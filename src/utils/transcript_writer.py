import os
from datetime import datetime
from src.utils.logger import setup_logger

logger = setup_logger("TranscriptWriter")

# Carpeta donde se guardarán todas las transcripciones
_TRANSCRIPCIONES_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "transcripciones")


class TranscriptWriter:
    """
    Guarda los fragmentos de transcripción en un archivo .md por sesión.
    El nombre del archivo usa la fecha y hora exacta de inicio como identificador único.
    """

    def __init__(self):
        os.makedirs(_TRANSCRIPCIONES_DIR, exist_ok=True)
        
        # Seed única basada en el instante exacto de arranque de la sesión
        session_start = datetime.now()
        seed = session_start.strftime("%Y-%m-%d_%H-%M-%S")
        self.filepath = os.path.abspath(
            os.path.join(_TRANSCRIPCIONES_DIR, f"sesion_{seed}.md")
        )

        # Escribir el encabezado del archivo una sola vez al iniciar
        with open(self.filepath, "w", encoding="utf-8") as f:
            f.write(f"# Transcripción de Sesión\n\n")
            f.write(f"**Inicio:** {session_start.strftime('%d/%m/%Y a las %H:%M:%S')}  \n")
            f.write(f"**Archivo:** `{os.path.basename(self.filepath)}`\n\n")
            f.write("---\n\n")

        logger.info(f"Transcripción guardándose en: {self.filepath}")

    def append(self, text: str) -> None:
        """Añade un nuevo fragmento de texto al archivo de transcripción con su timestamp."""
        timestamp = datetime.now().strftime("%H:%M:%S")
        linea = f"**[{timestamp}]** {text}\n\n"

        with open(self.filepath, "a", encoding="utf-8") as f:
            f.write(linea)
