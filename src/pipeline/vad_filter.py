import asyncio
import torch
import numpy as np
from src.utils.logger import setup_logger

logger = setup_logger("VADFilter")


class VADFilter:
    """
    Filtro de Detección de Actividad Vocal (VAD) basado en Silero VAD (CPU).
    Elimina silencios y ruidos, segmentando solo los fragmentos con voz.
    """

    def __init__(
        self,
        threshold: float = 0.08,
        sample_rate: int = 16000,
        frame_size: int = 512,
        max_speech_seconds: float = 30.0,
        min_silence_duration_ms: int = 380
    ):
        self.threshold = threshold
        self.sample_rate = sample_rate
        self.frame_size = frame_size
        self.max_speech_samples = int(max_speech_seconds * sample_rate)
        self.min_silence_frames = max(4, int((min_silence_duration_ms / 1000.0) * sample_rate / frame_size))

        logger.info("Cargando Silero VAD en CPU...")
        self.model, _ = torch.hub.load(
            repo_or_dir="snakers4/silero-vad",
            model="silero_vad",
            force_reload=False,
            onnx=False,
            trust_repo=True
        )
        self.model.to("cpu")
        self.model.eval()

        self.audio_buffer = np.array([], dtype=np.float32)
        self.speech_chunks = []
        self.silence_counter = 0
        self._frame_count = 0

    def set_threshold(self, value: float) -> None:
        """Actualiza dinámicamente el umbral de sensibilidad de Silero VAD en tiempo real."""
        clamped = max(0.01, min(float(value), 0.95))
        self.threshold = clamped
        logger.info(f"Umbral VAD actualizado dinámicamente a: {self.threshold:.2f}")

    async def process_loop(self, input_queue: asyncio.Queue, stt_queue: asyncio.Queue) -> None:
        """Procesa continuamente el audio entrante, descartando silencio y agrupando voz."""
        logger.info("Filtro VAD iniciado en segundo plano.")

        while True:
            audio_chunk = await input_queue.get()
            if audio_chunk is None:
                break

            self.audio_buffer = np.concatenate((self.audio_buffer, audio_chunk))

            # Procesar el buffer en ventanas fijas de 512 muestras (32 ms a 16 kHz)
            while len(self.audio_buffer) >= self.frame_size:
                frame = self.audio_buffer[:self.frame_size]
                self.audio_buffer = self.audio_buffer[self.frame_size:]

                rms = float(np.sqrt(np.mean(frame ** 2)))

                tensor_frame = torch.from_numpy(frame).unsqueeze(0).to("cpu")

                with torch.no_grad():
                    speech_prob = self.model(tensor_frame, self.sample_rate).item()

                self._frame_count += 1
                if self._frame_count % 90 == 0:
                    logger.info(f"Nivel de Audio (RMS): {rms:.4f} | VAD: {speech_prob:.2f} | Umbral: {self.threshold:.2f}")

                # Yield cooperativo para no bloquear el bucle de eventos
                await asyncio.sleep(0)

                # Detección combinada: probabilidad Silero VAD o energía RMS clara
                is_speech = (speech_prob >= self.threshold) or (rms >= 0.006 and speech_prob >= 0.03)

                if is_speech:
                    self.speech_chunks.append(frame)
                    self.silence_counter = 0
                else:
                    if len(self.speech_chunks) > 0:
                        self.silence_counter += 1
                        # Preservar hasta 4 tramas de silencio para transiciones naturales
                        if self.silence_counter <= 4:
                            self.speech_chunks.append(frame)

                current_samples = sum(len(c) for c in self.speech_chunks)

                # Emitir chunk a STT si se detecta silencio tras hablar o si excede los 30s
                if len(self.speech_chunks) > 0 and (
                    self.silence_counter >= self.min_silence_frames or current_samples >= self.max_speech_samples
                ):
                    full_speech = np.concatenate(self.speech_chunks)
                    self.speech_chunks.clear()
                    self.silence_counter = 0

                    # Filtrar fragmentos demasiado cortos (< 0.2 segundos)
                    if len(full_speech) >= int(0.20 * self.sample_rate):
                        await stt_queue.put(full_speech)

            input_queue.task_done()
