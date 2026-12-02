# Tasks

Plan de implementación posterior, no trabajo ya realizado. Tiempo objetivo total: 240 minutos. Los IDs QA/PO/ORD remiten a las tres specs; T-* identifica escenarios verificables que deberán conservarse en las pruebas. Las dos preguntas abiertas de design (modelo disponible y fecha de presentación) son configuración/calendario y no bloquean la construcción.

## 1. Entorno, fuentes y contratos — 25 minutos

- [x] 1.1 Configurar Python 3.12, uv, dependencias directas definidas, Pytest y Ruff, lockfile, variables de entorno de ejemplo sin secretos e ignorados; crear README de instalación. Verificar `uv sync --locked`, versión Python y ausencia de secretos y archivos runtime en entregables (D2, QA-06, ORD-06).
- [x] 1.2 Implementar carga inmutable de solicitud/proveedores y fuentes con SHA-256, localizadores, límites y contratos Pydantic del dominio; añadir fixtures de interpretación revisados contra los originales y documentar unidades/precios admitidos. Verificar T-QA-01–04 y T-PO-01–02 con Pytest sin API: separador/decimales, fuentes faltantes, referencias, duplicados, finitud y stock cero/null (R1–R3).

## 2. Agente, herramientas y evidencia — 45 minutos

Dependencia: 1.1–1.2. La herramienta de optimización se define con un doble de servicio hasta conectar el solver en 3.2.

- [x] 2.1 Crear ProcurementAgent sobre Responses API con modelo configurable, output estructurado y exactamente get_procurement_context, read_quotation, validate_offers y optimize_purchase; aislar IDs por ejecución y controlar secuencia/cobertura. Verificar T-QA-01, T-QA-03–04 y T-QA-10 mediante Runner/herramientas con respuestas controladas; documentar responsabilidades y cuatro contratos (R1, QA-01–02, QA-05).
- [x] 2.2 Implementar evaluaciones por requisito, exclusiones e incertidumbres de stock/especificación/vigencia; conservar condiciones originales y evidencia. Verificar T-QA-05–08: papel 70 g y permanente excluidos, borrado en seco pendiente, stocks C desconocidos y vigencia A/B/C desconocida; documentar estos supuestos sin convertirlos en datos confirmados (R2, QA-03–04).
- [x] 2.3 Añadir validación del output final, explicaciones por IDs, límites de archivo/turnos/tiempo/reintentos, saneamiento de errores y desactivación de exportación de trazas. Verificar T-QA-09–12 y T-ORD-11 con inyección, recurso externo, credencial inválida, timeout, contrato inválido y lectura histórica; asegurar que el agente no puede aprobar ni cambiar política (QA-05–06, ORD-06; apoya R1/R4/R6). Documentar errores y limitaciones del agente.

## 3. Normalización monetaria y optimización — 55 minutos

Dependencia: contratos 1.2 y entradas validadas 2.1–2.2. Las pruebas deterministas no dependen de API.

- [x] 3.1 Implementar normalización de unidades/stock, Decimal, tasa configurable y redondeo HALF_UP por línea con conservación del bruto incluido; documentar fórmula y granularidad entera. Verificar T-PO-01–06, incluyendo cuatro bolsas de detergente A, cajas cerradas, cero/null, S/ 1.434,88 de papel C y S/ 134,52 por cinco docenas C; sin float ni redondeo unitario intermedio (R3, PO-01–03).
- [x] 3.2 Implementar CP-SAT con cantidades enteras, cobertura, stock conocido, límites técnicos para desconocidos, costo exacto en centavos y dos fases costo/excedentes; conectar optimize_purchase al servicio real y revalidar con Decimal. Verificar T-PO-03–09 y T-PO-11–12: empate, infeasible, estados incompletos, rangos enteros y resultado original provisional S/ 4.577,22 con asignaciones correctas; contrastar instancias pequeñas con enumeración independiente (R3–R4, PO-02–06).
- [x] 3.3 Añadir regresiones de cambio de precio, tasa, demanda, stock, especificación y vigencia con nuevas asignaciones o imposibilidad. Verificar T-PO-10, T-PO-13–14 y una integración completa de las cuatro herramientas; demostrar que referencia y ganadores están solo en tests/documentación y registrar supuestos del objetivo en README (R4, PO-05–07).

## 4. Revisiones, órdenes y aprobación — 35 minutos

Dependencia: 3.1–3.3 y contratos de incertidumbre 2.2.

- [x] 4.1 Crear esquema SQLite mínimo, snapshots con dinero como cadenas, auditoría permitida y órdenes por proveedor de cantidad positiva con revisión y descarga JSON. Verificar T-ORD-01 y T-ORD-10: B S/ 2.548,80, C S/ 2.028,42, ninguna orden A y reconstrucción al reabrir con fuentes/política/modelo; documentar ubicación/retención de base local (R5, ORD-01/06).
- [x] 4.2 Implementar verificaciones humanas con valor, unidad, operador, fecha y nota, comprobación de vigencia al aprobar y reoptimización por cada verificación/cambio; invalidar revisión anterior antes del cálculo sin transferir aprobaciones. Verificar T-ORD-02–04, T-ORD-08–09 y T-PO-13–14 con confirmación positiva, negativa, vencimiento, rechazo, fuente cambiada y fallo de recalcular; documentar estados y ausencia de autenticación empresarial (R4/R6, ORD-02/03/05, PO-07).
- [x] 4.3 Implementar aprobación exclusivamente humana en transacción con revisión vigente, solución completa óptima, totales y bloqueos revalidados, actualización condicional y evento único. Verificar T-ORD-05–07 con llamada fuera de interfaz, doble clic, dos conexiones SQLite, fallo de auditoría y reapertura; aprobación y evento son atómicos e idempotentes. Documentar que el operador es autodeclarado y confirmar datos no aprueba (R6, ORD-03–04).

## 5. Interfaz Streamlit y recorrido humano — 45 minutos

Dependencia: servicios y pruebas 2–4.

- [x] 5.1 Integrar carga de archivos, botón de análisis sin rerun de API involuntario, revisión de ofertas con evidencia/exclusiones, solución con costos/excedentes/estado del solver/supuestos e historial marcado. Verificar recorrido desde cinco originales y T-QA-12/T-PO-11, con AppTest o checklist manual documentado; no mostrar resultados previos como nuevos y no renderizar HTML no confiable (R1–R4, QA-06, PO-06).
- [x] 5.2 Integrar formularios de verificación y acciones Aprobar/Rechazar independientes por orden, descarga JSON e historial persistente; backend mantiene bloqueos aunque se omita control visual. Verificar T-ORD-01–09 end-to-end desde estado provisional hasta aprobación explícita después de verificar, incluyendo doble clic y reinicio; añadir instrucciones de uso y ejemplo de defensa al README (R5–R6).

## 6. Integración y entrega revisable — 35 minutos

Dependencia: 1–5; esta fase ejecuta e integra pruebas y documentación ya incorporadas, no pospone hasta aquí su creación.

- [x] 6.1 Ejecutar suite completa sin red (`uv run pytest`), Ruff (`uv run ruff check .` y `uv run ruff format --check .`), sincronización bloqueada y un recorrido real opt-in con modelo/clave disponibles; contrastar cobertura y evidencia de las tres cotizaciones y S/ 4.577,22 provisional, sin exigir texto narrativo idéntico. Registrar resultados reales y corregir fallos antes de declarar listo (R1–R6; todos T-QA/PO/ORD).
- [x] 6.2 Revisar instrucciones desde entorno limpio, completar explicación de decisiones de máximo una página con uso real de herramientas IA y correcciones revisadas, límites locales y supuestos; comprobar trazabilidad de todos los escenarios a pruebas, ausencia de secretos y fuentes originales intactas. Preparar demo de 15 minutos y cambio sencillo de precio/stock/demanda para defensa; incluir plazo del repositorio un día antes de presentación, sin publicar ni enviar correo automáticamente (seis criterios de evaluación).

## Matriz de trazabilidad y aceptación

| Enunciado | Specs | Tareas verificables | Escenarios |
|---|---|---|---|
| R1 Interpretar cotizaciones | QA-01/02/06 | 1.2, 2.1, 2.3, 5.1, 6.1 | T-QA-01–04, T-QA-11–12 |
| R2 Identificar equivalencias | QA-03/04 | 2.2, 4.2, 5.1 | T-QA-05–08 |
| R3 Comparar mismas condiciones | PO-01/02/03 | 1.2, 3.1–3.2, 5.1 | T-PO-01–06 |
| R4 Proponer menor costo | PO-04/05/06/07 | 2.3, 3.2–3.3, 4.2, 5.1 | T-PO-07–14 |
| R5 Generar órdenes | ORD-01/05/06 | 4.1–4.2, 5.2 | T-ORD-01, T-ORD-08–11 |
| R6 Aprobación humana | ORD-02/03/04/05, QA-05 | 2.3, 4.2–4.3, 5.2 | T-ORD-02–09, T-QA-09–10 |

No dar una tarea por completada sin su verificación. El MVP está listo cuando el recorrido completo funciona con los originales, respeta bloqueos, aprueba solo tras intervención humana, conserva el historial y pasa comprobaciones; el total de referencia por sí solo no es suficiente.

## Workflow follow-up

- Revisar estos artefactos y solicitar explícitamente Apply para iniciar implementación.
- Publicar el repositorio y comunicar su enlace solo con la autorización correspondiente; el prototipo no incluye envío de correos.
- Archivar el cambio después de implementar, verificar y revisar; no archivar ni marcar implementación completada durante Propose.
