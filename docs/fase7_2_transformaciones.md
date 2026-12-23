# Fase 7.2 — Núcleo de transformaciones y preview

## Estado

Entregable de la Fase 7.2, ejecutado bajo la autorización controlada del usuario. Baseline: 121 tests en verde. Resultado final: **135 tests en verde** (`pytest -q`), `compileall` correcto y `git diff --check` sin bloqueos (solo avisos CRLF preexistentes de Git).

La fase se limitó al núcleo pedido: registro de operaciones, plan declarativo, preview, aplicación sobre copia, validación posterior y auditoría metadatos-only. **No se inició la Fase 7.3** (estandarización/deduplicación). No se modificaron el Quality Score, las reglas existentes, el comportamiento de la Fase 7.1 ni el esquema del historial. No se instalaron dependencias, no se reconstruyó `DQT_Portable.exe`, no se hicieron commits/push ni acciones externas.

## Objetivo y alcance

Flujo implementado:

`Original inmutable → Plan → Validación → Preview → Aprobación explícita → Aplicación sobre copia → Validación posterior → Auditoría`

No se implementó limpieza automática, deduplicación difusa, imputación, ML ni resolución de entidades. La exportación/overwrite de datasets transformados queda fuera de esta fase.

## Operaciones implementadas

Catálogo determinista en `src/dqt/operations/`:

- `trim_whitespace`: elimina espacios iniciales/finales de valores de texto seleccionados.
- `normalize_whitespace`: colapsa espacios repetidos y recorta extremos.
- `normalize_unicode`: aplica NFKC, NFC o NFD de forma explícita a texto seleccionado.
- `normalize_columns`: normaliza nombres seleccionados (o todas), con opción de forma Unicode/minúsculas y sufijos numéricos deterministas para colisiones.
- `convert_types`: conversión explícita a `numeric`, `datetime`, `boolean` o `text`, con formato datetime opcional y mapas de valores booleanos explícitos. Toda conversión es todo-o-nada: si falla un valor no faltante, la operación falla antes de devolver resultado.

Cada operación declara parámetros validados, riesgo, reversibilidad y texto de recuperación. No hay ejecución automática por anomalía.

## Arquitectura

- **`operations/`**: `spec.py` (contratos de operación/parámetros), `registry.py` (catálogo y validación), `text.py` y `types.py` (implementaciones deterministas).
- **`pipeline/plan.py`**: `Plan` con operaciones ordenadas, hash de contenido, estados draft/aplicado/cancelado y `Approval` ligado a `plan_id` + `content_hash`.
- **`pipeline/engine.py`**: ejecuta sobre `frame.copy(deep=True)`, no toca el original; valida post-operación (filas/columnas, columnas duplicadas, conteo de faltantes) y registra auditoría en éxito o fallo.
- **`preview/`**: `build.py` aplica el plan a una copia interna y calcula conteos por operación y agregados, cambios de columna y ejemplos acotados antes/después. No modifica el original, no escribe archivos y no genera auditoría.
- **`audit/`**: `AuditRecord`/`OperationAudit` con metadatos y conteos; `AuditStore` en memoria o SQLite separado en tabla `dqt_audit_events`. No guarda valores de celda, muestras ni contenido del dataset.
- **`ui/transforms.py`** + navegación **Transformaciones**: catálogo, editor JSON, plan/preview, aprobación explícita, aplicación sobre copia y auditoría en sesión.

La validación posterior falla si cambian el número de filas/columnas, aparecen columnas duplicadas o cambia el conteo de celdas faltantes. Un fallo aborta y no devuelve resultado parcial; el original permanece intacto.

## Archivos

Modificados: `app.py`, `README.md`, `docs/architecture.md`, `docs/limitations.md`.

Nuevos: `src/dqt/operations/{__init__,spec,registry,text,types}.py`, `src/dqt/pipeline/{__init__,plan,engine}.py`, `src/dqt/preview/{__init__,build,model}.py`, `src/dqt/audit/{__init__,store}.py`, `src/dqt/ui/transforms.py`, `tests/test_fase72_transforms.py`, `docs/fase7_2_transformaciones.md`.

## Pruebas y criterios

`tests/test_fase72_transforms.py` añade 14 pruebas:

- No mutación del original y copia independiente.
- Coincidencia entre conteos de preview y resultado de apply.
- Trim/normalización de espacios y Unicode NFKC.
- Normalización de nombres con colisión y sufijo.
- Conversión numérica/fecha/booleana/texto y conservación de faltantes.
- Parámetros inválidos y columnas inexistentes.
- Fallo de conversión: preview falla, apply aborta, original intacto y auditoría fallida sin valores.
- Cancelación de plan y bloqueo de aplicación.
- Aprobación vinculada a versión/hash del plan y nombre de aprobador.
- Auditoría en memoria y SQLite sin valores de celda.
- Validación posterior con cambios de forma/faltantes.
- Composición de múltiples operaciones.
- AppTest del flujo completo de la página Transformaciones: analizar CSV, crear plan, previsualizar, aprobar y aplicar sobre copia.

Resultado: **135 passed**, exit 0. También se verificó `compileall` y `git diff --check` (solo avisos CRLF preexistentes).

## Limitaciones y riesgos

- Solo las cinco familias de operaciones declaradas; no hay fuzzy, deduplicación, imputación ni ML.
- La conversión es todo-o-nada; no hay coerción parcial automática. Fechas sin formato explícito usan parseo mixto y pueden ser ambiguas.
- `normalize_columns` puede romper referencias/joints externos por el cambio de nombres; el preview muestra cambios y colisiones.
- Los ejemplos de preview incluyen valores por diseño; la auditoría nunca los incluye.
- La auditoría del UI es en memoria por sesión; el SQLite opcional es independiente y no modifica el historial. No incluye snapshot completo para restauración.
- No hay exportación/descarga del dataset transformado ni escritura sobre archivos de entrada; el resultado queda en memoria de sesión.
- Los planes son explícitos, no recomendaciones; no se aplican automáticamente.
- No se inició Fase 7.3 ni se reconstruyó el portable.

## Fase 7.2.1 — Correcciones de integridad y seguridad (documentación de cierre)

La Fase 7.2 se recalificó tras auditoría: no se aceptaba como fase técnicamente cerrada ni se autorizaba la 7.3. La Fase 7.2.1 corrige H1–H10 con los límites acordados y **no amplió el alcance funcional** (sin nuevas familias de operaciones ni limpieza). La Fase 7.3 sigue no autorizada.

### Hallazgos y correcciones

- **H1 Preview incorrecto:** el preview ahora clasifica cambios de esquema y contenido por nombre de columna y por posición cuando los nombres cambian; los renombrados no se muestran como modificación de valores. Se cubre sin solapamiento, con solapamiento, colisiones, iguales/diferentes y valores faltantes/tipos mixtos.
- **H2 Plan reutilizable:** `apply_plan` y `cancel_plan` son fail-closed. Un plan aplicado no se reejecuta; uno cancelado no se aplica; una aprobación no se reutiliza; una ejecución fallida queda `FAILED` y no se ejecuta de forma segura. El estado se escribe en el mismo objeto plan, no solo en la UI. Se actualizaron los tests que esperaban `DRAFT`.
- **H3 Aislamiento real:** se añadió copiado recursivo explícito con `copy.deepcopy` + `DataFrame.copy(deep=True)`; falla con error tipado si un objeto no es copiable. Se prueba con listas/dict/objetos mutables, modificación manual del resultado, fallos parciales y tipos no copiables. La estrategia soporta objetos copiables; objetos mutables no copiables se rechazan.
- **H4 Fechas ambiguas:** sin `datetime_format` se detectan cadenas día/mes ambiguas y se rechaza antes de convertir; con formato explícito se respeta DD/MM o MM/DD. Se prueban `03/04/2026` con ambos formatos, ambiguas sin formato, inequívocas, faltantes e inválidas. Todo-o-nada se mantiene.
- **H5 Datetime a numérico:** se rechaza por defecto; con `numeric_unit` explícito (`seconds`, `milliseconds`, `nanoseconds`) se convierte usando epoch de ns dividido. Nunca se elige nanosegundos silenciosamente.
- **H6 Validación posterior:** además de forma/faltantes/columnas duplicadas, se recalcula el resultado esperado y exige igualdad exacta con el ejecutado (incluye dtypes). No promete detectar cualquier cambio de contenido: valida el resultado esperado del plan e invariantes declaradas.
- **H7 Vinculación preview/apply:** `PreviewResult` y `Approval` incluyen huella del frame y hash del preview. `apply_plan` exige exacto plan + frame + preview; cambios de plan, dataset o preview generan `ApprovalError`. La UI reinyecta los campos y muestra `FAILED`.
- **H8 Columnas duplicadas:** `validate_plan` rechaza columnas duplicadas con error tipado `DUPLICATE_COLUMNS`; preview y apply usan el mismo error. La UI recibe el error.
- **H9 Inmutabilidad:** `create_plan` congela parámetros en `MappingProxyType` y convierte listas en tuplas; el hash usa serialización canónica. Se prueba que no se puede asignar/append y que el hash es estable ante reordenación.
- **H10 Privacidad:** errores inesperados se sanitizan antes de auditoría (mensaje genérico); se prueba con una excepción que contiene un valor sensible. Se añadió `max_total_examples` (límite global) y `mask_examples=True` para ocultar ejemplos; se prueba el corte global y el enmascaramiento. La auditoría sigue sin valores de celda.

### Decisiones arquitectónicas

- **Fail-closed en el modelo mutable:** se muta el mismo `Plan` a `APPLIED`/`CANCELLED`/`FAILED` antes de permitir cualquier reutilización. Se conserva el hash de contenido y la identidad del plan; no se cambió el esquema del historial.
- **Una sola ruta de ejecución:** preview y apply usan `apply_operation` sobre una copia; la validación posterior recalcula el resultado esperado con la misma ruta.
- **Copia explícita:** `deep_copy_frame` combina `copy.deepcopy` y `DataFrame.copy(deep=True)`; no se asume aislamiento recursivo. Tipos no copiables se rechazan antes de devolver resultado.
- **Fechas:** el formato explícito es la fuente de verdad; sin formato, se rechazan ambigüedades y se usa parseo mixto solo para inequívocas. No hay selección silenciosa DD/MM/MM-DD.
- **Binding:** el hash de preview cubre `plan_id`, `content_hash` y huella del frame; la aprobación guarda ambas. El hash de frame incluye shape, columnas, dtypes, índice y valores.
- **Pruebas:** se añadieron 21 pruebas específicas en `tests/test_fase72_1_integrity.py` (renombrados/colisiones, reaplicación, cancelación, mutables, fechas, datetime→numérico, binding distinto/plan cambiado, duplicadas, inmutabilidad, sanitización y límites/máscara) y se actualizaron tests de la fase 7.2 para el nuevo ciclo de vida y vínculo.

### Archivos modificados/nuevos

Modificados: `src/dqt/operations/types.py`, `src/dqt/operations/registry.py`, `src/dqt/pipeline/plan.py`, `src/dqt/pipeline/engine.py`, `src/dqt/preview/build.py`, `src/dqt/preview/model.py`, `src/dqt/preview/binding.py` (nuevo), `src/dqt/ui/transforms.py`, `tests/test_fase72_transforms.py`, `tests/test_fase72_1_integrity.py`, `docs/fase7_2_transformaciones.md`.

Nuevos: `src/dqt/preview/binding.py`.

### Pruebas y limitaciones

Resultado de la fase: **156 passed**, exit 0 (`.venv/Scripts/python -m pytest -q`), incluido el baseline de 135 y las 21 nuevas. Se verificó `compileall` y `git diff --check` (solo avisos CRLF preexistentes). No se modificó el Quality Score, las reglas existentes, el esquema del historial ni se inició la Fase 7.3; no se instalaron dependencias, no se reconstruyó `DQT_Portable.exe`, no se hicieron commits/push ni acciones externas.

Limitaciones que permanecen: no hay restauración persistente ni snapshots/exportación; el original queda disponible solo mientras siga accesible en memoria o releerse de su fuente. La auditoría no guarda datos, pero la UI puede mostrar ejemplos si no se activa la máscara. La estrategia de copia cubre objetos copiables; objetos mutables no copiables se rechazan. Las fechas ambiguas sin formato siguen rechazándose; no se implementa resolución semántica. No se inició la Fase 7.3 y no se afirmó undo persistente.

## Fase 7.2.2 — Robustez, compatibilidad y cierre de integridad

La Fase 7.2.2 corrige N1–N6 sin ampliar el alcance funcional: sin nuevas familias de operaciones, sin deduplicación/fuzzy, sin cambiar Quality Score, reglas, historial ni esquema, y sin exportación/undo persistente. La Fase 7.3 sigue no autorizada.

### Hallazgos y soluciones

- **N1 — Índices duplicados:** se corrigió el ejemplo de preview para procesar posicionalmente (`iat`) en lugar de etiquetas de índice (`at`/`loc`). Los índices duplicados ahora funcionan en preview y apply, incluso sin cambios; el resultado se valida contra el esperado y el original permanece intacto. No se prohibieron los índices duplicados.
- **N2 — Categorical en texto:** `_map_strings` rechaza con `OperationError` las columnas categorical seleccionadas en `trim_whitespace`, `normalize_whitespace` y `normalize_unicode`. El preview devuelve error controlado y apply falla tipado, sin `TypeError` crudo. Las categoricals no seleccionadas siguen funcionando.
- **N3 — Datetime timezone-aware a numérico:** se rechaza con `OperationError` antes de convertir, para todas las unidades (`seconds`, `milliseconds`, `nanoseconds`). No se pierde la zona horaria ni se elige una conversión silenciosa; datetimes naive siguen admitiéndose con unidad explícita.
- **N4 — Objetos personalizados:** se añadió `operations/comparability.py` con comparación fiable por deep-copy/equality. Los objetos sin comparación estable se rechazan antes de preview/apply con `UNCOMPARABLE_OBJECT`; los objetos con `__eq__`/`__hash__` estables siguen funcionando. El rechazo es controlado y no produce falsos diagnósticos genéricos de validación.
- **N5 — Huellas deterministas:** se eliminó el fallback a `repr` con identificadores de memoria. `ensure_fingerprintable` rechaza objetos/siniestros no hasheables o sin igualdad/hash estable con `FrameFingerprintError`; `build_preview` devuelve error controlado y `apply_plan` marca `FAILED` y rechaza. Se conservó una canonicalización determinista para contenedores anidados (listas/dicts) y objetos con igualdad/hash estable; los frames con `repr` inestable ya no producen huellas distintas.
- **N6 — Documentación:** se actualizó `docs/limitations.md:48` para reflejar el rechazo de ambiguas sin formato y la política de timezone-aware; se añadieron las líneas 53–56 sobre categoricals, timezone-aware, objetos personalizados y fingerprints.

### Decisiones arquitectónicas

- **Posicional en preview:** los ejemplos usan posiciones, no etiquetas; esto desacopla la visualización de la unicidad del índice.
- **Rechazo tipado antes de ejecutar:** categoricals, timezone-aware numérico y objetos no comparables fallan en la validación/operación con mensajes tipados; no se convierten ni se intentan heurísticas.
- **Fingerprint sin `repr`:** se valida que cada celda objeto/str sea hashable con igualdad/hash estable o contenedor serializable; si no, se rechaza el binding. La canonicalización solo cubre estructuras deterministas.
- **Fail-closed conservado:** los estados `APPLIED`/`CANCELLED`/`FAILED` y el binding plan+preview+frame siguen intactos; los nuevos rechazos marcan `FAILED` y no permiten reejecución insegura.

### Archivos modificados/nuevos

Nuevo: `src/dqt/operations/comparability.py`.

Modificados: `src/dqt/preview/binding.py`, `src/dqt/preview/build.py`, `src/dqt/operations/text.py`, `src/dqt/operations/types.py`, `src/dqt/pipeline/plan.py`, `src/dqt/pipeline/engine.py`, `tests/test_fase72_1_integrity.py` (ajuste del test de objeto no copiable al nuevo orden de rechazo), `tests/test_fase72_2_robustness.py` (nueva), `docs/limitations.md`, `docs/fase7_2_transformaciones.md`.

### Pruebas y verificación

`tests/test_fase72_2_robustness.py` añade **16 pruebas**: índices duplicados con/sin cambios, categorical seleccionado/no seleccionado para las tres operaciones de texto, timezone-aware con tres unidades, objetos con/sin igualdad, fingerprints estable/inestable, canonicalización de contenedores y rechazo controlado en apply. El test antiguo de objeto no copiable se ajustó para aceptar el nuevo rechazo temprano por comparabilidad/huella, siguiendo verificando error tipado y original intacto.

Resultado: **172 passed** en la suite completa, exit 0; AppTest del flujo Transformaciones pasa; `compileall` correcto; `git diff --check` solo avisos CRLF preexistentes. No se modificaron Quality Score, reglas, historial ni esquema; no se inició 7.3, no se implementaron fuzzy/deduplicación, exportación ni undo persistente; no se instalaron dependencias, no se reconstruyó `DQT_Portable.exe`, no se hicieron commits/push ni acciones externas. P0.1 posterior añade 19 pruebas (retención, privacidad, reportes y AppTest) y eleva la suite a 191. P0.1.1 añade 10 pruebas de F-01 a F-06 y eleva la suite a 201.

### Limitaciones abiertas

- N1 está resuelto de forma posicional para las operaciones actuales; no se definió un motor general de índices duplicados para futuras operaciones.
- N2/N3/N4/N5 rechazan casos no soportados de forma tipada; no se implementó soporte completo para categoricals en texto, timezone-aware numérico, objetos no comparables ni fingerprints sin hash/igualdad estable.
- La canonicalización de fingerprints cubre contenedores deterministas y objetos con igualdad/hash estable; no todas las estructuras Python custom son admitidas.
- Sigue sin haber restauración persistente, exportación ni undo; el original solo está disponible en memoria o releible de su fuente.
- El worktree venía con cambios/artefactos preexistentes; no se limpiaron ni sobrescribieron.