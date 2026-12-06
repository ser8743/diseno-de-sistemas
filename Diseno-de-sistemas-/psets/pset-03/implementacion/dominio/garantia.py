from dominio.valores import Dinero

POR_COBRAR = "POR_COBRAR"
COBRADA = "COBRADA"
REEMBOLSADA = "REEMBOLSADA"
RETENIDA = "RETENIDA"

MONTO_GARANTIA = Dinero(500)


class OperacionDeGarantiaInvalida(Exception):
    def __init__(self, motivo, codigo_http=409):
        super().__init__(motivo)
        self.motivo = motivo
        self.codigo_http = codigo_http


class Garantia:
    def __init__(self, id, reserva_id, pagador_id, monto):
        if monto != MONTO_GARANTIA:
            raise OperacionDeGarantiaInvalida(f"la garantía es de {MONTO_GARANTIA.texto()}", 422)
        self.id = id
        self.reserva_id = reserva_id
        self.pagador_id = pagador_id
        self.monto = monto
        self.estado = POR_COBRAR
        self.cargo_id = None

    def registrar_cobro(self, cargo_id):
        if self.estado == COBRADA and self.cargo_id == cargo_id:
            return
        if self.estado != POR_COBRAR:
            raise OperacionDeGarantiaInvalida("la garantía ya fue cobrada")
        self.estado = COBRADA
        self.cargo_id = cargo_id

    def accion_para(self, resultado):
        if self.estado in (REEMBOLSADA, RETENIDA):
            return None
        if self.estado != COBRADA:
            raise OperacionDeGarantiaInvalida("la garantía todavía no se cobró")
        if resultado in ("a_tiempo", "anulacion"):
            return "reembolsar"
        if resultado == "no_show":
            return "retener"
        raise OperacionDeGarantiaInvalida(f"resultado desconocido: {resultado}", 422)

    def marcar_reembolsada(self):
        self.estado = REEMBOLSADA

    def marcar_retenida(self):
        self.estado = RETENIDA