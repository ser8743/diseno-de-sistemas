from adaptadores.almacen_compartido import AlmacenCompartido, BloqueosCompartidos, IdsCompartidos, ConductaCompartida, ConflictosCompartidos, ListasCompartidas, IdempotenciaCompartida, GarantiasEnMemoria
from adaptadores.repositorios import RepositorioEnMemoria, RepositorioSQLite
from adaptadores.infraestructura import BitacoraEnConsola, RelojSimulado, CacheDeDisponibilidad, ColaEnMemoria, NotificadorSimulado, TrabajadorDeNotificaciones, ConsumidorDeResultados, PasarelaSimulada
from adaptadores.catalogo import CatalogoEnMemoria
from adaptadores.api import InstanciaAPI, BalanceadorDeCarga, Solicitud, ConexionPerdida
from casos_de_uso.reservas import ServicioDeReservas
from casos_de_uso.lista_espera_con_plazo import ListaDeEsperaConPlazo
from casos_de_uso.pagos import ServicioDePagos

MARTES = "2026-03-03"
LUNES = "2026-03-02"


class Sistema:
    pass


def construir_sistema(tipo_repositorio="memoria", lineas=None):
    s = Sistema()
    s.bitacora = BitacoraEnConsola(lineas)
    s.almacen = AlmacenCompartido()
    s.repositorio = RepositorioEnMemoria() if tipo_repositorio == "memoria" else RepositorioSQLite()
    s.reloj = RelojSimulado(LUNES, "07:00")
    s.cola = ColaEnMemoria()
    s.catalogo = CatalogoEnMemoria()
    s.pasarela = PasarelaSimulada()
    s.garantias = GarantiasEnMemoria()

    def crear_servicios():
        b = s.bitacora
        cache = CacheDeDisponibilidad(s.repositorio, s.reloj, s.almacen, b, ttl_segundos=30)
        reservas = ServicioDeReservas(s.repositorio, cache, s.catalogo, s.reloj, s.cola, BloqueosCompartidos(s.almacen), IdsCompartidos(s.almacen), ConductaCompartida(s.almacen), ConflictosCompartidos(s.almacen), b)
        lista = ListaDeEsperaConPlazo(ListasCompartidas(s.almacen), reservas, s.reloj, IdsCompartidos(s.almacen), b)

        def registrar_ocupada(v):
            if v.estado == "BLOQUEADA":
                b.paso(f"[UC-22 · 5] Calendario: {v.id} BLOQUEADA (anula lo que choque); avisa 'ocupada'")
            else:
                b.paso(f"[UC-12 · 7] Calendario: {v.id} registrada como {v.estado}; avisa 'ocupada'")

        def cache_ocupada(v):
            paso = "UC-22 · 5" if v.estado == "BLOQUEADA" else "UC-12 · 8"
            b.paso(f"[{paso}] Caché invalidada: {cache.invalidar(v)}")

        reservas.suscribir("ocupada", registrar_ocupada)
        reservas.suscribir("ocupada", cache_ocupada)
        reservas.suscribir("ocupada", lista.al_ocuparse)
        reservas.suscribir("liberada", lambda v: b.paso(f"[UC-14 · 5] Calendario: {v.id} pasa a CANCELADA; avisa 'liberada'"))
        reservas.suscribir("liberada", lambda v: b.paso(f"[UC-14 · 6] Caché invalidada: {cache.invalidar(v)}"))
        reservas.suscribir("liberada", lista.al_liberarse)

        pagos = ServicioDePagos(s.garantias, s.pasarela, b)
        return reservas, lista, pagos

    s.instancias = []
    for numero in (1, 2, 3):
        reservas, lista, pagos = crear_servicios()
        s.instancias.append(InstanciaAPI(f"api-{numero}", reservas, lista, pagos, IdempotenciaCompartida(s.almacen), s.bitacora))
    s.balanceador = BalanceadorDeCarga(s.instancias, s.bitacora)

    s.correo_norte = NotificadorSimulado("Correo Campus Norte")
    s.sms_sur = NotificadorSimulado("SMS Campus Sur")
    s.trabajador = TrabajadorDeNotificaciones(s.cola, {"norte": s.correo_norte, "sur": s.sms_sur}, s.bitacora)

    reservas_del_trabajador, lista_del_trabajador, pagos_del_trabajador = crear_servicios()
    s.consumidor_pagos = ConsumidorDeResultados(s.cola, pagos_del_trabajador, s.bitacora)

    def programador():
        lista_del_trabajador.vencer_ofertas()
    s.reloj.al_avanzar(programador)
    return s


def enviar(s, metodo, ruta, cuerpo=None, clave=None, uc="", reintentos=0):
    cabeceras = {"Idempotency-Key": clave} if clave else {}
    texto_clave = f"  [Idempotency-Key: {clave}]" if clave else ""
    etiqueta = f"[{uc} · 1] " if uc else ""
    intento = 0
    while True:
        intento += 1
        s.bitacora.paso(f"{etiqueta}App -> {metodo} {ruta} {cuerpo or ''}{texto_clave}" + (f"  (reintento {intento - 1})" if intento > 1 else ""))
        try:
            respuesta = s.balanceador.enviar(Solicitud(metodo, ruta, cuerpo or {}, cabeceras), uc)
            s.bitacora.paso(f"App <- {respuesta.codigo} {respuesta.cuerpo}")
            return respuesta
        except ConexionPerdida as error:
            s.bitacora.paso(f"App: no llegó respuesta ({error})")
            if intento > reintentos:
                return None


def titulo(texto):
    print()
    print("=" * 100)
    print(texto)
    print("=" * 100)


def subtitulo(texto):
    print(f"\n-- {texto}")


def v2_reserva(estudiante, recurso, fecha, inicio, duracion=60, rol="estudiante"):
    return {"estudiante": estudiante, "rol": rol, "recurso": recurso, "fecha": fecha, "inicio": inicio, "duracion_min": duracion}


def escenario_1():
    titulo("ESCENARIO 1 · La misma búsqueda (martes 18:00-19:00) a cuatro niveles del árbol")
    s = construir_sistema()
    subtitulo("Preparación (silenciosa): sala-201, cancha-2 y proyector-101 ya están reservados de 18:00 a 19:00")
    s.bitacora.silencio = True
    enviar(s, "POST", "/v2/reservas", v2_reserva("e-ana", "sala-201", MARTES, "18:00"))
    enviar(s, "POST", "/v2/reservas", v2_reserva("e-dani", "cancha-2", MARTES, "18:00", rol="capitan"))
    enviar(s, "POST", "/v2/reservas", v2_reserva("e-beto", "proyector-101", MARTES, "18:00"))
    s.bitacora.silencio = False
    for nodo in ("campus-norte", "biblioteca", "biblioteca-p2", "sala-101"):
        subtitulo(f"Búsqueda en '{nodo}'")
        respuesta = enviar(s, "GET", "/v2/disponibilidad", {"nodo": nodo, "fecha": MARTES, "inicio": "18:00", "duracion_min": 60}, uc="UC-11")
        s.bitacora.paso(f"[UC-11 · 6] {len(respuesta.cuerpo['libres'])} recurso(s) libre(s) en '{nodo}'")
    subtitulo("Misma búsqueda en un nodo que no existe")
    enviar(s, "GET", "/v2/disponibilidad", {"nodo": "biblioteca-ala-este", "fecha": MARTES, "inicio": "18:00", "duracion_min": 60}, uc="UC-11")


def escenario_2():
    titulo("ESCENARIO 2 · Media cancha principal y luego la cancha completa (todo o nada)")
    s = construir_sistema()
    subtitulo("e-luis reserva la mitad A de la cancha principal, martes 18:00")
    r = enviar(s, "POST", "/v2/reservas", v2_reserva("e-luis", "cancha-principal-A", MARTES, "18:00"), clave="res-luis-1", uc="UC-12")
    subtitulo("e-luis paga la garantía (UC-12 paso 11 incluye UC-13)")
    enviar(s, "POST", "/v2/pagos", {"reserva_id": r.cuerpo["id"], "pagador": "e-luis", "monto_centavos": 500}, clave="pago-luis-1", uc="UC-13")
    subtitulo("e-maria intenta la cancha principal COMPLETA a la misma hora")
    enviar(s, "POST", "/v2/reservas", v2_reserva("e-maria", "cancha-principal", MARTES, "18:00"), clave="res-maria-1", uc="UC-12")
    subtitulo("Comprobación: nada cambió para e-maria y la mitad B sigue libre")
    enviar(s, "GET", "/v2/estudiantes/e-maria/reservas")
    enviar(s, "GET", "/v2/disponibilidad", {"nodo": "cancha-principal", "fecha": MARTES, "inicio": "18:00", "duracion_min": 60}, uc="UC-11")


def escenario_3(s):
    subtitulo("e-ana reserva la sala 101 dos veces el martes desde dos teléfonos")
    enviar(s, "POST", "/v2/reservas", v2_reserva("e-ana", "sala-101", MARTES, "09:00"), clave="tel1-a", uc="UC-12")
    enviar(s, "POST", "/v2/reservas", v2_reserva("e-ana", "sala-101", MARTES, "10:00", 90), clave="tel2-a", uc="UC-12")
    subtitulo("Tercera reserva en el mismo recurso el mismo día (otra franja libre)")
    enviar(s, "POST", "/v2/reservas", v2_reserva("e-ana", "sala-101", MARTES, "14:00", 30), clave="tel1-b", uc="UC-12")
    subtitulo("Comprobación: e-ana sigue con 2 reservas y la franja de las 14:00 sigue libre")
    enviar(s, "GET", "/v2/estudiantes/e-ana/reservas")
    enviar(s, "GET", "/v2/disponibilidad", {"nodo": "sala-101", "fecha": MARTES, "inicio": "14:00", "duracion_min": 30}, uc="UC-11")


def escenario_4():
    titulo("ESCENARIO 4 · Cancelación con dos personas en la lista de espera; la primera deja vencer la oferta")
    s = construir_sistema()
    subtitulo("e-ana reserva la sala 201, martes 18:00-19:00")
    r = enviar(s, "POST", "/v2/reservas", v2_reserva("e-ana", "sala-201", MARTES, "18:00"), clave="k-ana", uc="UC-12")
    for estudiante in ("e-beto", "e-carla"):
        subtitulo(f"{estudiante} se une a la lista de espera de esa franja")
        enviar(s, "POST", "/v2/lista-espera", {"estudiante": estudiante, "recurso": "sala-201", "fecha": MARTES, "inicio": "18:00", "duracion_min": 60}, uc="UC-15")
    subtitulo("e-ana cancela con tiempo")
    enviar(s, "POST", f"/v2/reservas/{r.cuerpo['id']}/cancelacion", {"solicitante": "e-ana"}, uc="UC-14")
    subtitulo("UC-14 paso 11 (después): el trabajador entrega los avisos")
    s.trabajador.ejecutar_ciclo()
    subtitulo("Pasan 16 minutos simulados sin que e-beto acepte")
    s.reloj.avanzar(16 * 60)
    subtitulo("e-beto intenta aceptar tarde")
    enviar(s, "POST", "/v2/ofertas/O-0001/aceptacion", {"estudiante": "e-beto"}, uc="UC-16")
    subtitulo("e-carla acepta su oferta a tiempo")
    enviar(s, "POST", "/v2/ofertas/O-0002/aceptacion", {"estudiante": "e-carla"}, uc="UC-16")
    subtitulo("El trabajador entrega los avisos pendientes")
    s.trabajador.ejecutar_ciclo()
    recibidos = [texto for (para, texto) in s.correo_norte.entregados if para == "e-carla"]
    s.bitacora.paso(f"Avisos que recibió e-carla: {recibidos}")
    s.bitacora.paso("¿e-carla recibió 'ya no está disponible'? " + ("SÍ (error)" if any(("ya no está disponible" in t for t in recibidos)) else "No"))

    subtitulo("Caso extra: alguien reserva directamente antes de que el titular acepte")
    enviar(s, "POST", "/v2/lista-espera", {"estudiante": "e-dani", "recurso": "sala-201", "fecha": MARTES, "inicio": "18:00", "duracion_min": 60}, uc="UC-15")
    enviar(s, "POST", "/v2/reservas/R-0002/cancelacion", {"solicitante": "e-carla"}, uc="UC-14")
    enviar(s, "POST", "/v2/reservas", v2_reserva("e-eva", "sala-201", MARTES, "18:00"), clave="k-eva", uc="UC-12")


def escenario_5():
    titulo("ESCENARIO 5 · 50 consultas iguales, caché cache-aside e invalidación por evento")
    s = construir_sistema()
    consulta = {"nodo": "sala-102", "fecha": MARTES, "inicio": "18:00", "duracion_min": 60}
    s.bitacora.detalle_cache = True
    subtitulo("Consulta 1 (se muestra completa)")
    enviar(s, "GET", "/v2/disponibilidad", consulta, uc="UC-11")
    subtitulo("Consultas 2 a 50 (sin imprimir cada una)")
    s.bitacora.silencio = True
    for _ in range(49):
        ultima = enviar(s, "GET", "/v2/disponibilidad", consulta, uc="UC-11")
    s.bitacora.silencio = False
    s.bitacora.paso(f"50 consultas atendidas por 3 instancias; última respuesta: {ultima.cuerpo}")
    s.bitacora.paso(f"Lecturas que llegaron al repositorio: {s.repositorio.lecturas_de_ocupacion} (las otras 49 fueron aciertos de la caché compartida)")
    subtitulo("Una reserva de la sala 102 a esa hora invalida la caché")
    enviar(s, "POST", "/v2/reservas", v2_reserva("e-ana", "sala-102", MARTES, "18:00"), clave="k5", uc="UC-12")
    subtitulo("La consulta siguiente ya devuelve el dato actualizado")
    enviar(s, "GET", "/v2/disponibilidad", consulta, uc="UC-11")
    s.bitacora.paso(f"Lecturas al repositorio: {s.repositorio.lecturas_de_ocupacion}")
    subtitulo("Además, el TTL: 31 segundos después la entrada vence aunque nadie la invalide")
    s.reloj.avanzar(31)
    enviar(s, "GET", "/v2/disponibilidad", consulta, uc="UC-11")
    s.bitacora.paso(f"Lecturas al repositorio: {s.repositorio.lecturas_de_ocupacion}")


def escenario_6():
    titulo("ESCENARIO 6 · Proveedor de SMS de Campus Sur caído: la reserva se confirma igual")
    s = construir_sistema()
    s.sms_sur.caido = True
    s.bitacora.paso("!! El proveedor 'SMS Campus Sur' está caído")
    subtitulo("Un capitán reserva la cancha Sur 1 (equipo oficial, sin garantía)")
    enviar(s, "POST", "/v2/reservas", v2_reserva("e-sofi", "cancha-sur-1", MARTES, "18:00", rol="capitan"), clave="k6a", uc="UC-12")
    subtitulo("El trabajador intenta entregar el aviso")
    s.trabajador.ejecutar_ciclo()
    s.bitacora.paso(f"Mensajes esperando en la cola: {len(s.cola.pendientes('notificaciones'))}")
    subtitulo("El proveedor vuelve y el trabajador corre otra vez")
    s.sms_sur.caido = False
    s.trabajador.ejecutar_ciclo()
    subtitulo("Otro aviso, para un número que el proveedor nunca logra entregar")
    s.sms_sur.destinos_que_fallan.append("e-tomas")
    enviar(s, "POST", "/v2/reservas", v2_reserva("e-tomas", "cancha-sur-1", MARTES, "19:00", rol="capitan"), clave="k6b", uc="UC-12")
    for ciclo in (1, 2, 3):
        subtitulo(f"Ciclo {ciclo} del trabajador")
        s.trabajador.ejecutar_ciclo()
    muertos = s.cola.muertos.get("notificaciones", [])
    s.bitacora.paso(f"Cola de mensajes muertos: {[(m['id'], m['cuerpo']['para'], m['intentos']) for m in muertos]}")
    s.bitacora.paso(f"Pendientes en la cola: {len(s.cola.pendientes('notificaciones'))}  (ningún aviso se perdió)")


def escenario_7():
    titulo("ESCENARIO 7 · Cobro de garantía cuya respuesta se pierde dos veces en la red")
    s = construir_sistema()
    subtitulo("e-luis reserva la cancha 2 (queda pendiente de garantía)")
    r = enviar(s, "POST", "/v2/reservas", v2_reserva("e-luis", "cancha-2", MARTES, "18:00"), clave="k7", uc="UC-12")
    subtitulo("La app cobra la garantía; la red pierde las dos primeras respuestas y la app reintenta")
    s.balanceador.respuestas_a_perder = 2
    cuerpo = {"reserva_id": r.cuerpo["id"], "pagador": "e-luis", "monto_centavos": 500}
    enviar(s, "POST", "/v2/pagos", cuerpo, clave="pago-luis-7", uc="UC-13", reintentos=2)
    s.bitacora.paso(f"Cargos en la tarjeta de e-luis: {len(s.pasarela.cargos_de('e-luis'))}")
    subtitulo("La misma clave con otro monto")
    otro = {"reserva_id": r.cuerpo["id"], "pagador": "e-luis", "monto_centavos": 700}
    enviar(s, "POST", "/v2/pagos", otro, clave="pago-luis-7", uc="UC-13")
    s.bitacora.paso(f"Cargos en la tarjeta de e-luis: {len(s.pasarela.cargos_de('e-luis'))}")


def escenario_8():
    titulo("ESCENARIO 8 · Cancelación a tiempo (reembolso) y no-show (retención), comunicados a Pagos por cola")
    s = construir_sistema()
    subtitulo("e-luis reserva la cancha 2 el martes 18:00 y paga la garantía")
    r1 = enviar(s, "POST", "/v2/reservas", v2_reserva("e-luis", "cancha-2", MARTES, "18:00"), clave="k8a", uc="UC-12")
    enviar(s, "POST", "/v2/pagos", {"reserva_id": r1.cuerpo["id"], "pagador": "e-luis", "monto_centavos": 500}, clave="p8a", uc="UC-13")
    subtitulo("e-maria reserva la mitad B HOY a las 08:00 y paga la garantía")
    r2 = enviar(s, "POST", "/v2/reservas", v2_reserva("e-maria", "cancha-principal-B", LUNES, "08:00"), clave="k8b", uc="UC-12")
    enviar(s, "POST", "/v2/pagos", {"reserva_id": r2.cuerpo["id"], "pagador": "e-maria", "monto_centavos": 500}, clave="p8b", uc="UC-13")
    subtitulo("e-luis cancela con más de 2 horas de anticipación")
    enviar(s, "POST", f"/v2/reservas/{r1.cuerpo['id']}/cancelacion", {"solicitante": "e-luis"}, uc="UC-14")
    subtitulo("UC-14 paso 12 (después): Pagos consume la cola")
    s.consumidor_pagos.ejecutar_ciclo()
    subtitulo("Son las 09:10; e-maria nunca llegó. El administrador registra el no-show")
    s.reloj.avanzar(2 * 3600 + 10 * 60)
    enviar(s, "POST", f"/v2/reservas/{r2.cuerpo['id']}/no-show", {"solicitante": "admin-1", "rol": "admin"}, uc="UC-18")
    subtitulo("UC-18 paso 8 (después): Pagos consume la cola")
    s.consumidor_pagos.ejecutar_ciclo()
    subtitulo("El mismo mensaje llega dos veces (entrega al-menos-una-vez): Pagos no lo aplica otra vez")
    s.cola.publicar("resultados_cancelacion", {"reserva_id": r2.cuerpo["id"], "resultado": "no_show"})
    s.consumidor_pagos.ejecutar_ciclo()
    s.bitacora.paso(f"Reembolsos hechos por la pasarela: {len(s.pasarela.reembolsos)}")


def escenario_9():
    titulo("ESCENARIO 9 · App vieja (/v1) y app nueva (/v2) sobre las mismas reservas")
    s = construir_sistema()
    subtitulo("App vieja: un capitán reserva la cancha 2 con \"hora\": 18")
    r1 = enviar(s, "POST", "/v1/reservas", {"estudiante": "e-pedro", "rol": "capitan", "recurso": "cancha-2", "fecha": MARTES, "hora": 18}, uc="UC-12")
    subtitulo("App nueva: 90 minutos en la sala 202 desde las 18:30")
    r2 = enviar(s, "POST", "/v2/reservas", v2_reserva("e-ana", "sala-202", MARTES, "18:30", 90), clave="k9", uc="UC-12")
    subtitulo("Cada versión lee la reserva de la otra en su propio formato")
    enviar(s, "GET", f"/v2/reservas/{r1.cuerpo['id']}")
    enviar(s, "GET", f"/v1/reservas/{r2.cuerpo['id']}")


def escenario_10():
    titulo("ESCENARIO 10 · Una instancia se cae mientras se reintenta un cobro")
    s = construir_sistema()
    subtitulo("e-luis reserva la cancha 2 (pendiente de garantía)")
    r = enviar(s, "POST", "/v2/reservas", v2_reserva("e-luis", "cancha-2", MARTES, "18:00"), clave="k10", uc="UC-12")
    proxima = s.instancias[s.balanceador._siguiente % len(s.instancias)]
    proxima.caer_al_responder = True
    s.bitacora.paso(f"!! {proxima.nombre} va a caerse en la próxima solicitud que atienda")
    subtitulo("La app cobra la garantía y reintenta si no recibe respuesta")
    enviar(s, "POST", "/v2/pagos", {"reserva_id": r.cuerpo["id"], "pagador": "e-luis", "monto_centavos": 500}, clave="pago-luis-10", uc="UC-13", reintentos=2)
    s.bitacora.paso(f"Cargos en la tarjeta de e-luis: {len(s.pasarela.cargos_de('e-luis'))}")
    s.bitacora.paso(f"Instancias sanas: {[i.nombre for i in s.instancias if i.salud()]}")


def escenario_11():
    titulo("ESCENARIO 11 · El escenario 3 con el repositorio en memoria y con SQLite")
    salidas = {}
    for tipo in ("memoria", "sqlite"):
        subtitulo(f"Repositorio: {tipo}")
        lineas = []
        escenario_3(construir_sistema(tipo, lineas))
        salidas[tipo] = lineas
    print()
    iguales = salidas["memoria"] == salidas["sqlite"]
    print(f"   ¿Misma salida con los dos repositorios? {('Sí' if iguales else 'NO')} ({len(salidas['memoria'])} líneas comparadas)")


def escenario_12():
    titulo("ESCENARIO 12 (PSet 2) · Reserva recurrente con Builder: serie completa y serie rechazada")
    s = construir_sistema()
    subtitulo("El capitán Marco reserva la cancha 2 los lunes 17:00, 3 semanas, con balones y chalecos")
    enviar(s, "POST", "/v2/reservas-recurrentes", {"estudiante": "c-marco", "rol": "capitan", "recurso": "cancha-2", "fecha_inicio": "2026-03-09", "inicio": "17:00", "duracion_min": 60, "semanas": 3, "equipo_prestado": ["balones", "chalecos"], "notas": "Entrenamiento oficial Halcones FC"}, clave="rec-marco", uc="UC-21")
    subtitulo("La capitana Sofía ya tiene la cancha 2 el lunes 23 de marzo a las 19:00")
    s.bitacora.silencio = True
    enviar(s, "POST", "/v2/reservas", v2_reserva("c-sofia", "cancha-2", "2026-03-23", "19:00", rol="capitan"), clave="sofia-23")
    s.bitacora.silencio = False
    subtitulo("Luis pide la cancha 2 los lunes 19:00 desde el 16 de marzo, 3 semanas (la semana 2 choca)")
    enviar(s, "POST", "/v2/reservas-recurrentes", {"estudiante": "c-luis", "rol": "capitan", "recurso": "cancha-2", "fecha_inicio": "2026-03-16", "inicio": "19:00", "duracion_min": 60, "semanas": 3}, clave="rec-luis", uc="UC-21")
    subtitulo("Comprobación: no se registró ninguna semana de Luis")
    enviar(s, "GET", "/v2/estudiantes/c-luis/reservas")
    subtitulo("Una serie de 9 semanas (el Builder solo acepta de 2 a 8)")
    enviar(s, "POST", "/v2/reservas-recurrentes", {"estudiante": "c-luis", "rol": "capitan", "recurso": "cancha-2", "fecha_inicio": "2026-03-16", "inicio": "15:00", "duracion_min": 60, "semanas": 9}, clave="rec-luis-9", uc="UC-21")


def escenario_13():
    titulo("ESCENARIO 13 (PSet 2) · Bloqueo con Prototype en dos canchas; una reserva se anula y se reembolsa")
    s = construir_sistema()
    subtitulo("e-luis reserva la mitad A de la cancha principal el sábado 14 de marzo 10:00 y paga la garantía")
    s.bitacora.silencio = True
    r = enviar(s, "POST", "/v2/reservas", v2_reserva("e-luis", "cancha-principal-A", "2026-03-14", "10:00"), clave="k13")
    enviar(s, "POST", "/v2/pagos", {"reserva_id": r.cuerpo["id"], "pagador": "e-luis", "monto_centavos": 500}, clave="p13")
    s.bitacora.silencio = False
    s.bitacora.paso(f"(preparación) {r.cuerpo['id']} de e-luis CONFIRMADA con garantía cobrada")
    subtitulo("El administrador bloquea ambas canchas de 09:00 a 12:00 por el torneo intercampus")
    enviar(s, "POST", "/v2/bloqueos", {"solicitante": "admin-carla", "rol": "admin", "motivo": "Torneo intercampus", "inicio": "09:00", "duracion_min": 180, "equipo_montaje": ["mallas", "marcadores"], "destinos": [{"recurso": "cancha-principal", "fecha": "2026-03-14"}, {"recurso": "cancha-sur-1", "fecha": "2026-03-14"}]}, uc="UC-22")
    subtitulo("Pagos consume la cola: la anulación reembolsa la garantía")
    s.consumidor_pagos.ejecutar_ciclo()
    subtitulo("Nadie puede reservar dentro del bloqueo")
    enviar(s, "POST", "/v2/reservas", v2_reserva("c-sofia", "cancha-sur-1", "2026-03-14", "11:00", rol="capitan"), clave="k13b", uc="UC-12")

    subtitulo("Prueba del clon (en el dominio, fuera de la API): cambiar un clon no cambia la plantilla")
    from dominio.bloqueo import PlantillaDeBloqueo
    plantilla = PlantillaDeBloqueo("Torneo intercampus", 9 * 60, 180, ["mallas", "marcadores"])
    clon_1 = plantilla.clonar("B-x1", "cancha-principal", "2026-03-14")
    clon_2 = plantilla.clonar("B-x2", "cancha-sur-1", "2026-03-14")
    clon_1.equipo_montaje.append("tarima")
    print(f"   Equipo del clon 1      = {clon_1.equipo_montaje}")
    print(f"   Equipo del clon 2      = {clon_2.equipo_montaje}")
    print(f"   Equipo de la plantilla = {plantilla.equipo_montaje} (no cambió: deepcopy)")


def escenario_14():
    titulo("ESCENARIO 14 (PSet 1 y 2) · Conflicto de prioridad: el capitán antes de las 18:00")
    s = construir_sistema()
    subtitulo("e-ana reserva la cancha 2 el martes 10:00 y paga la garantía")
    r = enviar(s, "POST", "/v2/reservas", v2_reserva("e-ana", "cancha-2", MARTES, "10:00"), clave="k14", uc="UC-12")
    s.bitacora.silencio = True
    enviar(s, "POST", "/v2/pagos", {"reserva_id": r.cuerpo["id"], "pagador": "e-ana", "monto_centavos": 500}, clave="p14")
    s.bitacora.silencio = False
    subtitulo("El capitán Marco pide la misma franja (tiene prioridad antes de las 18:00)")
    c = enviar(s, "POST", "/v2/reservas", v2_reserva("c-marco", "cancha-2", MARTES, "10:00", rol="capitan"), clave="k14b", uc="UC-12")
    subtitulo("El administrador decide reasignar")
    enviar(s, "POST", f"/v2/conflictos/{c.cuerpo['conflicto']}/resolucion", {"solicitante": "admin-carla", "rol": "admin", "decision": "reasignar"}, uc="UC-23")
    subtitulo("Pagos consume la cola: e-ana recibe el reembolso de su garantía")
    s.consumidor_pagos.ejecutar_ciclo()
    subtitulo("La capitana Sofía tiene la cancha 2 a las 19:00; después de las 18:00 nadie tiene prioridad")
    s.bitacora.silencio = True
    enviar(s, "POST", "/v2/reservas", v2_reserva("c-sofia", "cancha-2", MARTES, "19:00", rol="capitan"), clave="k14c")
    s.bitacora.silencio = False
    enviar(s, "POST", "/v2/reservas", v2_reserva("c-marco", "cancha-2", MARTES, "19:00", rol="capitan"), clave="k14d", uc="UC-12")


def escenario_15():
    titulo("ESCENARIO 15 (PSet 2) · Horario permitido por sede: Campus Norte 6-22, Campus Sur 7-23")
    s = construir_sistema()
    subtitulo("Cancha 2 (Campus Norte) a las 22:00")
    enviar(s, "POST", "/v2/reservas", v2_reserva("c-marco", "cancha-2", MARTES, "22:00", rol="capitan"), clave="k15a", uc="UC-12")
    subtitulo("Cancha Sur 1 (Campus Sur) a las 22:00")
    enviar(s, "POST", "/v2/reservas", v2_reserva("c-sofia", "cancha-sur-1", MARTES, "22:00", rol="capitan"), clave="k15b", uc="UC-12")


def escenario_16():
    titulo("ESCENARIO 16 (PSet 2) · Tres no-shows en el mismo mes: suspensión de 7 días")
    s = construir_sistema()
    for numero, fecha in enumerate(("2026-03-02", "2026-03-03", "2026-03-04"), start=1):
        subtitulo(f"No-show {numero}: e-luis reserva la sala 102 el {fecha} 20:00 y cancela a las 19:30")
        s.bitacora.silencio = True
        r = enviar(s, "POST", "/v2/reservas", v2_reserva("e-luis", "sala-102", fecha, "20:00"), clave="k16-" + fecha)
        s.bitacora.silencio = False
        if numero == 1:
            s.reloj.avanzar(12 * 3600 + 30 * 60)
        else:
            s.reloj.avanzar(24 * 3600)
        enviar(s, "POST", f"/v2/reservas/{r.cuerpo['id']}/cancelacion", {"solicitante": "e-luis"}, uc="UC-14")
    subtitulo("e-luis intenta reservar otra vez")
    enviar(s, "POST", "/v2/reservas", v2_reserva("e-luis", "sala-201", "2026-03-06", "10:00"), clave="k16b", uc="UC-12")
    subtitulo("Pasan 8 días: la suspensión terminó")
    s.reloj.avanzar(8 * 86400)
    enviar(s, "POST", "/v2/reservas", v2_reserva("e-luis", "sala-201", "2026-03-13", "10:00"), clave="k16c", uc="UC-12")


def main():
    print("ReservaU v3 · simulación (3 instancias de la API detrás de un balanceador)")
    escenario_1()
    escenario_2()
    titulo("ESCENARIO 3 · Tercera reserva del mismo estudiante en el mismo recurso el mismo día")
    escenario_3(construir_sistema())
    escenario_4()
    escenario_5()
    escenario_6()
    escenario_7()
    escenario_8()
    escenario_9()
    escenario_10()
    escenario_11()
    escenario_12()
    escenario_13()
    escenario_14()
    escenario_15()
    escenario_16()
    print("\nSimulación terminada sin errores.")


if __name__ == "__main__":
    main()