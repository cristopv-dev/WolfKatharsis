<p align="center">
  <a href="https://github.com/cristopv-dev/WolfKatharsis/releases/tag/v2.0.0">
    <img src="docs/assets/wolfkatharsis-banner-v2.jpeg" alt="WolfKatharsis — Local-First Causal Data Cleaning & Schema Inference" width="100%" />
  </a>
</p>

<p align="center">
  <a href="https://github.com/cristopv-dev/WolfKatharsis/releases/latest"><img src="https://img.shields.io/github/v/release/cristopv-dev/WolfKatharsis?style=flat" alt="Version" /></a>
  <a href="https://github.com/cristopv-dev/WolfKatharsis/blob/main/LICENSE"><img src="https://img.shields.io/github/license/cristopv-dev/WolfKatharsis?style=flat" alt="License" /></a>
  <a href="https://github.com/cristopv-dev/WolfKatharsis/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/cristopv-dev/WolfKatharsis/ci.yml?branch=main&style=flat&label=CI" alt="CI" /></a>
  <a href="https://github.com/cristopv-dev/WolfKatharsis/blob/main/pyproject.toml"><img src="https://img.shields.io/badge/python-3.11--3.14-3776AB?style=flat&logo=python&logoColor=white" alt="Python 3.11-3.14" /></a>
  <a href="https://github.com/cristopv-dev/WolfKatharsis/releases"><img src="https://img.shields.io/github/downloads/cristopv-dev/WolfKatharsis/total?style=flat" alt="Downloads" /></a>
  <a href="https://github.com/cristopv-dev/WolfKatharsis/stargazers"><img src="https://img.shields.io/github/stars/cristopv-dev/WolfKatharsis?style=flat" alt="Stars" /></a>
</p>

## Direct Download / Descarga Directa (v2.0.0)

| Sistema / OS | Arquitectura / Arch | Descarga / Download |
|---|---|---|
| Windows | x64 | [![Windows](https://img.shields.io/badge/Windows-Download-0078D6?style=flat&logo=windows&logoColor=white)](https://github.com/cristopv-dev/WolfKatharsis/releases/download/v2.0.0/WolfKatharsis-Windows-x64.zip) |
| macOS | Apple Silicon (arm64) | [![macOS](https://img.shields.io/badge/macOS-Download-000000?style=flat&logo=apple&logoColor=white)](https://github.com/cristopv-dev/WolfKatharsis/releases/download/v2.0.0/WolfKatharsis-macOS-arm64.tar.gz) |
| Linux | x64 | [![Linux](https://img.shields.io/badge/Linux-Download-FCC624?style=flat&logo=linux&logoColor=black)](https://github.com/cristopv-dev/WolfKatharsis/releases/download/v2.0.0/WolfKatharsis-Linux-x64.tar.gz) |

> **EN:** Extract the archive and run `WolfKatharsis` (`WolfKatharsis.exe` on Windows) — no Python or Node.js required. Binaries are currently unsigned, so Windows SmartScreen or macOS Gatekeeper may show a warning on first launch.
>
> **ES:** Descomprime el archivo y ejecuta `WolfKatharsis` (`WolfKatharsis.exe` en Windows), sin instalar Python ni Node.js. Los binarios no están firmados todavía, por lo que Windows SmartScreen o macOS Gatekeeper pueden mostrar un aviso en el primer inicio.

<h1 align="center">WolfKatharsis</h1>

<p align="center">
  Local-first causal data cleaning, multilingual schema inference, and reproducible quality audits.
</p>

<p align="center">
  Free and open source · Runs locally · No API keys · No data sent to third-party services
</p>

WolfKatharsis helps teams inspect and clean CSV and Excel data with transparent, reviewable operations. Its Python engine profiles datasets, infers familiar business fields from multilingual headers and cell contents, proposes a causal cleaning plan, and can export a standalone Python script for repeatable runs.

> **English:** Local-first data cleaning and reproducible data quality audits, with offline multilingual schema inference and no API keys.
>
> **Español:** Limpieza causal local y auditorías reproducibles, con inferencia semántica multilingüe sin conexión y sin API Keys.

## What it does

- **Local-first and free:** files are analyzed on the user's machine. Analysis does not require an account, API key, paid service, or external data platform.
- **Multilingual schema inference:** `local_schema_mapper` maps common English, Spanish, and Portuguese column names to canonical fields by combining lexical/semantic evidence with statistical profiling of real values. The optional embedding model runs from the local cache only; aliases and content profiling remain available when it is absent.
- **Causal cleaning plan:** findings are translated into ordered, evidence-backed suggestions. Review a plan and preview its changes before applying operations to a copy of the input.
- **Reproducible Python export:** generate a `.py` script that applies the selected operations and validation rules locally.
- **Resilient ingestion:** detect headers in workbooks, remove summary rows, read common CSV dialects with CleverCSV fallback, normalize supported money formats, and preserve invalid source values in audit fields.
- **Encoding repair:** use `ftfy` to repair observed mojibake before whitespace and Unicode normalization.
- **Contact validation:** validate international telephone numbers and country matches with `phonenumbers`.
- **Entity resolution:** flag likely same-country duplicate entities with RapidFuzz without silently merging or deleting records.
- **Cross-column and multivariate audits:** chronology, country/currency consistency, paid non-positive amounts, robust currency outliers, and `unit_price_outlier` checks.
- **Reviewable outputs:** inspect findings and export reports, cleaned CSV (UTF-8 BOM with configurable `,` or `;` delimiter), and Excel files.

The original input is not overwritten. Cleaning operations run on a copy, and audit/quarantine fields preserve context for review.

## Para desarrolladores / For developers

### Requirements

- Python 3.11–3.14
- Node.js and npm (to build the web interface)
- [uv](https://docs.astral.sh/uv/) is recommended; pip is also supported

### Windows: one-click start

After cloning the repository, double-click `Iniciar_WolfKatharsis.bat`. On first run, it automatically creates the `.venv` environment, installs the web dependencies, installs the frontend packages, and builds the frontend. Subsequent launches start the application directly.

### Manual setup with uv

Use these commands on Linux/macOS or when setting up a development environment:

```powershell
uv sync --extra web
npm --prefix frontend ci
npm --prefix frontend run build
```

Start the local web application:

```powershell
uv run python launch_dqt.py
```

### Install with pip

Alternatively, use pip on Linux/macOS or in a development environment:

```powershell
python -m pip install -e ".[web]"
npm --prefix frontend ci
npm --prefix frontend run build
python launch_dqt.py
```

### Optional offline embeddings

For local sentence-transformer embeddings, install the optional extra and place `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` in the local Hugging Face model cache before analysis:

```powershell
uv sync --extra web --extra semantic
```

Inference sets `local_files_only=True`; it does not download model weights. If the model is not cached, the mapper falls back to local aliases and content profiling. No API key is used in either mode.

### CLI

The Python import package and command remain `dqt` for compatibility:

```powershell
uv run dqt --help
uv run dqt sample_data/dirty_dataset.csv --format both
```

## Development and tests

Install the optional test dependencies, then run the Python suite and production frontend build:

```powershell
uv sync --extra web --extra dev
uv run pytest -q
npm --prefix frontend run build
```

Synthetic examples are in [`sample_data/`](sample_data/). Automated tests use fixtures under [`tests/fixtures/`](tests/fixtures/).

## Privacy and storage

Data files are read locally and are not uploaded for analysis. There is no telemetry or hosted inference. The local SQLite history stores analysis metadata and aggregated findings, not source cell values or row samples. Runtime history and reports use local application data directories; `.data/` is ignored by Git.

Dependency installation and updates may access package registries. Once installed, normal analysis and cleaning do not require external services or API credentials.

## Project layout

```text
src/dqt/                   Python engine (kept as dqt for import compatibility)
  ingestion/                CSV/XLSX readers and local schema inference
  rules/                    Deterministic validation rules
  cleaning.py               Causal plan, execution, and Python script export
frontend/                   React + TypeScript web interface
api_server.py               Local FastAPI application
docs/assets/                WolfKatharsis branding assets
tests/                      Automated tests and official fixtures
sample_data/                Synthetic example datasets
```

## Compatibility and release status

The distribution name and product branding are **WolfKatharsis**. The internal Python package, `dqt` console command, `DQT_*` environment variables, and `launch_dqt.py` filename remain unchanged to preserve compatibility with existing imports and workflows.

The single-file Windows executable `DQT.exe` remains **pending (P0.4.6)**. The verified delivery path is the local web launcher and the Python CLI; the executable should not be treated as released until it is validated on a clean Windows machine.

## License and security

WolfKatharsis is open source under the [MIT License](LICENSE). For vulnerability reporting guidance, see [SECURITY.md](SECURITY.md).
