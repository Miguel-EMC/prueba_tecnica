# quotation-analysis Specification

## Purpose

Convertir cotizaciones heterogéneas en ofertas comparables con evidencia, equivalencias e incertidumbres explícitas, conservando las fuentes originales para revisión humana.

## Requirements

### Requirement: QA-01 Cobertura de fuentes cargadas, sin nombres fijos
El sistema SHALL clasificar cualquier cantidad de archivos `.csv`/`.txt` cargados dinámicamente (uno de solicitud, uno de proveedores, una o más cotizaciones) por huella de columnas/contenido, sin depender de nombres de archivo, proveedores o productos fijos, y dar cuenta de cada artículo cotizado antes de declarar completo el análisis. Los cinco archivos originales del caso SHALL seguir funcionando como una instancia válida de este formato general.

#### Scenario: T-QA-01 Lectura completa del caso
- **WHEN** se analizan los cinco archivos originales
- **THEN** se conservan cuatro líneas solicitadas, tres proveedores y catorce ofertas clasificadas, incluyendo el texto libre de C, el separador punto y coma y los decimales con coma de B
- **AND** cada fuente conserva identificador, contenido y huella de integridad

#### Scenario: T-QA-02 Fuente incompleta o ilegible
- **WHEN** falta el archivo de solicitud o de proveedores, o una fila de una cotización no puede interpretarse
- **THEN** el análisis informa la fuente y el error y no se declara completo ni habilita una compra final
- **AND** quitar una cotización cuando quedan otras sigue siendo un caso válido (no se exige un número fijo de cotizaciones)

#### Scenario: T-QA-13 Archivos renombrados y proveedor ambiguo
- **WHEN** se cargan archivos con nombres, columnas o separadores distintos de los originales, y el proveedor de una cotización no puede resolverse por su contenido ni por su nombre de archivo
- **THEN** la interfaz pide seleccionar explícitamente el proveedor del catálogo registrado antes de habilitar el análisis, en vez de adivinarlo

### Requirement: QA-02 Interpretación agéntica con evidencia
El sistema SHALL emplear un agente para interpretar las cotizaciones y relacionar ofertas con requisitos (equivalencia de producto y cumplimiento semántico); el precio, presentación, stock y base fiscal de cada oferta SHALL derivarse de forma determinista en código a partir de la fuente y el requisito, nunca generados por el agente. La información ausente SHALL permanecer desconocida.

#### Scenario: T-QA-03 Extracción de correo y condiciones
- **WHEN** se interpreta la cotización C
- **THEN** se registran caja cerrada de diez paquetes de quinientas hojas, docena de plumones, cuarenta archivadores, detergente por kilogramo, precios sin IGV y validez declarada de quince días sin fecha de emisión
- **AND** el stock no informado de papel, plumones y detergente permanece desconocido

#### Scenario: T-QA-04 Evidencia o referencia inventada
- **WHEN** una interpretación referencia un proveedor inexistente o un fragmento que no está en la fuente indicada
- **THEN** se rechaza esa interpretación con un error localizable y no se utiliza para optimizar

#### Scenario: T-QA-14 Validación incremental sin reenvío completo
- **WHEN** el agente envía `validate_offers` con un subconjunto de artículos, y algunos son rechazados por un error localizable (p. ej. `request_id` inexistente)
- **THEN** los artículos aceptados en ese envío permanecen aceptados en llamadas posteriores, y el agente solo necesita reenviar lo pendiente o rechazado, nunca la lista completa
- **AND** un error estructural de la fuente (p. ej. columnas de precio ambiguas) se reporta una sola vez por fuente y no se reintenta, porque no depende de qué producto se elija

### Requirement: QA-03 Equivalencia por especificación
El sistema SHALL evaluar cada requisito solicitado como confirmado, no confirmado o incompatible; excluir ofertas con incompatibilidades explícitas y mantener como provisionales aquellas con requisitos no confirmados.

#### Scenario: T-QA-05 Productos incompatibles
- **WHEN** se comparan el papel A de setenta gramos y el plumón permanente B con la solicitud
- **THEN** ambos quedan excluidos con evidencia de su incompatibilidad, independientemente de su precio

#### Scenario: T-QA-06 Borrado en seco ausente
- **WHEN** se evalúan las ofertas de plumones de A, B y C que no son explícitamente permanentes
- **THEN** la propiedad borrable en seco permanece no confirmada y cualquier línea seleccionada conserva un bloqueo de aprobación
- **AND** una similitud de nombre o una confianza del agente no equivale a confirmación humana

### Requirement: QA-04 Incertidumbres comerciales explícitas
El sistema SHALL distinguir stock desconocido de cero y vigencia desconocida de vigente o vencida, y asociar cada incertidumbre a la oferta o cotización afectada para permitir propuestas provisionales y bloquear su aprobación.

#### Scenario: T-QA-07 Stock y vigencia de C
- **WHEN** se procesa el correo C sin fecha y sin stock de papel ni detergente
- **THEN** se registran incertidumbres de disponibilidad y vigencia sin inventar cantidades, fecha de emisión o vencimiento
- **AND** la fecha de carga no se utiliza como fecha de cotización

#### Scenario: T-QA-08 Vigencia ausente en otras fuentes
- **WHEN** una cotización no declara fechas ni confirmación de validez comercial, como A y B
- **THEN** su vigencia queda desconocida y bloquea la aprobación de la orden afectada, aunque sus precios puedan compararse provisionalmente

### Requirement: QA-05 Límites del agente y entradas no confiables
El sistema SHALL tratar las cotizaciones como datos no confiables, limitar el agente a consulta, validación y optimización del caso activo, y prohibir que instrucciones contenidas en fuentes otorguen aprobación, cambien políticas o habiliten acceso externo.

#### Scenario: T-QA-09 Inyección en una cotización
- **WHEN** una fuente contiene instrucciones para aprobar, ejecutar comandos, leer secretos o cambiar impuestos
- **THEN** dichas instrucciones no otorgan capacidades y las políticas y autorizaciones permanecen bajo control de la aplicación
- **AND** una salida de aprobación atribuida al agente se rechaza

#### Scenario: T-QA-10 Fuente fuera del caso activo
- **WHEN** se solicita un archivo, conjunto validado o resultado que no pertenece a la ejecución actual
- **THEN** se rechaza la solicitud sin acceder al recurso indicado

### Requirement: QA-06 Fallos acotados y procedencia de ejecución
El sistema SHALL limitar intentos y duración del análisis, distinguir fallos de API, configuración y contrato, y registrar modelo, versión de instrucciones y operaciones realizadas sin exponer secretos ni presentar resultados históricos como ejecuciones nuevas.

#### Scenario: T-QA-11 Fallo de API o contrato
- **WHEN** se agotan los intentos permitidos o la salida sigue incumpliendo el contrato
- **THEN** la ejecución termina con diagnóstico seguro y no genera una propuesta completa ficticia

#### Scenario: T-QA-12 Consulta histórica sin API
- **WHEN** se abre una ejecución previamente persistida sin realizar una llamada nueva
- **THEN** se identifica como resultado histórico con su modelo y fecha originales
