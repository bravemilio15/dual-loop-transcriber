import os
import sys
from huggingface_hub import hf_hub_download
from src.utils.logger import setup_logger

logger = setup_logger("LLMPostProcessor")


class LLMPostProcessor:
    """
    Post-procesador gramatical y sintáctico en CPU basado en Qwen GGUF y llama-cpp-python.
    Optimizado para inferencia en los P-cores del Intel Core i9-14900HX sin tocar la VRAM.
    """

    def __init__(
        self,
        enabled: bool = True,
        repo_id: str = "bartowski/Qwen2.5-3B-Instruct-GGUF",
        filename: str = "Qwen2.5-3B-Instruct-Q4_K_M.gguf",
        model_path: str | None = None,
        n_threads: int = 8,
        n_ctx: int = 2048,
        temperature: float = 0.0,
    ):
        self.enabled = enabled
        self.repo_id = repo_id
        self.filename = filename
        self.custom_model_path = model_path
        self.n_threads = n_threads
        self.n_ctx = n_ctx
        self.temperature = temperature
        self.llm = None
        self._initialized = False

        if self.enabled:
            self._load_model()

    def _get_model_file(self) -> str:
        """Obtiene la ruta local del archivo .gguf o lo descarga de Hugging Face."""
        if self.custom_model_path and os.path.exists(self.custom_model_path):
            return self.custom_model_path

        token = os.environ.get("HF_TOKEN", None)
        logger.info(f"Descargando/Verificando modelo GGUF '{self.filename}' desde '{self.repo_id}'...")
        path = hf_hub_download(
            repo_id=self.repo_id,
            filename=self.filename,
            token=token,
        )
        logger.info(f"Modelo GGUF listo en: {path}")
        return path

    def _load_model(self) -> None:
        """Carga el modelo GGUF en memoria RAM de CPU."""
        try:
            from llama_cpp import Llama

            model_file = self._get_model_file()
            logger.info(f"Inicializando Llama en CPU ({self.n_threads} hilos, ctx={self.n_ctx})...")
            self.llm = Llama(
                model_path=model_file,
                n_threads=self.n_threads,
                n_threads_batch=self.n_threads,
                n_ctx=self.n_ctx,
                n_gpu_layers=0,  # 100% en CPU (0 VRAM)
                verbose=False,
            )
            self._initialized = True
            logger.info("Post-procesador LLM en CPU inicializado correctamente.")
        except Exception as e:
            logger.warning(f"No se pudo cargar el modelo LLM en CPU: {e}. Se continuará sin post-procesamiento.")
            self._initialized = False

    def correct_text(self, text: str, language: str = "es") -> str:
        """
        Corrige puntuación, ortografía y concordancia gramatical del texto transcrito.
        Retorna el texto corregido o el texto original en caso de fallo o fallback.
        """
        if not self.enabled or not self._initialized or not self.llm:
            return text

        cleaned_input = text.strip()
        if len(cleaned_input) < 4:
            return text

        sys_prompt = (
            "Eres un corrector de transcripciones de audio altamente preciso. "
            "Recibirás texto transcrito por un sistema STT. "
            "Tu tarea es corregir ÚNICAMENTE: ortografía, acentuación, puntuación y concordancia gramatical obvia. "
            "Reglas estrictas:\n"
            "1. NO agregues comentarios, explicaciones, saludos ni introducciones.\n"
            "2. NO inventes información ni cambies el sentido de lo dicho.\n"
            "3. Devuelve ÚNICAMENTE el texto final corregido."
        )

        messages = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": f"Transcripción original:\n{cleaned_input}"},
        ]

        try:
            response = self.llm.create_chat_completion(
                messages=messages,
                temperature=self.temperature,
                max_tokens=min(len(cleaned_input.split()) * 3 + 64, 512),
            )
            corrected = response["choices"][0]["message"]["content"].strip()
            
            # Sanitización de comillas extras o prefijos
            if corrected.startswith('"') and corrected.endswith('"'):
                corrected = corrected[1:-1].strip()
            if corrected.startswith("Transcripción corregida:"):
                corrected = corrected.replace("Transcripción corregida:", "").strip()

            if corrected:
                return corrected
            return text
        except Exception as e:
            logger.error(f"Error en post-procesamiento LLM: {e}")
            return text

    def close(self) -> None:
        """Libera la memoria del modelo LLM de la RAM."""
        if self.llm:
            del self.llm
            self.llm = None
        self._initialized = False
