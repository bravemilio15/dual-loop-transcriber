# Dual Loop Transcriber (Transcriptor Local Dual)

Transcriptor de audio local en tiempo real con arquitectura asíncrona (Productor-Filtro-Consumidor). Captura sonido del sistema (WASAPI Loopback) y micrófono en paralelo, filtra silencios con Silero VAD en CPU y transcribe con `faster-whisper` en GPU NVIDIA (CUDA).

## Características
- **Captura Dual de Audio**: Escucha en paralelo el micrófono y el sonido emitido por el sistema (altavoces/auriculares).
- **Procesamiento 100% en Memoria**: Cero lecturas/escrituras en disco para fragmentos de audio (`numpy` arrays).
- **Silero VAD (CPU)**: Detector de Actividad de Voz con pre-speech buffer de 160 ms.
- **Faster-Whisper (GPU)**: Transcripción con modelo `large-v3` en precisión `float16` (CUDA).
- **Diarización de Locutores (GPU + RAM)**: Embeddings ECAPA-TDNN y clustering online en tiempo real.
- **Post-procesamiento LLM (CPU)**: Corrección sintáctica determinista con Qwen2.5-3B-Instruct GGUF.
- **Monitoreo de VRAM**: Control continuo del uso de la memoria de video.

## Requisitos de Hardware
- **GPU**: NVIDIA (mínimo 6-8 GB VRAM, ej. RTX 3060/4060/5070).
- **SO**: Windows 11 / Linux (PipeWire / PulseAudio).
- **Python**: 3.11 gestionado con `uv`.

## Instalación y Uso con `uv`

```bash
# 1. Crear entorno e instalar dependencias
uv venv --python 3.11
uv pip install -e .

# 2. Ejecutar el transcriptor
uv run python src/main.py
```

Para detenerlo: **`Ctrl + C`** — el archivo `.md` queda guardado automáticamente.

---

## Documentación del Proyecto

| Documento | Descripción |
|-----------|-------------|
| [`docs/ENVIRONMENT.md`](docs/ENVIRONMENT.md) | Gestión de entorno con `uv`, aceleración CUDA y desinstalación limpia |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Pipeline, patrones de diseño y restricciones de hardware |
| [`docs/CONTRIBUTING.md`](docs/CONTRIBUTING.md) | Reglas de código, estrategia de ramas y formato de commits |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Trabajo completado, plan de diarización y backlog futuro |


