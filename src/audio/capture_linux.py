import asyncio
from src.audio.capture_base import BaseAudioCapture
from src.utils.logger import setup_logger

logger = setup_logger("CaptureLinux")

class LinuxAudioCapture(BaseAudioCapture):
    """Implementación de captura para Linux (PipeWire / sounddevice)."""

    def __init__(self, target_sample_rate: int = 16000):
        super().__init__(target_sample_rate=target_sample_rate)

    def start(self, output_queue: asyncio.Queue) -> None:
        """Stub de inicio para entornos Linux/PipeWire."""
        self.is_running = True
        logger.info("Captura en Linux (PipeWire) no inicializada en entorno Windows.")

    def stop(self) -> None:
        """Detiene la captura en Linux."""
        self.is_running = False
