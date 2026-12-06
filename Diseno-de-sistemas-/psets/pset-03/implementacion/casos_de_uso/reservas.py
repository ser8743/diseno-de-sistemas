from dominio.valores import FranjaHoraria, ValorInvalido, minutos_desde_texto
from dominio.calendario import ReservaRechazada, franja_libre, BLOQUEADA
from dominio.politicas import politica_para
from dominio.garantia import MONTO_GARANTIA
from dominio.recurrente import ConstructorDeSerie
from dominio.bloqueo import PlantillaDeBloqueo
from dominio.conflicto import ConflictoDePrioridad, ConflictoInvalido, tiene_prioridad


class SolicitudRechazada(Exception):
    def __init__(self, motivo, codigo_http):
        super().__init__(motivo)
        self.motivo = motivo
        self.codigo_http = codigo_http


class ConflictoDerivado(Exception):
    def __init__(self, conflicto_id):
        super().__init__(conflicto_id)
        self.conflicto_id = conflicto_id


class ServicioDeReservas:
    def __init__(self, repositorio, lector_ocupacion, catalogo, reloj, cola, bloqueos, ids, conducta, conflictos, bitacora):
        self.repositorio = repositorio
        self.lector = lector_ocupacion
        self.catalogo = catalogo
        self.reloj = reloj
        self.cola = cola
        self.bloqueos = bloqueos
        self.ids = ids
        self.conducta = conducta
        self.conflictos = conflictos
        self.bitacora = bitacora
        self._suscripciones = []

    def suscribir(self, evento, funcion):
        self._suscripciones.append((evento, funcion))

    def _cargar_calendario(self, calendario_id, fecha):
        calendario = self.repositorio.obtener_calendario(calendario_id, fecha)
        for evento, funcion in self._suscripciones:
            calendario.suscribir(evento, funcion)
        return calendario

    def _recurso(self, codigo):
        recurso = self.catalogo.recurso(codigo)
        if recurso is None:
            raise SolicitudRechazada(f"el recurso {codigo} no existe", 404)
        return recurso

    def buscar_disponibles(self, codigo_nodo, franja):
        nodo = self.catalogo.nodo(codigo_nodo)
        if nodo is None:
            raise SolicitudRechazada(f"el nodo {codigo_nodo} no existe", 404)
        self.bitacora.paso(f"[UC-11 · 4] Nodo ubicado en el árbol: {nodo.nombre}")

        def esta_libre(calendario_id, partes, franja_buscada):
            ocupacion = self.lector.ocupacion(calendario_id, franja_buscada.fecha)
            return franja_libre(ocupacion, franja_buscada, partes)

        self.bitacora.paso(f"[UC-11 · 5] {nodo.nombre} recorre sus hijos y cada recurso consulta su ocupación")
        return nodo.buscar_libres(franja, esta_libre)

    def reservar(self, estudiante_id, rol, codigo_recurso, franja, avisar=True):
        recurso = self._recurso(codigo_recurso)
        try:
            recurso.validar_franja(franja)
        except ValorInvalido as error:
            raise SolicitudRechazada(str(error), 422)
        self.bitacora.paso(f"[UC-12 · 4] Franja {franja.texto()} válida para {recurso.nombre}")

        self._verificar_no_suspendido(estudiante_id, "UC-12")

        requiere_garantia = recurso.tipo == "cancha" and rol == "estudiante"
        with self.bloqueos.bloquear(recurso.calendario_id + "|" + franja.fecha):
            calendario = self._cargar_calendario(recurso.calendario_id, franja.fecha)
            self.bitacora.paso(f"[UC-12 · 6] Calendario {recurso.calendario_id} {franja.fecha} bloqueado y leído de la base primaria (versión {calendario.version})")
            reserva_id = self.ids.siguiente("R")
            try:
                vista = calendario.reservar(reserva_id, codigo_recurso, estudiante_id, rol, franja, recurso.partes, requiere_garantia)
            except ReservaRechazada as error:
                if not calendario.esta_libre(franja, recurso.partes):
                    self._derivar_si_hay_prioridad(calendario, estudiante_id, rol, codigo_recurso, franja, recurso.partes)
                self.bitacora.paso(f"[UC-12 · 7a] El calendario rechaza: {error.motivo} (no cambió nada)")
                raise SolicitudRechazada(error.motivo, error.codigo_http)
            self.repositorio.guardar(calendario)
            self.bitacora.paso(f"[UC-12 · 9] Calendario guardado (versión {calendario.version}); bloqueo liberado")

        if vista.requiere_garantia:
            self.bitacora.paso(f"[UC-12 · 10] {vista.id} queda PENDIENTE_GARANTIA: falta cobrar {MONTO_GARANTIA.texto()}")
        else:
            self.bitacora.paso(f"[UC-12 · 10a] {vista.id} CONFIRMADA sin garantía (rol {rol}, {recurso.tipo})")
            if avisar:
                self._encolar_aviso(vista.estudiante_id, recurso.sede, f"Reserva {vista.id} confirmada: {recurso.nombre}, {franja.texto()}")
        return vista

    def confirmar_garantia_pagada(self, reserva_id):
        ubicacion = self.repositorio.ubicar_reserva(reserva_id)
        if ubicacion is None:
            raise SolicitudRechazada("la reserva no existe", 404)
        calendario_id, fecha = ubicacion
        with self.bloqueos.bloquear(calendario_id + "|" + fecha):
            calendario = self._cargar_calendario(calendario_id, fecha)
            try:
                vista = calendario.confirmar_garantia(reserva_id)
            except ReservaRechazada as error:
                raise SolicitudRechazada(error.motivo, error.codigo_http)
            self.repositorio.guardar(calendario)
        recurso = self._recurso(vista.codigo_recurso)
        self.bitacora.paso(f"[UC-13 · 7] Reservas confirma {reserva_id} (CONFIRMADA) y encola el aviso")
        self._encolar_aviso(vista.estudiante_id, recurso.sede, f"Reserva {vista.id} confirmada: {recurso.nombre}, {vista.franja.texto()}")
        return vista

    def cancelar(self, reserva_id, solicitante_id, rol_solicitante):
        ubicacion = self.repositorio.ubicar_reserva(reserva_id)
        if ubicacion is None:
            raise SolicitudRechazada("la reserva no existe", 404)
        calendario_id, fecha = ubicacion
        with self.bloqueos.bloquear(calendario_id + "|" + fecha):
            calendario = self._cargar_calendario(calendario_id, fecha)
            actual = calendario.reserva(reserva_id)
            if actual.estudiante_id != solicitante_id and rol_solicitante != "admin":
                raise SolicitudRechazada("solo el dueño o un administrador puede cancelar", 403)
            self.bitacora.paso(f"[UC-14 · 3] Calendario {calendario_id} {fecha} bloqueado y leído de la primaria")

            politica = politica_para(actual.rol_creador, rol_solicitante)
            segundos_antes = actual.franja.segundo_de_inicio() - self.reloj.ahora()
            resultado = politica.resultado(segundos_antes)
            self.bitacora.paso(f"[UC-14 · 4] Política {politica.nombre} (según quien creó la reserva) -> resultado '{resultado}'")
            try:
                vista = calendario.cancelar(reserva_id, resultado)
            except ReservaRechazada as error:
                raise SolicitudRechazada(error.motivo, error.codigo_http)
            self.repositorio.guardar(calendario)
            self.bitacora.paso(f"[UC-14 · 8] Calendario guardado (versión {calendario.version}); bloqueo liberado")

        if resultado == "no_show":
            self._sumar_no_show(vista.estudiante_id, "UC-14 · 8a", "UC-14 · 8b")
        self.cola.publicar("resultados_cancelacion", {"reserva_id": vista.id, "resultado": resultado})
        self.bitacora.paso(f"[UC-14 · 9] Publicado en la cola hacia Pagos: {{reserva_id: {vista.id}, resultado: {resultado}}}")
        recurso = self._recurso(vista.codigo_recurso)
        self._encolar_aviso(vista.estudiante_id, recurso.sede, f"Reserva {vista.id} cancelada ({resultado})")
        self.bitacora.paso("[UC-14 · 10] Aviso de cancelación encolado; se responde 200")
        return vista

    def registrar_no_show(self, reserva_id):
        ubicacion = self.repositorio.ubicar_reserva(reserva_id)
        if ubicacion is None:
            raise SolicitudRechazada("la reserva no existe", 404)
        calendario_id, fecha = ubicacion
        with self.bloqueos.bloquear(calendario_id + "|" + fecha):
            calendario = self._cargar_calendario(calendario_id, fecha)
            self.bitacora.paso(f"[UC-18 · 3] Calendario {calendario_id} {fecha} bloqueado y leído de la primaria")
            actual = calendario.reserva(reserva_id)
            if self.reloj.ahora() < actual.franja.segundo_de_inicio():
                raise SolicitudRechazada("la franja todavía no empieza", 409)
            try:
                vista = calendario.registrar_no_show(reserva_id)
            except ReservaRechazada as error:
                raise SolicitudRechazada(error.motivo, error.codigo_http)
            self.bitacora.paso(f"[UC-18 · 4] {reserva_id} pasa a NO_SHOW")
            self.repositorio.guardar(calendario)
        self._sumar_no_show(vista.estudiante_id, "UC-18 · 5", "UC-18 · 5a")
        self.cola.publicar("resultados_cancelacion", {"reserva_id": vista.id, "resultado": "no_show"})
        self.bitacora.paso(f"[UC-18 · 6] Publicado en la cola hacia Pagos: {{reserva_id: {vista.id}, resultado: no_show}}")
        return vista

    def _verificar_no_suspendido(self, estudiante_id, uc):
        historial = self.conducta.obtener(estudiante_id)
        if historial.esta_suspendido(self.reloj.ahora()):
            hasta = self.reloj.texto_de(historial.suspendido_hasta())
            self.bitacora.paso(f"[{uc} · 5a] {estudiante_id} está suspendido hasta {hasta}")
            raise SolicitudRechazada(f"{estudiante_id} está suspendido hasta {hasta}", 403)
        self.bitacora.paso(f"[{uc} · 5] {estudiante_id} no está suspendido")

    def _sumar_no_show(self, estudiante_id, paso, paso_suspension):
        historial = self.conducta.obtener(estudiante_id)
        suspendido = historial.registrar_no_show(self.reloj.ahora())
        self.conducta.guardar(historial)
        self.bitacora.paso(f"[{paso}] {estudiante_id} suma un no-show: lleva {historial.no_shows_del_mes(self.reloj.ahora())} este mes")
        if suspendido:
            hasta = self.reloj.texto_de(historial.suspendido_hasta())
            self.bitacora.paso(f"[{paso_suspension}] Tercer no-show del mes: {estudiante_id} queda suspendido 7 días (hasta {hasta})")

    def reservar_recurrente(self, estudiante_id, rol, codigo_recurso, fecha_inicio, inicio_texto, duracion, semanas, equipo_prestado, notas):
        recurso = self._recurso(codigo_recurso)
        try:
            constructor = ConstructorDeSerie()
            constructor.para(codigo_recurso, fecha_inicio, minutos_desde_texto(inicio_texto), duracion, estudiante_id, rol)
            constructor.con_numero_semanas(semanas)
            if equipo_prestado:
                constructor.con_equipo_prestado(equipo_prestado)
            if notas:
                constructor.con_notas(notas)
            serie = constructor.construir()
            franjas = serie.franjas()
            for franja in franjas:
                recurso.validar_franja(franja)
        except ValorInvalido as error:
            raise SolicitudRechazada(str(error), 422)
        self.bitacora.paso(f"[UC-21 · 4] El Builder arma la serie: {semanas} semanas de {franjas[0].texto()} a {franjas[-1].texto()}")
        self._verificar_no_suspendido(estudiante_id, "UC-21")

        claves = [recurso.calendario_id + "|" + f.fecha for f in franjas]
        cerrojos = [self.bloqueos.bloquear(c) for c in claves]
        for cerrojo in cerrojos:
            cerrojo.acquire()
        try:
            calendarios = [self._cargar_calendario(recurso.calendario_id, f.fecha) for f in franjas]
            self.bitacora.paso(f"[UC-21 · 6] {len(calendarios)} calendarios bloqueados y leídos de la primaria")
            numero = 1
            for calendario, franja in zip(calendarios, franjas):
                try:
                    calendario.validar_reserva(estudiante_id, franja, recurso.partes)
                except ReservaRechazada as error:
                    self.bitacora.paso(f"[UC-21 · 7a] Semana {numero} ({franja.fecha}) EN CONFLICTO: {error.motivo}. No se registra ninguna semana")
                    raise SolicitudRechazada(f"la semana {numero} ({franja.fecha}) está en conflicto", 409)
                self.bitacora.paso(f"[UC-21 · 7.{numero}] Semana {numero} ({franja.fecha}): disponible")
                numero += 1
            requiere_garantia = recurso.tipo == "cancha" and rol == "estudiante"
            self.bitacora.paso(f"[UC-21 · 8] Se registran las {len(franjas)} semanas (cada calendario avisa 'ocupada')")
            vistas = []
            for calendario, franja in zip(calendarios, franjas):
                vistas.append(calendario.reservar(self.ids.siguiente("R"), codigo_recurso, estudiante_id, rol, franja, recurso.partes, requiere_garantia))
            for calendario in calendarios:
                self.repositorio.guardar(calendario)
            self.bitacora.paso(f"[UC-21 · 9] Las {len(vistas)} reservas de la serie quedan guardadas")
        finally:
            for cerrojo in reversed(cerrojos):
                cerrojo.release()
        extra = f" (equipo prestado: {', '.join(serie.equipo_prestado)})" if serie.equipo_prestado else ""
        self._encolar_aviso(estudiante_id, recurso.sede, f"Reserva recurrente confirmada: {recurso.nombre}, {semanas} semanas{extra}")
        self.bitacora.paso("[UC-21 · 10] Aviso de la serie encolado; se responde 201")
        return vistas

    def bloquear(self, administrador_id, motivo, inicio_texto, duracion, equipo_montaje, destinos):
        try:
            plantilla = PlantillaDeBloqueo(motivo, minutos_desde_texto(inicio_texto), duracion, equipo_montaje)
        except ValorInvalido as error:
            raise SolicitudRechazada(str(error), 422)
        self.bitacora.paso(f"[UC-22 · 3] Plantilla '{motivo}' ({inicio_texto}, {duracion} min, equipo: {equipo_montaje}) para {len(destinos)} destino(s)")
        aplicados = []
        numero = 1
        for codigo_recurso, fecha in destinos:
            recurso = self._recurso(codigo_recurso)
            clon = plantilla.clonar(self.ids.siguiente("B"), codigo_recurso, fecha)
            franja = clon.franja()
            self.bitacora.paso(f"[UC-22 · 4.{numero}] Se clona la plantilla (Prototype): {clon.id} para {recurso.nombre} el {fecha}")
            with self.bloqueos.bloquear(recurso.calendario_id + "|" + fecha):
                calendario = self._cargar_calendario(recurso.calendario_id, fecha)
                anuladas = calendario.aplicar_bloqueo(clon.id, codigo_recurso, franja, recurso.partes, administrador_id)
                self.repositorio.guardar(calendario)
            for vista in anuladas:
                self.bitacora.paso(f"[UC-22 · 5a] {vista.id} de {vista.estudiante_id} chocaba con el bloqueo: queda anulada sin penalidad")
                self.cola.publicar("resultados_cancelacion", {"reserva_id": vista.id, "resultado": "anulacion"})
                self._encolar_aviso(vista.estudiante_id, recurso.sede, f"Tu reserva {vista.id} fue anulada por el bloqueo '{motivo}'")
            self.bitacora.paso(f"[UC-22 · 6] Bloqueo {clon.id} aplicado y guardado")
            aplicados.append(clon)
            numero += 1
        return aplicados

    def _derivar_si_hay_prioridad(self, calendario, capitan_id, rol, codigo_recurso, franja, partes):
        if not tiene_prioridad(rol, franja):
            return
        chocan = calendario.solapadas(franja, partes)
        for vista in chocan:
            if vista.estado == BLOQUEADA or tiene_prioridad(vista.rol_creador, vista.franja):
                return
        conflicto = ConflictoDePrioridad(self.ids.siguiente("CFL"), codigo_recurso, franja, capitan_id, [v.id for v in chocan])
        self.conflictos.guardar(conflicto)
        self.bitacora.paso(f"[UC-12 · 7b] El capitán tiene prioridad antes de las 18:00 y la franja es de {', '.join((v.estudiante_id for v in chocan))}: conflicto {conflicto.id} derivado al administrador (UC-23); el calendario no cambia")
        raise ConflictoDerivado(conflicto.id)

    def resolver_conflicto(self, conflicto_id, decision):
        conflicto = self.conflictos.obtener(conflicto_id)
        if conflicto is None:
            raise SolicitudRechazada("el conflicto no existe", 404)
        recurso = self._recurso(conflicto.codigo_recurso)
        self.bitacora.paso(f"[UC-23 · 3] El administrador revisa {conflicto.id}: {conflicto.capitan_id} pide {recurso.nombre} {conflicto.franja.texto()}")
        with self.bloqueos.bloquear(recurso.calendario_id + "|" + conflicto.franja.fecha):
            try:
                conflicto.resolver(decision)
            except ConflictoInvalido as error:
                raise SolicitudRechazada(error.motivo, error.codigo_http)
            self.bitacora.paso(f"[UC-23 · 4] Decisión: '{decision}' -> conflicto {conflicto.estado}")
            if decision == "mantener":
                self.conflictos.guardar(conflicto)
                self._encolar_aviso(conflicto.capitan_id, recurso.sede, f"Tu solicitud para {recurso.nombre} fue rechazada")
                self.bitacora.paso("[UC-23 · 5a] Se mantiene la reserva existente; aviso de rechazo encolado")
                return None
            calendario = self._cargar_calendario(recurso.calendario_id, conflicto.franja.fecha)
            anuladas = []
            try:
                for reserva_id in conflicto.reservas_afectadas:
                    anuladas.append(calendario.anular_para_reasignar(reserva_id))
                nueva = calendario.reservar(self.ids.siguiente("R"), conflicto.codigo_recurso, conflicto.capitan_id, "capitan", conflicto.franja, recurso.partes, False)
            except ReservaRechazada as error:
                raise SolicitudRechazada(error.motivo, error.codigo_http)
            self.repositorio.guardar(calendario)
            self.conflictos.guardar(conflicto)
        for vista in anuladas:
            self.bitacora.paso(f"[UC-23 · 5] {vista.id} de {vista.estudiante_id} queda anulada sin penalidad")
            self.cola.publicar("resultados_cancelacion", {"reserva_id": vista.id, "resultado": "anulacion"})
            self._encolar_aviso(vista.estudiante_id, recurso.sede, f"Tu reserva {vista.id} fue anulada por conflicto de prioridad")
        self._encolar_aviso(conflicto.capitan_id, recurso.sede, f"Reserva {nueva.id} confirmada en {recurso.nombre}")
        self.bitacora.paso(f"[UC-23 · 6] {nueva.id} confirmada para {conflicto.capitan_id}; avisos encolados")
        return nueva

    def consultar(self, reserva_id):
        ubicacion = self.repositorio.ubicar_reserva(reserva_id)
        if ubicacion is None:
            raise SolicitudRechazada("la reserva no existe", 404)
        calendario = self.repositorio.obtener_calendario(ubicacion[0], ubicacion[1])
        return calendario.reserva(reserva_id)

    def mis_reservas(self, estudiante_id):
        return self.repositorio.reservas_de_estudiante(estudiante_id)

    def franja_ocupada_en_primaria(self, codigo_recurso, franja):
        recurso = self._recurso(codigo_recurso)
        calendario = self.repositorio.obtener_calendario(recurso.calendario_id, franja.fecha)
        return not calendario.esta_libre(franja, recurso.partes)

    def _encolar_aviso(self, estudiante_id, sede, texto):
        self.cola.publicar("notificaciones", {"para": estudiante_id, "sede": sede, "texto": texto})