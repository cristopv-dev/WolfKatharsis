# WolfKatharsis Security Policy

## Estado actual

WolfKatharsis es una herramienta **local** de análisis de datos: procesa archivos CSV/XLSX en memoria, no realiza llamadas de red y no envía datos a servicios externos. Este documento describe cómo se tratarán los reportes de vulnerabilidades; no se afirma aquí que exista un soporte de seguridad activo.

## Cómo informar de una vulnerabilidad

**No publiques vulnerabilidades en Issues públicos:** los Issues son visibles para cualquier persona.

- **Ahora:** **no hay habilitado ningún canal privado de reporte** en este repositorio. Esta página se actualizará cuando exista un canal formal, y se indicará aquí y en la sección "Security" del repositorio.
- **Futuro:** cuando se habilite, los reportes privados se recibirán mediante **GitHub Security Advisories**. Dicha funcionalidad está condicionada a que el propietario la habilite en el repositorio; hasta entonces no existe un canal formal.

Si el repositorio todavía no es público, comunícate con el propietario por el canal habitual del proyecto.

## Qué incluir en un reporte

Un buen reporte debe incluir:

- Descripción clara y precisa del problema.
- Pasos para reproducirlo, usando **datos sintéticos** (nunca datos reales).
- Impacto potencial de la vulnerabilidad.
- Entorno: versión del proyecto (o commit), sistema operativo, versión de Python/Node y modo de ejecución (FastAPI + React, CLI).

## Alcance

**Dentro de alcance:**

- Errores en el código fuente que puedan exponer datos.
- Problemas en el proceso de construcción.
- Configuraciones que podrían permitir acceso no autorizado.

**Fuera de alcance:**

- Problemas funcionales no relacionados con seguridad.
- Solicitudes de funcionalidad.
- Cuestiones de documentación.
- Errores que solo sean explotables disponiendo de acceso a datos sensibles en el entorno.

## Qué esperar

No se prometen plazos de respuesta específicos. Cuando exista un canal habilitado, los reportes privados se revisarán y se tratarán en la medida en que el proyecto tenga mantenimiento activo.