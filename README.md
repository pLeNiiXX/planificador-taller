# Planificador de taller

Motor que convierte las órdenes de fabricación abiertas de un taller en un **plan por persona, día y hora**, con los avisos de material. Lo enseña en una web de una sola pieza, y con el servidor local permite **dar de alta órdenes nuevas** (formulario o hoja CSV/Excel) y replanificar al momento.

> Los datos de este repositorio son **inventados**: un taller ficticio de mochilas y bolsos con cinco personas (`python3 -m planificador ejemplo`). Sirven para ver el motor funcionando.

## El problema

Un taller pequeño tiene decenas de órdenes abiertas, cada una con su ruta de operaciones (cortar, coser, montar, embalar…), sus materiales y una fecha en la que hace falta. Planificar a mano en una hoja de cálculo cuesta horas cada semana. Además, el resultado suele dejar a gente sin tarea mientras otras órdenes llegan tarde, y nadie ve a tiempo qué material va a faltar.

## Qué hace

1. **Decide cuándo hace falta cada orden**: el primer pedido de cliente pendiente que el stock ya no cubre, o el día en que se acaba el stock al consumo medio, lo que llegue antes. Un semielaborado hereda la fecha de lo que alimenta, a lo largo de toda la cadena.
2. **Reparte el material por prioridad**, almacén por almacén (taller y subcontratas). Avisa de lo que falta, de lo que depende de un envío en camino y del stock que no llega para todas las órdenes.
3. **Reparte el trabajo** entre las personas, con las reglas del taller:
   - horario de cada persona (jornadas de 8 h y de 4 h);
   - tareas con persona fija y máquinas que solo llevan ciertas personas;
   - una persona por máquina, y la máquina ocupada de principio a fin de la orden;
   - pasos de cada orden seguidos, en el orden de la secuencia oficial del artículo;
   - cada operación entera en días seguidos, sin pasar de un máximo; lo corto, de una sentada;
   - lo de bajo pedido sin pedido de cliente, lo último.
4. **Busca el mejor reparto**. Combina un programa por sucesos con búsqueda local en varios procesos, con semillas fijas: el mismo plan con 1 proceso o con 8. La clave, por este orden: nada necesario llega tarde, **nadie se queda con horas sin tarea** antes del último día, y se acaba cuanto antes.
5. **Revisa** el plan con un comprobador independiente, que vuelve a revisar todas las reglas duras y mide los huecos por persona y día. Si el plan no pasa, el programa termina con error.
6. **Publica** una web con el tablero por persona, las órdenes, las llamadas de material, las hojas de trabajo imprimibles, las máquinas y las reglas, y dos CSV: el plan de tareas y el control de stock.
7. **Admite órdenes nuevas** que aún no están en el ERP. La ruta y los materiales salen del catálogo de artículos. Una orden para un cliente cuenta como su pedido y se prioriza por la fecha de entrega. Entre lotes del mismo artículo, las nuevas van detrás de las del ERP.

## Cómo se usa

Necesita Python 3.9 o superior. No usa librerías externas.

```bash
./servidor.sh          # web + órdenes nuevas en http://127.0.0.1:8765/
./planifica.sh         # solo calcular: salida/planning.html y los CSV
./prueba.sh            # banco de pruebas (unos 15 s)
```

Todo pasa por una sola línea de órdenes:

```bash
python3 -m planificador planifica [--optimista] [--intentos N] [--max-dias N] [--sin-web]
python3 -m planificador valida [--json]                 # revisa el último plan
python3 -m planificador servidor [--puerto 8765]
python3 -m planificador orden alta MO-20 200 --cliente "Deportes Ejemplo" --entrega 20/03/2026
python3 -m planificador orden importa pedidos.xlsx      # todas las filas o ninguna
python3 -m planificador orden lista
python3 -m planificador orden baja N001
python3 -m planificador catalogo                        # artículos que se pueden fabricar
python3 -m planificador ejemplo                         # regenera los datos de ejemplo
```

Códigos de salida: `0` bien · `1` el plan no pasa la revisión · `2` datos o configuración con problemas · `3` no encontrado. Los errores dicen el archivo, la fila (como se ve en la hoja de cálculo) y el campo, y los junta todos de una vez.

### Órdenes nuevas

- **En la web** (pestaña «Órdenes nuevas», con el servidor arrancado): formulario con el catálogo, importación de hojas CSV o Excel (.xlsx) con plantilla descargable, lista con baja y botón «Replanificar». Los errores salen junto a cada campo o con el número de fila de la hoja.
- **Columnas de la hoja**: `articulo` y `cantidad`, y si hace falta `cliente` (vacío: para stock) y `entrega`. Se aceptan alias habituales (código, uds, fecha entrega…).
- Se guardan en `datos/ordenes_nuevas.csv` con números `N001`, `N002`… que no se reutilizan. Al regenerar el ejemplo no se tocan.

### El servidor

Pensado para usarlo en el propio ordenador. Solo escucha en `127.0.0.1`, rechaza peticiones con otro `Host` y exige la cabecera `X-Planificador` para escribir, así que otra web no puede mandarle órdenes. Además limita cada hoja a 5 MB y 500 filas, envía una cabecera CSP y nunca enseña trazas de error al navegador: se quedan en la consola. No tiene usuarios ni contraseñas: no lo expongas a una red.

## Cómo se adapta a otro taller

- **`config/taller.json`**: personas y horarios, máquinas con operario, tareas fijas, centros de trabajo, almacenes, subcontratas, festivos, clientes bajo pedido, los parámetros del reparto y el tema de la web: `"sibol"` (el diseño de la CRM de Sibol) o `"neutro"` (sin marca).
- **`datos/*.csv`**: lo que en un taller real sale del ERP.
  - `ordenes.csv`: las órdenes abiertas.
  - `rutas.csv`: las operaciones de cada orden, con su recurso y sus horas.
  - `materiales.csv`: la lista de materiales de cada orden.
  - `articulos.csv`: la proyección de stock (stock, pedidos de venta, consumo medio y clase).
  - `stock.csv`: el stock por almacén y lo que está en camino.
  - `pedidos.csv`: los pedidos de cliente pendientes.
  - `secuencias.csv`: el orden oficial de los pasos por artículo.
  - `catalogo_articulos.csv`, `catalogo_rutas.csv` y `catalogo_materiales.csv`: la ruta y los materiales estándar de lo que se puede fabricar, para las órdenes nuevas (horas y cantidades por cada 100 unidades o por unidad).

Para leer de otro origen (una base de datos, la API del ERP) basta con otra clase que devuelva la misma `Entrada` que `RepositorioCSV`.

## Estructura

```
planificador/
  errores.py            errores con la lista de problemas (archivo, fila, campo)
  config.py             config/taller.json → Config validada (inmutable)
  modelos.py            Orden, Artículo, Pedido, Entrada…
  rutas.py              dónde vive cada cosa de un proyecto
  datos/                lectura de CSV y Excel, repositorio, datos de ejemplo
  ordenes/              catálogo y órdenes nuevas (validación, numeración, expansión)
  motor/                taller (calendario) → demanda → material → problema → búsqueda → comprobaciones → salida
  validacion.py         comprobador independiente del plan
  informes/             web y CSV
  servicio.py           casos de uso (alta, importa, baja, replanifica) con un cerrojo: una escritura a la vez
  servidor.py, cli.py   las dos puertas: API local y línea de órdenes
web/app.js, app.css     la web (sin dependencias); temas en web/temas/
pruebas/                banco de pruebas y el plan de referencia (pruebas/oro/)
salida/                 lo que genera (no se sube)
```

El banco de pruebas comprueba, entre otras cosas, que el motor da **exactamente el mismo plan** que la versión original de un solo script (plan de referencia en `pruebas/oro/`), con uno y con varios procesos.
