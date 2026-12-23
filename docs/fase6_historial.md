# Fase 6 — Historial y comparaciones

## Objetivo

Permitir consultar análisis anteriores, identificar archivo/hoja/fecha/tamaño, consultar el Quality Score, comparar versiones del mismo dataset, ver evolución de score e incidencias, distinguir incidencias nuevas/resueltas/persistentes, revisar dimensiones y eliminar registros individualmente con confirmación — sin guardar datos originales ni muestras sensibles.

## Persistencia

SQLite en `.data/history.db` con tres tablas:

- `analyses`: id, fecha, archivo, tipo de origen, hoja, filas, columnas, score, número de incidencias, SHA-256 del contenido, versión del motor y JSON de componentes (proporciones, penalizaciones y score).
- `analysis_findings`: una fila por huella de hallazgo, con código, regla, categoría, columna, severidad, cantidad afectada y columnas clave.
- `app_settings`: retención local (30, 90 o sin límite).

La huella se calcula con código, regla, categoría, columna y columnas clave; no incluye índices de fila ni cantidad afectada. Así un hallazgo que cambia de cantidad sigue siendo el mismo hallazgo para comparar, pero se marca como persistente con cambio.

No se guardan valores de celdas, muestras, índices de fila, archivos originales ni datos de usuario. La migración de esquemas antiguos añade columnas nuevas y crea `analysis_findings`; los registros previos quedan con componentes vacíos y cero hallazgos agregados.

## Comparación

`history/comparison.py` decide la comparación:

- Mismo hash de contenido: permitida; misma versión.
- Mismo archivo/hoja con hashes distintos: permitida; versión modificada.
- Distinto archivo/hoja y contenido distinto: rechazada con motivo explícito; no se compara como evolución.
- Sin hash completo: se compara por archivo/hoja y se advierte que no se puede confirmar la igualdad exacta de versión.

La comparación muestra score A/B/cambio, dimensiones (faltantes, duplicados, tipos inválidos, consistencia y score), incidencias nuevas, resueltas, persistentes y persistentes con cambio de severidad/cantidad. La evolución se agrupa por archivo/hoja y exige al menos dos análisis; los gráficos separan datasets y muestran score e incidencias.

## Interfaz

Página **Historial** con pestañas:

- **Historial**: tabla de análisis recientes (fecha, archivo, hoja, filas, columnas, score, incidencias, versión/hash, motor).
- **Comparar análisis**: selección A/B, metadatos y comparación; si no es comparable, error con motivo.
- **Evolución**: selección de dataset con al menos dos análisis, gráficos de score e incidencias y tabla de versiones.
- **Eliminar registro**: selección, advertencia de acción irreversible y confirmación explícita antes de borrar; elimina también los hallazgos agregados. La barra lateral usa la misma confirmación obligatoria.

## Verificación

- `pytest -q`: **108 passed**, exit 0. Incluye 7 pruebas nuevas de historial/comparación y 3 pruebas nuevas de UI (página con comparación/evolución, no reanalizar al navegar, eliminación con confirmación).
- Navegador real 1280×1000: Historial, comparación con dos versiones de `dirty.csv`, evolución y pestaña de eliminación renderizadas sin errores.
- Pruebas de migración de esquema antiguo, `content_hash`, componentes, hallazgos agregados y borrado de hallazgos.
- El servidor de prueba se detuvo al terminar la verificación.

## P0.1 (posterior): retención, reportes y confirmación

- Se añadió `app_settings` para la retención (30, 90 o sin límite) y una limpieza atómica e idempotente que se ejecuta al abrir Historial, Dashboard/análisis recientes o Configuración.
- Los registros con fecha naive, inválida o ausente se conservan y se reportan como omitidos; el límite exacto se considera vencido.
- HTML, Excel y Data Profiling ocultan `min`/`max` cuando el dataset tiene menos de 10 filas, con explicación visible; `mean`/`mediana` siguen visibles.
- La barra lateral y la pestaña Eliminar de Historial exigen confirmación vinculada al ID actual; al cambiar de registro se desmarca y después de borrar se reinicia. Cancelar no elimina y solo se borra el registro seleccionado con sus hallazgos.
- `docs/privacy_retention.md` documenta la clasificación de metadatos y las limitaciones. La suite actual tiene 201 pruebas.

## Limitaciones y pendientes

- La comparación no mezcla datasets distintos; si los hashes están ausentes, la comparación por archivo/hoja no demuestra que la versión sea idéntica.
- El historial guarda metadatos y hallazgos agregados, no los resultados completos ni valores; una comparación detallada de descripciones/ramas no está disponible porque esos textos no se persisten.
- El portable `DQT_Portable.exe` se reconstruyó y se verificó con `--check`, HTTP 200 y las pestañas Historial/Comparar/Evolución en 1280×1000.
- No se hizo commit ni push; los cambios permanecen en el worktree para revisión.