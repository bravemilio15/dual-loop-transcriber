# Preroadmap de Investigación y Mejoras Arquitectónicas

Este documento detalla las líneas de investigación, optimización y rediseño técnico previstas para las próximas iteraciones del sistema.

---

## 1. Transición de Modelos STT y Post-Procesamiento: Precisión Fonética Absoluta

### Objetivo
Sustituir el modelo anterior (`large-v3-turbo`) por una arquitectura en dos fases orientada a máxima fidelidad y tasa de error de palabras mínima (WER), combinando inferencia FP16 en GPU NVIDIA RTX 5070 con post-procesamiento orto-gramatical en CPU Intel Core i9-14900HX.

### Implementación y Decisiones
- **Modelo STT Primario (GPU): Faster-Whisper `large-v3` estándar:**
  - Restauración de la arquitectura completa de 32 capas de codificador/decodificador.
  - Precisión `compute_type="float16"` (VRAM ~3.5 - 4.3 GB) para eliminar artefactos de cuantización.
  - Búsqueda profunda en árbol de hipótesis: `beam_size: 10`, `patience: 2.0`, `temperature: [0.0, 0.2, 0.4, 0.6, 0.8]` con fallback térmico.
  - Coherencia contextual continua: `condition_on_previous_text: true`.
  - Desalojo explícito de memoria en shutdown (`gc.collect()` + `torch.cuda.empty_cache()`).
- **Post-Procesador Sintáctico en CPU: Qwen2.5-3B-Instruct (GGUF Q4_K_M):**
  - Ejecución en CPU mediante `llama-cpp-python` asignado a los 8 P-cores del i9-14900HX (`n_threads=8`).
  - Corrección determinista (`temperature=0.0`) de ortografía, acentuación, puntuación y concordancia gramatical sin consumir VRAM de GPU (~3 GB RAM).
- **Soporte Multilingüe Dinámico:**
  - Soporte nativo para 99 idiomas con alternancia en caliente ('es', 'en', o auto-detección) vía endpoint `/api/language` y comandos IPC UDP.


---

## 2. Reingeniería del Pipeline de Captura de Micrófono

### Objetivo
Acondicionar la señal del micrófono físico para eliminar ruido estructural y permitir la conmutación al modo *Loopback Puro* (Zero-Mic Overhead) sin sobrecarga de hilos cuando la entrada física no sea requerida.

### Implementación y Decisiones
- **Acondicionamiento Acústico Digital (DSP):**
  - Implementación de `HighPassFilter` en `src/audio/dsp.py` basado en filtro Butterworth de 2do orden cortando a 80 Hz con representación SOS (`scipy.signal.sosfilt`) y persistencia de estado temporal continuo (`zi`).
  - Eliminación efectiva de la resonancia mecánica de chasis y ventiladores de la laptop sin alterar formantes vocales humanos.
- **Modo Loopback Puro (Zero-Mic Overhead):**
  - Parámetro de configuración `audio.mic_enabled: false` en `config.yaml`.
  - Inhibe la creación de subprocesos `parec` y workers de lectura para el canal de micrófono, reduciendo la carga del planificador a solo el stream de sistema.

---

## 3. Optimización de Métodos de VAD y Padding Fonético

### Objetivo
Garantizar la segmentación de voz sin descartar oraciones suaves ni truncar consonantes iniciales debido a la latencia de activación del detector.

### Implementación y Decisiones
- **Pre-Speech Buffer Acústico Circular:**
  - Buffer circular `deque(maxlen=pre_speech_frames)` de 160 ms (5 tramas de 32 ms a 16 kHz) en `src/pipeline/vad_filter.py`.
  - Antepone automáticamente el audio previo a la confirmación probabilística de Silero VAD al inicio de cada frase, preservando oclusivas y fricativas iniciales (p, b, t, k, s).
- **Ventana de Silencio Adaptada:**
  - `min_silence_duration_ms: 800` para oraciones completas y contextualizadas.


---

## 4. Captura y Aislamiento de Audio por Aplicación Específica (Process-Level Loopback)

### Objetivo
Permitir al usuario seleccionar y escuchar exclusivamente el flujo de audio de un software en ejecución (ej. Google Chrome, Zoom, Discord, VLC, Spotify), omitiendo sonidos de otras pestañas, juegos o notificaciones del sistema operativo.

### Líneas de Trabajo
- **Inspección de Streams de PipeWire / PulseAudio:**
  - Consulta periódica de `sink-inputs` mediante `pactl list sink-inputs` o la API de eventos de PipeWire.
  - Extracción de metadatos de los flujos activos:
    - `application.name` (ej. "Google Chrome", "Spotify", "Firefox")
    - `application.process.id` (PID del proceso emisor)
    - `media.name` / `media.title`
- **Enrutamiento y Redirección Dinámica:**
  - Creación de un `null-sink` virtual o módulo de remap en PipeWire (`module-null-sink` o `module-combine-sink`).
  - Movimiento del flujo de la aplicación seleccionada al sink de análisis sin afectar la reproducción hacia los auriculares/altavoces del usuario (`pactl move-sink-input <id> <target-sink>`).
- **Control en Interfaz Web (Dashboard):**
  - Selector desplegable en el Header que liste las aplicaciones con audio activo en tiempo real.
  - Opción de conmutar entre "Todo el Audio del Sistema (Master Loopback)" y "Aplicación Específica".
