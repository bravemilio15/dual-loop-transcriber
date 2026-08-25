import asyncio
import os
import signal
import sys
import yaml

# Asegurar que el directorio raíz del proyecto esté en sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.audio import create_audio_capture
from src.pipeline import VADFilter, STTEngine
from src.utils.logger import setup_logger
from src.utils.memory_monitor import VRAMMonitor

logger = setup_logger("Main")

def load_config() -> dict:
    """Carga el archivo de configuración config.yaml."""
    config_path = os.path.join(os.path.dirname(__file__), "config.yaml")
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

async def main():
    config = load_config()
    audio_cfg = config["audio"]
    vad_cfg = config["vad"]
    stt_cfg = config["stt"]

    logger.info("=== Inicializando Transcriptor Local Dual ===")

    # Colas asíncronas para conectar Productor, Filtro y Consumidor
    audio_queue = asyncio.Queue(maxsize=100)
    stt_queue = asyncio.Queue(maxsize=20)

    # 1. Productor: Captura de Audio
    audio_capture = create_audio_capture(target_sample_rate=audio_cfg["sample_rate"])

    # 2. Filtro: Silero VAD en CPU
    vad_filter = VADFilter(
        threshold=vad_cfg["threshold"],
        sample_rate=audio_cfg["sample_rate"],
        frame_size=audio_cfg["frame_size"],
        max_speech_seconds=vad_cfg["max_speech_duration_s"],
        min_silence_duration_ms=vad_cfg["min_silence_duration_ms"]
    )

    # 3. Consumidor: Faster-Whisper en GPU
    stt_engine = STTEngine(
        model_size=stt_cfg["model_size"],
        device=stt_cfg["device"],
        compute_type=stt_cfg["compute_type"],
        language=stt_cfg.get("language", "es")
    )

    # 4. Monitor de VRAM
    vram_monitor = VRAMMonitor(interval_seconds=15.0)

    # Tareas asíncronas
    tasks = []

    try:
        # Iniciar captura de audio
        audio_capture.start(audio_queue)

        # Crear tareas de procesamiento
        vad_task = asyncio.create_task(vad_filter.process_loop(audio_queue, stt_queue))
        stt_task = asyncio.create_task(stt_engine.process_loop(stt_queue))
        vram_task = asyncio.create_task(vram_monitor.start())
        tasks.extend([vad_task, stt_task, vram_task])

        logger.info("🟢 Transcriptor en vivo activo. Presiona Ctrl+C para detener.")

        # Mantener el bucle principal en ejecución
        await asyncio.Event().wait()

    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("Deteniendo el sistema...")
    finally:
        audio_capture.stop()
        vram_monitor.stop()
        
        # Cancelar tareas asíncronas
        for t in tasks:
            t.cancel()
        
        await asyncio.gather(*tasks, return_exceptions=True)
        logger.info("Sistema detenido limpiamente.")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
