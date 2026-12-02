# Presentación y defensa

## Recorrido de 15 minutos

1. Minutos 0–2: explicar los seis requisitos y mostrar los cinco archivos. Señalar
   formatos diferentes, presentaciones, IGV y stock; no subir datos reales.
2. Minutos 2–5: pulsar Analizar con OpenAI con entorno configurado. Revisar evidencia,
   papel 70 g y permanente excluidos, borrado en seco pendiente y vigencia desconocida.
3. Minutos 5–8: mostrar resultado provisional de referencia S/ 4.577,22, dos órdenes y
   los costos por línea. Explicar por qué C papel se compra por caja y C archivos solo
   aporta cuarenta. Mostrar ahorro condicionado frente a excluir una oferta; no sumarlo.
4. Minutos 8–11: registrar verificaciones ficticias con nota: B borrable en seco y
   vigencia; C stock de ocho cajas de papel y cincuenta kg, más vigencia. Cada registro
   crea revisión. No afirmar que existe contacto real con proveedores.
5. Minutos 11–13: mostrar orden lista, aprobar con nombre y confirmación explícita,
   descargar JSON, repetir consulta y reabrir para demostrar persistencia/idempotencia.
6. Minutos 13–15: explicar división IA/código, límites, pruebas, seguridad y uso de IA.

Si OpenAI falla, mostrar el diagnóstico y un historial previo marcado como histórico;
no presentar un fixture o resultado anterior como ejecución nueva.

## Preparación para cambio en vivo

- Crear copias de los cinco originales en otra carpeta, sin modificar los del repositorio.
- Cambiar el precio de detergente C a S/ 100,00; subir las cinco copias. El plan anterior
  queda histórico y el nuevo análisis debe seleccionar otra oferta para ese producto.
- Alternativa sin nueva llamada IA: confirmar que C solo tiene siete cajas de papel;
  reoptimiza con setenta paquetes como máximo y muestra la nueva compra.
- Explicar `procurement/optimization.py`, la política de redondeo, `validation.py`, las
  cuatro herramientas y la transacción de `Repository.approve`.
- Ejecutar Pytest y explicar los oráculos de enumeración, revisiones y rollback.

## Checklist de entrega

- `uv sync --locked`, Pytest y Ruff aprobados; confirmar el smoke real con tu cuenta.
- Revisar personalmente código y DECISIONES.md; no atribuirse revisiones no realizadas.
- No incluir claves, base local, entorno virtual ni trazas; conservar fuentes ficticias.
- Publicar repositorio al menos un día antes, a la misma hora de la presentación.
  Si es privado, conceder acceso al evaluador. Comunicar el enlace por el canal solicitado.
  Esta aplicación no realiza publicaciones ni envíos.
