# Guía de Entorno, Dependencias y Ejecución con `uv`

Este documento detalla la arquitectura de aislamiento, gestión de dependencias y ciclo de vida del entorno de ejecución de **dual-loop-transcriber**.

---

## 1. Arquitectura de Aislamiento

Para garantizar que el sistema operativo anfitrión no se contamine con paquetes pesados de Machine Learning y evitar conflictos de versiones con el Python del sistema (`/usr/bin/python3`), el proyecto utiliza **`uv`** como gestor de paquetes y entornos virtuales.

### Principales Ventajas
- **Aislamiento Total:** Todas las bibliotecas (`torch`, `torchaudio`, `speechbrain`, `faster-whisper`, `llama-cpp-python`) se instalan estrictamente dentro del directorio local `.venv/`.
- **Cero Residuos en el Sistema:** Si se desea desinstalar el proyecto por completo, basta con eliminar el directorio `.venv/`.
- **Resolución Ultrarrápida y Determinista:** `uv` resuelve e instala dependencias compiladas en milisegundos y genera un archivo de bloqueo reproducible (`uv.lock`).

---

## 2. Configuración de Hardware y Aceleración CUDA

El archivo [`pyproject.toml`](../pyproject.toml) está configurado para obtener los binarios oficiales de PyTorch compilados con soporte para **CUDA 12.8** (compatible con drivers NVIDIA modernos para series RTX 30/40/50):

```toml
[tool.uv.sources]
torch = [
    { index = "pytorch-cu128" },
]
torchaudio = [
    { index = "pytorch-cu128" },
]

[[tool.uv.index]]
name = "pytorch-cu128"
url = "https://download.pytorch.org/whl/cu128"
explicit = true
```

---

## 3. Instalación Inicial desde Cero

Si estás clonando el repositorio por primera vez o configurando una máquina nueva:

```bash
# 1. Instalar uv (si no está instalado en el sistema)
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. Situarse en la raíz del proyecto
cd dual-loop-transcriber

# 3. Crear el entorno virtual aislado con Python 3.11
uv venv --python 3.11

# 4. Instalar todas las dependencias del proyecto (incluyendo CUDA PyTorch)
uv pip install -e .
```

---

## 4. Ejecución del Sistema

Existen dos formas estándar de ejecutar el transcriptor:

### Opción A: Ejecución directa con `uv run` (Recomendada)
`uv` detecta y utiliza automáticamente el intérprete de `.venv` sin necesidad de activar manualmente la terminal:

```bash
uv run python src/main.py
```

### Opción B: Activación tradicional del entorno virtual
```bash
# En Linux:
source .venv/bin/activate
python src/main.py

# En Windows:
# .venv\Scripts\activate
# python src\main.py
```

Para detener la ejecución: presionar **`Ctrl + C`**. El sistema liberará la memoria VRAM/CPU explícitamente y cerrará la sesión de transcripción.

---

## 5. Variables de Entorno y Credenciales (`.env`)

El sistema funciona de forma **100% local y offline** por defecto, por lo que ninguna API externa ni credencial es estrictamente obligatoria.

Sin embargo, si deseas configurar un token de Hugging Face para evitar advertencias de *rate-limiting* en descargas de modelos públicos o ajustar parámetros del servidor:

```bash
# Crear tu archivo local a partir de la plantilla
cp .env.example .env
```

Contenido de `.env`:
```ini
# Token opcional de Hugging Face
HF_TOKEN=hf_xxxxxxxxxxxxxxxxxxxx

# Nivel de logging
LOG_LEVEL=INFO

# Servidor Dashboard Web
DASHBOARD_HOST=127.0.0.1
DASHBOARD_PORT=9753
```

> **Seguridad:** El archivo `.env` está expresamente excluido en `.gitignore` para evitar filtrar tokens personales en el control de versiones.

---

## 6. Gestión de Dependencias

- **Agregar una nueva dependencia al proyecto:**
  ```bash
  uv add <nombre-paquete>
  ```

- **Eliminar una dependencia:**
  ```bash
  uv remove <nombre-paquete>
  ```

- **Sincronizar el entorno con el archivo de bloqueo `uv.lock`:**
  ```bash
  uv sync
  ```

---

## 7. Desinstalación y Limpieza Completa

Para desinstalar y eliminar **absolutamente todos** los paquetes, modelos descargados y entornos asociados al proyecto sin dejar ningún residuo en el sistema:

```bash
# 1. Eliminar el entorno virtual del proyecto
rm -rf .venv/

# 2. (Opcional) Limpiar la caché de descargas de uv
uv cache clean

# 3. (Opcional) Eliminar modelos en caché de HuggingFace/Silero (en ~/.cache)
rm -rf ~/.cache/huggingface/hub/models--speechbrain--spkrec-ecapa-voxceleb
rm -rf ~/.cache/torch/hub/snakers4_silero-vad_master
```

Una vez eliminada la carpeta `.venv/`, el sistema operativo queda en su estado original sin librerías huérfanas.
