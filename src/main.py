import asyncio
import os
import subprocess
import sys
import time
import urllib.request
import webbrowser
import yaml

from dotenv import load_dotenv

# Cargar variables de entorno desde archivo .env si existe
load_dotenv()

# Asegurar que el directorio raíz del proyecto esté en sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.api.ipc import IPCReceiverProtocol, _DEFAULT_IPC_HOST, _DEFAULT_CMD_PORT
from src.audio import create_audio_capture
from src.pipeline import VADFilter, STTEngine, SpeakerDiarizer, TranscriptFuser
from src.utils.error_reporter import error_reporter
from src.utils.logger import setup_logger
from src.utils.memory_monitor import VRAMMonitor

logger = setup_logger("Main")


def load_config() -> dict:
    """Carga el archivo de configuración config.yaml."""
    config_path = os.path.join(os.path.dirname(__file__), "config.yaml")
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _start_dashboard_process(host: str, port: int) -> subprocess.Popen | None:
    """Inicia el servidor del dashboard como un subproceso independiente y aislado."""
    try:
        server_script = os.path.join(os.path.dirname(__file__), "api", "server.py")
        proc = subprocess.Popen(
            [sys.executable, server_script],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        # Esperar hasta 2 segundos a que el endpoint de salud responda
        health_url = f"http://{host}:{port}/health"
        for _ in range(20):
            try:
                with urllib.request.urlopen(health_url, timeout=0.2) as resp:
                    if resp.status == 200:
                        logger.info(f"Dashboard Web activo en http://{host}:{port}")
                        return proc
            except Exception:
                time.sleep(0.1)

        return proc
    except Exception as e:
        logger.warning(f"No se pudo iniciar el proceso del dashboard web: {e}")
        error_reporter.report("Main", e, {"stage": "dashboard_startup"})
        return None


async def main():
    config = load_config()
    audio_cfg = config["audio"]
    vad_cfg = config["vad"]
    stt_cfg = config["stt"]
    diar_cfg = config.get("diarizer", {})
    dash_cfg = config.get("dashboard", {})

    diar_enabled = diar_cfg.get("enabled", False)

    logger.info("=== Inicializando Transcriptor Local Dual ===")
    if diar_enabled:
        logger.info("Módulo de Diarización de Locutores: ACTIVADO (v0.2)")

    # 1. Iniciar servidor Dashboard Web en proceso separado
    dashboard_proc = None
    dash_enabled = dash_cfg.get("enabled", True)
    dash_host = dash_cfg.get("host", "127.0.0.1")
    dash_port = dash_cfg.get("port", 9753)

    if dash_enabled:
        dashboard_proc = _start_dashboard_process(dash_host, dash_port)
        if dash_cfg.get("auto_open", True):
            try:
                webbrowser.open(f"http://{dash_host}:{dash_port}")
            except Exception:
                pass

    # Colas asíncronas para conectar Productor, Filtro, Consumidores y Fuser
    audio_queue = asyncio.Queue(maxsize=100)
    stt_queue = asyncio.Queue(maxsize=20)
    diar_queue = asyncio.Queue(maxsize=20) if diar_enabled else None
    diar_result_queue = asyncio.Queue(maxsize=20) if diar_enabled else None
    stt_result_queue = asyncio.Queue(maxsize=20) if diar_enabled else None

    # 2. Productor: Captura de Audio Multiplataforma
    audio_capture = create_audio_capture(
        target_sample_rate=audio_cfg["sample_rate"],
        mic_gain=audio_cfg.get("mic_gain", 2.2),
        mic_enabled=audio_cfg.get("mic_enabled", True),
        high_pass_filter=audio_cfg.get("high_pass_filter", True),
    )

    # 3. Filtro: Silero VAD en CPU
    vad_filter = VADFilter(
        threshold=vad_cfg["threshold"],
        sample_rate=audio_cfg["sample_rate"],
        frame_size=audio_cfg["frame_size"],
        max_speech_seconds=vad_cfg["max_speech_duration_s"],
        min_silence_duration_ms=vad_cfg["min_silence_duration_ms"],
        pre_speech_duration_ms=vad_cfg.get("pre_speech_duration_ms", 160),
    )

    # 4. Consumidor STT: Faster-Whisper en GPU con TextCleaner, LLMPostProcessor e IPC
    stt_engine = STTEngine(
        model_size=stt_cfg["model_size"],
        device=stt_cfg["device"],
        compute_type=stt_cfg["compute_type"],
        language=stt_cfg.get("language", "es"),
        beam_size=stt_cfg.get("beam_size", 10),
        patience=stt_cfg.get("patience", 2.0),
        temperature=stt_cfg.get("temperature", [0.0, 0.2, 0.4, 0.6, 0.8]),
        condition_on_previous_text=stt_cfg.get("condition_on_previous_text", True),
        no_speech_threshold=stt_cfg.get("no_speech_threshold", 0.40),
        hallucination_silence_threshold=stt_cfg.get("hallucination_silence_threshold", 0.60),
        min_confidence=stt_cfg.get("min_confidence", -1.8),
        initial_prompt=None,
        llm_config=config.get("llm", {}),
    )

    # 5. Diarizador y Fuser (v0.2)
    speaker_diarizer = None
    fuser = None
    if diar_enabled:
        speaker_diarizer = SpeakerDiarizer(
            model=diar_cfg.get("model", "speechbrain/spkrec-ecapa-voxceleb"),
            device=diar_cfg.get("device", "cuda"),
            cosine_threshold=diar_cfg.get("cosine_threshold", 0.75),
            max_speakers=diar_cfg.get("max_speakers", 10),
        )
        fuser = TranscriptFuser(
            writer=stt_engine.writer,
            ipc=stt_engine.ipc,
            timeout_s=5.0,
        )

    # Canal de control UDP para recibir comandos del dashboard en caliente
    async def handle_control_command(cmd_dict: dict):
        cmd = cmd_dict.get("cmd")
        data = cmd_dict.get("data", {})
        if cmd == "set_devices":
            mic = data.get("mic_id")
            loopback = data.get("loopback_id")
            logger.info(f"Aplicando cambio dinámico de dispositivos: Mic={mic}, Loopback={loopback}")
            audio_capture.reconfigure_devices(mic_id=mic, loopback_id=loopback)
        elif cmd == "set_mode":
            mode = data.get("mode", "live")
            is_test = mode == "test"
            stt_engine.set_test_mode(is_test)
            if fuser is not None:
                fuser.set_test_mode(is_test)
        elif cmd == "set_language":
            lang = data.get("language")
            stt_engine.set_language(lang)
        elif cmd == "set_vad_threshold":
            threshold = data.get("threshold", 0.15)
            vad_filter.set_threshold(threshold)
        elif cmd == "set_mute":
            channel = data.get("channel")
            muted = data.get("muted", False)
            audio_capture.set_mute(channel, muted)
        elif cmd == "rename_speaker":
            sid = data.get("speaker_id")
            alias = data.get("alias")
            if speaker_diarizer and sid and alias:
                speaker_diarizer.rename_speaker(sid, alias)

    loop = asyncio.get_running_loop()
    cmd_transport = None
    try:
        cmd_transport, _ = await loop.create_datagram_endpoint(
            lambda: IPCReceiverProtocol(handle_control_command),
            local_addr=(_DEFAULT_IPC_HOST, _DEFAULT_CMD_PORT)
        )
        logger.info(f"Canal de comandos de control activo en {_DEFAULT_IPC_HOST}:{_DEFAULT_CMD_PORT}")
    except Exception as e:
        logger.warning(f"No se pudo enlazar canal de comandos UDP: {e}")

    # 6. Monitor de VRAM
    vram_monitor = VRAMMonitor(interval_seconds=10.0)

    # Tareas asíncronas
    tasks = []

    try:
        # Iniciar captura de audio
        audio_capture.start(audio_queue)

        # Crear tareas de procesamiento
        vad_task = asyncio.create_task(vad_filter.process_loop(audio_queue, stt_queue, diar_queue))
        stt_task = asyncio.create_task(stt_engine.process_loop(stt_queue, stt_result_queue))
        vram_task = asyncio.create_task(vram_monitor.start())
        tasks.extend([vad_task, stt_task, vram_task])

        if diar_enabled and speaker_diarizer and fuser:
            diar_task = asyncio.create_task(speaker_diarizer.process_loop(diar_queue, diar_result_queue))
            fuser_task = asyncio.create_task(fuser.process_loop(stt_result_queue, diar_result_queue))
            tasks.extend([diar_task, fuser_task])

        logger.info("Transcriptor en vivo activo con Diarización. Presiona Ctrl+C para detener.")

        # Mantener el bucle principal en ejecución
        await asyncio.Event().wait()

    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("Deteniendo el sistema...")
    except Exception as e:
        logger.error(f"Fallo crítico en bucle principal: {e}")
        error_reporter.report("Main", e, {"stage": "runtime_loop"})
    finally:
        audio_capture.stop()
        vram_monitor.stop()

        if cmd_transport:
            cmd_transport.close()

        # Cancelar tareas asíncronas
        for t in tasks:
            t.cancel()

        await asyncio.gather(*tasks, return_exceptions=True)

        if stt_engine.writer:
            stt_engine.writer.close()

        # Liberar memoria de GPU y CPU explícitamente
        stt_engine.cleanup_vram()
        if speaker_diarizer:
            speaker_diarizer.cleanup()

        # Finalizar proceso del dashboard web
        if dashboard_proc:
            try:
                dashboard_proc.terminate()
                dashboard_proc.wait(timeout=1.0)
            except Exception:
                pass

        logger.info("Sistema detenido limpiamente.")



if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
