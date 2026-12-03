# purchase-optimization Specification

## Purpose

Obtener compras de menor desembolso verificable a partir de ofertas normalizadas, respetando demanda, presentaciones, impuestos y disponibilidad sin ocultar supuestos comerciales.

## Requirements

### Requirement: PO-01 Validación de entradas normalizadas
El sistema SHALL aceptar para optimización únicamente ofertas con precios positivos y finitos, moneda y base fiscal conocidas, unidades convertibles y cantidades y stock válidos; SHALL rechazar referencias inválidas, duplicadas o ambiguas que impidan calcular el costo.

#### Scenario: T-PO-01 Datos inválidos
- **WHEN** se recibe precio negativo, NaN, unidad no convertible, identificador duplicado, moneda no admitida o impuesto desconocido
- **THEN** se informa el campo afectado y no se calcula una propuesta completa hasta resolverlo

#### Scenario: T-PO-02 Stock cero y desconocido
- **WHEN** una oferta tiene stock cero y otra no informa stock
- **THEN** la primera no aporta cantidades y la segunda solo puede participar provisionalmente, con bloqueo de aprobación

### Requirement: PO-02 Presentaciones enteras y cobertura
El sistema SHALL cubrir cada demanda mediante cantidades enteras de presentaciones, permitir reparto entre proveedores y excedentes indivisibles, respetar stock conocido y mostrar cantidades compradas, unidades base y excedentes por producto.

#### Scenario: T-PO-03 Cajas, bolsas y stock parcial
- **WHEN** se evalúan las presentaciones originales
- **THEN** C papel se compra por cajas de diez paquetes, los plumones por cajas, paquetes o docenas y A detergente por bolsas de quince kg
- **AND** cubrir cincuenta kg solo con A requiere cuatro bolsas y genera diez kg excedentes
- **AND** C no puede aportar más de cuarenta archivadores

#### Scenario: T-PO-04 Demanda imposible
- **WHEN** las ofertas admisibles no pueden cubrir una demanda
- **THEN** se informa que no existe solución completa y no se presentan órdenes parciales como cumplimiento de la solicitud

### Requirement: PO-03 Cálculo monetario verificable
El sistema SHALL calcular con precisión decimal, usar IGV configurable del 18 % por defecto y redondeo HALF_UP a dos decimales por línea; conservar el bruto cotizado con impuesto incluido y sumar las mismas líneas para el objetivo y las órdenes.

#### Scenario: T-PO-05 Presentación sin IGV
- **WHEN** se compran ocho cajas de papel C a S/ 152,00 sin IGV con tasa del 18 %
- **THEN** el neto es S/ 1.216,00, el IGV S/ 218,88 y el total S/ 1.434,88

#### Scenario: T-PO-06 Precio incluido y redondeo por línea
- **WHEN** se calculan treinta paquetes de plumones B a S/ 8,26 con IGV y cinco docenas C a S/ 22,80 sin IGV
- **THEN** B conserva total S/ 247,80 y C tiene neto S/ 114,00, IGV S/ 20,52 y total S/ 134,52
- **AND** C no se calcula multiplicando cinco veces un bruto unitario previamente redondeado

### Requirement: PO-04 Objetivo lexicográfico y estado de optimalidad
El sistema SHALL minimizar primero costo total con IGV y después excedentes de unidades base; distinguir optimalidad de factibilidad y solo afirmar menor costo cuando ambos objetivos se hayan resuelto óptimamente bajo las restricciones y supuestos mostrados.

#### Scenario: T-PO-07 Empate de costo
- **WHEN** dos compras cubren la misma solicitud con igual costo redondeado y distinto excedente
- **THEN** se selecciona la de menor excedente sin sacrificar el costo mínimo

#### Scenario: T-PO-08 Solver incompleto
- **WHEN** la búsqueda termina como factible sin prueba de optimalidad, desconocida o modelo inválido
- **THEN** el estado se muestra explícitamente, no se afirma menor costo y no se habilita aprobación

### Requirement: PO-05 Resultado de referencia derivado de fuentes
El sistema SHALL derivar las asignaciones de los datos validados y no de ganadores o totales predefinidos; para los originales y los supuestos declarados SHALL producir el resultado provisional de referencia de S/ 4.577,22.

#### Scenario: T-PO-09 Referencia original
- **WHEN** las catorce ofertas originales se interpretan correctamente y se optimizan al 18 % con reparto y unidades enteras
- **THEN** se seleccionan B papel 120 paquetes, C papel 8 cajas, B plumones 30 paquetes, B archivadores 20 unidades, C archivadores 40 unidades y C detergente 50 kg
- **AND** el neto total es S/ 3.879,00, el IGV S/ 698,22 y el bruto S/ 4.577,22 con bloqueos comerciales pendientes

#### Scenario: T-PO-10 Cambio real de datos
- **WHEN** se modifica un precio, stock, demanda o tasa y cambia la solución de menor costo
- **THEN** se recalculan asignaciones y totales desde esos datos sin conservar ganadores ni total de referencia por defecto

### Requirement: PO-06 Incertidumbre y explicación de decisiones
El sistema SHALL permitir optimizar ofertas provisionales sin confundir límites técnicos con stock confirmado y explicar selección, exclusiones, cobertura, excedentes y supuestos utilizando los datos y costos del resultado verificado.

#### Scenario: T-PO-11 Propuesta condicionada
- **WHEN** se seleccionan C papel o detergente con stock desconocido
- **THEN** se muestran las cantidades requeridas para confirmar, el ahorro bajo ese supuesto y el bloqueo correspondiente sin afirmar disponibilidad real

#### Scenario: T-PO-12 Solo ofertas verificadas
- **WHEN** se intenta cubrir los originales usando exclusivamente ofertas sin incertidumbres pendientes
- **THEN** no se declara una compra completa verificada, en particular porque el borrado en seco de los plumones sigue sin confirmarse

### Requirement: PO-07 Reoptimización por cambio comercial
El sistema SHALL crear una nueva revisión optimizada cuando una confirmación negativa o un cambio de condiciones afecte la compra; conservar la anterior como histórica y no reutilizar aprobaciones automáticamente.

#### Scenario: T-PO-13 Confirmación negativa de disponibilidad
- **WHEN** la persona confirma que C tiene menos papel que el requerido por la propuesta
- **THEN** se reemplaza el stock desconocido por la cantidad confirmada, se recalcula la compra y las órdenes anteriores dejan de ser aprobables

#### Scenario: T-PO-14 Confirmación negativa de especificación o vigencia
- **WHEN** se confirma que un plumón no es borrable en seco o que una cotización ya no está vigente
- **THEN** las ofertas afectadas se excluyen y se genera una nueva revisión óptima o un diagnóstico de imposibilidad
