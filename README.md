# Compras con aprobación humana

Prototipo local para los cinco archivos ficticios del caso. Python 3.12, uv, Docker
(para Postgres) y una clave OpenAI con acceso a un modelo que soporte tool calling y
structured outputs.

```sh
docker compose up -d db
uv sync --locked
export OPENAI_API_KEY='tu-clave-local'
export OPENAI_MODEL='modelo-disponible-en-tu-cuenta'
uv run streamlit run app.py
```

La clave se configura únicamente en tu entorno. `.env.example` es una plantilla y no se
carga automáticamente. No publiques claves ni la base local. `docker compose up -d db`
levanta un contenedor Postgres nuevo y aislado (proyecto Compose `agentic-procurement`,
puerto local `5433`, volumen propio) sin afectar otros contenedores que ya tengas
corriendo. La app se conecta con `PROCUREMENT_DB` (por defecto
`postgresql+psycopg://procurement:procurement@localhost:5433/procurement`, ver
`.env.example`).

## Alcance y unidades

PEN, precios cotizados positivos de hasta dos decimales, cantidades enteras de venta y
kilogramos enteros. El stock se interpreta en presentaciones de venta. IGV configurable
del 18 % por defecto. Se permite repartir compras y excedentes indivisibles. Se minimiza
el desembolso con IGV y después el excedente; no se ponderan crédito, entrega ni transporte.

Los originales se conservan sin cambios. Stock, especificación o vigencia desconocidos
permiten propuestas provisionales y bloquean las órdenes afectadas. La confirmación
humana exige evidencia o nota; confirmar datos no equivale a aprobar.

## Comprobaciones

```sh
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

La prueba real con OpenAI es opt-in; las pruebas normales no consumen API.
Con clave/modelo exportados: `RUN_LIVE_TESTS=1 uv run pytest tests/test_live.py -v`.
Consulta [TESTING.md](TESTING.md) para trazabilidad de los 37 escenarios y límites de las pruebas.

## Agente y herramientas

Un único ProcurementAgent interpreta las tres cotizaciones y usa cuatro herramientas:
`get_procurement_context`, `read_quotation(source_id)`, `validate_offers(candidates)` y
`optimize_purchase(validation_id)`. Solo acepta fuentes del caso activo. El agente no
dispone de shell, correo, SQL, rutas arbitrarias ni herramientas de aprobación. Se exige
cobertura de todos los artículos, evidencia literal y explicaciones por oferta.

Una salida estructurada no garantiza interpretación correcta: revisa su evidencia.
Papel 70 g y plumones permanentes son incompatibles. Acrílico no confirma borrado en
seco. C no informa stock de papel, plumones ni detergente; ninguna fuente tiene vigencia
fechada verificable. No se toma la fecha de carga como fecha de cotización.

Máximo 16 turnos, 180 segundos por análisis, 30 segundos por petición y dos reintentos
HTTP transitorios; una corrección de interpretación. Fallos de configuración o API se
muestran sin secretos y sin fingir éxito. Exportación de trazas desactivada; solo eventos
locales seleccionados. Una ejecución guardada se identifica como histórica.

Para importes sin IGV: neto = precio × presentaciones; IGV = neto × tasa, HALF_UP a dos
decimales. Para importes incluidos se conserva el bruto y se deriva el neto por línea.
El solver usa centavos y redondeo entero equivalente. El desempate suma excedentes base
de productos distintos: es una convención, no un valor económico del desperdicio.

## Revisión y aprobación

1. Usa los archivos incluidos o sube los cinco reemplazos con sus nombres originales.
2. Pulsa **Analizar con OpenAI**. Revisa equivalencias, evidencia, importes y estado del solver.
3. En **Verificar condiciones comerciales**, registra comprobación, nombre y nota. Stock
   se expresa en presentaciones enteras (80 paquetes C equivalen a 8 cajas). Para vigencia,
   indica la fecha límite confirmada; no inventa una fecha del proveedor.
4. Cada verificación reoptimiza y crea una revisión. Una negativa puede cambiar ganadores
   o dejar la solicitud sin solución. Confirmar no aprueba ni admite un riesgo sin verificar.
5. Una orden sin bloqueos pasa a lista para aprobación. Introduce tu nombre, marca la
   decisión explícita y pulsa **Aprobar orden**. También puedes rechazar con motivo.
6. Descarga el JSON y consulta el historial. No se envía correo ni se crea una compra externa.

Las dos órdenes iniciales están bloqueadas: B por borrado en seco y vigencia; C por stock
de papel/detergente y vigencia. Las incertidumbres no seleccionadas no bloquean otras órdenes.
Repetir una aprobación es idempotente. Cambiar fuentes, política o condiciones reemplaza
las revisiones anteriores, conserva eventos y no transfiere aprobaciones. Si falla el
recálculo, el plan anterior sigue histórico y no aprobable. La vigencia se comprueba otra
vez al aprobar.

La base Postgres (contenedor Docker aislado) conserva fuentes, modelo, versión de
instrucciones, resultados y eventos. Respáldala si necesitas el historial. No implementa
retención automática ni migraciones de esquemas futuros. El operador es autodeclarado:
esta demo no autentica usuarios y no protege frente a alguien con permiso para editar
el código o la base Postgres.

Las cifras originales se usan solo como referencia de pruebas: S/ 4.577,22 provisional,
B S/ 2.548,80 y C S/ 2.028,42. Los ganadores se calculan desde los datos; cambios de precio,
stock o demanda pueden cambiarlos. La tabla de ahorros compara excluir una oferta por
vez manteniendo las demás incertidumbres: no sumar esos importes.

[DECISIONES.md](DECISIONES.md) resume decisiones, uso de IA y límites en una página.
[DEMO.md](DEMO.md) contiene el recorrido de presentación, cambio en vivo y checklist de entrega.
No se requiere infraestructura cloud. Publica el repositorio al menos un día antes de la
presentación y revisa personalmente todo el código antes de defenderlo.
