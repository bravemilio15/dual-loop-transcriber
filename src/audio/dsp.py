import numpy as np
from scipy.signal import butter, sosfilt, sosfilt_zi


class HighPassFilter:
    """
    Filtro Pasa-Altas Butterworth en formato Second-Order Sections (SOS).
    Mantiene estado temporal continuo (zi) para procesamiento en streaming sin artefactos de frontera.
    Diseñado para eliminar vibraciones mecánicas del chasis/ventiladores (<80 Hz) en el micrófono.
    """

    def __init__(self, cutoff: float = 80.0, sample_rate: int = 16000, order: int = 2):
        self.cutoff = cutoff
        self.sample_rate = sample_rate
        self.order = order
        self.sos = butter(self.order, self.cutoff, btype="highpass", fs=self.sample_rate, output="sos")
        self.zi = sosfilt_zi(self.sos)

    def process(self, chunk: np.ndarray) -> np.ndarray:
        """Aplica el filtro pasa-altas manteniendo la continuidad de estado entre tramas."""
        if chunk is None or chunk.size == 0:
            return chunk
        filtered, self.zi = sosfilt(self.sos, chunk, zi=self.zi)
        return filtered.astype(np.float32)

    def reset(self) -> None:
        """Reinicia las condiciones iniciales del filtro."""
        self.zi = sosfilt_zi(self.sos)
