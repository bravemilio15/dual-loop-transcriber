import asyncio
import threading
import time
import numpy as np
import pyaudiowpatch as pyaudio
from src.audio.capture_base import BaseAudioCapture
from src.utils.logger import setup_logger

logger = setup_logger("CaptureWin")

# Intervalo en segundos para verificar si el dispositivo de salida cambió
_DEVICE_CHECK_INTERVAL = 3.0


def _get_default_loopback(py_audio_instance) -> tuple[dict, dict | None]:
    """
    Retorna el dispositivo de salida predeterminado y su loopback correspondiente.
    Busca por nombre del dispositivo de salida. Si no hay coincidencia, retorna el primer loopback.
    """
    wasapi_info = py_audio_instance.get_host_api_info_by_type(pyaudio.paWASAPI)
    default_speakers = py_audio_instance.get_device_info_by_index(wasapi_info["defaultOutputDevice"])

    loopback_device = None
    for dev in py_audio_instance.get_loopback_device_info_generator():
        if default_speakers["name"] in dev["name"]:
            loopback_device = dev
            break

    if not loopback_device:
        loopback_devices = list(py_audio_instance.get_loopback_device_info_generator())
        loopback_device = loopback_devices[0] if loopback_devices else None

    return default_speakers, loopback_device


class WindowsAudioCapture(BaseAudioCapture):
    """Captura de audio para Windows 11 usando WASAPI Loopback y Micrófono."""

    def __init__(self, target_sample_rate: int = 16000):
        super().__init__(target_sample_rate=target_sample_rate)
        self.py_audio = None
        self.stream_loopback = None
        self.stream_mic = None
        self.thread = None
        self.loop = None
        self.queue = None
        self._current_loopback_index: int | None = None
        self._current_mic_index: int | None = None

    def start(self, output_queue: asyncio.Queue) -> None:
        """Inicia los hilos de captura de audio en segundo plano."""
        self.queue = output_queue
        self.loop = asyncio.get_running_loop()
        self.is_running = True

        self.thread = threading.Thread(target=self._capture_worker, daemon=True)
        self.thread.start()
        logger.info("Captura de audio en Windows (WASAPI Loopback + Mic) iniciada.")

    def _open_streams(self) -> tuple:
        """Abre los streams de loopback y micrófono. Retorna los parámetros de cada stream."""
        _, loopback_device = _get_default_loopback(self.py_audio)

        if not loopback_device:
            raise RuntimeError("No se encontró ningún dispositivo WASAPI Loopback activo.")

        speaker_rate = int(loopback_device["defaultSampleRate"])
        speaker_channels = loopback_device["maxInputChannels"]

        stream_loopback = self.py_audio.open(
            format=pyaudio.paInt16,
            channels=speaker_channels,
            rate=speaker_rate,
            input=True,
            input_device_index=loopback_device["index"],
            frames_per_buffer=1024
        )
        self._current_loopback_index = loopback_device["index"]
        logger.info(f"Loopback activo: {loopback_device['name']} ({speaker_rate}Hz, {speaker_channels} canales)")

        # Micrófono
        stream_mic = None
        mic_rate = None
        mic_channels = None
        try:
            wasapi_info = self.py_audio.get_host_api_info_by_type(pyaudio.paWASAPI)
            mic_info = self.py_audio.get_device_info_by_index(wasapi_info["defaultInputDevice"])
            mic_rate = int(mic_info["defaultSampleRate"])
            mic_channels = mic_info["maxInputChannels"]
            stream_mic = self.py_audio.open(
                format=pyaudio.paInt16,
                channels=mic_channels,
                rate=mic_rate,
                input=True,
                input_device_index=mic_info["index"],
                frames_per_buffer=1024
            )
            self._current_mic_index = mic_info["index"]
            logger.info(f"Microfono activo: {mic_info['name']}")
        except Exception as mic_err:
            logger.warning(f"No se pudo abrir el microfono: {mic_err}")

        return stream_loopback, speaker_rate, speaker_channels, stream_mic, mic_rate, mic_channels

    def _device_changed(self) -> bool:
        """Verifica si el dispositivo de salida predeterminado cambió desde la última comprobación."""
        try:
            wasapi_info = self.py_audio.get_host_api_info_by_type(pyaudio.paWASAPI)
            current_out_index = wasapi_info["defaultOutputDevice"]
            current_in_index = wasapi_info["defaultInputDevice"]

            # Encontrar el loopback que corresponde al nuevo dispositivo de salida
            default_speakers = self.py_audio.get_device_info_by_index(current_out_index)
            new_loopback_index = None
            for dev in self.py_audio.get_loopback_device_info_generator():
                if default_speakers["name"] in dev["name"]:
                    new_loopback_index = dev["index"]
                    break

            if new_loopback_index is None:
                loopback_devices = list(self.py_audio.get_loopback_device_info_generator())
                if loopback_devices:
                    new_loopback_index = loopback_devices[0]["index"]

            loopback_changed = new_loopback_index != self._current_loopback_index
            mic_changed = current_in_index != self._current_mic_index

            if loopback_changed:
                logger.info(f"Cambio de dispositivo de SALIDA detectado (idx {self._current_loopback_index} -> {new_loopback_index}). Reconectando...")
            if mic_changed:
                logger.info(f"Cambio de dispositivo de ENTRADA/MICROFONO detectado (idx {self._current_mic_index} -> {current_in_index}). Reconectando...")

            return loopback_changed or mic_changed
        except Exception:
            return False

    def _close_streams(self, stream_loopback, stream_mic) -> None:
        """Cierra los streams abiertos sin terminar PyAudio."""
        for stream in (stream_loopback, stream_mic):
            if stream:
                try:
                    stream.stop_stream()
                    stream.close()
                except Exception:
                    pass

    def _capture_worker(self) -> None:
        """Worker en hilo secundario con reconexión automática ante cambio de dispositivo."""
        try:
            self.py_audio = pyaudio.PyAudio()
            stream_loopback, speaker_rate, speaker_channels, stream_mic, mic_rate, mic_channels = self._open_streams()

            last_device_check = time.monotonic()

            while self.is_running:
                # Verificar cambio de dispositivo cada _DEVICE_CHECK_INTERVAL segundos
                now = time.monotonic()
                if now - last_device_check >= _DEVICE_CHECK_INTERVAL:
                    last_device_check = now
                    if self._device_changed():
                        self._close_streams(stream_loopback, stream_mic)
                        stream_loopback, speaker_rate, speaker_channels, stream_mic, mic_rate, mic_channels = self._open_streams()
                        continue

                # Leer audio del sistema (loopback)
                try:
                    data_loopback = stream_loopback.read(1024, exception_on_overflow=False)
                    raw_loopback = np.frombuffer(data_loopback, dtype=np.int16)
                    norm_loopback = self.normalize_and_resample(
                        raw_loopback, speaker_rate, self.target_sample_rate, num_channels=speaker_channels
                    )
                except Exception:
                    norm_loopback = np.array([], dtype=np.float32)

                # Leer audio del micrófono
                norm_mic = np.array([], dtype=np.float32)
                if stream_mic:
                    try:
                        data_mic = stream_mic.read(1024, exception_on_overflow=False)
                        raw_mic = np.frombuffer(data_mic, dtype=np.int16)
                        norm_mic = self.normalize_and_resample(
                            raw_mic, mic_rate, self.target_sample_rate, num_channels=mic_channels
                        )
                    except Exception:
                        pass

                # Mezclar loopback y micrófono sin atenuación de volumen
                if norm_loopback.size > 0 and norm_mic.size > 0:
                    min_len = min(len(norm_loopback), len(norm_mic))
                    combined = np.clip(norm_loopback[:min_len] + norm_mic[:min_len], -1.0, 1.0)
                elif norm_loopback.size > 0:
                    combined = norm_loopback
                else:
                    combined = norm_mic

                if combined.size > 0 and self.loop and self.loop.is_running():
                    asyncio.run_coroutine_threadsafe(self.queue.put(combined), self.loop)

        except Exception as e:
            logger.error(f"Fallo en el hilo de captura WASAPI: {e}")
        finally:
            self._cleanup()

    def stop(self) -> None:
        """Detiene la captura de audio."""
        self.is_running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=1.0)
        logger.info("Captura de audio detenida.")

    def _cleanup(self) -> None:
        """Cierra streams y libera PyAudio."""
        for stream in (self.stream_loopback, self.stream_mic):
            if stream:
                try:
                    stream.stop_stream()
                    stream.close()
                except Exception:
                    pass
        if self.py_audio:
            try:
                self.py_audio.terminate()
            except Exception:
                pass
