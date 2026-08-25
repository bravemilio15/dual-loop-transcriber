import asyncio
import numpy as np
import torch
from src.utils.logger import setup_logger

logger = setup_logger("VADFilter")

class VADFilter:
    """
    Filtro de Actividad de Voz basado en Silero VAD.
    Regla estricta: Ejecución obligatoria en CPU.
    """

    def __init__(
        self,
        threshold: float = 0.5,
        sample_rate: int = 16000,
        frame_size: int = 512,
        max_speech_seconds: float = 30.0,
        min_silence_duration_ms: int = 400
    ):
        self.threshold = threshold
        self.sample_rate = sample_rate
        self.frame_size = frame_size
        self.max_speech_samples = int(max_speech_seconds * sample_rate)
        self.min_silence_frames = int((min_silence_duration_ms / 1000.0) * sample_rate / frame_size)
        
        # Cargar Silero VAD forzando CPU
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

    async def process_loop(self, input_queue: asyncio.Queue, stt_queue: asyncio.Queue) -> None:
        """Procesa continuamente el audio entrante, descartando silencio y agrupando voz."""
        logger.info("Filtro VAD iniciado en segundo plano.")
        
        while True:
            audio_chunk = await input_queue.get()
            if audio_chunk is None:
                break  # Señal de parada

            self.audio_buffer = np.concatenate((self.audio_buffer, audio_chunk))

            # Procesar el buffer en ventanas fijas de 512 muestras (32 ms a 16 kHz)
            while len(self.audio_buffer) >= self.frame_size:
                frame = self.audio_buffer[:self.frame_size]
                self.audio_buffer = self.audio_buffer[self.frame_size:]

                # Ganancia adaptativa: amplificar señal débil para que Silero VAD funcione bien
                rms = float(np.sqrt(np.mean(frame ** 2)))
                if rms > 1e-6:  # Evitar división por cero en silencio total
                    target_rms = 0.1  # RMS objetivo donde VAD funciona de forma óptima
                    gain = min(target_rms / rms, 20.0)  # Ganancia máx x20 para no saturar
                    frame_amplified = np.clip(frame * gain, -1.0, 1.0)
                else:
                    frame_amplified = frame

                tensor_frame = torch.from_numpy(frame_amplified).unsqueeze(0).to("cpu")

                with torch.no_grad():
                    speech_prob = self.model(tensor_frame, self.sample_rate).item()

                # Reporte periódico de nivel de audio y probabilidad VAD (cada ~5 segundos)
                if not hasattr(self, "_frame_count"):
                    self._frame_count = 0
                self._frame_count += 1

                if self._frame_count % 150 == 0:
                    logger.info(f"Nivel de Audio (RMS): {rms:.4f} | Ganancia: {gain if rms > 1e-6 else 1.0:.1f}x | VAD: {speech_prob:.2f}")

                if speech_prob >= self.threshold:
                    self.speech_chunks.append(frame)
                    self.silence_counter = 0
                else:
                    if len(self.speech_chunks) > 0:
                        self.silence_counter += 1
                        # Mantener un par de tramas de silencio para evitar cortes bruscos
                        if self.silence_counter <= 3:
                            self.speech_chunks.append(frame)

                current_samples = sum(len(c) for c in self.speech_chunks)

                # Emitir chunk a STT si se detecta silencio tras hablar o si excede los 30s
                if len(self.speech_chunks) > 0 and (
                    self.silence_counter >= self.min_silence_frames or current_samples >= self.max_speech_samples
                ):
                    full_speech = np.concatenate(self.speech_chunks)
                    self.speech_chunks.clear()
                    self.silence_counter = 0

                    # Filtrar fragmentos demasiado cortos (< 0.3 segundos)
                    if len(full_speech) >= int(0.3 * self.sample_rate):
                        await stt_queue.put(full_speech)

            input_queue.task_done()
