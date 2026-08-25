# Guía de Contribución y Reglas del Repositorio

> Estas reglas rigen el flujo de trabajo del repositorio, los estándares de código y la estrategia de ramas. Deben seguirse para cualquier contribución nueva, incluidas funcionalidades futuras como la diarización.

---

## Estrategia de Ramas (Branch Strategy)

```
main  ←── (solo merges desde dev, código estable y listo para producción)
 │
dev   ←── (rama de desarrollo activa, aquí se trabaja)
 │
feature/nombre-descriptivo  ←── (ramas de funcionalidades nuevas, salen de dev)
```

### Flujo estándar para una funcionalidad nueva:

```bash
# 1. Posicionarse en dev y actualizar
git checkout dev
git pull origin dev

# 2. Crear la rama de la funcionalidad
git checkout -b feature/diarizacion-pyannote

# 3. Desarrollar, hacer commits atómicos con formato Conventional Commits
git commit -m "feat(diarizer): agregar modelo PyAnnote con soporte FP16"

# 4. Fusionar de vuelta a dev cuando esté lista
git checkout dev
git merge feature/diarizacion-pyannote

# 5. Actualizar main cuando dev esté estable
git checkout main
git merge dev
git push origin main
```

---

## Formato de Commits (Conventional Commits)

Todos los commits deben seguir el estándar [Conventional Commits](https://www.conventionalcommits.org/):

```
<tipo>(<alcance>): <descripción en imperativo, español>
```

### Tipos permitidos:

| Tipo | Cuándo usarlo |
|------|--------------|
| `feat` | Nueva funcionalidad |
| `fix` | Corrección de bug |
| `refactor` | Mejora de código sin cambio de funcionalidad |
| `docs` | Cambios solo en documentación |
| `perf` | Mejora de rendimiento o uso de memoria |
| `chore` | Tareas de mantenimiento (dependencias, config) |

### Ejemplos válidos:
```
feat(diarizer): agregar identificacion de locutores con PyAnnote
fix(capture_win): corregir hot-swap cuando hay un solo dispositivo activo
perf(vad_filter): reducir uso de CPU bajando la frecuencia de ganancia adaptativa
docs(readme): actualizar instrucciones de instalacion para Linux
```

---

## Estándares de Código

### Lenguaje y Comentarios

- Todo el código, variables, funciones, comentarios y mensajes de log se escriben en **español**.
- Los comentarios deben explicar **el por qué** de una decisión técnica, no lo que hace el código literalmente.
- Cero comentarios basura o redundantes.

### Type Hinting Estricto

- Toda función nueva debe tener anotaciones de tipo tanto en parámetros como en el retorno:
  ```python
  def process_audio(buffer: np.ndarray, sample_rate: int) -> np.ndarray:
  ```
- Para arrays multidimensionales, especificar el `dtype` y la forma en el docstring.

### Estructura de Módulos

- Cada módulo nuevo que actúe como etapa del pipeline debe seguir este esquema:
  1. **`__init__`**: Carga el modelo o recurso en el dispositivo correcto (CPU o GPU).
  2. **`process_loop`**: Método asíncrono (`async def`) que consume de una `asyncio.Queue` y produce a otra.
  3. Los métodos de inferencia síncronos deben delegarse a un ejecutor de hilos via `loop.run_in_executor` para no bloquear `asyncio`.

### Regla de Dispositivos (CPU vs GPU)

```python
# CORRECTO: Respetar explícitamente la asignación de dispositivo
self.model.to("cpu")   # VAD — NUNCA en GPU

# INCORRECTO: Dejar que PyTorch decida por defecto
self.model = load_model()  # Sin especificar dispositivo
```

---

## Lo que NUNCA se debe hacer

- ❌ Guardar archivos `.wav` temporales en disco dentro del pipeline de inferencia.
- ❌ Cargar un modelo de IA sin especificar explícitamente el dispositivo (`cpu` o `cuda`).
- ❌ Usar `pip` directamente para instalar dependencias — siempre usar `uv add`.
- ❌ Hardcodear valores numéricos (umbrales, frecuencias, tamaños de buffer) directamente en el código — deben ir en `config.yaml`.
- ❌ Hacer merges directamente a `main` sin pasar por `dev`.
- ❌ Subir archivos de la carpeta `transcripciones/` al repositorio.
