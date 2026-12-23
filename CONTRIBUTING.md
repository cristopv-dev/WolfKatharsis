# Contribuir al Data Quality Toolkit

Gracias por tu interés. Las contribuciones se aceptan mediante **Issues** (reportes de errores y solicitudes de funcionalidad) y **Pull Requests**, sujetos a revisión.

## Código de conducta

Este proyecto sigue el **Contributor Covenant v2.1** (texto íntegro en [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)). Al participar en issues, pull requests o cualquier interacción del proyecto, aceptas sus términos.

## Requisitos previos

- Python 3.11–3.14 (declarado en `pyproject.toml`; la única versión verificada en el entorno de desarrollo es la 3.14.3).
- [uv](https://docs.astral.sh/uv/) (recomendado).
- Acceso a red para resolver e instalar dependencias la primera vez.

## Configuración del entorno

```bash
uv venv
uv pip install -e ".[dev,app]"
```

- `uv venv` crea un entorno virtual local (`.venv`).
- `uv pip install -e ".[dev,app]"` instala el paquete `dqt` en modo editable desde `src/` junto con las dependencias opcionales declaradas en `pyproject.toml`: `dev` (pytest) y `app` (streamlit y altair). Es el mismo conjunto `.[dev,app]` que instala el workflow de CI.

## Ejecutar tests

```bash
uv run pytest -q
```

La suite cubre: ingestion CSV/XLSX (codificaciones, delimitadores, límites), profiling y diagnostics, reglas de calidad, exportación HTML/Excel y protección de fórmulas, historial y migración, UI (Streamlit AppTest), muestras sintéticas y launcher/portable. Si usas un entorno virtual ya activo, el equivalente es `python -m pytest -q` (`addopts = "-q"` ya está definido en `pyproject.toml`).

## Estilo y calidad de código

- **No hay formateador ni verificador de tipos configurado** en el proyecto: Ruff y mypy no están instalados ni configurados.
- Respeta la estructura existente de `src/dqt/` y los contratos/dataclasses ya definidos.
- No añadas dependencias nuevas sin justificarlas en la descripción del PR.

## Proceso de contribución

1. Busca y revisa los Issues existentes antes de abrir uno nuevo.
2. Para errores o mejoras, abre un Issue usando los formularios de [`.github/ISSUE_TEMPLATE/`](.github/ISSUE_TEMPLATE/).
3. Haz un fork del repositorio y crea una rama descriptiva (`feature/...` o `fix/...`).
4. Implementa el cambio con commits claros y ejecuta la suite completa localmente.
5. Abre un Pull Request contra la rama `main`, completando la plantilla de [`.github/PULL_REQUEST_TEMPLATE.md`](.github/PULL_REQUEST_TEMPLATE.md). Los PRs se revisan antes de integrarse.
6. Al abrir un PR se ejecuta automáticamente el workflow de CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)): matriz de 3 sistemas operativos × Python 3.11–3.14 que instala `.[dev,app]`, ejecuta la suite de tests y verifica los comandos CLI (`dqt --help`, `dqt detect-history --help`, `dqt backup-history --help`, `dqt migrate-history --help`, `dqt verify-migration --help`).

## Consideraciones de privacidad

- **No adjuntes ni incluyas** archivos, fragmentos ni capturas con información empresarial, personal o sensible. Los reportes y ejemplos deben usar datos sintéticos (por ejemplo, los de `sample_data/` o los generados por `src/dqt/demo_data.py`).
- DQT procesa localmente y no envía datos a servicios externos; los cambios no deben romper ese principio.

## Preguntas frecuentes

- **¿Dónde puedo pedir ayuda?** Abre un Issue describiendo el problema; no se requiere ninguna etiqueta específica.
- **¿Cómo se decide qué se integra?** Los Issues y PRs se revisan y se cierran con comentarios; no se promete un plazo de respuesta.
- **¿Cómo reporto un problema de seguridad?** Consulta [SECURITY.md](SECURITY.md): no uses Issues públicos.