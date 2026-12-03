# Proposal

## Why

El caso práctico requiere convertir cotizaciones heterogéneas en una compra de menor costo verificable, conservando la decisión final en una persona. Este cambio propone un MVP local realizable en cuatro horas que demuestre interpretación agéntica útil, optimización matemática y aprobación segura frente a incertidumbres comerciales.

## What Changes

- Clasificar dinámicamente cualquier archivo `.csv`/`.txt` cargado desde Streamlit por huella de columnas/contenido (solicitud, proveedores o cotización), sin depender de nombres fijos ni de proveedores/productos específicos; los cinco archivos originales siguen siendo un caso válido de este formato general. Resolver el proveedor de cada cotización por contenido, luego por nombre de archivo, y pedir selección explícita en la UI si es ambiguo — nunca adivinar.
- Interpretar las cotizaciones mediante un único ProcurementAgent (LangChain `ChatOpenAI.bind_tools`, loop manual de tool calling, no un framework de agentes) con cuatro function tools y contratos Pydantic con evidencia por oferta. El agente solo decide equivalencia de producto y cumplimiento semántico de requisitos (contrato `OfferMatch`); precio, stock, base fiscal y presentación los deriva el código de forma determinista (`derive_offer_fields`), nunca el modelo. `validate_offers` acepta envíos parciales e incrementales: lo ya aceptado se conserva entre llamadas.
- Clasificar equivalencias y descartar incompatibilidades explícitas; conservar stock, especificaciones y vigencia desconocidos como incertidumbres que permiten propuestas provisionales y bloquean las órdenes afectadas.
- Normalizar presentaciones, stock e IGV configurable (18 % por defecto) con Decimal y optimizar con OR-Tools CP-SAT: menor desembolso con IGV y luego menor excedente, permitiendo división entre proveedores y cantidades enteras.
- Generar una orden preliminar por proveedor seleccionado, con cantidades de venta y base, neto, IGV, total y justificación trazable.
- Revisar y verificar desde Streamlit; persistir revisiones, confirmaciones y aprobación exclusivamente humana, explícita e idempotente en Postgres (SQLAlchemy Core). Los cambios de condiciones y confirmaciones negativas exigen nueva optimización. Una ejecución activa de otra sesión legítima nunca se invalida; solo se reconcilian ejecuciones huérfanas más viejas que el presupuesto total del análisis.
- Verificar con Pytest y Ruff; documentar instalación reproducible, supuestos, uso de IA y limitaciones. S/ 4.577,22 es únicamente una referencia provisional para pruebas de los originales.
- Excluir correo automatizado, autenticación empresarial, múltiples agentes, RAG, PostgREST e infraestructura cloud.

## Capabilities

### New Capabilities

- `quotation-analysis`: lectura de fuentes, interpretación agéntica, equivalencias, evidencia, incertidumbres y límites de herramientas.
- `purchase-optimization`: validación determinista, normalización monetaria y de cantidades, optimización y explicaciones verificables.
- `purchase-orders`: generación de órdenes, revisión humana, vigencia, persistencia, aprobación y auditoría por revisión.

### Modified Capabilities

Ninguna. El inventario de especificaciones está vacío y no existe código productivo previo.

## Impact

- Proyecto nuevo en esta carpeta: Python 3.12 y uv; dependencias directas langchain-core, langchain-openai, Pydantic, OR-Tools, SQLAlchemy, psycopg y Streamlit; Decimal de la biblioteca estándar; Pytest y Ruff para desarrollo.
- API externa: solo OpenAI (modelo configurable, por defecto `gpt-6-luna` con `OPENAI_REASONING_EFFORT=none`), con clave y modelo configurados por entorno; ninguna credencial en repositorio, documentos o trazas exportadas.
- Mantener los cinco archivos ficticios y el PDF originales como caso de referencia; la aplicación acepta cualquier cantidad de `.csv`/`.txt` cargados desde Streamlit además de ese caso fijo.
- Supuestos: PEN; precios originales con dos decimales; stocks en presentaciones de venta; kilogramos enteros; sin transporte cotizado ni ponderación financiera de crédito/plazos. No se garantiza exactitud semántica del modelo ni disponibilidad comercial sin verificación.
- Cobertura: R1 interpretación y R2 equivalencias en quotation-analysis; R3 comparación y R4 menor costo en purchase-optimization; R5 órdenes y R6 aprobación humana en purchase-orders. Design y tasks detallan la matriz requisito–especificación–tarea–prueba.
