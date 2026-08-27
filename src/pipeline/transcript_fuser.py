import asyncio
import time
from src.api.ipc import IPCSender
from src.utils.logger import setup_logger
from src.utils.transcript_writer import TranscriptWriter

logger = setup_logger("TranscriptFuser")


class TranscriptFuser:
    """
    Sincroniza y fusiona de manera thread-safe y no bloqueante los resultados
    paralelos de transcripción (STT) y clasificación de locutor (Diarización) por chunk_id.
    """

    def __init__(
        self,
        writer: TranscriptWriter,
        ipc: IPCSender,
        timeout_s: float = 5.0,
    ):
        self.writer = writer
        self.ipc = ipc
        self.timeout_s = timeout_s
        self._pending: dict[int, dict] = {}
        self._lock = asyncio.Lock()
        self.is_test_mode = False

    def set_test_mode(self, enabled: bool) -> None:
        """Habilita o deshabilita el modo de prueba efímero."""
        self.is_test_mode = enabled

    async def _flush_entry(self, chunk_id: int, entry: dict) -> None:
        """Escribe en disco y emite por IPC la línea consolidada con locutor."""
        text = entry.get("text", "")
        ts = entry.get("ts", "")
        speaker = entry.get("speaker", "Desconocido")

        if not text:
            return

        formatted_line = f"**[{ts}] [{speaker}]:** {text}"

        if self.is_test_mode:
            logger.info(f"[TEST] {formatted_line}")
            self.ipc.send("test_transcript", {
                "timestamp": ts,
                "speaker": speaker,
                "text": text,
            })
        else:
            logger.info(f"Transcripción consolidada: [{speaker}] {text}")
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, self.writer.append_raw, formatted_line)
            self.ipc.send("transcript", {
                "timestamp": ts,
                "speaker": speaker,
                "text": text,
            })

    async def _handle_stt_result(self, text: str, ts: str, chunk_id: int) -> None:
        async with self._lock:
            if chunk_id not in self._pending:
                self._pending[chunk_id] = {
                    "text": text,
                    "ts": ts,
                    "created_at": time.monotonic(),
                }
            else:
                self._pending[chunk_id]["text"] = text
                self._pending[chunk_id]["ts"] = ts
                if "speaker" in self._pending[chunk_id]:
                    entry = self._pending.pop(chunk_id)
                    await self._flush_entry(chunk_id, entry)

    async def _handle_diar_result(self, speaker: str, chunk_id: int) -> None:
        async with self._lock:
            if chunk_id not in self._pending:
                self._pending[chunk_id] = {
                    "speaker": speaker,
                    "created_at": time.monotonic(),
                }
            else:
                self._pending[chunk_id]["speaker"] = speaker
                if "text" in self._pending[chunk_id]:
                    entry = self._pending.pop(chunk_id)
                    await self._flush_entry(chunk_id, entry)

    async def _timeout_sweeper(self) -> None:
        """Limpia periódicamente entradas incompletas que excedieron el tiempo de espera."""
        while True:
            await asyncio.sleep(1.0)
            now = time.monotonic()
            timed_out_ids = []

            async with self._lock:
                for cid, entry in list(self._pending.items()):
                    if now - entry.get("created_at", now) >= self.timeout_s:
                        timed_out_ids.append((cid, entry))

                for cid, entry in timed_out_ids:
                    self._pending.pop(cid, None)
                    if "text" in entry:
                        entry.setdefault("speaker", "Desconocido")
                        await self._flush_entry(cid, entry)

    async def process_loop(
        self,
        stt_result_queue: asyncio.Queue,
        diar_result_queue: asyncio.Queue,
    ) -> None:
        """Bucle principal de escucha concurrente de STT, Diarización y Timeout."""
        logger.info("Fuser de Transcripción y Diarización iniciado.")

        async def stt_worker():
            while True:
                item = await stt_result_queue.get()
                if item is None:
                    break
                text, ts, chunk_id = item
                await self._handle_stt_result(text, ts, chunk_id)
                stt_result_queue.task_done()

        async def diar_worker():
            while True:
                item = await diar_result_queue.get()
                if item is None:
                    break
                speaker, chunk_id = item
                await self._handle_diar_result(speaker, chunk_id)
                diar_result_queue.task_done()

        sweeper_task = asyncio.create_task(self._timeout_sweeper())
        stt_task = asyncio.create_task(stt_worker())
        diar_task = asyncio.create_task(diar_worker())

        try:
            await asyncio.gather(stt_task, diar_task)
        finally:
            sweeper_task.cancel()
