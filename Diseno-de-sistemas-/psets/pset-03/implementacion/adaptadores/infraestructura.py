from dominio.valores import texto_hora
from casos_de_uso.puertos import Reloj, LectorDeOcupacion, ColaDeMensajes, Notificador, PasarelaDePagos, ProveedorNoDisponible, Bitacora
from datetime import date


class BitacoraEnConsola(Bitacora):
    def __init__(self, guardar_en=None):
        self.lineas = guardar_en
        self.silencio = False
        self.detalle_cache = False

    def paso(self, texto):
        if self.silencio:
            return
        print("   " + texto)
        if self.lineas is not None:
            self.lineas.append(texto)


class RelojSimulado(Reloj):
    def __init__(self, fecha, hora):
        horas, minutos = hora.split(":")
        self._segundos = date.fromisoformat(fecha).toordinal() * 86400 + int(horas) * 3600 + int(minutos) * 60
        self._al_avanzar = []

    def ahora(self):
        return self._segundos

    def al_avanzar(self, funcion):
        self._al_avanzar.append(funcion)

    def avanzar(self, segundos):
        self._segundos += segundos
        for funcion in self._al_avanzar:
            funcion()

    def texto(self):
        return self.texto_de(self._segundos)

    def texto_de(self, segundos):
        dia = date.fromordinal(segundos // 86400).isoformat()
        return f"{dia} {texto_hora((segundos % 86400) // 60)}"


class CacheDeDisponibilidad(LectorDeOcupacion):
    def __init__(self, repositorio, reloj, almacen, bitacora, ttl_segundos=30):
        self.repositorio = repositorio
        self.reloj = reloj
        self.datos = almacen.datos.setdefault("cache", {})
        self.bitacora = bitacora
        self.ttl = ttl_segundos

    def ocupacion(self, calendario_id, fecha):
        clave = calendario_id + "|" + fecha
        guardado = self.datos.get(clave)
        if guardado is not None and self.reloj.ahora() < guardado[0]:
            return guardado[1]
        ocupacion = self.repositorio.ocupacion(calendario_id, fecha)
        self.datos[clave] = (self.reloj.ahora() + self.ttl, ocupacion)
        if self.bitacora.detalle_cache:
            self.bitacora.paso(f"[UC-11 · 5b] Caché: fallo en {clave} -> se lee del repositorio y se guarda {self.ttl} s")
        return ocupacion

    def invalidar(self, vista):
        clave = vista.calendario_id + "|" + vista.franja.fecha
        self.datos.pop(clave, None)
        return clave


class ColaEnMemoria(ColaDeMensajes):
    def __init__(self):
        self.colas = {}
        self.muertos = {}
        self._contador = 0

    def publicar(self, cola, mensaje):
        self._contador += 1
        self.colas.setdefault(cola, []).append({"id": self._contador, "intentos": 0, "cuerpo": mensaje})

    def pendientes(self, cola):
        return list(self.colas.get(cola, []))

    def tomar(self, cola):
        pendientes = self.colas.get(cola, [])
        return pendientes[0] if pendientes else None

    def confirmar(self, cola, mensaje):
        self.colas[cola].remove(mensaje)

    def devolver_al_final(self, cola, mensaje):
        self.colas[cola].remove(mensaje)
        self.colas[cola].append(mensaje)

    def mover_a_muertos(self, cola, mensaje):
        self.muertos.setdefault(cola, []).append(mensaje)


class NotificadorSimulado(Notificador):
    def __init__(self, nombre):
        self.nombre = nombre
        self.caido = False
        self.destinos_que_fallan = []
        self.entregados = []

    def enviar(self, destinatario, mensaje):
        if self.caido or destinatario in self.destinos_que_fallan:
            raise ProveedorNoDisponible(f"{self.nombre} no responde")
        self.entregados.append((destinatario, mensaje))


class TrabajadorDeNotificaciones:
    MAX_INTENTOS = 3

    def __init__(self, cola, notificadores_por_sede, bitacora):
        self.cola = cola
        self.notificadores = notificadores_por_sede
        self.bitacora = bitacora

    def ejecutar_ciclo(self):
        for _ in range(len(self.cola.pendientes("notificaciones"))):
            mensaje = self.cola.tomar("notificaciones")
            cuerpo = mensaje["cuerpo"]
            notificador = self.notificadores[cuerpo["sede"]]
            mensaje["intentos"] += 1
            try:
                notificador.enviar(cuerpo["para"], cuerpo["texto"])
                self.cola.confirmar("notificaciones", mensaje)
                self.bitacora.paso(f'''[UC-20 · 3-4] {notificador.nombre} entregó a {cuerpo['para']}: "{cuerpo['texto']}" (intento {mensaje['intentos']}) -> ack''')
            except ProveedorNoDisponible:
                if mensaje["intentos"] >= self.MAX_INTENTOS:
                    self.cola.mover_a_muertos("notificaciones", mensaje)
                    self.cola.confirmar("notificaciones", mensaje)
                    self.bitacora.paso(f"[UC-20 · 3b] Intento {mensaje['intentos']} falló: mensaje {mensaje['id']} pasa a la cola de mensajes muertos -> ack")
                else:
                    self.cola.devolver_al_final("notificaciones", mensaje)
                    self.bitacora.paso(f"[UC-20 · 3a] {notificador.nombre} caído: intento {mensaje['intentos']} falló; el mensaje {mensaje['id']} sigue en la cola (sin ack)")


class ConsumidorDeResultados:
    def __init__(self, cola, servicio_pagos, bitacora):
        self.cola = cola
        self.pagos = servicio_pagos
        self.bitacora = bitacora

    def ejecutar_ciclo(self):
        while True:
            mensaje = self.cola.tomar("resultados_cancelacion")
            if mensaje is None:
                return
            cuerpo = mensaje["cuerpo"]
            self.bitacora.paso(f"[UC-19 · 1] Pagos toma de la cola {{reserva_id: {cuerpo['reserva_id']}, resultado: {cuerpo['resultado']}}}")
            self.pagos.aplicar_resultado(cuerpo["reserva_id"], cuerpo["resultado"])
            self.cola.confirmar("resultados_cancelacion", mensaje)
            self.bitacora.paso("[UC-19 · 6] Mensaje confirmado (ack)")


class PasarelaSimulada(PasarelaDePagos):
    def __init__(self):
        self.cargos = {}
        self.reembolsos = {}
        self.perder_respuestas = 0

    def cobrar(self, clave_idempotencia, pagador_id, monto):
        if clave_idempotencia not in self.cargos:
            cargo_id = "CH-" + str(len(self.cargos) + 1)
            self.cargos[clave_idempotencia] = (cargo_id, pagador_id, monto)
        return self.cargos[clave_idempotencia][0]

    def reembolsar(self, clave_idempotencia, cargo_id, monto):
        if clave_idempotencia not in self.reembolsos:
            self.reembolsos[clave_idempotencia] = (cargo_id, monto)
        return clave_idempotencia

    def cargos_de(self, pagador_id):
        return [c for c in self.cargos.values() if c[1] == pagador_id]