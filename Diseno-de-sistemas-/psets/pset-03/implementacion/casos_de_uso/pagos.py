from dominio.valores import Dinero, ValorInvalido
from dominio.garantia import Garantia, OperacionDeGarantiaInvalida
from casos_de_uso.reservas import SolicitudRechazada


class ServicioDePagos:
    def __init__(self, repositorio_garantias, pasarela, bitacora):
        self.garantias = repositorio_garantias
        self.pasarela = pasarela
        self.bitacora = bitacora

    def cobrar_garantia(self, reserva_id, pagador_id, centavos):
        try:
            monto = Dinero(centavos)
            garantia = self.garantias.por_reserva(reserva_id)
            if garantia is None:
                garantia = Garantia("G-" + reserva_id, reserva_id, pagador_id, monto)
        except (ValorInvalido, OperacionDeGarantiaInvalida) as error:
            raise SolicitudRechazada(str(error), 422)
        self.bitacora.paso(f"[UC-13 · 4] Pagos: garantía {garantia.id} de {monto.texto()} para la reserva {reserva_id}")
        if garantia.estado != "POR_COBRAR":
            self.bitacora.paso(f"[UC-13 · 4a] La garantía ya estaba {garantia.estado}: no se cobra otra vez")
            return garantia
        cargo_id = self.pasarela.cobrar(garantia.id, pagador_id, monto)
        self.bitacora.paso(f"[UC-13 · 5] Pasarela cobra con clave {garantia.id} -> cargo {cargo_id}")
        garantia.registrar_cobro(cargo_id)
        self.garantias.guardar(garantia)
        self.bitacora.paso(f"[UC-13 · 6] Garantía {garantia.id} COBRADA")
        return garantia

    def aplicar_resultado(self, reserva_id, resultado):
        garantia = self.garantias.por_reserva(reserva_id)
        if garantia is None:
            self.bitacora.paso(f"[UC-19 · 2a] {reserva_id} no tiene garantía: nada que hacer")
            return None
        self.bitacora.paso(f"[UC-19 · 2] Garantía {garantia.id} encontrada por reserva_id")
        accion = garantia.accion_para(resultado)
        if accion is None:
            self.bitacora.paso(f"[UC-19 · 3a] La garantía ya estaba {garantia.estado}: mensaje repetido, se ignora")
            return garantia
        self.bitacora.paso(f"[UC-19 · 3] Resultado '{resultado}' -> {accion}")
        if accion == "reembolsar":
            self.pasarela.reembolsar("reembolso-" + garantia.id, garantia.cargo_id, garantia.monto)
            self.bitacora.paso(f"[UC-19 · 4] Pasarela reembolsa {garantia.monto.texto()} (clave reembolso-{garantia.id})")
            garantia.marcar_reembolsada()
        else:
            self.bitacora.paso("[UC-19 · 4a] No-show: la garantía se retiene; no se llama a la pasarela")
            garantia.marcar_retenida()
        self.garantias.guardar(garantia)
        self.bitacora.paso(f"[UC-19 · 5] Garantía {garantia.id} {garantia.estado}")
        return garantia