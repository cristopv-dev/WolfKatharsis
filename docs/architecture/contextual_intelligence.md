# Arquitectura de Fase I — Inteligencia Contextual y Experiencia de Usuario

> **Documento técnico de diseño (Solo lectura / Arquitectura)**  
> **Proyecto**: Data Quality Toolkit (DQT)  
> **Ruta exclusiva**: `C:\Users\Zhafx\Desktop\DataQualityToolkit`  
> **Estado**: Borrador aprobado para diseño (Pendiente de implementación futura).

---

## 1. Propósito y Alcance

La **Fase I — Inteligencia Contextual y Experiencia de Usuario** amplía DQT más allá de la detección de anomalías sintácticas y estadísticas. Su objetivo es dotar al motor y a la interfaz de una comprensión contextual, semántica y funcional de los datasets analizados, permitiendo interpretar los hallazgos en función del dominio del negocio, ofrecer recomendaciones explicables y soportar la confirmación interactiva por parte del usuario (Human-in-the-Loop), manteniendo estrictamente la filosofía *local-first* y la privacidad por defecto.

---

## 2. Las Ocho Subfases de la Fase I

1. **I.1 — UX Intuitiva y Jerarquía**: Paneles comprensibles, explicaciones en lenguaje natural y navegación guiada.
2. **I.2 — Comprensión Contextual**: Inferencia de rubro, propósito, unidad de análisis y naturaleza del dataset.
3. **I.3 — Interpretación Semántica**: Reconocimiento automático de identificadores, fechas, montos, cantidades, porcentajes, dimensiones y métricas.
4. **I.4 — Detección de Relaciones**: Identificación de claves candidatas, dependencias funcionales y reglas de negocio implícitas.
5. **I.5 — Diagnóstico Contextual**: Traducción de anomalías técnicas a impactos funcionales según el significado semántico.
6. **I.6 — Recomendaciones Explicables**: Estructuración de hallazgos en Hallazgo, Evidencia, Impacto Potencial, Confianza y Acciones Sugeridas.
7. **I.7 — Confirmación Humana (HITL)**: Mecanismos para corregir inferencias, aportar contexto y registrar *overrides* locales.
8. **I.8 — Privacidad y Ejecución Local**: Garantía de procesamiento 100% local, sin telemetría ni envío de datos a servicios externos.

---

## 3. Dependencias entre Subfases

El flujo lógico de la inteligencia contextual se estructura en un grafo acíclico de dependencias:

```
[I.8 Privacidad / Local-First] (Capa base de seguridad)
       │
       ▼
[I.2 Comprensión Contextual] ──► [I.3 Interpretación Semántica]
       │                                     │
       ▼                                     ▼
[I.5 Diagnóstico Contextual] ◄───── [I.4 Detección de Relaciones]
       │
       ▼
[I.6 Recomendaciones Explicables]
       │
       ▼
[I.7 Confirmación Humana (HITL)] ◄── [I.1 UX Intuitiva y Jerarquía]
```

- **I.8** es requisito transversal y previo a cualquier inferencia.
- **I.2** (Contexto) e **I.3** (Semántica) operan en paralelo tras la ingesta y perfilado básico.
- **I.4** (Relaciones) depende de la semántica de columnas (I.3).
- **I.5** (Diagnóstico) y **I.6** (Recomendaciones) sintetizan el análisis estadístico base con I.2, I.3 e I.4.
- **I.7** (HITL) e **I.1** (UX) constituyen la capa superior de interacción con el usuario.

---

## 4. Los Tres Niveles de Comprensión

| Nivel | Enfoque | Artefactos / Módulos Involucrados | Ejemplo en Dominio Financiero |
|---|---|---|---|
| **1. Estructural** | Forma, tipos de datos, conteos, nulos, rangos estadísticos y sintaxis (existente en DQT base). | `src/dqt/profiling/`, `src/dqt/rules/` | Columna `monto` tiene 5% de nulos y formato mixto string/float. |
| **2. Semántico** | Significado de las columnas y celdas (identificador, moneda, fecha contable, porcentaje, dimensión). | `src/dqt/context/semantic.py` | Columna `monto` se clasifica semánticamente como `MONETARIO` (moneda local) y `fecha` como `FECHA_TRANSACCION`. |
| **3. Funcional** | Propósito del dataset, reglas de negocio, unidad de análisis y criticidad del dominio. | `src/dqt/context/functional.py` | El dataset es un "Libro Mayor de Ventas"; la regla de negocio exige `monto > 0` salvo notas de crédito, y la unidad de análisis es la transacción. |

---

## 5. Fronteras Arquitectónicas

Para mantener el principio de que **el motor analítico es independiente de la interfaz**, se definen tres capas claramente separadas:

```
┌─────────────────────────────────────────────────────────────┐
│ 1. Capa de Presentación (Streamlit / CLI)                   │
│    - Módulos ui/contextual_*.py                             │
│    - Renderizado de tarjetas de hallazgos y modales HITL    │
├─────────────────────────────────────────────────────────────┤
│ 2. Capa de Inferencia Contextual (DQT Engine Extensions)   │
│    - dqt.context.profiler (Inferencia de dominio y semántica)│
│    - dqt.context.diagnostics (Traducción a impacto funcional)│
├─────────────────────────────────────────────────────────────┤
│ 3. Capa Analítica Base (Invariante y Existente)             │
│    - dqt.application.analyze, dqt.profiling, dqt.rules      │
└─────────────────────────────────────────────────────────────┘
```

- **Regla de oro**: La Capa 3 (Motor base) no conoce Streamlit ni conceptos de UI. La Capa 2 opera sobre estructuras de datos puras (`ColumnProfile`, `DataFrame`, metadatos) sin interactuar con Session State de Streamlit. La Capa 1 consume los resultados enriquecidos y gestiona la interactividad visual.

---

## 6. Propuesta de Módulos Independientes de Streamlit (`src/dqt/ui/`)

Para soportar la Fase I en la interfaz web sin acoplar la lógica de negocio, se proponen los siguientes submódulos en `src/dqt/ui/` y `src/dqt/context/`:

- `src/dqt/context/domain.py`: Detección heurística de rubro y unidad de análisis.
- `src/dqt/context/semantic.py`: Clasificador semántico de columnas (regex, distribuciones, nombres).
- `src/dqt/context/recommendations.py`: Generador estructurado de recomendaciones explicables.
- `src/dqt/ui/context_panel.py`: Componente Streamlit para resumen contextual y tarjeta de dominio.
- `src/dqt/ui/hitl_modal.py`: Componente Streamlit para confirmación humana y corrección de inferencias.
- `src/dqt/ui/explainable_cards.py`: Renderizador de hallazgos con desglose de evidencia, impacto y confianza.

---

## 7. Representación de Evidencias, Inferencias, Confianza y Confirmación Humana

Se define un modelo de datos unificado para las recomendaciones y diagnósticos contextuales:

```python
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional

@dataclass
class ContextualInference:
    target_type: str                  # "column" | "dataset" | "relation"
    target_name: str                  # Nombre de columna o dataset
    inferred_role: str                # Ej. "IDENTIFICADOR", "MONTO", "FECHA"
    confidence_score: float           # 0.0 a 1.0
    evidence_summary: List[str]       # Lista de indicios estadísticos/lexicos
    human_override: Optional[str] = None  # Corrección aportada por el usuario
    is_confirmed: bool = False        # Estado de validación HITL

@dataclass
class ExplainableRecommendation:
    finding_code: str
    finding_title: str
    evidence: str
    functional_impact: str
    confidence: float                 # 0.0 a 1.0
    suggested_actions: List[str]
    context_tags: List[str]
```

---

## 8. Requisitos de Privacidad y Ejecución Local

1. **Aislamiento de Red**: Ninguna llamada a APIs externas de LLM, telemetría o servicios cloud. Todo el análisis semántico y heurístico se ejecuta mediante reglas deterministas, expresiones regulares y modelos heurísticos locales integrados en el paquete Python.
2. **Persistencia Local**: Los ajustes de confirmación humana (*overrides*) y metadatos contextuales se almacenan exclusivamente en el archivo SQLite local de metadatos (`dqt_audit_events` o una tabla análoga `dqt_context_overrides`), respetando la directiva de no almacenar valores de celdas ni datos de usuario en texto plano fuera del ámbito de ejecución efímera.
3. **Mascado de Datos**: Los resúmenes de evidencia y explicaciones nunca incluyen muestras de celdas de datos sensibles para datasets pequeños o restringidos.

---

## 9. Reutilización de Funcionalidades Existentes en DQT

La Fase I no requiere reinventar la infraestructura analítica; se apoyará firmemente en los siguientes componentes ya construidos y testeados:

- **`src/dqt/profiling/diagnostics.py`**: Proveerá correlaciones de Pearson, dependencias funcionales candidatas e índices de variabilidad (`MAD`) como evidencia cuantitativa para la inferencia de relaciones y semántica.
- **`src/dqt/models.py`**: Extenderá las estructuras base (`ColumnProfile`, `Finding`) para incorporar metadatos contextuales opcionales sin romper contratos existentes.
- **`src/dqt/ingestion/structure.py`**: Proveerá metadatos estructurales (cabeceras duplicadas, posibles múltiples tablas, filas de título) para la subfase I.2 (Comprensión Contextual).
- **`src/dqt/audit/store.py`**: Servirá como base para registrar eventos de confirmación humana y trazabilidad de inferencias corregidas.

---

## 10. Roadmap Incremental (P0 / P1 / P2) y Criterios de Aceptación

### P0 — MVP Contextual y Semántico (Fundación)
- **Alcance**: Subfases I.2, I.3 y I.8.
- **Entregables**: Módulos `dqt.context.domain` y `dqt.context.semantic` basados en heurísticas locales deterministas. Integración básica en la UI (`Context Panel`).
- **Criterio de Aceptación**: Clasificación automática correcta de al menos 5 tipos semánticos estándar (fechas, montos, IDs, emails, categorías) en datasets de prueba, con 0 llamadas de red.

### P1 — Diagnóstico Funcional y Recomendaciones Explicables
- **Alcance**: Subfases I.5, I.6 y I.1.
- **Entregables**: Traducción de hallazgos técnicos a impacto de negocio y tarjetas de recomendación explicable (`Explainable Cards`).
- **Criterio de Aceptación**: Cada hallazgo crítico generado por el motor base muestra su correspondiente explicación de impacto y nivel de confianza.

### P2 — Confirmación Humana y Relaciones Avanzadas
- **Alcance**: Subfases I.4 y I.7 (HITL).
- **Entregables**: Modal de corrección interactiva, almacenamiento local de *overrides* y detección asistida de claves/dependencias.
- **Criterio de Aceptación**: El usuario puede sobreescribir una inferencia semántica errónea y la aplicación persiste dicha corrección localmente para análisis subsiguientes del mismo archivo.

---
*Fin del documento de arquitectura de Fase I.*
