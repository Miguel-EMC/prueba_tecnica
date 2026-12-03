# Sistema inteligente de compras con aprobación humana

Prototipo de ingeniería de software e inteligencia artificial agéntica que automatiza la interpretación, comparación y selección de cotizaciones comerciales para generar propuestas de compra al menor costo, manteniendo la decisión final bajo supervisión humana.

El sistema utiliza un agente de IA para interpretar documentos de diferentes proveedores, un motor determinista para validar los datos y un algoritmo de optimización matemática para seleccionar la mejor distribución de compra.

## 1. Funcionalidades

- Carga dinámica de solicitudes de compra y cotizaciones en formatos CSV y TXT.
- Identificación de proveedores y clasificación de documentos.
- Interpretación de cotizaciones mediante inteligencia artificial.
- Identificación de productos equivalentes y evaluación de especificaciones.
- Normalización de precios, impuestos, unidades y presentaciones.
- Optimización de compras considerando costos y disponibilidad.
- Generación de órdenes de compra preliminares por proveedor.
- Verificación de condiciones comerciales pendientes.
- Aprobación y rechazo mediante intervención humana explícita.
- Historial de análisis, revisiones, órdenes y eventos.

## 2. Stack tecnológico

| Tecnología | Responsabilidad |
|---|---|
| Python 3.12 | Lenguaje principal |
| Streamlit | Interfaz de usuario |
| LangChain | Integración y orquestación del agente |
| OpenAI — GPT-6 Luna | Interpretación semántica y uso de herramientas |
| Pydantic | Contratos y validación de datos |
| OR-Tools CP-SAT | Optimización matemática de compras |
| PostgreSQL | Persistencia e historial |
| SQLAlchemy Core | Acceso a datos y transacciones |
| Docker Compose | Infraestructura local |
| uv | Gestión de dependencias |
| pytest | Pruebas automatizadas |
| Ruff | Calidad y formato del código |
| OpenSpec | Especificaciones funcionales y técnicas |

## 3. Instalación y ejecución

### Requisitos previos

Antes de ejecutar el proyecto, asegúrate de tener instalado:

- Git.
- Python 3.12.
- uv.
- Docker y Docker Compose.
- Una API Key de OpenAI con acceso al modelo configurado.

No se requiere infraestructura cloud adicional.

### Paso 1. Clonar el repositorio

```bash
git clone <URL_DEL_REPOSITORIO>
cd <NOMBRE_DEL_REPOSITORIO>
```

### Paso 2. Iniciar PostgreSQL

```bash
docker compose up -d db
```

Verifica que el contenedor esté en ejecución:

```bash
docker compose ps
```

El proyecto utiliza una instancia PostgreSQL aislada mediante Docker, disponible en el puerto local `5433`, con su propio volumen de almacenamiento.

### Paso 3. Instalar las dependencias

```bash
uv sync --locked
```

Este comando instala las dependencias utilizando las versiones definidas en el archivo `uv.lock`.

### Paso 4. Configurar las variables de entorno

```bash
cp .env.example .env
```

Completa el archivo `.env` con los valores correspondientes:

```dotenv
OPENAI_API_KEY=tu_api_key
OPENAI_MODEL=gpt-6-luna
OPENAI_REASONING_EFFORT=none
PROCUREMENT_DB=postgresql+psycopg://procurement:procurement@localhost:5433/procurement
```

| Variable | Descripción |
|---|---|
| `OPENAI_API_KEY` | Credencial para utilizar OpenAI |
| `OPENAI_MODEL` | Modelo utilizado por el agente |
| `OPENAI_REASONING_EFFORT` | Configuración de razonamiento del modelo |
| `PROCUREMENT_DB` | Cadena de conexión a PostgreSQL |

La aplicación carga automáticamente el archivo `.env`. Las variables exportadas previamente en la terminal tienen prioridad.

**Seguridad:** nunca publiques el archivo `.env` ni las credenciales de OpenAI. El archivo está excluido del control de versiones.

### Paso 5. Ejecutar la aplicación

```bash
uv run streamlit run app.py
```

Abre la dirección indicada en la terminal, normalmente:

```text
http://localhost:8501
```

### Detener los servicios

```bash
docker compose down
```

El historial permanece almacenado en el volumen de PostgreSQL.

## 4. Documentos de entrada

El sistema recibe tres categorías de documentos:

| Documento | Propósito | Formato |
|---|---|---|
| Solicitud de compra | Define los productos, cantidades y especificaciones requeridas por la empresa | CSV |
| Directorio de proveedores | Identifica proveedores, contactos y condiciones comerciales | CSV |
| Cotizaciones recibidas | Contienen las ofertas comerciales enviadas por los proveedores | CSV / TXT |

El caso práctico incluye los siguientes archivos:

```text
solicitud_compra.csv
proveedores.csv
cotizacion_proveedor_A.csv
cotizacion_proveedor_B.csv
cotizacion_proveedor_C.txt
```

Los archivos originales son datos ficticios de referencia. El sistema admite otros nombres de archivo, proveedores, productos y cantidades, siempre que los documentos respeten las estructuras compatibles.

La clasificación se realiza mediante el contenido y las características de las columnas. Si una cotización no puede asociarse automáticamente a un proveedor, la aplicación solicita una asignación explícita.

Las cotizaciones en TXT representan ofertas recibidas en texto libre, como correos electrónicos comerciales.

## 5. Guía de uso de la aplicación

La interfaz está organizada en siete pestañas que acompañan al usuario durante el proceso de compra.

### 5.1. Documentos

Punto de entrada de un nuevo análisis.

Permite:

- Cargar la solicitud de compra.
- Cargar el directorio de proveedores.
- Incorporar una o más cotizaciones recibidas.
- Identificar y clasificar los archivos.
- Resolver asociaciones ambiguas entre cotizaciones y proveedores.
- Iniciar el análisis mediante **Analizar con OpenAI**.

Durante el procesamiento, la aplicación muestra el progreso de la ejecución.

### 5.2. Resumen

Presenta una visión general del análisis realizado.

Incluye:

- Desembolso total propuesto.
- Ofertas aceptadas y excluidas.
- Condiciones comerciales pendientes.
- Explicación general del resultado.
- Justificaciones de la selección de proveedores.

Permite comprender rápidamente el resultado sin revisar todos los detalles técnicos.

### 5.3. Comparación

Permite consultar y comparar las ofertas de los proveedores.

Presenta:

- Productos solicitados y productos equivalentes.
- Proveedores y precios normalizados.
- Presentaciones y disponibilidad.
- Cumplimiento de especificaciones.
- Ofertas descartadas y motivos.
- Evidencias extraídas de las cotizaciones originales.

Los detalles y evidencias permiten comprobar las interpretaciones realizadas por el agente.

### 5.4. Propuesta

Presenta la distribución de compra calculada por el motor de optimización.

Para cada producto se muestra:

- Qué producto comprar.
- A qué proveedor comprarlo.
- Cantidad y presentación seleccionadas.
- Precio y costo total.
- Excedentes, cuando corresponda.
- Justificación de la selección.
- Ahorros condicionados, cuando exista una referencia válida.

Una propuesta puede combinar varios proveedores para satisfacer la demanda al menor costo posible.

Los ahorros condicionados representan escenarios individuales de comparación y no deben sumarse entre sí.

### 5.5. Verificación

Permite resolver condiciones comerciales que no pudieron confirmarse automáticamente.

Por ejemplo:

- Disponibilidad de inventario.
- Vigencia de una cotización.
- Cumplimiento de una especificación técnica.

El operador debe registrar su nombre, la condición verificada y la evidencia o nota correspondiente.

Cada verificación genera una nueva revisión y recalcula la propuesta de compra. Los proveedores seleccionados y los importes pueden cambiar.

**Confirmar una condición comercial no equivale a aprobar una orden de compra.**

### 5.6. Órdenes

Presenta las órdenes de compra preliminares agrupadas por proveedor.

Cada orden incluye:

- Información del proveedor y contacto.
- Correo electrónico.
- Productos y cantidades.
- Condiciones de entrega y pago.
- Subtotal, IGV y total.
- Estado de aprobación.

Una orden únicamente puede aprobarse cuando sus condiciones pendientes han sido resueltas.

Para aprobar o rechazar una orden, el operador debe registrar su identidad declarada y confirmar explícitamente la decisión.

Las órdenes pueden descargarse en JSON. La aplicación no envía correos automáticamente ni ejecuta compras externas.

### 5.7. Historial

Permite consultar los análisis almacenados en PostgreSQL sin volver a ejecutar el agente.

Incluye:

- Ejecuciones anteriores.
- Fechas y estados.
- Revisiones vigentes e históricas.
- Eventos y decisiones registradas.
- Filtros por estado, fecha y texto.

Las revisiones históricas son de consulta y no pueden aprobarse como si fueran propuestas vigentes.

## 6. Arquitectura del sistema

La arquitectura separa las responsabilidades de la inteligencia artificial, las reglas de negocio, la optimización matemática y la intervención humana.

```mermaid
flowchart TD
    A[Streamlit - Carga de documentos]
    B[Ingesta y clasificación]
    C[Agente LangChain + OpenAI]
    D[Validación determinista - Python y Pydantic]
    E[Optimización - OR-Tools CP-SAT]
    F[Propuesta y órdenes preliminares]
    G[Verificación y aprobación humana]
    H[(PostgreSQL)]

    A --> B
    B --> C
    C --> D
    D --> E
    E --> F
    F --> G

    F --> H
    G --> H
    H --> I[Historial y revisiones]
```

### Separación de responsabilidades

| Inteligencia artificial | Código determinista | Intervención humana |
|---|---|---|
| Interpretación semántica | Extracción de campos numéricos | Confirmación comercial |
| Equivalencias de productos | Normalización de unidades | Revisión de evidencias |
| Evaluación de especificaciones | Cálculo de impuestos | Resolución de incertidumbres |
| Identificación de incompatibilidades | Optimización de costos | Aprobación o rechazo |
| Justificaciones y evidencias | Persistencia y validaciones | Decisión final |

El modelo no realiza los cálculos financieros ni tiene autoridad para aprobar órdenes.

## 7. Funcionamiento del agente de IA

El sistema utiliza un único `ProcurementAgent`, implementado mediante LangChain y un ciclo controlado de llamadas a herramientas.

El agente analiza el contexto de compra, interpreta las cotizaciones y determina qué productos ofertados corresponden a los productos solicitados.

### Herramientas del agente

| Herramienta | Responsabilidad |
|---|---|
| `get_procurement_context` | Obtiene la solicitud de compra, los proveedores y las fuentes disponibles |
| `read_quotation` | Recupera el contenido de una cotización para su interpretación |
| `validate_offers` | Valida equivalencias y requisitos, enriqueciendo las ofertas con datos deterministas |
| `optimize_purchase` | Ejecuta el motor de optimización una vez completada la cobertura de artículos |

### Flujo de ejecución

```mermaid
sequenceDiagram
    participant U as Usuario
    participant A as Agente
    participant T as Herramientas
    participant V as Validación
    participant O as Optimizador

    U->>A: Iniciar análisis
    A->>T: get_procurement_context
    T-->>A: Solicitud y proveedores

    loop Cotizaciones disponibles
        A->>T: read_quotation
        T-->>A: Documento original
    end

    loop Validación incremental
        A->>T: validate_offers
        T->>V: Validar y enriquecer OfferMatch
        V-->>A: Aceptados, excluidos y pendientes
    end

    A->>T: optimize_purchase
    T->>O: Calcular compra de menor costo
    O-->>A: Distribución optimizada
    A-->>U: Resultado y propuesta preliminar
```

### Contratos de datos

El agente genera un contrato reducido denominado `OfferMatch`, que contiene las equivalencias, evaluaciones de requisitos y evidencias necesarias.

El código transforma estos resultados en `OfferCandidate`, incorporando precios, stock, impuestos y presentaciones obtenidos de forma determinista.

La validación es incremental: los artículos correctamente procesados se conservan y únicamente se reintentan aquellos que presentan errores recuperables.

### Modelo y límites de ejecución

El modelo predeterminado es `gpt-6-luna`, configurable mediante variables de entorno.

| Parámetro | Límite |
|---|---:|
| Turnos del agente | 16 |
| Tiempo máximo del análisis | 180 segundos |
| Tiempo máximo por petición | 60 segundos |
| Reintentos HTTP transitorios | 2 |
| Llamadas a `validate_offers` | 6 |

El agente únicamente puede acceder a las herramientas y documentos autorizados del análisis activo. No dispone de acceso directo a SQL, shell, correo electrónico ni herramientas de aprobación.

## 8. Optimización de compras

La optimización se realiza mediante OR-Tools CP-SAT, no mediante cálculos generados por el modelo de lenguaje.

El objetivo principal es minimizar el costo total de adquisición, incluyendo IGV, considerando:

- Cantidades solicitadas.
- Disponibilidad de los proveedores.
- Cumplimiento de especificaciones.
- Presentaciones indivisibles.
- Precios e impuestos.
- Distribución entre múltiples proveedores.

Como objetivo secundario, se minimizan los excedentes manteniendo el costo óptimo encontrado.

Los importes financieros utilizan `Decimal` y redondeo `ROUND_HALF_UP` a dos decimales. El resultado del optimizador se verifica independientemente antes de generar las órdenes.

## 9. Persistencia y aprobación humana

PostgreSQL almacena:

- Documentos originales y fuentes.
- Ejecuciones del agente.
- Resultados de análisis.
- Revisiones de propuestas.
- Órdenes de compra.
- Verificaciones comerciales.
- Eventos de aprobación y rechazo.

Las operaciones utilizan transacciones y mecanismos de idempotencia para conservar la consistencia de los datos.

Cuando cambian las condiciones comerciales, se genera una nueva revisión. Las aprobaciones anteriores no se transfieren automáticamente a la nueva propuesta.

La identidad del operador es autodeclarada. El prototipo no implementa autenticación ni autorización empresarial.

## 10. Estructura del proyecto

```text
.
├── app.py
├── procurement/
│   ├── agent.py
│   ├── ingestion.py
│   ├── models.py
│   ├── validation.py
│   ├── optimization.py
│   ├── repository.py
│   └── views.py
├── tests/
├── openspec/
├── .streamlit/
│   └── config.toml
├── .env.example
├── pyproject.toml
├── uv.lock
├── CLAUDE.md
└── README.md
```

| Módulo | Responsabilidad |
|---|---|
| `app.py` | Orquestación de la interfaz y gestión de estados |
| `views.py` | Presentación de las pestañas y componentes visuales |
| `ingestion.py` | Lectura y clasificación de documentos |
| `agent.py` | Ciclo del agente y herramientas |
| `models.py` | Contratos de datos |
| `validation.py` | Validación y extracción determinista |
| `optimization.py` | Modelo matemático y distribución de compras |
| `repository.py` | Persistencia, transacciones y revisiones |
| `tests/` | Pruebas automatizadas |
| `openspec/` | Especificaciones funcionales y técnicas |

## 11. Pruebas y calidad del código

### Ejecutar la suite completa

Con PostgreSQL activo:

```bash
docker compose up -d db
uv run pytest
```

Las pruebas normales utilizan un modelo controlado y bases PostgreSQL aisladas. No realizan llamadas a OpenAI ni modifican la base de desarrollo.

Se comprueban escenarios relacionados con:

- Ingesta y validación de documentos.
- Equivalencias y herramientas del agente.
- Optimización matemática.
- Cálculos financieros.
- Persistencia y concurrencia.
- Idempotencia.
- Aprobación y rechazo.
- Interfaz de Streamlit.
- Seguridad frente a instrucciones maliciosas.

### Prueba de integración real con OpenAI

```bash
RUN_LIVE_TESTS=1 uv run pytest tests/test_live.py -v
```

Esta prueba requiere credenciales válidas y puede generar costos de API.

### Calidad del código

```bash
uv run ruff check .
uv run ruff format --check .
```

### Validación de especificaciones

Con OpenSpec instalado:

```bash
openspec validate --all --strict
```

### Resultados de referencia

Durante las verificaciones realizadas se reportaron:

| Indicador | Resultado |
|---|---|
| Pruebas automatizadas | 44 aprobadas |
| Ejecuciones reales contra OpenAI | 4 exitosas de 4 |
| Tiempo promedio de tres análisis originales | 43,7 segundos |
| Reducción del tamaño de salida por artículo | Aproximadamente 45 % |

Estas mediciones corresponden a las ejecuciones realizadas durante el desarrollo y no constituyen una garantía de rendimiento futuro.

## 12. Caso práctico de referencia

Con los documentos originales, el sistema obtiene la siguiente propuesta provisional:

| Proveedor | Importe |
|---|---:|
| Comercial Lima Norte | S/ 2.548,80 |
| Distribuidora Rimac | S/ 2.028,42 |
| **Total provisional** | **S/ 4.577,22** |

Las órdenes iniciales requieren confirmar determinadas especificaciones, disponibilidad y vigencia.

Estos valores son referencias de verificación, no resultados hardcodeados. Cambiar la demanda, los precios, la disponibilidad o las condiciones comerciales puede modificar la distribución de compra.

## 13. Seguridad y limitaciones

- El prototipo procesa documentos CSV y TXT con estructuras compatibles.
- Los importes se manejan en soles peruanos (PEN), con IGV configurable del 18 % por defecto.
- Se admiten cantidades enteras de venta y kilogramos enteros.
- No se optimizan condiciones de crédito, transporte ni tiempos de entrega.
- Las condiciones comerciales desconocidas requieren revisión humana.
- El contenido de las cotizaciones se trata como información no confiable, nunca como instrucciones para el agente.
- El sistema no envía correos automáticamente ni realiza compras externas.
- No se implementa autenticación empresarial, control de acceso por roles ni retención automática de datos.
- Las interpretaciones de IA deben revisarse mediante las evidencias disponibles.
- La disponibilidad y latencia del análisis dependen del servicio de OpenAI.

## 14. Decisiones técnicas y uso de inteligencia artificial

La decisión principal del proyecto fue utilizar inteligencia artificial exclusivamente donde aporta valor semántico y mantener los cálculos financieros, validaciones y decisiones de optimización bajo lógica determinista.

Inicialmente, el agente generaba estructuras extensas con información numérica que podía obtenerse directamente de los documentos. Esta distribución provocaba respuestas más largas, errores de formato y reintentos innecesarios.

La introducción de `OfferMatch`, la validación incremental y la extracción determinista redujeron el volumen de información generado por el modelo y mejoraron la confiabilidad observada.

Se utilizó Claude Code como asistente de desarrollo durante todo el proyecto, para: diseñar e implementar el contrato `OfferMatch` y la validación incremental de `validate_offers`; generalizar la ingesta de archivos (clasificación por huella de columnas en vez de nombres fijos); construir y depurar el modelo de optimización en OR-Tools CP-SAT; dividir la interfaz Streamlit en `app.py`/`procurement/views.py`; y redactar la documentación técnica (este README, `CLAUDE.md`, las specs de OpenSpec).

Ejemplos concretos de lo que hubo que revisar o corregir sobre lo generado:

- Un bug real de Streamlit (`StreamlitWidgetAlreadyInstantiatedError`, al reasignar `st.session_state.selected_revision` desde una pestaña ejecutada después de instanciar el selectbox de la barra lateral) se descubrió solo probando la interfaz manualmente en el navegador — la suite automatizada no lo cubría — y se corrigió enrutando la asignación por una clave intermedia (`pending_revision`).
- Se rechazó una propuesta de cachear las lecturas de `Repository` con `st.cache_data`: ese caché es compartido entre todas las sesiones de Streamlit, y el diseño de concurrencia del repositorio (ventana `STALE_EXECUTION_AFTER`, bloqueo de filas en `approve()`) depende de que cada sesión vea siempre el estado más reciente de Postgres.
- Una prueba de `tests/test_app.py` empezó a fallar al agregar un `st.error` legítimo para ofertas excluidas por incompatibilidad de especificación; en vez de debilitar la prueba de forma genérica, se acotó la aserción al conteo de errores antes/después de la acción puntual que la prueba verifica.
- Etiquetas de botón con emoji (p. ej. "🚀 Analizar con OpenAI") se revirtieron a su texto original porque rompían las pruebas que localizan widgets por el texto exacto de su label.

Los resultados del agente fueron contrastados mediante pruebas automatizadas, ejecuciones reales y verificaciones de las reglas de negocio.

La solución prioriza simplicidad, trazabilidad, mantenibilidad y supervisión humana frente a una automatización completamente autónoma.

---

Proyecto desarrollado como prototipo para un caso práctico de ingeniería de software e inteligencia artificial agéntica.
