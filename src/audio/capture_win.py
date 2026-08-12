import asyncio
import threading
import numpy as np
import pyaudiowpatch as pyaudio
from src.audio.capture_base import BaseAudioCapture
from src.utils.logger import setup_logger

logger = setup_logger("CaptureWin")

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

    def start(self, output_queue: asyncio.Queue) -> None:
        """Inicia los hilos de captura de audio en segundo plano."""
        self.queue = output_queue
        self.loop = asyncio.get_running_loop()
        self.is_running = True
        
        self.thread = threading.Thread(target=self._capture_worker, daemon=True)
        self.thread.start()
        logger.info("Captura de audio en Windows (WASAPI Loopback + Mic) iniciada.")

    def _capture_worker(self) -> None:
        """Worker en hilo secundario para evitar el bloqueo del bucle principal de asyncio."""
        try:
            self.py_audio = pyaudio.PyAudio()

            # Obtener dispositivo de salida predeterminado en modo Loopback (WASAPI)
            wasapi_info = self.py_audio.get_host_api_info_by_type(pyaudio.paWASAPI)
            default_speakers = self.py_audio.get_device_info_by_index(wasapi_info["defaultOutputDevice"])
            
            # Buscar el dispositivo loopback para los altavoces
            loopback_device = None
            for dev in self.py_audio.get_loopback_device_info_generator():
                if dev["name"] == default_speakers["name"]:
                    loopback_device = dev
                    break
            if not loopback_device:
                loopback_device = self.py_audio.get_default_wasapi_loopback_device()

            speaker_rate = int(loopback_device["defaultSampleRate"])
            speaker_channels = loopback_device["maxInputChannels"]

            logger.info(f"Dispositivo Loopback detectado: {loopback_device['name']} ({speaker_rate}Hz, {speaker_channels} canales)")

            # Abrir stream de audio del sistema (loopback)
            self.stream_loopback = self.py_audio.open(
                format=pyaudio.paInt16,
                channels=speaker_channels,
                rate=speaker_rate,
                input=True,
                input_device_index=loopback_device["index"],
                frames_per_buffer=1024
            )

            # Intentar abrir micrófono por defecto
            try:
                mic_info = self.py_audio.get_default_input_device_info()
                mic_rate = int(mic_info["defaultSampleRate"])
                mic_channels = mic_info["maxInputChannels"]
                self.stream_mic = self.py_audio.open(
                    format=pyaudio.paInt16,
                    channels=mic_channels,
                    rate=mic_rate,
                    input=True,
                    input_device_index=mic_info["index"],
                    frames_per_buffer=1024
                )
                logger.info(f"Micrófono detectado: {mic_info['name']}")
            except Exception as mic_err:
                logger.warning(f"No se pudo abrir el micrófono (solo captura de sistema activa): {mic_err}")
                self.stream_mic = None

            while self.is_running:
                # Leer audio del sistema
                try:
                    data_loopback = self.stream_loopback.read(1024, exception_on_overflow=False)
                    raw_loopback = np.frombuffer(data_loopback, dtype=np.int16)
                    norm_loopback = self.normalize_and_resample(raw_loopback, speaker_rate, self.target_sample_rate)
                except Exception:
                    norm_loopback = np.array([], dtype=np.float32)

                # Leer audio del micrófono
                norm_mic = np.array([], dtype=np.float32)
                if self.stream_mic:
                    try:
                        data_mic = self.stream_mic.read(1024, exception_on_overflow=False)
                        raw_mic = np.frombuffer(data_mic, dtype=np.int16)
                        norm_mic = self.normalize_and_resample(raw_mic, mic_rate, self.target_sample_rate)
                    except Exception:
                        pass

                # Mezclar/combinar canales de audio
                if norm_loopback.size > 0 and norm_mic.size > 0:
                    min_len = min(len(norm_loopback), len(norm_mic))
                    combined = (norm_loopback[:min_len] + norm_mic[:min_len]) * 0.5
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
