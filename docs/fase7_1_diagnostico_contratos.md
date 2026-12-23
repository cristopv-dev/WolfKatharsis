# Fase 7.1 — Diagnóstico extendido y contratos

## Estado

Entregable de la Fase 7.1, ejecutado solo después de la autorización explícita del usuario. No se inició la Fase 7.2 (motor de transformaciones). No se modificó el Quality Score, las reglas existentes ni el esquema/historial actual. No se instalaron dependencias, no se reconstruyó `DQT_Portable.exe`, no se hicieron commits/push ni acciones externas.

Baseline antes de la fase: 110 tests en verde. Resultado final: **121 tests en verde** (`pytest -q`), `compileall` correcto y `git diff --check` sin bloqueos (solo avisos CRLF preexistentes de Git).

## Objetivo

Ampliar el diagnóstico sin modificar datos y añadir contratos declarativos no destructivos. La Fase 7.1 no elimina, imputa, deduplica ni reescribe valores; solo produce evidencia agregada y validaciones contra reglas explícitas del usuario.

## Implementación

### 1. Perfilado extendido

- **`src/dqt/profiling/statistics.py`**: se añadieron `mad` y `mad_outlier_count` a `ColumnProfile`. MAD es `mediana(|x − mediana|)`; el conteo usa z modificado `0,6745 × (x − mediana) / MAD > 3,5`. Si MAD = 0, el conteo se queda en 0. Es independiente del conteo IQR exploratorio y no alimenta el score.
- **`src/dqt/profiling/diagnostics.py`** (nuevo):
  - `MissingPatternSummary`: filas completas, filas con algún/todos los faltantes, columnas siempre vacías y las combinaciones de columnas faltantes más frecuentes (top 10). Solo agregados.
  - `UnicodeProfile`: por columna, conteos de espacios iniciales/finales, espacios repetidos, espacios no separables, caracteres de formato/invisibles, caracteres de control y celdas que cambiarían con NFKC. No normaliza ni modifica valores.
  - `DependencyDiagnostics`: hasta 10 correlaciones de Pearson con `|r| ≥ 0,9` (pares completos) y hasta 10 dependencias funcionales candidatas con cero violaciones, buscando acotado. La correlación no es causalidad; la dependencia es una hipótesis, no una prueba de clave.
- **`build_data_diagnostics`** integra estos agregados en `QualityResult.diagnostics` sin tocar `findings`, `components` ni el score.

### 2. Estructura XLSX

- **`src/dqt/ingestion/structure.py`** (nuevo): inspecciona celdas combinadas (conteo y primeras 20 posiciones), filas de título posibles, encabezados vacíos/duplicados, filas separadoras y posibles varias tablas. Devuelve `ExcelStructure` con metadatos y notas.
- **`src/dqt/ingestion/excel_reader.py`**: el dato sigue leyéndose con la rama read-only existente; la inspección estructural usa un workbook normal aparte y es no bloqueante. Si la inspección falla, se registra una nota y el análisis continúa.
- Limitación importante: el lector sigue asumiendo fila 1 como encabezado. La detección avisa de posibles filas de título/múltiples tablas, pero no desplaza el encabezado ni separa tablas automáticamente; eso corresponde a una fase posterior de transformaciones.

### 3. Contratos declarativos

- **`src/dqt/contracts/__init__.py`** (nuevo): reglas `not_null`, `unique`, `min`, `max`, `allowed_values`, `regex` y `type` (`numeric`, `datetime`, `boolean`, `text`). Soporta JSON/mapping, severidades `error`/`warning`/`info` y mensajes propios.
- `validate_contract` devuelve violaciones con código, columna, regla, severidad, conteo de celdas/filas afectadas, descripción, explicación y recomendación. No escribe valores de celda.
- Las reglas `error` hacen fallar la validación; `warning` y `info` se muestran sin fallarla. `text` no rechaza cadenas que parecen numéricas; es una decisión documentada, no una validación semántica de negocio.
- Los contratos no se guardan en SQLite ni en historial.

### 4. Interfaz

- **`src/dqt/ui/diagnostics.py`** (nuevo): sección “Diagnóstico extendido” en Data Profiling con patrones de nulos, tabla Unicode, tabla MAD, correlaciones/dependencias y estructura Excel.
- **`src/dqt/ui/contracts.py`** (nueva): página **Contratos** con JSON editable, plantilla ilustrativa, validación contra el frame actual en memoria y tablas de violaciones con conteos.
- **`app.py`**: añade la sección “Contratos” y guarda el frame en memoria para la validación. El frame no se escribe en historial, logs ni exports.
- **`src/dqt/application/analyze.py`**: se añadió `analyze_source_with_dataset` para devolver el DataFrame en memoria junto al resultado; `analyze_source` conserva su comportamiento y firma.

## Archivos modificados/nuevos

Modificados: `src/dqt/models.py`, `src/dqt/profiling/statistics.py`, `src/dqt/profiling/__init__.py`, `src/dqt/ingestion/excel_reader.py`, `src/dqt/application/analyze.py`, `src/dqt/ui/profiling.py`, `app.py`, `README.md`, `docs/architecture.md`, `docs/limitations.md`.

Nuevos: `src/dqt/profiling/diagnostics.py`, `src/dqt/ingestion/structure.py`, `src/dqt/contracts/__init__.py`, `src/dqt/ui/diagnostics.py`, `src/dqt/ui/contracts.py`, `tests/test_fase71_diagnostics.py`, `docs/fase7_1_diagnostico_contratos.md`.

## Métodos y límites

- MAD: robusto frente a valores extremos, pero depende de la mediana; el umbral 3,5 es una convención. MAD = 0 no permite z modificado.
- Correlaciones: Pearson, pares completos, `|r| ≥ 0,9`, top 10; no implican causalidad y no capturan relaciones no lineales.
- Dependencias funcionales: búsqueda acotada por determinantes/dependientes; una dependencia con cero violaciones en la muestra no prueba clave ni regla de negocio.
- Unicode: detecta problemas de representación/espacios; NFKC puede cambiar caracteres visualmente similares. No se aplica automáticamente.
- Excel: detección heurística; celdas combinadas/filas de título/separadores son señales, no pruebas. El encabezado sigue siendo fila 1 y el lector no separa varias tablas.
- Contratos: validación sintáctica/dominio declarativo, no sustituye validación de negocio. Warnings no fallan; `text` no valida formato semántico. No se persisten contratos ni valores.

## Resultados de verificación

- `pytest -q`: **121 passed**, exit 0.
- `python -m compileall -q src app.py`: OK.
- `git diff --check`: solo avisos CRLF preexistentes de Git, sin errores.
- Cobertura nueva: MAD vs IQR, patrones de nulos, Unicode/NFKC, correlaciones/dependencias, estructura XLSX (merged/title/blank headers/separator), contratos válidos/inválidos/columna desconocida/regla desconocida/regex/max/type/severidades, no mutación del frame, plantilla JSON, tabla de violaciones sin valores, AppTest de diagnóstico extendido y validación de contrato con el frame actual.
- Score/historial: los nuevos diagnósticos no se pasan a `run_rules` ni a `compute_quality_components`; los contratos se validan fuera del motor. El esquema SQLite actual no se alteró.

## Limitaciones

No se implementó transformación, preview de cambios, aprobación, aplicación sobre copias, reversibilidad, auditoría de operaciones ni exportación de dataset limpio; eso es Fase 7.2 y requiere aprobación separada. Tampoco se incorporaron RapidFuzz, MICE/KNN ni resolución probabilística. El portable no se reconstruyó.

## Siguiente paso

Fase 7.2: motor de transformaciones con operaciones puras, preview separado, diff, aprobación, aplicación sobre copia, declaración de reversibilidad, validación post-operación y auditoría. No debe comenzar sin aprobación explícita.