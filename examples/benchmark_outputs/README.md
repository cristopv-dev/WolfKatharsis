# Salidas de referencia del pipeline actual — benchmark Datamopa

Estos CSVs son las salidas de **referencia** del pipeline actual del repo, generadas el 2026-12-25
con el camino que ejecuta el producto:

`read_table → analyze_dataset → suggest_plan_from_result → plan_with_schema →
generate_python_script → script generado ejecutado` (storage temporal aislado; no usa `.data`).

- **Fuentes**: los 6 XLSX `datamopa_test_*_sucia.xlsx` del benchmark Datamopa
  (`rrhh`, `ventas`, `inventario`, `crm_v2`, `facturacion`, `logistica_v2`).
- **Contrato de salida**: UTF-8, LF, `QUOTE_MINIMAL`, legible con
  `pd.read_csv(..., keep_default_na=False)` (los literales `N/A` no se convierten en NaN).
- **Dedup**: normalización `casefold` por clave de negocio; los 6 archivos colapsan de 6 → 5 filas;
  la fila duplicada queda en `*_quarantine.csv` con regla `dedup:key`.
- **Auditoría**: columnas `*_raw_invalid`, `*_is_missing` y `flag_*` evidencian la limpieza aplicada.

| Archivo | Cleaned | Quarantine (reglas) |
|---|---|---|
| `rrhh_clean.csv` | 5×10 | 5 (3×`format:email`, `range:out` salary −500, `dedup:key` Emp-003) |
| `ventas_clean.csv` | 5×10 | 3 (`catalog:channel` Store, `range:out` amount −150, `dedup:key` Ord-1003) |
| `inventario_clean.csv` | 5×10 | 2 (`range:out` qty −5, `dedup:key` Inv-10) |
| `crm_clean.csv` | 5×11 | 6 (3×`format:email`, `format:phone`, `range:out` ltv −250, `dedup:key` Crm-10) |
| `facturacion_clean.csv` | 5×11 | 2 (`range:out` gross −300, `dedup:key` FAC-501) |
| `logistica_clean.csv` | 5×10 | 3 (2×`range:out`, `dedup:key` Shp-901) |

> **Nota**: los `cleaned_*.csv` previos del benchmark (corridas intermedias del pipeline, sin flags
> o con duplicados sin colapsar) NO representan el estado actual — no usarlos como referencia.