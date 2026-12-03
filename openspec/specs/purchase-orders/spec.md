# purchase-orders Specification

## Purpose

Transformar una propuesta de compra en órdenes preliminares trazables por proveedor, permitiendo verificar incertidumbres y registrar una aprobación humana explícita, persistente y segura por revisión.

## Requirements

### Requirement: ORD-01 Órdenes por proveedor seleccionado
El sistema SHALL generar una orden preliminar por proveedor seleccionado con identificador y revisión, contacto, condiciones comerciales, productos, presentaciones, cantidades base, precios, base fiscal, neto, IGV, total y bloqueos de sus líneas y cotización.

#### Scenario: T-ORD-01 Órdenes originales
- **WHEN** se generan órdenes para la solución provisional original
- **THEN** B tiene una orden por S/ 2.548,80 y C una por S/ 2.028,42, con suma S/ 4.577,22 y sin orden vacía para A
- **AND** ambas son preliminares y descargables con su estado y revisión, sin enviar correos

### Requirement: ORD-02 Bloqueos locales y verificación humana
El sistema SHALL bloquear la orden afectada por stock, especificación o vigencia desconocidos hasta verificación humana registrada; SHALL exigir dato confirmado, operador, fecha y evidencia o nota, sin sustituir verificación por aceptación genérica del riesgo.

#### Scenario: T-ORD-02 Bloqueos iniciales
- **WHEN** se muestran las órdenes originales
- **THEN** B está bloqueada por borrado en seco y vigencia desconocidos, y C por stock de papel y detergente y vigencia desconocidos
- **AND** incertidumbres de ofertas no seleccionadas no bloquean órdenes ajenas

#### Scenario: T-ORD-03 Stock insuficiente y vigencia
- **WHEN** se registran setenta paquetes disponibles para una necesidad de ochenta o se confirma una oferta vencida
- **THEN** no se elimina el bloqueo por simple aceptación y se solicita nueva optimización con las condiciones confirmadas
- **AND** la vigencia positiva requiere fecha límite válida o confirmación explícita de vigencia con fecha y nota

### Requirement: ORD-03 Aprobación exclusivamente humana
El sistema SHALL aprobar solo mediante acción humana explícita sobre una orden vigente, sin bloqueos, con solución completa óptima y totales revalidados; SHALL separar confirmar datos de aprobar y rechazar aprobaciones originadas en el agente o en texto de proveedores.

#### Scenario: T-ORD-04 Confirmar no aprueba
- **WHEN** se resuelven positivamente todos los bloqueos de una orden
- **THEN** su estado pasa a lista para aprobación y permanece sin aprobar hasta una acción humana independiente
- **AND** las otras órdenes pueden conservar sus propios bloqueos

#### Scenario: T-ORD-05 Comprobación fuera de interfaz
- **WHEN** se intenta aprobar directamente una orden bloqueada, obsoleta o con totales inconsistentes
- **THEN** el servicio rechaza la operación aunque el control visual haya sido omitido

### Requirement: ORD-04 Persistencia e idempotencia de aprobación
El sistema SHALL guardar aprobación y evento de auditoría de forma atómica con operador, fecha, orden y revisión; SHALL impedir duplicación por clic repetido, reejecución o concurrencia y conservar el resultado al reiniciar la aplicación.

#### Scenario: T-ORD-06 Clic repetido y reapertura
- **WHEN** se aprueba dos veces la misma revisión válida y se reinicia la aplicación
- **THEN** existe una única aprobación efectiva y un único evento de aprobación, recuperables junto con la revisión aprobada

#### Scenario: T-ORD-07 Cambio concurrente o error de persistencia
- **WHEN** la revisión deja de ser vigente durante la aprobación o falla la escritura de auditoría
- **THEN** la operación completa se rechaza o revierte y no queda una aprobación parcial

### Requirement: ORD-05 Revisiones y estados auditables
El sistema SHALL conservar estados provisional, lista para aprobación, aprobada, rechazada y reemplazada; cualquier cambio de condiciones SHALL generar una nueva optimización y revisión sin transferir aprobaciones ni alterar la evidencia histórica.

#### Scenario: T-ORD-08 Nueva revisión comercial
- **WHEN** cambian fuentes, política, precio, stock, especificaciones o vigencia comercial
- **THEN** se reoptimiza, las órdenes previas quedan reemplazadas para nuevas acciones y sus decisiones históricas se conservan
- **AND** si falla la nueva optimización, la anterior no vuelve a ser aprobable automáticamente

#### Scenario: T-ORD-09 Rechazo humano
- **WHEN** la persona rechaza una orden con motivo
- **THEN** se persiste el rechazo sin envío ni aprobación y cualquier reconsideración requiere una nueva revisión

### Requirement: ORD-06 Trazabilidad y confidencialidad
El sistema SHALL permitir reconstruir cada orden desde fuentes, interpretaciones, política, resultado matemático y verificaciones; SHALL registrar operaciones y decisiones sin claves, razonamiento interno del modelo ni exportación automática de datos sensibles.

#### Scenario: T-ORD-10 Reconstrucción de decisión
- **WHEN** se consulta una orden histórica
- **THEN** se recuperan huellas y evidencia originales, modelo e instrucciones utilizados, operaciones del agente, cantidades, costos, estado del solver y decisiones humanas de esa revisión

#### Scenario: T-ORD-11 Datos sensibles en errores
- **WHEN** ocurre un error de API o persistencia
- **THEN** la interfaz y la auditoría muestran un diagnóstico útil sin clave API ni parámetros secretos y sin marcar éxito
