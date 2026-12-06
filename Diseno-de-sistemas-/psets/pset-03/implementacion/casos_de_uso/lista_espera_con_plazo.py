from dominio.lista_espera import ListaDeEspera, OperacionDeListaInvalida
from dominio.calendario import ReservaRechazada
from casos_de_uso.reservas import SolicitudRechazada


class ListaDeEsperaConPlazo:
    def __init__(self, repositorio_listas, servicio_reservas, reloj, ids, bitacora):
        self.listas = repositorio_listas
        self.reservas = servicio_reservas
        self.reloj = reloj
        self.ids = ids
        self.bitacora = bitacora

    def al_liberarse(self, vista):
        lista = self.listas.buscar(vista.codigo_recurso, vista.franja)
        if lista is None or not lista.fila():
            self.bitacora.paso(f"[UC-14 · 7a] Nadie espera {vista.codigo_recurso} {vista.franja.texto()}")
            return
        oferta = lista.ofrecer_al_siguiente(self.ids.siguiente("O"), self.reloj.ahora())
        self.listas.guardar(lista)
        if oferta is not None:
            self.bitacora.paso(f"[UC-14 · 7] Lista de espera: oferta {oferta.id} para {oferta.estudiante_id} (15 minutos); aviso encolado")
            self._avisar_oferta(oferta)

    def al_ocuparse(self, vista):
        lista = self.listas.buscar(vista.codigo_recurso, vista.franja)
        if lista is None:
            return
        cerrada = lista.cerrar_por_reserva_directa(vista.estudiante_id)
        if cerrada is None:
            return
        self.listas.guardar(lista)
        self.bitacora.paso(f"[UC-12 · 8] Lista de espera: oferta {cerrada.id} CERRADA; aviso 'ya no está disponible' para {cerrada.estudiante_id}")
        self._encolar(cerrada.estudiante_id, cerrada.codigo_recurso, f"La franja {cerrada.franja.texto()} ya no está disponible")

    def unirse(self, estudiante_id, codigo_recurso, franja):
        if not self.reservas.franja_ocupada_en_primaria(codigo_recurso, franja):
            raise SolicitudRechazada("la franja está libre: resérvala directamente", 409)
        self.bitacora.paso(f"[UC-15 · 4] La franja {franja.texto()} está ocupada (dato de la primaria)")
        lista = self.listas.obtener(codigo_recurso, franja)
        try:
            posicion = lista.unirse(estudiante_id)
        except OperacionDeListaInvalida as error:
            raise SolicitudRechazada(error.motivo, error.codigo_http)
        self.listas.guardar(lista)
        self.bitacora.paso(f"[UC-15 · 5] {estudiante_id} entra a la lista en la posición {posicion}")
        return posicion

    def aceptar(self, oferta_id, estudiante_id):
        lista = self.listas.por_oferta(oferta_id)
        if lista is None:
            raise SolicitudRechazada("la oferta no existe", 404)
        recurso = self.reservas.catalogo.recurso(lista.codigo_recurso)
        with self.reservas.bloqueos.bloquear(recurso.calendario_id + "|" + lista.franja.fecha):
            self.bitacora.paso(f"[UC-16 · 3] Lista de la oferta {oferta_id} ubicada; calendario bloqueado")
            calendario = self.reservas.repositorio.obtener_calendario(recurso.calendario_id, lista.franja.fecha)
            try:
                calendario.validar_reserva(estudiante_id, lista.franja, recurso.partes)
            except ReservaRechazada as error:
                raise SolicitudRechazada(error.motivo, error.codigo_http)
            self.bitacora.paso("[UC-16 · 4] La franja sigue libre y no supera el límite diario")
            try:
                oferta = lista.aceptar(oferta_id, estudiante_id, self.reloj.ahora())
            except OperacionDeListaInvalida as error:
                alterno = {"la oferta venció": "5a", "la oferta es de otro estudiante": "5b"}.get(error.motivo, "5c")
                self.bitacora.paso(f"[UC-16 · {alterno}] La lista rechaza: {error.motivo} (no cambió nada)")
                raise SolicitudRechazada(error.motivo, error.codigo_http)
            self.listas.guardar(lista)
            self.bitacora.paso(f"[UC-16 · 5] Oferta {oferta.id} ACEPTADA (estado final)")
            self.bitacora.paso("[UC-16 · 6] Se reserva a su nombre; como ya no hay oferta abierta, no recibirá 'ya no está disponible'")
            return self.reservas.reservar(estudiante_id, "estudiante", lista.codigo_recurso, lista.franja)

    def vencer_ofertas(self):
        ahora = self.reloj.ahora()
        abiertas = self.listas.con_oferta_abierta()
        if abiertas:
            self.bitacora.paso(f"[UC-17 · 1-2] El reloj avanzó: el programador revisa {len(abiertas)} lista(s) con oferta abierta")
        for lista in abiertas:
            vencida = lista.vencer_si_corresponde(ahora)
            if vencida is None:
                continue
            self.bitacora.paso(f"[UC-17 · 3] Oferta {vencida.id} de {vencida.estudiante_id} VENCIDA (pasaron 15 minutos)")
            self._encolar(vencida.estudiante_id, vencida.codigo_recurso, f"Tu oferta para {vencida.franja.texto()} venció")
            self.bitacora.paso(f"[UC-17 · 4] Aviso 'tu oferta venció' encolado para {vencida.estudiante_id}")
            if self.reservas.franja_ocupada_en_primaria(lista.codigo_recurso, lista.franja):
                self.bitacora.paso("[UC-17 · 5b] La franja ya está ocupada: no se ofrece")
            else:
                siguiente = lista.ofrecer_al_siguiente(self.ids.siguiente("O"), ahora)
                if siguiente is None:
                    self.bitacora.paso("[UC-17 · 5a] Fila vacía: la franja queda libre")
                else:
                    self.bitacora.paso(f"[UC-17 · 5] Nueva oferta {siguiente.id} para {siguiente.estudiante_id} (15 minutos); aviso encolado")
                    self._avisar_oferta(siguiente)
            self.listas.guardar(lista)

    def _avisar_oferta(self, oferta):
        self._encolar(oferta.estudiante_id, oferta.codigo_recurso, f"Se liberó {oferta.franja.texto()}. Acepta la oferta {oferta.id} en 15 minutos")

    def _encolar(self, estudiante_id, codigo_recurso, texto):
        sede = self.reservas.catalogo.recurso(codigo_recurso).sede
        self.reservas.cola.publicar("notificaciones", {"para": estudiante_id, "sede": sede, "texto": texto})