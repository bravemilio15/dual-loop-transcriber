import asyncio
import os
import sys
import numpy as np
from faster_whisper import WhisperModel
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
        language: str = "es"
    ):
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.language = language

        logger.info(f"Cargando modelo Faster-Whisper '{model_size}' en {device} ({compute_type})...")
        self.model = WhisperModel(
            model_size_or_path=model_size,
            device=device,
            compute_type=compute_type
        )
        logger.info("Modelo Faster-Whisper cargado exitosamente.")

        # Escritor de transcripciones: crea el archivo .md de sesión al iniciar
        self.writer = TranscriptWriter()

    async def process_loop(self, stt_queue: asyncio.Queue) -> None:
        """Consumidor asíncrono: Extrae bloques de audio en memoria y realiza transcripción."""
        logger.info("Consumidor STT iniciado. Listo para transcribir.")
        
        while True:
            audio_data: np.ndarray = await stt_queue.get()
            if audio_data is None:
                break  # Señal de parada

            try:
                # Ejecutar la inferencia en un ejecutor de hilos para no bloquear el bucle de eventos
                loop = asyncio.get_running_loop()
                segments, info = await loop.run_in_executor(
                    None, 
                    self._transcribe_in_memory, 
                    audio_data
                )

                full_text = " ".join([seg.text.strip() for seg in segments if seg.text.strip()])
                if full_text:
                    logger.info(f"🗣️ Transcripción: {full_text}")
                    self.writer.append(full_text)

            except Exception as e:
                logger.error(f"Error durante la transcripción: {e}")
            finally:
                stt_queue.task_done()

    def _transcribe_in_memory(self, audio_data: np.ndarray):
        """Inferencia síncrona pasando directamente el array float32 en memoria (cero I/O a disco)."""
        segments, info = self.model.transcribe(
            audio_data,
            beam_size=5,
            language=self.language,
            task="transcribe",
            vad_filter=False,                  # El VAD ya fue aplicado previamente
            condition_on_previous_text=False,  # Evita alucinaciones o bucles repetitivos ("Gracias", "Ok")
            no_speech_threshold=0.6,           # Filtra alucinaciones cuando hay música de fondo
            hallucination_silence_threshold=1.0 # Evita re-generación en zonas de silencio relativo
        )
        return list(segments), info
