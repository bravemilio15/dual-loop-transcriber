import asyncio
import os
import sys
from datetime import datetime
import numpy as np
from faster_whisper import WhisperModel
from src.api.ipc import IPCSender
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
        model_size: str = "large-v3-turbo",
        device: str = "cuda",
        compute_type: str = "int8_float16",
        language: str = "es",
        beam_size: int = 5,
        no_speech_threshold: float = 0.60,
        hallucination_silence_threshold: float = 0.60,
        min_confidence: float = -1.0,
        initial_prompt: str | None = None,
        temperature: float = 0.0,
    ):
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.language = language
        self.beam_size = beam_size
        self.temperature = temperature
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

        # Post-procesador de texto
        self.cleaner = TextCleaner(min_confidence=min_confidence)

        # Emisor de eventos desacoplado para Dashboard Web
        self.ipc = IPCSender()

        # Bandera de modo de prueba efímero
        self.is_test_mode = False

    def set_test_mode(self, enabled: bool) -> None:
        """Habilita o deshabilita el modo de prueba efímero."""
        self.is_test_mode = enabled
        logger.info(f"Modo de prueba STT: {'ACTIVADO (sin guardado en disco)' if enabled else 'DESACTIVADO (sesión en vivo)'}")

    async def process_loop(self, stt_queue: asyncio.Queue) -> None:
        """Consumidor asíncrono: Extrae bloques de audio en memoria y realiza transcripción."""
        logger.info("Consumidor STT iniciado. Listo para transcribir.")

        while True:
            audio_data: np.ndarray = await stt_queue.get()
            if audio_data is None:
                break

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
                    ts = datetime.now().strftime("%H:%M:%S")

                    if self.is_test_mode:
                        # Modo prueba: emitir evento especial sin persistir en archivo .md
                        logger.info(f"[TEST] Transcripción efímera: {clean_text}")
                        self.ipc.send("test_transcript", {"timestamp": ts, "text": clean_text})
                    else:
                        # Modo sesión en vivo: persistir en .md y emitir
                        logger.info(f"Transcripción: {clean_text}")
                        await loop.run_in_executor(None, self.writer.append, clean_text, ts)
                        self.ipc.send("transcript", {"timestamp": ts, "text": clean_text})

            except Exception as e:
                logger.error(f"Error durante la transcripción: {e}")
                error_reporter.report("STTEngine", e, {"audio_samples": len(audio_data) if audio_data is not None else 0})
            finally:
                stt_queue.task_done()

    def _transcribe_in_memory(self, audio_data: np.ndarray):
        """Inferencia síncrona con normalización dinámica AGC para audios y voces de bajo volumen."""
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
            language=self.language,
            task="transcribe",
            temperature=self.temperature,
            vad_filter=False,
            condition_on_previous_text=False,
            no_speech_threshold=self.no_speech_threshold,
            hallucination_silence_threshold=self.hallucination_silence_threshold,
        )
        return list(segments), info
