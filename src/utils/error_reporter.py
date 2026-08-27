import json
import os
import traceback
from datetime import datetime
from src.utils.logger import setup_logger

logger = setup_logger("ErrorReporter")

_ERROR_LOG_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "transcripciones", "errores")


class ErrorReporter:
    """
    Gestor de registro estructurado (JSON lines) para capturar y persistir excepciones
    del sistema sin interrumpir la ejecución principal.
    """

    def __init__(self):
        os.makedirs(_ERROR_LOG_DIR, exist_ok=True)
        date_str = datetime.now().strftime("%Y-%m-%d")
        self.filepath = os.path.abspath(os.path.join(_ERROR_LOG_DIR, f"error_{date_str}.jsonl"))

    def report(self, module: str, error: Exception | str, context: dict | None = None) -> None:
        """Registra un error con traza completa y contexto en formato JSON Lines."""
        entry = {
            "timestamp": datetime.now().isoformat(),
            "module": module,
            "error_type": type(error).__name__ if isinstance(error, Exception) else "Error",
            "message": str(error),
            "traceback": traceback.format_exc() if isinstance(error, Exception) else None,
            "context": context or {}
        }

        try:
            with open(self.filepath, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception as e:
            logger.error(f"Fallo al guardar reporte de error estructurado: {e}")


# Instancia global reutilizable (Singleton de conveniencia)
error_reporter = ErrorReporter()
