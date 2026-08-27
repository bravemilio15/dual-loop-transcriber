import asyncio
import os
import sys
import uvicorn
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from dotenv import load_dotenv

load_dotenv()

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from src.api.ipc import IPCReceiverProtocol, IPCCommandSender, _DEFAULT_IPC_HOST, _DEFAULT_IPC_PORT
from src.audio.device_manager import list_audio_devices
from src.utils.logger import setup_logger

logger = setup_logger("DashboardServer")

_DASHBOARD_DIR = os.path.join(os.path.dirname(__file__), "dashboard")
_HTML_PATH = os.path.join(_DASHBOARD_DIR, "index.html")
_CSS_DIR = os.path.join(_DASHBOARD_DIR, "css")
_JS_DIR = os.path.join(_DASHBOARD_DIR, "js")

os.makedirs(_CSS_DIR, exist_ok=True)
os.makedirs(_JS_DIR, exist_ok=True)


class DeviceSelectionRequest(BaseModel):
    mic_id: str | None = None
    loopback_id: str | None = None


class ModeSelectionRequest(BaseModel):
    mode: str  # "live" o "test"


class LanguageSelectionRequest(BaseModel):
    language: str | None = "es"  # "es", "en", o None / "auto"


class VADThresholdRequest(BaseModel):
    threshold: float



class MuteRequest(BaseModel):
    channel: str  # "mic" o "loopback"
    muted: bool


class SpeakerRenameRequest(BaseModel):
    speaker_id: str
    alias: str



class ConnectionManager:
    """
    Gestiona las conexiones WebSocket con colas asíncronas dedicadas por cliente.
    Evita concurrencia en escrituras de socket y descarta paquetes antiguos en clientes lentos.
    """

    def __init__(self):
        self.active_connections: dict[WebSocket, asyncio.Queue] = {}

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        queue = asyncio.Queue(maxsize=100)
        self.active_connections[websocket] = queue
        asyncio.create_task(self._client_sender(websocket, queue))
        logger.info(f"Cliente WebSocket conectado (Total: {len(self.active_connections)})")

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            del self.active_connections[websocket]
            logger.info(f"Cliente WebSocket desconectado (Total: {len(self.active_connections)})")

    async def _client_sender(self, websocket: WebSocket, queue: asyncio.Queue):
        """Worker dedicado para serializar el envío de mensajes a un cliente específico."""
        try:
            while websocket in self.active_connections:
                message = await queue.get()
                await websocket.send_json(message)
                queue.task_done()
        except Exception:
            self.disconnect(websocket)

    async def broadcast(self, message: dict):
        """Distribuye el mensaje de forma no bloqueante a todas las colas de clientes activos."""
        for ws, q in list(self.active_connections.items()):
            try:
                if q.full():
                    try:
                        q.get_nowait()
                        q.task_done()
                    except Exception:
                        pass
                q.put_nowait(message)
            except Exception:
                self.disconnect(ws)


manager = ConnectionManager()
cmd_sender = IPCCommandSender()


async def handle_ipc_message(message: dict):
    """Callback invocado cuando el emisor IPC envía un nuevo evento (transcripción, VRAM, niveles)."""
    await manager.broadcast(message)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Inicia el receptor de datagramas UDP para recibir eventos del transcriptor."""
    loop = asyncio.get_running_loop()
    transport, protocol = await loop.create_datagram_endpoint(
        lambda: IPCReceiverProtocol(handle_ipc_message),
        local_addr=(_DEFAULT_IPC_HOST, _DEFAULT_IPC_PORT)
    )
    logger.info(f"Receptor IPC de eventos activo en {_DEFAULT_IPC_HOST}:{_DEFAULT_IPC_PORT}")
    try:
        yield
    finally:
        transport.close()
        cmd_sender.close()


app = FastAPI(title="Dual Loop Transcriber Dashboard", lifespan=lifespan)

# Montar archivos estáticos CSS y JS
app.mount("/css", StaticFiles(directory=_CSS_DIR), name="css")
app.mount("/js", StaticFiles(directory=_JS_DIR), name="js")


@app.get("/", response_class=HTMLResponse)
async def get_dashboard():
    """Sirve la página HTML del dashboard."""
    if os.path.exists(_HTML_PATH):
        with open(_HTML_PATH, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>Error: Archivo index.html no encontrado</h1>", status_code=404)


@app.get("/health")
async def health_check():
    """Endpoint de comprobación de salud para el proceso principal."""
    return JSONResponse(content={"status": "ok", "service": "dual-loop-transcriber-dashboard"})


@app.get("/api/devices")
async def get_audio_devices():
    """Retorna la lista de dispositivos de micrófono y monitores de audio del sistema."""
    devices = list_audio_devices()
    return JSONResponse(content=devices)


@app.post("/api/devices/select")
async def select_audio_devices(req: DeviceSelectionRequest):
    """Envía la solicitud de reconfiguración de dispositivos al transcriptor en caliente."""
    cmd_sender.send_command("set_devices", {
        "mic_id": req.mic_id,
        "loopback_id": req.loopback_id
    })
    logger.info(f"Comando de selección de dispositivos enviado: Mic={req.mic_id}, Loopback={req.loopback_id}")
    return JSONResponse(content={"status": "success", "message": "Dispositivos actualizados"})


@app.post("/api/mode")
async def set_operating_mode(req: ModeSelectionRequest):
    """Cambia el modo de operación entre 'live' (sesión grabada) y 'test' (prueba efímera)."""
    cmd_sender.send_command("set_mode", {"mode": req.mode})
    logger.info(f"Modo de operación solicitado: {req.mode}")
    return JSONResponse(content={"status": "success", "mode": req.mode})


@app.post("/api/language")
async def set_transcription_language(req: LanguageSelectionRequest):
    """Configura el idioma de transcripción en caliente ('es', 'en', o 'auto')."""
    cmd_sender.send_command("set_language", {"language": req.language})
    logger.info(f"Idioma de transcripción solicitado: {req.language}")
    return JSONResponse(content={"status": "success", "language": req.language})


@app.post("/api/vad/threshold")
async def set_vad_threshold(req: VADThresholdRequest):

    """Ajusta dinámicamente el umbral de sensibilidad de Silero VAD en tiempo real."""
    cmd_sender.send_command("set_vad_threshold", {"threshold": req.threshold})
    logger.info(f"Comando de umbral VAD enviado: {req.threshold:.2f}")
    return JSONResponse(content={"status": "success", "threshold": req.threshold})


@app.post("/api/devices/mute")
async def set_device_mute(req: MuteRequest):
    """Silencia o desactiva el silencio de un canal específico (mic o loopback)."""
    cmd_sender.send_command("set_mute", {"channel": req.channel, "muted": req.muted})
    logger.info(f"Comando de mute enviado: Canal={req.channel}, Silenciado={req.muted}")
    return JSONResponse(content={"status": "success", "channel": req.channel, "muted": req.muted})


@app.post("/api/speaker/rename")
async def rename_speaker(req: SpeakerRenameRequest):
    """Renombra un locutor asignándole un alias personalizado en caliente."""
    cmd_sender.send_command("rename_speaker", {"speaker_id": req.speaker_id, "alias": req.alias})
    logger.info(f"Comando de renombramiento de locutor enviado: '{req.speaker_id}' -> '{req.alias}'")
    return JSONResponse(content={"status": "success", "speaker_id": req.speaker_id, "alias": req.alias})



@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """Endpoint WebSocket para suscripción de eventos en tiempo real."""
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception:
        manager.disconnect(websocket)


def run_server(host: str = "127.0.0.1", port: int = 9753):
    """Función de arranque del servidor uvicorn."""
    uvicorn.run(app, host=host, port=port, log_level="warning", ws="websockets")


if __name__ == "__main__":
    run_server()
