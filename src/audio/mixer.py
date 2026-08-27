import numpy as np


class AudioMixer:
    """
    Componente de responsabilidad única (SRP) para la mezcla y normalización de señales de audio.
    Garantiza una combinación segura en rango [-1.0, 1.0] manejando fallbacks de fuentes no disponibles.
    """

    @staticmethod
    def mix_signals(signal_a: np.ndarray, signal_b: np.ndarray) -> np.ndarray:
        """
        Mezcla dos señales float32 de 1 dimensión.
        Si una de las señales está vacía (fallback por fallo de dispositivo), retorna la señal disponible.
        """
        has_a = signal_a is not None and signal_a.size > 0
        has_b = signal_b is not None and signal_b.size > 0

        if has_a and has_b:
            min_len = min(len(signal_a), len(signal_b))
            combined = signal_a[:min_len] + signal_b[:min_len]
            return np.clip(combined, -1.0, 1.0).astype(np.float32)
        elif has_a:
            return signal_a.astype(np.float32)
        elif has_b:
            return signal_b.astype(np.float32)
        else:
            return np.array([], dtype=np.float32)
