import sys
from src.audio.capture_base import BaseAudioCapture

def create_audio_capture(target_sample_rate: int = 16000, mic_gain: float = 2.0) -> BaseAudioCapture:
    """Patrón Factory: Retorna la implementación adecuada según el sistema operativo."""
    if sys.platform == "win32":
        from src.audio.capture_win import WindowsAudioCapture
        return WindowsAudioCapture(target_sample_rate=target_sample_rate)
    else:
        from src.audio.capture_linux import LinuxAudioCapture
        return LinuxAudioCapture(target_sample_rate=target_sample_rate, mic_gain=mic_gain)
