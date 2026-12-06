# PSet 3 · ReservaU a escala

En este PSet ReservaU crece: llegan las salas de estudio, la cancha que se divide en dos, la lista de espera, la garantía de $5 y el tráfico del día de inscripciones. Partimos del PSet 2 (que queda tal cual en `pset-02/`) y lo reorganizamos con arquitectura hexagonal.

## Qué hay en la carpeta

```
pset-03/
├── README.md
├── Requerimientos.pdf
├── Modelo de dominio y contextos.pdf
├── Casos de uso y flujos.pdf
├── Diagrama de arquitectura.pdf
├── Diagrama hexagonal.pdf
├── Diagrama de secuencia.pdf
├── Maquina de estados.pdf
└── implementacion/
    ├── dominio/          reglas del negocio (no conoce nada de afuera)
    ├── casos_de_uso/     lo que hace el sistema + los puertos
    ├── adaptadores/      API, repositorios, caché, colas, notificadores, pasarela
    ├── simulacion.py
    └── Dockerfile
```

## Cómo correrlo

```bash
cd psets/pset-03/implementacion
docker build -t reservau-v3 .
docker run reservau-v3
```

También se puede correr con `python simulacion.py`. Solo usa librerías que vienen con Python (incluido `sqlite3`).

La simulación imprime 16 escenarios: los 11 que pide el enunciado y 5 más con lo que venía del PSet 2 (reserva recurrente, bloqueos, prioridad del capitán, horario por sede y la regla de no-shows). Cada línea dice a qué caso de uso y a qué paso corresponde. Por ejemplo, `[UC-14 · 5]` es el paso 5 de "Cancelar una reserva", igual que en los diagramas de flujo y de secuencia.

## ¿Qué pasó con el Facade del PSet 2?

El Facade hacía dos cosas a la vez: era la puerta de entrada del sistema y coordinaba todo (reservar, cancelar, bloquear…). Para hacerlo, creaba por su cuenta lo que necesitaba: el notificador de cada sede, la lista de reservas en memoria y el lock.

En este PSet lo separamos en dos:
- **La coordinación** pasó a los casos de uso (`ServicioDeReservas`, `ListaDeEsperaConPlazo`, `ServicioDePagos`). Ahora reciben lo que necesitan por medio de puertos y no lo crean ellos.
- **La puerta de entrada** ahora es la API REST (`InstanciaAPI`).

No lo dejamos como estaba porque guardaba todo dentro del proceso. Con 3 servidores, cada uno habría tenido sus propias reservas y su propio lock, y cambiar a una base de datos o a otro proveedor de SMS nos habría obligado a tocar las reglas del negocio.

Otros cambios a lo que traíamos del PSet 2:
- El Builder (reserva recurrente) y el Prototype (bloqueos) siguen igual.
- La Abstract Factory por sede se partió en dos: el horario quedó en el dominio (`HorarioDeSede`) y el notificador quedó como adaptador.
- El Singleton de configuración se volvió constantes en `dominio/reglas.py`. Con 3 servidores, un Singleton serían 3 copias distintas.
- Corregimos el error que nos marcaron: la política de cancelación ahora depende de quién **creó** la reserva, no de quién la cancela.

## Decisiones de escalabilidad

### Estimación

| Dato | Cuenta |
|---|---|
| Consultas en la hora pico | 12 000 estudiantes × 20 = 240 000 |
| Reservas en la hora pico | 12 000 × 1.5 = 18 000 |
| Total en la hora | 258 000 solicitudes |
| Minuto pico (10 %) | 25 800 solicitudes |
| Por segundo | 25 800 / 60 = **430 solicitudes/s** |

Un servidor aguanta 500 por segundo, así que con 1 alcanza (430 / 500 → 1). Para que el sistema siga funcionando si uno se cae, hace falta uno más: **2 servidores**.

Nosotros ponemos **3**. Con 2 servidores, si uno cae, el otro queda al 86 % de su capacidad, muy al límite. Si queremos trabajar al 70 %, necesitamos 430 / 350 → 2 servidores, más uno de respaldo = 3. Así, si uno se cae, cada uno de los otros dos atiende 215 por segundo.

### Balanceo

Usamos **round robin con revisión de salud**: los pedidos se reparten por turnos y cada 5 segundos se revisa que los servidores respondan. Como los servidores no guardan nada propio, cualquiera puede atender cualquier pedido y no hace falta mandar a un estudiante siempre al mismo. Si un servidor falla 2 revisiones seguidas, deja de recibir pedidos (escenario 10).

Si se cae el balanceador, se cae todo, igual que pasó a las 7:12. Para evitarlo proponemos **dos balanceadores, uno activo y otro de respaldo**, que comparten una IP virtual: si el activo deja de responder, el de respaldo toma la IP en segundos.

### Clave de partición

Proponemos repartir la tabla de reservas por **recurso** (`hash(recurso_id)`). Así, todas las reservas de una cancha o sala quedan en la misma parte de la base.

- **¿Reparte parejo?** Sí. Hay cientos de recursos en 4 sedes y el hash los distribuye de forma pareja. Una cancha muy pedida no satura nada, porque tiene un número limitado de franjas por día.
- **Disponibilidad de un recurso en una fecha** (la consulta más común): va a **un solo shard**. Además, ahí mismo vive el calendario que valida las reglas, así que no hacen falta transacciones entre shards.
- **"Mis reservas" de un estudiante:** es **scatter-gather**, porque sus reservas están en recursos distintos. Lo aliviamos con un índice por estudiante y leyendo de réplicas.
- **Reporte semanal por sede:** también es **scatter-gather**, pero es la consulta menos frecuente y no corre apuro. Se ejecuta en las réplicas, fuera de la hora pico.

Descartamos repartir por estudiante, porque las reservas de una misma cancha quedarían en shards distintos y no se podría validar que no choquen. Por sede no reparte parejo (Campus Norte es mucho más grande), y por fecha el día de inscripciones caería todo en el mismo shard.

**Con las dos sedes nuevas:** sus recursos tienen ids nuevos que el hash reparte entre los shards que ya existen, así que no hay que cambiar nada. Si hace falta más espacio, se agregan shards con hashing consistente, y solo se mueve una parte pequeña de los datos.

### Réplicas

| Lectura | ¿De dónde lee? | Por qué |
|---|---|---|
| Disponibilidad | Réplica (y antes, la caché) | Es casi todo el tráfico y aguanta unos segundos de atraso, porque no decide nada |
| Mis reservas | Réplica, salvo justo después de reservar | Ver abajo |
| Reporte semanal | Réplica | Es pesado y no debe competir con las escrituras |
| **Verificación antes de reservar** | **Principal, siempre** | Con una réplica atrasada, dos estudiantes podrían ver la misma franja libre y reservarla los dos |

**Para que el estudiante vea su reserva apenas la hace:** la respuesta del POST ya trae la reserva completa. Además, durante 30 segundos después de reservar, sus consultas van a la base principal y no a una réplica. Esa marca se guarda en el almacén compartido, así que funciona aunque el siguiente pedido lo atienda otro servidor.

### Caché y CDN

- **Qué guardamos en caché:** las franjas ocupadas de cada recurso en cada fecha. Con eso se responde cualquier búsqueda de disponibilidad.
- **Estrategia:** *cache-aside*. Primero se busca en la caché; si no está, se lee de la base y se guarda. En el escenario 5, de 50 consultas iguales solo 1 llega a la base.
- **Tiempo de vida:** 30 segundos.
- **¿Por qué también invalidamos?** Si solo dependiéramos de los 30 segundos, después de una reserva la franja seguiría saliendo libre hasta medio minuto, y muchos estudiantes intentarían reservarla para nada. Por eso, cuando el calendario avisa que algo se ocupó o se liberó, borramos esa entrada al instante. Los 30 segundos quedan como respaldo por si alguna vez no se borra.
- **Nunca confirmamos una reserva con la caché**: eso siempre se hace con la base principal.
- **El CDN** sirve las fotos de los espacios y los mapas de los edificios. Son archivos grandes, iguales para todos y que casi no cambian. No los ponemos en nuestra caché porque igual tendrían que pasar por el balanceador y los servidores, gastando capacidad que necesitamos para las reservas. El CDN los entrega directamente al estudiante.

### Observer o cola

| Evento | ¿Cómo se reparte? | Por qué |
|---|---|---|
| Se ocupó una franja → borrar la caché | Observer | Tiene que pasar en el momento para que la siguiente consulta ya lo vea. La caché es compartida, así que da igual qué servidor la borre. Si falla, a los 30 segundos se vence sola. |
| Se ocupó una franja → cerrar la oferta de otro | Observer | Si no se cierra en ese momento, queda una oferta abierta sobre una franja que ya está tomada. |
| Se liberó una franja → borrar la caché | Observer | Igual que cuando se ocupa. |
| Se liberó una franja → ofrecerla al primero de la lista | Observer | Tiene que pasar mientras el calendario está bloqueado, para que nadie reserve en medio. |
| Avisos al estudiante | Cola | El proveedor de SMS o de correo puede estar caído. Con la cola, la reserva se confirma igual y el aviso se reintenta. Si falla 3 veces, queda guardado aparte. |
| Resultado de una cancelación → Pagos | Cola | Pagos es otro contexto y puede estar caído o en otro servidor. Con la cola, la cancelación termina igual y Pagos procesa el resultado cuando pueda. Si le llega dos veces, no devuelve el dinero dos veces. |
| Una oferta se vence | Reloj + cola para el aviso | Nadie hace un pedido cuando pasan los 15 minutos, así que lo dispara el reloj. |

En la simulación, la cola se publica justo después de guardar. En producción usaríamos una tabla *outbox* dentro de la misma transacción, para no perder el mensaje si el servidor se cae justo entre guardar y publicar.

## Contrato REST

| Método | Ruta | Cuerpo | Respuestas | ¿Idempotente? |
|---|---|---|---|---|
| GET | `/health` | — | 200 | Sí |
| POST | `/v1/reservas` | `{estudiante, rol?, recurso, fecha, hora}` | 201 · 202 conflicto de prioridad · 403 suspendido · 404 · 409 ocupada o límite · 422 | No |
| GET | `/v1/reservas/{id}` | — | 200 `{id, recurso, fecha, hora, estado}` · 404 | Sí |
| DELETE | `/v1/reservas/{id}` | `{estudiante, rol?}` | 200 · 403 · 404 · 409 ya cancelada | Sí |
| GET | `/v2/disponibilidad` | `{nodo, fecha, inicio, duracion_min}` | 200 `{libres}` · 404 · 422 | Sí |
| POST | `/v2/reservas` | `{estudiante, rol, recurso, fecha, inicio, duracion_min}` + `Idempotency-Key` | 201 · 202 conflicto · 403 · 404 · 409 · 422 (también si la clave se repite con otro cuerpo) | Sí, con la clave |
| GET | `/v2/reservas/{id}` | — | 200 · 404 | Sí |
| GET | `/v2/estudiantes/{id}/reservas` | — | 200 | Sí |
| POST | `/v2/reservas/{id}/cancelacion` | `{solicitante, rol?}` | 200 `{estado, resultado}` · 403 · 404 · 409 | Sí |
| POST | `/v2/reservas/{id}/no-show` | `{solicitante, rol: admin}` | 200 · 403 · 404 · 409 | Sí |
| POST | `/v2/lista-espera` | `{estudiante, recurso, fecha, inicio, duracion_min}` | 201 `{posicion}` · 404 · 409 · 422 | Sí |
| POST | `/v2/ofertas/{id}/aceptacion` | `{estudiante}` | 201 · 403 · 404 · 409 | Sí |
| POST | `/v2/pagos` | `{reserva_id, pagador, monto_centavos}` + `Idempotency-Key` (obligatoria) | 201 · 400 sin clave · 404 · 409 · 422 | Sí, con la clave |
| POST | `/v2/reservas-recurrentes` | `{estudiante, rol, recurso, fecha_inicio, inicio, duracion_min, semanas, equipo_prestado?, notas?}` + `Idempotency-Key` | 201 · 403 · 409 dice qué semana choca · 422 | Sí, con la clave |
| POST | `/v2/bloqueos` | `{solicitante, rol: admin, motivo, inicio, duracion_min, equipo_montaje, destinos}` | 201 · 403 · 404 · 422 | No |
| POST | `/v2/conflictos/{id}/resolucion` | `{solicitante, rol: admin, decision}` | 200 · 403 · 404 · 409 · 422 | Sí |

En "¿Idempotente?", el "Sí" de las cancelaciones, el no-show y las aceptaciones significa que repetir el pedido no cambia nada más: la segunda vez responde 409.

**Cómo evitamos el doble cobro:** la primera vez que llega una `Idempotency-Key` se guarda junto con la respuesta en el almacén compartido. Si llega otra vez con el mismo cuerpo, se devuelve la misma respuesta sin volver a cobrar (escenarios 7 y 10). Si llega con otro cuerpo, se responde 422. Además, Pagos le pasa a la pasarela el id de la garantía como clave, así que tampoco se cobra dos veces si el reintento es nuestro.

**¿Por qué hizo falta /v2?** Por la hora. La app vieja manda y espera `"hora": 18`, un número entero que siempre significa una hora completa. Las salas necesitan `"inicio": "18:30"` y `"duracion_min": 90`. Si cambiábamos eso en /v1, la app vieja dejaba de funcionar para la mitad de los estudiantes. Por eso /v1 sigue igual, /v2 usa el formato nuevo y las dos trabajan sobre las mismas reservas (escenario 9).

## Tabla de decisiones

| Decisión | Requerimiento | Alternativa descartada | Qué se rompe sin ella | Clases y métodos |
|---|---|---|---|---|
| Hexagonal | RNF-15 | Seguir con el Facade, que crea todo por su cuenta | Cambiar la base de datos o el SMS obligaría a tocar las reglas | `puertos.py`, `RepositorioEnMemoria`, `RepositorioSQLite` |
| Agregado CalendarioDeRecurso | RF-20, RF-21, RNF-09 | Validar el límite en el caso de uso | Dos teléfonos a la vez terminan en 3 reservas; la cancha completa puede chocar con una mitad | `CalendarioDeRecurso.reservar`, `validar_reserva`, `cancelar` |
| Agregado ListaDeEspera | RF-22 a RF-24 | Ofertas sueltas en una tabla | Dos ofertas abiertas a la vez, o aceptar una oferta vencida | `ListaDeEspera.aceptar`, `ofrecer_al_siguiente`, `vencer_si_corresponde` |
| Agregado Garantia | RF-25 a RF-28 | Guardar la garantía dentro de la reserva | Reservas tocaría la contabilidad de Finanzas; un mensaje repetido devolvería el dinero dos veces | `Garantia.registrar_cobro`, `accion_para` |
| Agregado HistorialDeConducta | RF-34 | Contar los no-shows en el objeto del estudiante en memoria (como en el PSet 2) | Cada servidor llevaría su propia cuenta y nunca se llegaría a 3 | `HistorialDeConducta.registrar_no_show`, `esta_suspendido` |
| Agregado ConflictoDePrioridad | RF-37 | Que el sistema reasigne solo | Se le quitaría la cancha a un estudiante sin revisión | `ConflictoDePrioridad.resolver` |
| Composite | RF-16, RF-17 | Una búsqueda con un `if` por cada tipo de nodo | Agregar alas obligaría a reescribir la búsqueda | `NodoEspacio.buscar_libres`, `Agrupacion`, `CanchaDivisible` |
| Observer | RF-23, RF-24, RNF-11 | Que el calendario llame directo a la caché y a la lista | El dominio dependería de la infraestructura; si avisara antes de cambiar, la caché quedaría con el dato viejo | `CalendarioDeRecurso.suscribir`, `ListaDeEsperaConPlazo.al_liberarse` |
| Caché | RNF-11, RNF-13 | Leer siempre de la base | 240 000 consultas por hora irían directo a la base | `CacheDeDisponibilidad.ocupacion`, `invalidar` |
| Cola | RNF-08, RF-28 | Mandar el aviso dentro del pedido | Si el SMS se cae, el estudiante recibe error aunque su reserva sí se guardó | `ColaEnMemoria`, `TrabajadorDeNotificaciones` |
| Idempotencia | RNF-07 | Confiar en que la app no reintente | Respuesta perdida + reintentos = tres cobros | `InstanciaAPI`, `IdempotenciaCompartida` |
| Versionado | RF-29, RNF-14 | Cambiar el formato en /v1 | La app vieja deja de funcionar | `como_v1`, `como_v2` |
| Balanceo | RNF-10, RNF-13 | Un solo servidor más grande | Si ese servidor cae, se cae todo | `BalanceadorDeCarga.enviar` |
| Clave de partición | RNF-17 | Por estudiante, sede o fecha | No se podría validar el calendario en un solo shard | (no se implementa) |
| Réplicas | RNF-11, RNF-12, RNF-16 | Todo a la base principal | La principal se satura; confirmar con una réplica atrasada da reservas dobles | (no se implementa) |

## Escenarios de la simulación

| # | Qué muestra |
|---|---|
| 1 | La misma búsqueda en campus, edificio, piso y sala da 10, 4, 2 y 1 resultados |
| 2 | Media cancha reservada; la completa se rechaza y nada cambia |
| 3 | La tercera reserva del día se rechaza |
| 4 | La oferta vence, pasa a la segunda persona, que acepta y no recibe "ya no está disponible" |
| 5 | 50 consultas: solo 1 llega a la base; la reserva borra la caché |
| 6 | SMS caído: la reserva se confirma, el aviso espera y otro termina en la cola de fallidos |
| 7 | Se pierden 2 respuestas del cobro: un solo cargo; otro monto con la misma clave da 422 |
| 8 | Cancelación a tiempo con devolución y no-show con retención, por la cola |
| 9 | La app vieja y la nueva leen las reservas de la otra |
| 10 | Un servidor se cae durante el cobro: el reintento va a otro y no se cobra dos veces |
| 11 | El escenario 3 con memoria y con SQLite da la misma salida |
| 12 | Reserva recurrente: una serie completa y otra rechazada por la semana 2 |
| 13 | Bloqueo copiado a dos canchas; la reserva que chocaba se anula y se devuelve la garantía |
| 14 | El capitán pide antes de las 18:00 y el administrador reasigna |
| 15 | Horario por sede: 22:00 no se puede en Campus Norte pero sí en Campus Sur |
| 16 | Tres no-shows en el mes: suspendido 7 días y después puede volver a reservar |