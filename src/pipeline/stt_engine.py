import asyncio
import gc
import os
import sys
from datetime import datetime
import numpy as np
import torch
from faster_whisper import WhisperModel
from src.api.ipc import IPCSender
from src.pipeline.llm_postprocessor import LLMPostProcessor
from src.pipeline.text_cleaner import TextCleaner
from src.utils.error_reporter import error_reporter
from src.utils.logger import setup_logger
from src.utils.transcript_writer import TranscriptWriter

logger = setup_logger("STTEngine")


def _setup_cuda_dll_paths():
    """Registra dinámicamente las rutas de DLLs de CUDA en Windows."""
    if sys.platform == "win32":
        site_packages = os.path.join(sys.prefix, "Lib", "site-packages")
        nvidia_dir = os.path.join(site_packages, "nvidia")
        if os.path.exists(nvidia_dir):
            for root, dirs, files in os.walk(nvidia_dir):
                if any(f.endswith(".dll") for f in files):
                    try:
                        os.add_dll_directory(root)
                        os.environ["PATH"] = root + os.path.pathsep + os.environ.get("PATH", "")
                    except Exception:
                        pass


_setup_cuda_dll_paths()


class STTEngine:
    """Wrapper para el motor de transcripción Faster-Whisper optimizado para GPU."""

    def __init__(
        self,
        model_size: str = "large-v3",
        device: str = "cuda",
        compute_type: str = "float16",
        language: str | None = "es",
        beam_size: int = 10,
        patience: float = 2.0,
        temperature: float | list[float] = [0.0, 0.2, 0.4, 0.6, 0.8],
        condition_on_previous_text: bool = True,
        no_speech_threshold: float = 0.40,
        hallucination_silence_threshold: float = 0.60,
        min_confidence: float = -1.8,
        initial_prompt: str | None = None,
        llm_config: dict | None = None,
    ):
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.language = language
        self.beam_size = beam_size
        self.patience = patience
        self.temperature = temperature
        self.condition_on_previous_text = condition_on_previous_text
        self.no_speech_threshold = no_speech_threshold
        self.hallucination_silence_threshold = hallucination_silence_threshold
        self.initial_prompt = initial_prompt

        logger.info(f"Cargando modelo Faster-Whisper '{model_size}' en {device} ({compute_type})...")
        self.model = WhisperModel(
            model_size_or_path=model_size,
            device=device,
            compute_type=compute_type,
        )
        logger.info("Modelo Faster-Whisper cargado exitosamente.")

        # Escritor en disco (.md)
        self.writer = TranscriptWriter()

        # Post-procesador de texto por expresiones regulares
        self.cleaner = TextCleaner(min_confidence=min_confidence)

        # Post-procesador sintáctico LLM en CPU
        llm_cfg = llm_config or {}
        self.llm_postprocessor = LLMPostProcessor(
            enabled=llm_cfg.get("enabled", False),
            repo_id=llm_cfg.get("repo_id", "bartowski/Qwen2.5-3B-Instruct-GGUF"),
            filename=llm_cfg.get("filename", "Qwen2.5-3B-Instruct-Q4_K_M.gguf"),
            n_threads=llm_cfg.get("n_threads", 8),
            n_ctx=llm_cfg.get("n_ctx", 2048),
            temperature=llm_cfg.get("temperature", 0.0),
        )

        # Emisor de eventos desacoplado para Dashboard Web
        self.ipc = IPCSender()

        # Bandera de modo de prueba efímero
        self.is_test_mode = False

    def set_test_mode(self, enabled: bool) -> None:
        """Habilita o deshabilita el modo de prueba efímero."""
        self.is_test_mode = enabled
        logger.info(f"Modo de prueba STT: {'ACTIVADO (sin guardado en disco)' if enabled else 'DESACTIVADO (sesión en vivo)'}")

    def set_language(self, language: str | None) -> None:
        """Configura el idioma de transcripción ('es', 'en', o None para autodetectar)."""
        lang = None if language in (None, "auto", "null", "") else str(language).strip()
        self.language = lang
        logger.info(f"Idioma de transcripción actualizado a: {self.language or 'Auto-detección'}")

    async def process_loop(
        self,
        stt_queue: asyncio.Queue,
        stt_result_queue: asyncio.Queue | None = None,
    ) -> None:
        """Consumidor asíncrono: Extrae bloques de audio en memoria y realiza transcripción."""
        logger.info(f"Consumidor STT iniciado. (Modo Fusión: {'Activo' if stt_result_queue is not None else 'Directo'}).")

        while True:
            item = await stt_queue.get()
            if item is None:
                break

            if isinstance(item, tuple) and len(item) == 2:
                audio_data, chunk_id = item
            else:
                audio_data = item
                chunk_id = None

            try:
                loop = asyncio.get_running_loop()
                segments, info = await loop.run_in_executor(
                    None,
                    self._transcribe_in_memory,
                    audio_data,
                )

                # Limpieza y deduplicación de texto
                clean_text = self.cleaner.clean_segments(segments)

                if clean_text:
                    # Corrección gramatical profunda en CPU mediante LLM
                    if self.llm_postprocessor.enabled:
                        clean_text = await loop.run_in_executor(
                            None,
                            self.llm_postprocessor.correct_text,
                            clean_text,
                            self.language or "es",
                        )

                    ts = datetime.now().strftime("%H:%M:%S")

                    if stt_result_queue is not None and chunk_id is not None:
                        await stt_result_queue.put((clean_text, ts, chunk_id))
                    else:
                        if self.is_test_mode:
                            logger.info(f"[TEST] Transcripción efímera: {clean_text}")
                            self.ipc.send("test_transcript", {"timestamp": ts, "text": clean_text})
                        else:
                            logger.info(f"Transcripción: {clean_text}")
                            await loop.run_in_executor(None, self.writer.append, clean_text, ts)
                            self.ipc.send("transcript", {"timestamp": ts, "text": clean_text})

            except Exception as e:
                logger.error(f"Error durante la transcripción: {e}")
                error_reporter.report("STTEngine", e, {"audio_samples": len(audio_data) if audio_data is not None else 0})
            finally:
                stt_queue.task_done()


    def _transcribe_in_memory(self, audio_data: np.ndarray):
        """Inferencia síncrona con normalización dinámica AGC y parámetros de alta precisión."""
        max_val = float(np.max(np.abs(audio_data))) if audio_data is not None and audio_data.size > 0 else 0.0
        if max_val > 1e-4:
            target_peak = 0.75
            gain = min(target_peak / max_val, 25.0)
            norm_audio = (audio_data * gain).astype(np.float32)
        else:
            norm_audio = audio_data

        segments, info = self.model.transcribe(
            norm_audio,
            beam_size=self.beam_size,
            patience=self.patience,
            language=self.language,
            task="transcribe",
            temperature=self.temperature,
            vad_filter=False,
            condition_on_previous_text=self.condition_on_previous_text,
            no_speech_threshold=self.no_speech_threshold,
            hallucination_silence_threshold=self.hallucination_silence_threshold,
        )
        return list(segments), info

    def cleanup_vram(self) -> None:
        """Libera de forma explícita la memoria GPU y CPU al cerrar."""
        logger.info("Liberando memoria VRAM y modelos...")
        if hasattr(self, "model") and self.model:
            del self.model
            self.model = None
        if hasattr(self, "llm_postprocessor") and self.llm_postprocessor:
            self.llm_postprocessor.close()
        gc.collect()
        try:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
        logger.info("Recursos de memoria liberados.")

