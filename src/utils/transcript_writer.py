import os
from datetime import datetime
from src.utils.logger import setup_logger

logger = setup_logger("TranscriptWriter")

_TRANSCRIPCIONES_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "transcripciones")


class TranscriptWriter:
    """
    Guarda los fragmentos de transcripción en un archivo .md por sesión.
    El nombre del archivo usa la fecha y hora exacta de inicio como identificador único.
    """

    def __init__(self):
        os.makedirs(_TRANSCRIPCIONES_DIR, exist_ok=True)
        
        session_start = datetime.now()
        seed = session_start.strftime("%Y-%m-%d_%H-%M-%S")
        self.filepath = os.path.abspath(
            os.path.join(_TRANSCRIPCIONES_DIR, f"sesion_{seed}.md")
        )

        # Inicializar el archivo con encabezado
        with open(self.filepath, "w", encoding="utf-8") as f:
            f.write("# Transcripción de Sesión\n\n")
            f.write(f"**Inicio:** {session_start.strftime('%d/%m/%Y a las %H:%M:%S')}  \n")
            f.write(f"**Archivo:** `{os.path.basename(self.filepath)}`\n\n")
            f.write("---\n\n")

        self._file = open(self.filepath, "a", encoding="utf-8", buffering=1)
        logger.info(f"Transcripción guardándose en: {self.filepath}")

    def append(self, text: str, timestamp_str: str | None = None) -> tuple[str, str]:
        """
        Añade un fragmento de texto al archivo de transcripción con timestamp.
        Retorna (timestamp, texto).
        """
        ts = timestamp_str or datetime.now().strftime("%H:%M:%S")
        linea = f"**[{ts}]** {text}\n\n"

        try:
            self._file.write(linea)
            self._file.flush()
        except Exception as e:
            logger.error(f"Error al escribir en archivo de transcripción: {e}")

        return ts, text

    def append_raw(self, formatted_line: str) -> None:
        """
        Escribe una línea ya estructurada y formateada (ej. con locutor y timestamp) directamente al archivo.
        """
        try:
            self._file.write(f"{formatted_line}\n\n")
            self._file.flush()
        except Exception as e:
            logger.error(f"Error al escribir línea raw en archivo de transcripción: {e}")

    def close(self) -> None:
        """Cierra el manejador de archivo si está abierto."""
        if hasattr(self, "_file") and self._file and not self._file.closed:
            try:
                self._file.flush()
                self._file.close()
            except Exception:
                pass

    def __del__(self):
        self.close()
