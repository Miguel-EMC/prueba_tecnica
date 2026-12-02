# Decisiones, uso de IA y límites

Un ProcurementAgent usa LangChain (`ChatOpenAI.bind_tools` con un loop manual de tool
calling, sin AgentExecutor ni LangGraph), cuatro tools y contratos Pydantic para
interpretar cotizaciones, relacionar productos y explicar la compra con evidencia. Las
herramientas consultan contexto/fuentes, validan y optimizan; el modelo no aprueba,
envía correos, ejecuta comandos ni modifica políticas. La salida final se fuerza con
`with_structured_output(ProcurementAnalysis)`.

Python valida referencias, evidencia y cifras originales. Decimal calcula dinero y
OR-Tools CP-SAT compra presentaciones enteras, cubre demanda y respeta stock conocido.
Minimiza desembolso con IGV y luego excedentes. El redondeo HALF_UP se aplica por línea
completa, incluido en el objetivo entero del solver y revalidado con Decimal.

Supuestos: PEN, IGV configurable del 18 %, precios con hasta dos decimales, stock por
presentación, kg enteros, reparto entre proveedores y excedentes permitidos. No hay
costos de transporte ni ponderación financiera de crédito/plazos. El desempate suma
excedentes de unidades distintas como convención, sin atribuirles valor económico.

Incompatibilidades se excluyen; stock, especificación o vigencia no confirmados permiten
propuestas provisionales y bloquean las órdenes afectadas. Verificar exige persona,
nota y dato comprobado; recalcula una revisión y nunca aprueba. Aprobar requiere otro
acto humano, sin bloqueos, resultado óptimo y validaciones en transacción Postgres.
Eventos y aprobaciones persisten y el doble clic es idempotente. Cambiar condiciones
reemplaza el plan y conserva historial sin transferir aprobaciones.

Se utilizó Codex para analizar los seis documentos originales, redactar OpenSpec,
generar implementación/pruebas y revisar fallos. Las revisiones automáticas corrigieron
una referencia de línea del fixture, el contexto ToolContext del SDK, la inserción de
auditoría SQLite y la transición de selección de revisión en Streamlit. Se reforzó la
comprobación numérica contra fuentes y el redondeo con pruebas independientes. Ruff y
Pytest verifican estilo y comportamiento; las cifras esperadas existen solo en pruebas
y documentación. El candidato debe revisar, entender y modificar el código antes de
defenderlo: estos resultados no certifican una revisión humana que no haya realizado.

En una segunda pasada se usó Claude Code para migrar el agente del OpenAI Agents SDK a
LangChain (loop manual de tool calling con `ChatOpenAI.bind_tools`, por preferencia y
dominio propio del candidato) y la persistencia de SQLite a Postgres en un contenedor
Docker aislado (`docker-compose.yml`, proyecto `agentic-procurement`), usando SQLAlchemy
Core (no ORM declarativo) sobre las mismas 4 tablas: cada fila sigue guardando un
snapshot JSON en una columna de texto cuya integridad se verifica con sha256, en vez de
mapear `Revision`/`PurchaseOrder` como entidades ORM, lo que rompería esa verificación al
reconstruir el objeto desde columnas. Los contratos Pydantic, la revalidación
independiente y el solver CP-SAT no se tocaron por ser independientes del framework del
agente. La suite de pytest no se actualizó en esta migración (queda pendiente) porque
depende de tipos del SDK anterior y de rutas de archivo SQLite; se revisó manualmente,
con el contenedor Postgres real, el flujo completo (analizar → verificar → aprobar,
incluida una aprobación concurrente con dos hilos) en su lugar.

Límites: puede haber errores semánticos de IA aunque la salida cumpla un esquema; hay
evidencia para revisión, sin garantía absoluta contra prompt injection. El formato libre
admitido para extracción numérica corresponde al correo del caso (importe S/, stock
explícito y presentaciones reconocibles); formatos ambiguos fallan sin inventar cifras.
La demo es local, monousuario y de confianza: nombre autodeclarado, sin autenticación
ni auditoría resistente a un usuario que edite Postgres. Las trazas externas están
desactivadas; clave en entorno. Sin correo, cloud, RAG ni múltiples agentes. La prueba
real de OpenAI requiere clave/modelo y opt-in; consultar historial no finge una llamada.
