import asyncio
import json
import socket
from typing import Callable, Awaitable

_DEFAULT_IPC_HOST = "127.0.0.1"
_DEFAULT_IPC_PORT = 9754      # Transcriptor -> Dashboard (Eventos de transcripción / VRAM)
_DEFAULT_CMD_PORT = 9755      # Dashboard -> Transcriptor (Comandos de control y dispositivos)


class IPCSender:
    """
    Emisor de eventos desacoplado basado en UDP localhost.
    Garantiza que el transcriptor principal nunca se bloquee ni falle
    si el dashboard no está activo o se reinicia.
    """

    def __init__(self, host: str = _DEFAULT_IPC_HOST, port: int = _DEFAULT_IPC_PORT):
        self.host = host
        self.port = port
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send(self, event_type: str, data: dict) -> None:
        """Envía un mensaje JSON de forma instantánea y no bloqueante."""
        try:
            payload = json.dumps({"type": event_type, "data": data}, ensure_ascii=False).encode("utf-8")
            self._sock.sendto(payload, (self.host, self.port))
        except Exception:
            pass

    def close(self) -> None:
        try:
            self._sock.close()
        except Exception:
            pass


class IPCReceiverProtocol(asyncio.DatagramProtocol):
    """Protocolo asíncrono para recibir datagramas UDP en el servidor FastAPI o Transcriptor."""

    def __init__(self, callback: Callable[[dict], Awaitable[None]]):
        self.callback = callback

    def datagram_received(self, data: bytes, addr: tuple):
        try:
            message = json.loads(data.decode("utf-8"))
            asyncio.create_task(self.callback(message))
        except Exception:
            pass


class IPCCommandSender:
    """Emisor de comandos desde el servidor web hacia el transcriptor (ej. cambiar dispositivos)."""

    def __init__(self, host: str = _DEFAULT_IPC_HOST, port: int = _DEFAULT_CMD_PORT):
        self.host = host
        self.port = port
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send_command(self, cmd: str, data: dict) -> None:
        try:
            payload = json.dumps({"cmd": cmd, "data": data}, ensure_ascii=False).encode("utf-8")
            self._sock.sendto(payload, (self.host, self.port))
        except Exception:
            pass

    def close(self) -> None:
        try:
            self._sock.close()
        except Exception:
            pass
