# Dual Loop Transcriber (Transcriptor Local Dual)

Transcriptor de audio local en tiempo real con arquitectura asíncrona (Productor-Filtro-Consumidor). Captura sonido del sistema (WASAPI Loopback) y micrófono en paralelo, filtra silencios con Silero VAD en CPU y transcribe con `faster-whisper` en GPU NVIDIA (CUDA).

## Características
- **Captura Dual de Audio**: Escucha en paralelo el micrófono y el sonido emitido por el sistema (altavoces/auriculares).
- **Procesamiento 100% en Memoria**: Cero lecturas/escrituras en disco para fragmentos de audio (`numpy` arrays).
- **Silero VAD (CPU)**: Detector de Actividad de Voz optimizado para ejecutarse en CPU sin consumir VRAM.
- **Faster-Whisper (GPU)**: Transcripción con modelo `large-v3-turbo` en precisión `int8_float16` (~3.5 GB VRAM).
- **Monitoreo de VRAM**: Control continuo del uso de la memoria de video.

## Requisitos de Hardware
- **GPU**: NVIDIA (mínimo 6-8 GB VRAM, ej. RTX 3060/4060/5070).
- **SO**: Windows 11 / Linux (PipeWire).
- **Python**: 3.10 o 3.11.

## Instalación y Uso con `uv`

```bash
# 1. Sincronizar el entorno y dependencias
uv sync

# 2. Ejecutar el transcriptor
uv run python src/main.py
```

Para detenerlo: **`Ctrl + C`** — el archivo `.md` queda guardado automáticamente.

---

## Documentación del Proyecto

| Documento | Descripción |
|-----------|-------------|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Pipeline, patrones de diseño y restricciones de hardware |
| [`docs/CONTRIBUTING.md`](docs/CONTRIBUTING.md) | Reglas de código, estrategia de ramas y formato de commits |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Trabajo completado, plan de diarización y backlog futuro |

