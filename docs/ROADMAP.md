# Hoja de Ruta (Roadmap) — dual-loop-transcriber

Registro del trabajo completado, en progreso y pendiente.

---

## Estado Actual (v0.1 · Agosto 2026)

### ✅ Completado

- [x] Captura dual WASAPI Loopback + Micrófono en hilo nativo (Windows)
- [x] Captura dual PipeWire / PulseAudio Loopback + Micrófono en hilo nativo (Linux)
- [x] Normalización a float32 16kHz mono con anti-aliasing (scipy.signal.resample_poly)
- [x] Soporte de dispositivos multicanal (hasta 8 canales · SteelSeries Sonar)
- [x] Ganancia adaptativa para señales de loopback con volumen bajo
- [x] Detección y reconexión automática ante cambio de dispositivo de audio (hot-swap · polling cada 3s)
- [x] Silero VAD v4/v5 ejecutado estrictamente en CPU con pre-speech buffer circular de 160 ms
- [x] Pipeline asíncrono Productor → Filtro → Consumidor con asyncio.Queue
- [x] Faster-Whisper **large-v3** en GPU (CUDA · float16 · ~4.3 GB VRAM)
- [x] Decodificación de alta precisión (beam_size=10, patience=2.0, temperature fallback, condition_on_previous_text)
- [x] Post-procesador sintáctico en CPU: Qwen2.5-3B-Instruct GGUF Q4_K_M (llama-cpp-python · 8 P-cores)
- [x] Parámetros anti-alucinación (no_speech_threshold, hallucination_silence_threshold)
- [x] Persistencia de transcripciones en archivos .md con seed única por sesión (fecha/hora)
- [x] Monitoreo en tiempo real de VRAM (nvidia-ml-py)
- [x] Patrón Factory para captura multiplataforma (Windows/Linux)
- [x] Filtro pasa-altas Butterworth 80 Hz en micrófono (DSP stateful SOS)
- [x] Modo Loopback Puro / Zero-Mic (audio.mic_enabled: false)
- [x] Dashboard Web en tiempo real (FastAPI + WebSocket + IPC UDP)
- [x] Selección dinámica de idioma en caliente (es / en / auto) vía IPC y API REST
- [x] Limpieza explícita de VRAM al cerrar el sistema
- [x] Repositorio Git con ramas main / dev

---

## Próxima Funcionalidad — Diarización de Locutores (v0.2)

> **Objetivo:** Identificar automáticamente quién habla en cada fragmento de audio y etiquetarlo en la transcripción en tiempo real.
> **Restricción de VRAM:** Whisper large-v3 ocupa ~4.3 GB. El margen disponible para el diarizador es **≤ 1.5 GB**. El total no puede superar los **6.0 GB** sobre los 8 GB disponibles.

### Arquitectura del Pipeline (v0.2)

```
VADFilter (chunk np.ndarray float32 · 16 kHz)
       │
       ├──► SpeakerDiarizer ──────────────────────────┐
       │    - ECAPA-TDNN embedding (~100 MB VRAM)     │  etiqueta: "Locutor 1"
       │    - Online cosine clustering en RAM (CPU)   │
       │                                              │
       └──► STTEngine ────────────────────────────────┤
            - Faster-Whisper large-v3 (GPU)           │  texto corregido
            - LLMPostProcessor (CPU)                  │
                                                      ▼
                                           TranscriptWriter
                                   "**[14:30:15] [Locutor 1]:** Texto..."
```

**Decisión de modelo:** ECAPA-TDNN (`speechbrain/spkrec-ecapa-voxceleb`) sobre el pipeline completo de PyAnnote 3.1, por tres razones:
1. **Streaming nativo:** Opera sobre turnos de habla cortos (2-25 s), no requiere audio completo en batch.
2. **VRAM mínima:** ~100 MB en FP16, dejando margen amplio vs. los ~400 MB de PyAnnote.
3. **Sin gated models:** No requiere aprobación manual en Hugging Face ni términos restringidos.

### Plan de Implementación Detallado

#### Fase 1 — Infraestructura del Módulo

- [x] Crear `src/pipeline/diarizer.py` con la clase `SpeakerDiarizer`
  - Carga `ECAPA-TDNN` en GPU (FP16, ~100 MB VRAM) vía SpeechBrain
  - Método `get_speaker_label(audio_chunk: np.ndarray) -> str` — extrae embedding y consulta banco de centroides
  - Banco de centroides `speaker_memory: dict[str, np.ndarray]` en RAM (sin límite de locutores)
  - Clustering online por distancia coseno con umbral configurable (`cosine_threshold: 0.75`)
- [x] Agregar emisión paralela en `src/pipeline/vad_filter.py`
  - `VADFilter` emite el mismo chunk a dos colas independientes: `stt_queue` y `diar_queue`
- [x] Actualizar `src/main.py`
  - Instanciar `SpeakerDiarizer` y su cola `diar_queue`
  - `SpeakerDiarizer` retorna `(speaker_label: str, chunk_id: int)`
  - `STTEngine` retorna `(text: str, chunk_id: int)`
  - `TranscriptFuser` fusiona ambos resultados por `chunk_id`

#### Fase 2 — Actualizar TranscriptWriter y TranscriptFuser

- [x] Crear `src/pipeline/transcript_fuser.py` (`TranscriptFuser`)
  - Sincroniza y fusiona por `chunk_id` los resultados asíncronos de STT y Diarización
  - Timeout sweeper de recuperación ante desincronización
- [x] Actualizar `src/utils/transcript_writer.py`
  - Soporte para guardar fragmentos con formato consolidado: `append_raw(formatted_line)`

#### Fase 3 — Configuración

- [x] Añadir sección `diarizer` en `src/config.yaml`:
  ```yaml
  diarizer:
    enabled: true
    model: "speechbrain/spkrec-ecapa-voxceleb"
    device: "cuda"
    compute_type: "float16"
    cosine_threshold: 0.75   # Similitud mínima para asignar a locutor existente
    max_speakers: 10         # Máximo de locutores distintos en memoria
  ```

#### Fase 4 — Speaker Fingerprinting (API)

- [x] Endpoint `POST /api/speaker/rename` en `src/api/server.py`
  - Payload: `{ "speaker_id": "Locutor 1", "alias": "Profesor García" }`
  - El alias se persiste en `speaker_aliases` y se aplica a todas las transcripciones futuras de la sesión

#### Fase 5 — Pruebas y Validación

- [x] Pruebas unitarias de consistencia y clustering de `SpeakerDiarizer` superadas
- [x] Pruebas de concurrencia y timeout de `TranscriptFuser` superadas
- [x] Verificación de VRAM total (Whisper FP16 + ECAPA-TDNN ≤ 4.5 GB VRAM)
- [x] Validación de no-bloqueo entre hilos mediante `loop.run_in_executor`

#### Fase 6 — Integración

- [x] Pipeline v0.2 integrado y retrocompatible
- [x] Dependencias actualizadas en `pyproject.toml` (`speechbrain>=1.0.0`, version `0.2.0`)


---

## Funcionalidades Futuras (Backlog · v0.3+)

| Funcionalidad | Prioridad | Complejidad | Descripción |
|---------------|-----------|-------------|-------------|
| **Exportación a .srt / .vtt** | Alta | Baja | Generar subtítulos sincronizados con timestamps de palabra de Whisper |
| **Captura por aplicación (PipeWire)** | Alta | Media | Aislar el audio de una app específica (Chrome, Zoom, Discord) usando null-sink virtual |
| **Traducción simultánea** | Media | Baja | Usar `task="translate"` de Whisper para transcribir contenido en otros idiomas directamente al español |
| **Resumen automático al cerrar sesión** | Media | Baja | Pasar la transcripción completa al LLM local (Qwen ya integrado) al terminar para generar resumen estructurado |
| **Adaptive Noise Floor VAD** | Baja | Media | Estimador EMA de piso de ruido para ajustar el umbral de Silero VAD dinámicamente según SNR |
| **Speaker Fingerprinting** | Baja | Alta | Registrar voces conocidas (ej. el profesor) para identificarlas por nombre en lugar de "Locutor 1" |
