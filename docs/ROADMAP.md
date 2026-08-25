# Hoja de Ruta (Roadmap) — dual-loop-transcriber

Registro del trabajo completado, en progreso y pendiente.

---

## Estado Actual (v0.1 · Agosto 2026)

### ✅ Completado

- [x] Captura dual WASAPI Loopback + Micrófono en hilo nativo
- [x] Normalización a float32 16kHz mono con anti-aliasing (scipy.signal.resample_poly)
- [x] Soporte de dispositivos multicanal (hasta 8 canales · SteelSeries Sonar)
- [x] Ganancia adaptativa para señales de loopback con volumen bajo
- [x] Detección y reconexión automática ante cambio de dispositivo de audio (hot-swap · polling cada 3s)
- [x] Silero VAD v4/v5 ejecutado estrictamente en CPU
- [x] Pipeline asíncrono Productor → Filtro → Consumidor con asyncio.Queue
- [x] Faster-Whisper large-v3-turbo en GPU (CUDA · int8_float16 · ~1.8GB VRAM)
- [x] Parámetros anti-alucinación (no_speech_threshold, condition_on_previous_text, hallucination_silence_threshold)
- [x] Persistencia de transcripciones en archivos .md con seed única por sesión (fecha/hora)
- [x] Monitoreo en tiempo real de VRAM (nvidia-ml-py)
- [x] Patrón Factory para captura multiplataforma (Windows/Linux)
- [x] Repositorio Git con ramas main / dev

---

## Próxima Funcionalidad — Diarización de Locutores (v0.2)

> **Objetivo:** Identificar automáticamente quién habla en cada fragmento de audio de la reunión de Zoom y etiquetarlo en la transcripción.
> **Restricción principal:** El modelo de diarización más el de transcripción no pueden superar 4.5 GB de VRAM en total.

### Plan de Implementación Detallado

#### Fase 1 — Investigación y Selección de Modelo

- [ ] Evaluar PyAnnote 3.1 (requiere token de HuggingFace · ~400MB VRAM en FP16)
- [ ] Evaluar NeMo MSDD Diarization de NVIDIA (diseñado para CUDA · ~500MB VRAM)
- [ ] Verificar que el total de VRAM (Whisper + Diarizador) ≤ 4.5 GB
- [ ] Obtener token de acceso de HuggingFace y aceptar términos de uso de PyAnnote

#### Fase 2 — Infraestructura del Módulo

- [ ] Crear `src/pipeline/diarizer.py` con la clase `SpeakerDiarizer`
  - Carga el modelo en GPU con cuantificación FP16
  - Método `process_loop(stt_queue, output_queue)` — consume fragmentos de voz etiquetados
  - Retorna `(texto: str, locutor: str, timestamp: str)`
- [ ] Agregar nueva cola `speaker_queue: asyncio.Queue` en `src/main.py`
  - Flujo: `stt_queue → STTEngine → speaker_queue → SpeakerDiarizer → TranscriptWriter`
- [ ] Actualizar `src/utils/transcript_writer.py`
  - Soporte para guardar fragmentos con etiqueta de locutor: `**[18:35:42] [Locutor 1]:** Buenas tardes a todos.`

#### Fase 3 — Configuración

- [ ] Añadir sección `diarizer` en `src/config.yaml`:
  ```yaml
  diarizer:
    enabled: true
    model: "pyannote/speaker-diarization-3.1"
    device: "cuda"
    compute_type: "float16"
    min_speakers: 1
    max_speakers: 10
    hf_token: ""  # Rellenar con token de HuggingFace
  ```

#### Fase 4 — Pruebas y Validación

- [ ] Prueba con grabación de clase de Zoom de 1 hora
- [ ] Verificar que el total de VRAM no excede 4.5 GB durante la diarización
- [ ] Medir latencia total (tiempo entre habla detectada y etiqueta impresa en consola)
- [ ] Ajustar `min_speakers` / `max_speakers` para reuniones de distintos tamaños

#### Fase 5 — Integración y Merge

- [ ] Desarrollar en `feature/diarizacion-pyannote`
- [ ] Merge a `dev` con pruebas superadas
- [ ] Merge a `main` como v0.2

---

## Funcionalidades Futuras (Backlog · v0.3+)

| Funcionalidad | Prioridad | Complejidad | Descripción |
|---------------|-----------|-------------|-------------|
| **Exportación a .srt / .vtt** | Alta | Baja | Generar subtítulos sincronizados con timestamps de palabra de Whisper |
| **Traducción simultánea al inglés** | Media | Baja | Usar `task="translate"` de Whisper para clases en otros idiomas |
| **Dashboard Web en tiempo real** | Media | Media | Servidor WebSocket local + página HTML para ver la transcripción en vivo desde el navegador |
| **Modo solo-micrófono** | Baja | Muy baja | Parámetro en config.yaml para deshabilitar el canal de loopback y capturar únicamente el micrófono |
| **Soporte Linux completo (PipeWire)** | Media | Media | Implementar `src/audio/capture_linux.py` para monitores virtuales de PipeWire/PulseAudio |
| **Resumen automático con LLM local** | Baja | Alta | Pasar la transcripción completa a un LLM local (LLaMA/Mistral) al terminar la sesión para generar un resumen estructurado |
| **Speaker Fingerprinting** | Baja | Alta | Registrar voces conocidas (ej. el profesor) para identificarlas por nombre en lugar de "Locutor 1" |
