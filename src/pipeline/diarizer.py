import asyncio
import gc
import threading
import numpy as np
import torch
from src.utils.logger import setup_logger

logger = setup_logger("SpeakerDiarizer")


class SpeakerDiarizer:
    """
    Identificador y clasificador acústico de locutores basado en embeddings ECAPA-TDNN
    y clustering en línea por similitud coseno sobre turnos de habla discretos.
    """

    def __init__(
        self,
        model: str = "speechbrain/spkrec-ecapa-voxceleb",
        device: str = "cuda",
        cosine_threshold: float = 0.75,
        max_speakers: int = 10,
    ):
        self.model_name = model
        if torch.cuda.is_available() and device.startswith("cuda"):
            self.device = "cuda:0" if device == "cuda" else device
        else:
            self.device = "cpu"
        self.cosine_threshold = cosine_threshold
        self.max_speakers = max_speakers

        self.speaker_memory: dict[str, np.ndarray] = {}
        self.speaker_aliases: dict[str, str] = {}
        self._lock = threading.Lock()
        self._next_speaker_id: int = 1

        logger.info(f"Cargando modelo de embeddings de locutor ({self.model_name}) en {self.device}...")
        try:
            from speechbrain.inference.speaker import EncoderClassifier
            self.classifier = EncoderClassifier.from_hparams(
                source=self.model_name,
                run_opts={"device": self.device},
            )
            logger.info("Modelo ECAPA-TDNN inicializado exitosamente.")
        except Exception as e:
            logger.error(f"Fallo al cargar modelo de diarización: {e}")
            self.classifier = None

    def get_embedding(self, audio_chunk: np.ndarray) -> np.ndarray | None:
        """Extrae el embedding acústico de 192 dimensiones normalizado L2."""
        if self.classifier is None or audio_chunk is None or audio_chunk.size == 0:
            return None

        tensor = torch.from_numpy(audio_chunk).unsqueeze(0).to(self.device)
        with torch.no_grad():
            emb = self.classifier.encode_batch(tensor).squeeze().detach().cpu().numpy()

        norm = np.linalg.norm(emb)
        if norm > 1e-6:
            return (emb / norm).astype(np.float32)
        return emb.astype(np.float32)

    def get_speaker_label(self, audio_chunk: np.ndarray) -> str:
        """Clasifica el turno de habla contra el banco de centroides de locutores en memoria."""
        emb = self.get_embedding(audio_chunk)
        if emb is None:
            return "Desconocido"

        with self._lock:
            if not self.speaker_memory:
                label = f"Locutor {self._next_speaker_id}"
                self.speaker_memory[label] = emb
                self._next_speaker_id += 1
                return self.speaker_aliases.get(label, label)

            # Comparación por similitud coseno contra centroides existentes
            sims = {
                spk: float(np.dot(emb, centroid))
                for spk, centroid in self.speaker_memory.items()
            }
            best_spk, best_score = max(sims.items(), key=lambda item: item[1])

            if best_score >= self.cosine_threshold:
                # Actualización adaptativa del centroide (EMA 85/15)
                updated = 0.85 * self.speaker_memory[best_spk] + 0.15 * emb
                norm = np.linalg.norm(updated)
                self.speaker_memory[best_spk] = (updated / norm).astype(np.float32)
                assigned_label = best_spk
            elif len(self.speaker_memory) < self.max_speakers:
                assigned_label = f"Locutor {self._next_speaker_id}"
                self.speaker_memory[assigned_label] = emb
                self._next_speaker_id += 1
                logger.info(f"Nuevo locutor detectado: {assigned_label} (Similitud máx previa: {best_score:.2f})")
            else:
                assigned_label = best_spk

            return self.speaker_aliases.get(assigned_label, assigned_label)

    def rename_speaker(self, speaker_id: str, alias: str) -> bool:
        """Asigna un alias persistente a un locutor identificado."""
        with self._lock:
            if speaker_id in self.speaker_memory or any(alias_orig == speaker_id for alias_orig in self.speaker_aliases):
                self.speaker_aliases[speaker_id] = alias
                logger.info(f"Locutor '{speaker_id}' renombrado a '{alias}'")
                return True
            self.speaker_aliases[speaker_id] = alias
            return True

    async def process_loop(self, diar_queue: asyncio.Queue, result_queue: asyncio.Queue) -> None:
        """Consumidor asíncrono que procesa chunks de audio en paralelo a STT."""
        logger.info("Consumidor de Diarización iniciado.")
        loop = asyncio.get_running_loop()

        while True:
            item = await diar_queue.get()
            if item is None:
                break

            try:
                audio_chunk, chunk_id = item
                label = await loop.run_in_executor(None, self.get_speaker_label, audio_chunk)
                await result_queue.put((label, chunk_id))
            except Exception as e:
                logger.error(f"Error en diarización de chunk: {e}")
                if isinstance(item, tuple) and len(item) == 2:
                    await result_queue.put(("Desconocido", item[1]))
            finally:
                diar_queue.task_done()

    def cleanup(self) -> None:
        """Libera los recursos del modelo de diarización de memoria."""
        logger.info("Liberando modelo de Diarización...")
        with self._lock:
            self.speaker_memory.clear()
            self.speaker_aliases.clear()
            if hasattr(self, "classifier") and self.classifier is not None:
                del self.classifier
                self.classifier = None

        gc.collect()
        if torch.cuda.is_available():
            try:
                torch.cuda.empty_cache()
            except Exception:
                pass
        logger.info("Recursos de Diarización liberados.")
