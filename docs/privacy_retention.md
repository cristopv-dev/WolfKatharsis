# Privacidad, retención y borrado (P0.1)

Este documento describe el comportamiento implementado en P0.1. No cambia el
Quality Score, las reglas existentes ni el esquema de `analyses`; se añade una
tabla de configuración y se documentan las políticas de historial, reportes y
borrado.

## 1. Qué se almacena y qué no

El historial local es SQLite. Sigue guardando metadatos y agregados, no valores
de celdas, muestras ni índices de fila.

| Campo | Antes | Después | Clasificación | Justificación |
|---|---|---|---|---|
| `analyses.analyzed_at` | Sí | Sí | Necesario | Orden, comparaciones y retención. |
| `analyses.file_name` | Sí | Sí | Necesario / potencialmente identificable | Historial y comparación por archivo. No se eliminó: el motor lo necesita. |
| `analyses.source_type` | Sí | Sí | Necesario | Origen del análisis. |
| `analyses.sheet` | Sí | Sí | Necesario / potencialmente identificable | Comparación y evolución en Excel. |
| `analyses.rows`, `columns`, `score`, `issues_count` | Sí | Sí | Necesario / agregado útil | KPIs, evolución y comparaciones. |
| `analyses.content_hash` | Sí | Sí | Necesario para comparar | Permite distinguir mismo contenido, versión modificada y dataset distinto. No es un valor de celda. |
| `analyses.engine_version` | Sí | Sí | Útil / opcional | Diagnóstico de compatibilidad. |
| `analyses.components_json` | Sí | Sí | Agregado necesario | Evolución y diferencias por dimensión; solo razones, penalizaciones y puntuación. |
| `analysis_findings.*` | Sí | Sí | Necesario / útil | Hallazgos agregados para comparar; incluye columna y columnas clave, que pueden ser identificables. |
| `app_settings` | No | Nueva | Necesario para la política | Guarda la retención elegida (`30`, `90` o `none`). |
| Valores de celdas, muestras, índices de fila | No | No | Prescindible / ya no se almacenan | Nunca se escribieron; P0.1 no los introduce. |

No se eliminó ningún campo del esquema `analyses` y no se requirió migración de
esquema para el historial. La tabla `app_settings` es aditiva. La retención se
persiste localmente; los demás ajustes de interfaz siguen siendo preferencias de
sesión.

### Minimización aplicada

- No se guardan valores de celdas ni muestras.
- No se guardan índices de fila.
- No se añade telemetría ni llamadas de red.
- No se envían archivos o metadatos a APIs externas.
- No se introducen campos de ejemplo ni identificadores nuevos.
- `file_name` y `sheet` se conservan porque Historial, comparaciones y evolución
  los necesitan. Si un usuario necesita ocultarlos, esa sería una decisión de
  producto futura, no parte de P0.1.

## 2. Política de retención

La preferencia por defecto es **90 días**. La configuración ofrece **30 días**,
**90 días** y **Sin límite**. La elección se guarda en `app_settings`.

- **30 días:** se eliminan los análisis con antigüedad mayor o igual al corte
  (`analizado_at <= ahora - 30 días`). El registro exacto en el límite se
  considera vencido.
- **90 días:** equivalente con 90 días.
- **Sin límite:** no se elimina nada por antigüedad.
- Si el valor persistido es `0`, negativo o una etiqueta no reconocida, la API lanza `HistoryError`; no se interpreta como límite ni como retención ilimitada. El defecto de 90 días solo se aplica cuando la clave de retención no existe.

La limpieza se ejecuta de forma predecible al abrir **Historial**, al mostrar
análisis recientes en **Dashboard** y en **Configuración**, y también cuando se
usa el historial reciente de la barra lateral. Es idempotente: una segunda
ejecución no borra dos veces ni requiere un paso extra.

Reglas de seguridad:

- La borrada es una transacción: se eliminan primero los hallazgos agregados y
  después el análisis; si algo falla, se revierte y el historial queda intacto.
- Los fallos de apertura de conexión se normalizan a `HistoryError`; no se
  propagan excepciones SQLite crudas al consumidor y no se exponen datos de
  celdas.
- Los registros con fecha ausente, inválida o sin zona horaria **no se borran**;
  se cuentan como `skipped_invalid` y se conservan para no borrar por error.
- Una ejecución repetida con la misma política elimina lo que ya estaba vencido
  y devuelve `deleted = 0` en la siguiente.
- El resultado se reporta con conteos, política y corte, sin valores de celdas ni
  nombres de archivos.
- No hay snapshots ni restauración persistente.

## 3. Privacidad de reportes y agregaciones

Los reportes HTML y Excel no muestran valores de celdas. Para evitar que
`min`/`max` revelen información en datasets pequeños, P0.1 aplica una política
explícita:

- Si el dataset tiene **menos de 10 filas**, `minimo` y `maximo` se muestran como
  `Oculto (dataset pequeño)` en HTML y Excel.
- Con **10 filas o más**, se muestran los valores reales.
- La misma función `profiles_to_dataframe` alimenta la vista previa, HTML y Excel, por lo que ambas exportaciones son coherentes.
- Data Profiling aplica la misma política a su tabla y al detalle numérico: con menos de 10 filas, `min`/`max` se muestran como `Oculto (dataset pequeño)`; con 10 o más se muestran. Se reutiliza la misma función de enmascaramiento.
- El resumen de Excel incluye una fila que explica la protección cuando se aplica.
- `media` y `mediana` siguen visibles; P0.1 protege específicamente `min`/`max`. Si esos agregados también fueran sensibles, habría que ampliar la política en una fase posterior.
- El escapado HTML y la protección de fórmulas en Excel se mantienen; P0.1 no los debilita.

## 4. Confirmación antes de borrar

Ambas rutas de interfaz piden confirmación explícita:

- **Barra lateral → Historial reciente:** casilla
  `Confirmo que deseo eliminar este registro histórico`; el botón
  `Eliminar registro seleccionado` queda deshabilitado hasta marcarla.
- **Pestaña Eliminar registro de Historial:** casilla de confirmación y botón
  deshabilitado hasta confirmar.

Al confirmar se elimina únicamente el registro seleccionado y sus hallazgos
agregados. La confirmación está vinculada al ID del registro actual: al
cambiar de registro se desmarca y el nuevo registro exige confirmación
explícita; después de un borrado la confirmación se reinicia. Cancelar no
elimina nada. No se eliminan archivos originales ni otros datasets. No hay
undo persistente.

## 5. Limitaciones

- DQT no garantiza privacidad absoluta. Los nombres de archivo/hoja y los
  metadatos combinados pueden ser identificables.
- La retención depende de que la aplicación se abra o se ejecute la limpieza;
  no es un cron servidor.
- Un registro con fecha naive o inválida se conserva; puede requerir revisión
  manual.
- Los reportes y Data Profiling ocultan `min`/`max` en datasets pequeños, pero no ocultan
  necesariamente `media`, `mediana` u otros agregados.
- La protección de fórmulas y el escapado HTML son medidas de mitigación, no garantías contra todos los riesgos de integración.
- No se implementó exportación nueva, undo persistente, P0.2 ni Fase 7.3.

## 6. Reidentificación y huérfanos (P0.1.1)

- El historial no almacena valores de celdas, muestras ni índices de fila.
- Los reportes sí pueden incluir referencias de fila y columnas clave para investigación. Esos elementos pueden facilitar la reidentificación indirecta de registros en datasets pequeños o con información singular.
- Ocultar `min`/`max` no convierte un reporte en anónimo. El umbral de 10 filas es una medida de reducción de exposición, no una garantía de anonimización.
- P0.1.1 no añade una opción para ocultar referencias de fila; esa posibilidad queda fuera de este alcance.
- P0.1.1 no implementa claves foráneas, cascadas, migraciones ni reparación automática de huérfanos heredados. La limpieza elimina hallazgos antes que análisis dentro de una transacción y no crea huérfanos nuevos, pero no repara huérfanos preexistentes. Esa mejora queda aplazada para una evaluación posterior.