import asyncio
import pynvml
from src.api.ipc import IPCSender
from src.utils.logger import setup_logger

logger = setup_logger("MemoryMonitor")


class VRAMMonitor:
    """Monitor asíncrono para verificar el consumo de VRAM en tiempo real."""
    
    def __init__(self, interval_seconds: float = 10.0):
        self.interval = interval_seconds
        self._running = False
        self._initialized = False
        self._ipc = IPCSender()
        
        try:
            pynvml.nvmlInit()
            self.handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            self.gpu_name = pynvml.nvmlDeviceGetName(self.handle)
            if isinstance(self.gpu_name, bytes):
                self.gpu_name = self.gpu_name.decode("utf-8")
            self._initialized = True
        except Exception as e:
            logger.warning(f"No se pudo inicializar NVML para monitoreo de GPU: {e}")

    async def start(self) -> None:
        """Inicia el monitoreo continuo de VRAM en segundo plano."""
        if not self._initialized:
            return
        
        self._running = True
        logger.info(f"Monitoreo de VRAM iniciado para: {self.gpu_name}")
        
        while self._running:
            try:
                info = pynvml.nvmlDeviceGetMemoryInfo(self.handle)
                used_mb = info.used / (1024 ** 2)
                total_mb = info.total / (1024 ** 2)
                percent = (info.used / info.total) * 100
                
                logger.info(f"VRAM Uso: {used_mb:.1f} MB / {total_mb:.1f} MB ({percent:.1f}%)")
                self._ipc.send("vram", {
                    "used_mb": round(used_mb, 1),
                    "total_mb": round(total_mb, 1),
                    "percent": round(percent, 1),
                    "gpu": self.gpu_name
                })
            except Exception as e:
                logger.error(f"Error al leer estado de VRAM: {e}")
                
            await asyncio.sleep(self.interval)

    def stop(self) -> None:
        """Detiene la tarea de monitoreo."""
        self._running = False
        if self._initialized:
            try:
                pynvml.nvmlShutdown()
            except Exception:
                pass
