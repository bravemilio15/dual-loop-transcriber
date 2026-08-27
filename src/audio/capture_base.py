import math
from abc import ABC, abstractmethod
import asyncio
import numpy as np
from scipy.signal import resample_poly

class BaseAudioCapture(ABC):
    """Interfaz abstracta para la captura de audio en directo."""

    def __init__(self, target_sample_rate: int = 16000):
        self.target_sample_rate = target_sample_rate
        self.is_running = False

    @abstractmethod
    def start(self, output_queue: asyncio.Queue) -> None:
        """Inicia la captura de audio y envía bloques normalizados (16kHz float32) a la cola."""
        pass

    @abstractmethod
    def stop(self) -> None:
        """Detiene la captura de audio y libera los recursos del dispositivo."""
        pass

    def reconfigure_devices(self, mic_id: str | int | None = None, loopback_id: str | int | None = None) -> None:
        """Reconfigura dinámicamente los dispositivos de entrada/loopback en caliente."""
        pass

    @staticmethod
    def _dispatch_to_queue(loop: asyncio.AbstractEventLoop | None, queue: asyncio.Queue | None, data: np.ndarray) -> None:
        """Método helper threadsafe (DRY) para transferir bloques de audio al evento asíncrono."""
        if data is not None and data.size > 0 and loop and loop.is_running() and queue:
            asyncio.run_coroutine_threadsafe(queue.put(data), loop)


    @staticmethod
    def normalize_and_resample(
        audio_data: np.ndarray, 
        original_sample_rate: int, 
        target_sample_rate: int = 16000,
        num_channels: int = 1
    ) -> np.ndarray:
        """
        Función pura (DRY) que convierte audio int16/float32 stereo/multicanal
        a un array unidimensional (mono) float32 normalizado a 16 kHz [-1.0, 1.0].
        """
        if audio_data.size == 0:
            return np.array([], dtype=np.float32)

        # 1. Si el audio viene en 1D pero el stream es multicanal, remodelar a 2D (muestras, canales)
        if audio_data.ndim == 1 and num_channels > 1:
            if audio_data.size % num_channels == 0:
                audio_data = audio_data.reshape(-1, num_channels)

        # 2. Normalizar valores int16/int32 a float32 en rango [-1.0, 1.0] INMEDIATAMENTE
        if audio_data.dtype == np.int16:
            audio_data = audio_data.astype(np.float32) / 32768.0
        elif audio_data.dtype == np.int32:
            audio_data = audio_data.astype(np.float32) / 2147483648.0
        else:
            audio_data = audio_data.astype(np.float32)

        # 3. Convertir estéreo/multicanal a mono mediante promediado de canales
        if audio_data.ndim > 1 and audio_data.shape[1] > 1:
            audio_data = audio_data.mean(axis=1)
        elif audio_data.ndim > 1:
            audio_data = audio_data.flatten()

        # 4. Re-muestreo filtrado con anti-aliasing (scipy.signal.resample_poly)
        if original_sample_rate != target_sample_rate and len(audio_data) > 0:
            gcd = math.gcd(original_sample_rate, target_sample_rate)
            up = target_sample_rate // gcd
            down = original_sample_rate // gcd
            audio_data = resample_poly(audio_data, up, down).astype(np.float32)

        return audio_data.astype(np.float32)
