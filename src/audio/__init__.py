import sys
from src.audio.capture_base import BaseAudioCapture
from src.audio.capture_win import WindowsAudioCapture
from src.audio.capture_linux import LinuxAudioCapture

def create_audio_capture(target_sample_rate: int = 16000) -> BaseAudioCapture:
    """Patrón Factory: Retorna la implementación adecuada según el sistema operativo."""
    if sys.platform == "win32":
        return WindowsAudioCapture(target_sample_rate=target_sample_rate)
    else:
        return LinuxAudioCapture(target_sample_rate=target_sample_rate)
