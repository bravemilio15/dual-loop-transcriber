import asyncio
import queue
import subprocess
import threading
import time
import numpy as np
from src.api.ipc import IPCSender
from src.audio.capture_base import BaseAudioCapture
from src.audio.dsp import HighPassFilter
from src.audio.mixer import AudioMixer
from src.utils.logger import setup_logger

logger = setup_logger("CaptureLinux")


def _get_best_linux_source() -> str | None:
    """Detecta y prioriza el micrófono integrado activo de la laptop."""
    try:
        res = subprocess.run(["pactl", "list", "sources", "short"], capture_output=True, text=True, timeout=1.5)
        if res.returncode == 0:
            sources = [line.split("\t")[1] for line in res.stdout.strip().split("\n") if line and len(line.split("\t")) > 1]
            
            # Prioridad 1: Micrófono Integrado Digital (Mic2)
            for s in sources:
                if "monitor" not in s and ("Mic2" in s or "digital" in s.lower()):
                    return s

            # Prioridad 2: Fuente por defecto de pactl
            res_def = subprocess.run(["pactl", "get-default-source"], capture_output=True, text=True, timeout=1.0)
            if res_def.returncode == 0 and res_def.stdout.strip():
                return res_def.stdout.strip()

            # Prioridad 3: Cualquier entrada que no sea monitor
            for s in sources:
                if "monitor" not in s:
                    return s
    except Exception:
        pass
    return None


def _get_default_linux_sink_monitor() -> str | None:
    """Obtiene el monitor del sink predeterminado de audio del sistema."""
    try:
        res = subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True, timeout=1.5)
        if res.returncode == 0 and res.stdout.strip():
            return f"{res.stdout.strip()}.monitor"
    except Exception:
        pass
    return None


class LinuxAudioCapture(BaseAudioCapture):
    """
    Captura de audio multihilo sincronizada y desacoplada para Linux (PipeWire / PulseAudio).
    Garantiza continuidad acústica estricta de 16 kHz para Silero VAD y Faster-Whisper.
    """

    def __init__(
        self,
        target_sample_rate: int = 16000,
        mic_gain: float = 2.2,
        mic_enabled: bool = True,
        high_pass_filter: bool = True,
    ):
        super().__init__(target_sample_rate=target_sample_rate)
        self.mic_gain = mic_gain
        self.mic_enabled = mic_enabled
        self.high_pass_filter = high_pass_filter
        self.hpf = HighPassFilter(cutoff=80.0, sample_rate=target_sample_rate) if high_pass_filter else None

        self.loop = None
        self.queue = None
        self._ipc = IPCSender()

        self._mic_id: str | None = None
        self._loopback_id: str | None = None

        self._mic_queue = queue.Queue(maxsize=60)
        self._loop_queue = queue.Queue(maxsize=60)

        self._mic_proc: subprocess.Popen | None = None
        self._loop_proc: subprocess.Popen | None = None

        self._mic_thread: threading.Thread | None = None
        self._loop_thread: threading.Thread | None = None
        self._mixer_thread: threading.Thread | None = None

        self._stop_event = threading.Event()
        self._reconfig_lock = threading.Lock()

        self.is_mic_muted = False
        self.is_loop_muted = False

    def set_mute(self, channel: str, muted: bool) -> None:
        """Activa o desactiva el silenciamiento por hardware/software de un canal específico."""
        if channel == "mic":
            self.is_mic_muted = bool(muted)
            logger.info(f"Canal Micrófono {'SILENCIADO' if muted else 'ACTIVO'}")
        elif channel in ("loopback", "pc"):
            self.is_loop_muted = bool(muted)
            logger.info(f"Canal Audio PC {'SILENCIADO' if muted else 'ACTIVO'}")

    def start(self, output_queue: asyncio.Queue) -> None:
        """Inicia los hilos de captura y mezcla en segundo plano."""
        self.queue = output_queue
        self.loop = asyncio.get_running_loop()
        self.is_running = True
        self._start_capture_threads()
        logger.info(
            f"Captura de audio Linux iniciada (Mic: {'Habilitado' if self.mic_enabled else 'Deshabilitado - Loopback Puro'}, "
            f"HPF 80Hz: {'Activo' if self.high_pass_filter else 'Inactivo'})."
        )

    def reconfigure_devices(self, mic_id: str | None = None, loopback_id: str | None = None) -> None:
        """Reconfigura en caliente los dispositivos seleccionados de forma segura."""
        with self._reconfig_lock:
            logger.info(f"Reconfigurando dispositivos en caliente: Mic={mic_id}, Loopback={loopback_id}")
            self._mic_id = mic_id
            self._loopback_id = loopback_id

            self._stop_capture_threads()
            self._start_capture_threads()

    def _start_capture_threads(self) -> None:
        """Inicia los subprocesos parec y los hilos lectores sincronizados."""
        self._stop_event.clear()

        # Limpiar colas de residuos
        while not self._mic_queue.empty():
            try:
                self._mic_queue.get_nowait()
            except Exception:
                break

        while not self._loop_queue.empty():
            try:
                self._loop_queue.get_nowait()
            except Exception:
                break

        # Determinar fuentes activas
        mic_source = self._mic_id or _get_best_linux_source()
        loop_source = self._loopback_id or _get_default_linux_sink_monitor()

        # 1. Hilo Lector de Micrófono
        if self.mic_enabled and mic_source and mic_source != "disabled":
            try:
                self._mic_proc = subprocess.Popen(
                    [
                        "parec",
                        "-d", str(mic_source),
                        "--raw",
                        "--format=s16le",
                        "--rate=16000",
                        "--channels=1",
                        "--latency-msec=20"
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    bufsize=0
                )
                self._mic_thread = threading.Thread(
                    target=self._reader_worker,
                    args=(self._mic_proc, self._mic_queue, "Mic"),
                    daemon=True
                )
                self._mic_thread.start()
                logger.info(f"Micrófono Linux activo en: {mic_source}")
            except Exception as e:
                logger.warning(f"No se pudo iniciar stream de micrófono: {e}")
        else:
            logger.info("Micrófono deshabilitado (Zero-Mic / Loopback Puro activo).")

        # 2. Hilo Lector de Loopback (Audio del Sistema)
        if loop_source and loop_source != "disabled":
            try:
                self._loop_proc = subprocess.Popen(
                    [

                        "parec",
                        "-d", str(loop_source),
                        "--raw",
                        "--format=s16le",
                        "--rate=16000",
                        "--channels=1",
                        "--latency-msec=20"
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    bufsize=0
                )
                self._loop_thread = threading.Thread(
                    target=self._reader_worker,
                    args=(self._loop_proc, self._loop_queue, "Loopback"),
                    daemon=True
                )
                self._loop_thread.start()
                logger.info(f"Loopback Linux activo en: {loop_source}")
            except Exception as e:
                logger.warning(f"No se pudo iniciar stream de loopback: {e}")
        else:
            logger.info("Loopback del sistema deshabilitado o no configurado.")

        # 3. Hilo Mezclador Sincronizado
        self._mixer_thread = threading.Thread(target=self._mixer_worker, daemon=True)
        self._mixer_thread.start()

    def _stop_capture_threads(self) -> None:
        """Detiene y une de forma limpia los procesos y subhilos de captura."""
        self._stop_event.set()

        for proc in [self._mic_proc, self._loop_proc]:
            if proc:
                try:
                    proc.terminate()
                    proc.wait(timeout=0.3)
                except Exception:
                    pass

        self._mic_proc = None
        self._loop_proc = None

        if self._mic_thread and self._mic_thread.is_alive():
            self._mic_thread.join(timeout=0.2)
        if self._loop_thread and self._loop_thread.is_alive():
            self._loop_thread.join(timeout=0.2)
        if self._mixer_thread and self._mixer_thread.is_alive():
            self._mixer_thread.join(timeout=0.2)

        self._mic_thread = None
        self._loop_thread = None
        self._mixer_thread = None

    @staticmethod
    def _read_exact(stream, n_bytes: int) -> bytes | None:
        """Lee exactamente n_bytes de una tubería unbuffered, acumulando lecturas parciales."""
        buf = bytearray()
        while len(buf) < n_bytes:
            chunk = stream.read(n_bytes - len(buf))
            if not chunk:
                return None
            buf.extend(chunk)
        return bytes(buf)

    def _reader_worker(self, proc: subprocess.Popen, out_queue: queue.Queue, label: str) -> None:
        """Lee bloques de 512 muestras (1024 bytes = 32ms) del proceso parec sin romper el ciclo por lecturas parciales."""
        chunk_bytes = 512 * 2  # 512 muestras int16 = 1024 bytes
        while not self._stop_event.is_set():
            try:
                if not proc.stdout:
                    break
                data = self._read_exact(proc.stdout, chunk_bytes)
                if not data:
                    break
                arr = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
                if label == "Mic":
                    if self.hpf is not None:
                        arr = self.hpf.process(arr)
                    if self.mic_gain > 1.0:
                        arr = np.tanh(arr * self.mic_gain).astype(np.float32)


                # Si la cola está llena, descartar la más antigua para mantener baja latencia
                if out_queue.full():
                    try:
                        out_queue.get_nowait()
                    except Exception:
                        pass
                out_queue.put(arr)
            except Exception:
                break

    def _mixer_worker(self) -> None:
        """Sincroniza y mezcla muestras de 512 elementos manteniendo flujo temporal continuo a 16 kHz."""
        iter_count = 0

        while not self._stop_event.is_set() and self.is_running:
            mic_active = self._mic_proc is not None and self._mic_proc.poll() is None
            loop_active = self._loop_proc is not None and self._loop_proc.poll() is None

            # Obtener tramas de las colas de forma no bloqueante
            try:
                mic_chunk = self._mic_queue.get_nowait() if mic_active else None
            except queue.Empty:
                mic_chunk = None

            try:
                loop_chunk = self._loop_queue.get_nowait() if loop_active else None
            except queue.Empty:
                loop_chunk = None

            if self.is_mic_muted:
                mic_chunk = None

            if self.is_loop_muted:
                loop_chunk = None

            if mic_chunk is None and loop_chunk is None:
                time.sleep(0.005)
                continue

            # AGC adaptativo en Loopback si el volumen del reproductor viene bajo
            if loop_chunk is not None:
                raw_loop_rms = float(np.sqrt(np.mean(loop_chunk ** 2)))
                if 0.0003 < raw_loop_rms < 0.04:
                    l_gain = min(0.06 / raw_loop_rms, 8.0)
                    loop_chunk = np.tanh(loop_chunk * l_gain).astype(np.float32)

            if mic_chunk is not None and loop_chunk is not None:
                combined = AudioMixer.mix_signals(mic_chunk, loop_chunk)
            elif mic_chunk is not None:
                combined = mic_chunk
            else:
                combined = loop_chunk

            # Medir niveles RMS de cada canal
            mic_rms = float(np.sqrt(np.mean(mic_chunk ** 2))) if mic_chunk is not None and mic_chunk.size > 0 else 0.0
            loop_rms = float(np.sqrt(np.mean(loop_chunk ** 2))) if loop_chunk is not None and loop_chunk.size > 0 else 0.0

            iter_count += 1
            if iter_count % 6 == 0:
                if self.is_mic_muted:
                    mic_status = "muted"
                else:
                    mic_status = "ok" if (mic_active and mic_rms > 0.003) else ("warn" if mic_active else "error")

                if self.is_loop_muted:
                    loop_status = "muted"
                else:
                    loop_status = "ok" if (loop_active and loop_rms > 0.003) else ("warn" if loop_active else "error")

                self._ipc.send("audio_levels", {
                    "mic_level": 0.0 if self.is_mic_muted else min(round(mic_rms * 12, 3), 1.0),
                    "mic_rms": 0.0 if self.is_mic_muted else round(mic_rms, 4),
                    "mic_status": mic_status,
                    "is_mic_muted": self.is_mic_muted,
                    "loopback_level": 0.0 if self.is_loop_muted else min(round(loop_rms * 12, 3), 1.0),
                    "loopback_rms": 0.0 if self.is_loop_muted else round(loop_rms, 4),
                    "loopback_status": loop_status,
                    "is_loop_muted": self.is_loop_muted
                })

            if combined.size > 0:
                self._dispatch_to_queue(self.loop, self.queue, combined)

    def stop(self) -> None:
        """Detiene limpiamente la captura."""
        self.is_running = False
        self._stop_capture_threads()
        logger.info("Captura de audio en Linux detenida.")
