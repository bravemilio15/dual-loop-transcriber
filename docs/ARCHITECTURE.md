# Arquitectura del Proyecto — dual-loop-transcriber

> Este documento describe la arquitectura técnica, los patrones de diseño aplicados y las restricciones de hardware que **deben respetarse obligatoriamente** al construir cualquier módulo nuevo.

---

## Pipeline Asíncrono (Productor → Filtro → Consumidor → Post-Procesador)

```
[Dispositivos de Audio] (PipeWire / WASAPI Loopback + Micrófono)
         │
         ▼  audio crudo 16-bit PCM (48/96kHz)
┌─────────────────────────────────┐
│  PRODUCTOR  capture_*.py        │  ← Hilo nativo (threading.Thread)
│  - Captura dual de audio        │
│  - Resampling a 16kHz mono      │
│  - Hot-swap de dispositivos     │
└─────────────────────────────────┘
         │ audio_queue (asyncio.Queue · np.ndarray float32)
         ▼
┌─────────────────────────────────┐
│  FILTRO     vad_filter.py       │  ← asyncio task (CPU)
│  - Silero VAD (CPU obligatorio) │
│  - Ganancia adaptativa          │
│  - Empaquetado chunks 8s-25s    │
└─────────────────────────────────┘
         │ stt_queue (asyncio.Queue · np.ndarray float32)
         ▼
┌─────────────────────────────────┐
│  CONSUMIDOR stt_engine.py       │  ← asyncio task + executor (GPU)
│  - Faster-Whisper large-v3      │
│  - float16 · ~3.5-4.3 GB VRAM   │
│  - beam_size: 10, patience: 2.0 │
│  - 0 I/O a disco                │
└─────────────────────────────────┘
         │ texto crudo
         ▼
┌─────────────────────────────────┐
│  POST-PROC  llm_postprocessor.py│  ← asyncio task + executor (CPU)
│  - Qwen GGUF Q4_K_M             │
│  - llama-cpp-python (P-cores)   │
│  - Corrección orto-gramatical   │
│  - 0 MB VRAM / ~3 GB RAM        │
└─────────────────────────────────┘
         │ texto corregido
         ▼
┌─────────────────────────────────┐
│  SALIDA  transcript_writer.py   │  ← asyncio task (I/O disco: sólo aquí)
│  - Escritura atómica en .md     │
│  - Seed única por sesión        │
└─────────────────────────────────┘
```

---

## Patrones de Diseño Aplicados

| Patrón | Dónde se aplica | Por qué |
|--------|----------------|---------|
| **Factory** | `src/audio/__init__.py` | Instanciar captura según el SO sin cambiar el core |
| **Abstract Base Class (ABC)** | `src/audio/capture_base.py` | Contrato obligatorio para cualquier nuevo motor de captura |
| **Producer-Filter-Consumer** | `main.py` + `asyncio.Queue` | Desacoplar captura, filtrado e inferencia para no bloquear el hilo de audio |
| **DRY (Don't Repeat Yourself)** | `normalize_and_resample()` en `capture_base.py` | Una sola función pura reutilizada por todos los módulos de captura |
| **Configuration-Driven** | `src/config.yaml` | Los parámetros numéricos nunca están hardcodeados en el código |

---

## Restricciones de Hardware — Reglas Inviolables

### VRAM (8 GB · RTX 5070 Laptop)

| Módulo | Dispositivo | VRAM Permitida |
|--------|-------------|----------------|
| Silero VAD | **CPU obligatorio** | 0 MB |
| Faster-Whisper large-v3 | GPU (CUDA FP16) | ~3.5 – 4.3 GB |
| Diarizador futuro (PyAnnote/NeMo) | GPU (FP16) | ≤1.5 GB |
| **Total reservado para el sistema** | — | **≤5.8 GB** |
| **Margen de seguridad libre** | — | ≥2.0 GB |

### RAM del Sistema (32 GB · Intel Core i9-14900HX)

| Módulo | Dispositivo | RAM Estimada |
|--------|-------------|--------------|
| Silero VAD | CPU | ~150 MB |
| Faster-Whisper (host side) | CPU | ~200 MB |
| LLM PostProcessor (Qwen GGUF) | CPU (8 P-cores) | ~3.0 GB |
| OS + Dashboard + buffers | CPU | ~4.0 GB |
| **Total activo estimado** | — | **~7.5 GB** |
| **Margen de seguridad libre** | — | ≥24 GB |

### Reglas Estrictas de Señal de Audio

- Todo audio debe normalizarse a **float32 en rango `[-1.0, 1.0]`** antes de llegar a cualquier modelo.
- La frecuencia de muestreo obligatoria para VAD y STT es **16.000 Hz mono**.
- El re-muestreo debe hacerse con filtro anti-aliasing (`scipy.signal.resample_poly`), nunca con interpolación lineal simple.

### Cero I/O de Disco en el Pipeline de Inferencia

- El audio **jamás** se escribe en disco como `.wav` o archivo temporal.
- Se trabaja exclusivamente con `numpy.ndarray` (`float32`) en memoria RAM.
- El único punto de escritura en disco permitido es `TranscriptWriter`.

