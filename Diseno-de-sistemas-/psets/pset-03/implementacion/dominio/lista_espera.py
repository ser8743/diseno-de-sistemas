from dataclasses import dataclass
from dominio.valores import FranjaHoraria

PLAZO_SEGUNDOS = 15 * 60

PENDIENTE = "PENDIENTE"
ACEPTADA = "ACEPTADA"
VENCIDA = "VENCIDA"
CERRADA = "CERRADA"
ESTADOS_FINALES = (ACEPTADA, VENCIDA, CERRADA)


class OperacionDeListaInvalida(Exception):
    def __init__(self, motivo, codigo_http=409):
        super().__init__(motivo)
        self.motivo = motivo
        self.codigo_http = codigo_http


@dataclass(frozen=True)
class OfertaVista:
    id: str
    estudiante_id: str
    codigo_recurso: str
    franja: FranjaHoraria
    estado: str
    vence: int


class _Oferta:
    def __init__(self, id, estudiante_id, vence):
        self.id = id
        self.estudiante_id = estudiante_id
        self.vence = vence
        self.estado = PENDIENTE


class ListaDeEspera:
    def __init__(self, codigo_recurso, franja):
        self.codigo_recurso = codigo_recurso
        self.franja = franja
        self._fila = []
        self._ofertas = []

    @staticmethod
    def clave_de(codigo_recurso, franja):
        return codigo_recurso + "|" + franja.texto()

    @property
    def clave(self):
        return ListaDeEspera.clave_de(self.codigo_recurso, self.franja)

    def fila(self):
        return tuple(self._fila)

    def _vista(self, oferta):
        return OfertaVista(oferta.id, oferta.estudiante_id, self.codigo_recurso, self.franja, oferta.estado, oferta.vence)

    def _abierta(self):
        if self._ofertas and self._ofertas[-1].estado == PENDIENTE:
            return self._ofertas[-1]
        return None

    def oferta_abierta(self):
        abierta = self._abierta()
        return self._vista(abierta) if abierta else None

    def tiene_oferta(self, oferta_id):
        for oferta in self._ofertas:
            if oferta.id == oferta_id:
                return True
        return False

    def unirse(self, estudiante_id):
        abierta = self._abierta()
        if estudiante_id in self._fila or (abierta and abierta.estudiante_id == estudiante_id):
            raise OperacionDeListaInvalida("el estudiante ya está en esta lista de espera")
        self._fila.append(estudiante_id)
        return len(self._fila)

    def ofrecer_al_siguiente(self, oferta_id, ahora):
        if self._abierta() is not None or not self._fila:
            return None
        estudiante = self._fila.pop(0)
        oferta = _Oferta(oferta_id, estudiante, ahora + PLAZO_SEGUNDOS)
        self._ofertas.append(oferta)
        return self._vista(oferta)

    def aceptar(self, oferta_id, estudiante_id, ahora):
        abierta = self._abierta()
        if abierta is None or abierta.id != oferta_id:
            raise OperacionDeListaInvalida("la oferta ya no puede cambiar")
        if abierta.estudiante_id != estudiante_id:
            raise OperacionDeListaInvalida("la oferta es de otro estudiante", 403)
        if ahora >= abierta.vence:
            raise OperacionDeListaInvalida("la oferta venció")
        abierta.estado = ACEPTADA
        return self._vista(abierta)

    def vencer_si_corresponde(self, ahora):
        abierta = self._abierta()
        if abierta is None or ahora < abierta.vence:
            return None
        abierta.estado = VENCIDA
        return self._vista(abierta)

    def cerrar_por_reserva_directa(self, estudiante_que_reservo):
        abierta = self._abierta()
        if abierta is None or abierta.estudiante_id == estudiante_que_reservo:
            return None
        abierta.estado = CERRADA
        return self._vista(abierta)