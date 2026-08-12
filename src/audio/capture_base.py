from abc import ABC, abstractmethod
import numpy as np
import asyncio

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

    @staticmethod
    def normalize_and_resample(
        audio_data: np.ndarray, 
        original_sample_rate: int, 
        target_sample_rate: int = 16000
    ) -> np.ndarray:
        """
        Función pura (DRY) que convierte audio int16/float32 stereo/mono
        a un array unidimensional (mono) float32 normalizado a 16 kHz.
        """
        if audio_data.size == 0:
            return np.array([], dtype=np.float32)

        # Convertir estéreo a mono mediante promediado de canales
        if audio_data.ndim > 1 and audio_data.shape[1] > 1:
            audio_data = audio_data.mean(axis=1)
        elif audio_data.ndim > 1:
            audio_data = audio_data.flatten()

        # Normalizar a rango [-1.0, 1.0] si es entero
        if audio_data.dtype == np.int16:
            audio_data = audio_data.astype(np.float32) / 32768.0
        elif audio_data.dtype == np.int32:
            audio_data = audio_data.astype(np.float32) / 2147483648.0

        # Re-muestreo a 16 kHz si la tasa original difiere
        if original_sample_rate != target_sample_rate:
            num_target_samples = int(len(audio_data) * target_sample_rate / original_sample_rate)
            if num_target_samples > 0:
                audio_data = np.interp(
                    np.linspace(0, len(audio_data), num_target_samples, endpoint=False),
                    np.arange(len(audio_data)),
                    audio_data
                ).astype(np.float32)

        return audio_data.astype(np.float32)
