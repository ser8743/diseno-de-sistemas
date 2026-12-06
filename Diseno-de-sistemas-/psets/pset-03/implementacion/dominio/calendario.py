from dataclasses import dataclass
from dominio.valores import FranjaHoraria

PENDIENTE_GARANTIA = "PENDIENTE_GARANTIA"
CONFIRMADA = "CONFIRMADA"
CANCELADA = "CANCELADA"
NO_SHOW = "NO_SHOW"
BLOQUEADA = "BLOQUEADA"
ESTADOS_ACTIVOS = (PENDIENTE_GARANTIA, CONFIRMADA, BLOQUEADA)

MAX_RESERVAS_POR_DIA = 2


class ReservaRechazada(Exception):
    def __init__(self, motivo, codigo_http=409):
        super().__init__(motivo)
        self.motivo = motivo
        self.codigo_http = codigo_http


@dataclass(frozen=True)
class ReservaVista:
    id: str
    codigo_recurso: str
    calendario_id: str
    estudiante_id: str
    rol_creador: str
    franja: FranjaHoraria
    partes: tuple
    estado: str
    requiere_garantia: bool
    resultado: str


def franja_libre(ocupacion, franja, partes):
    for franja_tomada, partes_tomadas in ocupacion:
        comparten_parte = False
        for parte in partes:
            if parte in partes_tomadas:
                comparten_parte = True
        if comparten_parte and franja_tomada.se_solapa_con(franja):
            return False
    return True


class _Reserva:
    def __init__(self, id, codigo_recurso, estudiante_id, rol_creador, franja, partes, estado, requiere_garantia, resultado=None):
        self.id = id
        self.codigo_recurso = codigo_recurso
        self.estudiante_id = estudiante_id
        self.rol_creador = rol_creador
        self.franja = franja
        self.partes = tuple(partes)
        self.estado = estado
        self.requiere_garantia = requiere_garantia
        self.resultado = resultado

    def activa(self):
        return self.estado in ESTADOS_ACTIVOS

    def vista(self, calendario_id):
        return ReservaVista(self.id, self.codigo_recurso, calendario_id, self.estudiante_id, self.rol_creador, self.franja, self.partes, self.estado, self.requiere_garantia, self.resultado)


class CalendarioDeRecurso:
    def __init__(self, calendario_id, fecha, version=0):
        self._id = calendario_id
        self._fecha = fecha
        self._version = version
        self._reservas = {}
        self._observadores = {"ocupada": [], "liberada": []}

    @property
    def id(self):
        return self._id

    @property
    def fecha(self):
        return self._fecha

    @property
    def version(self):
        return self._version

    def reserva(self, reserva_id):
        if reserva_id not in self._reservas:
            return None
        return self._reservas[reserva_id].vista(self._id)

    def reservas(self):
        return tuple(r.vista(self._id) for r in self._reservas.values())

    def ocupacion(self):
        return tuple((r.franja, r.partes) for r in self._reservas.values() if r.activa())

    def esta_libre(self, franja, partes):
        return franja_libre(self.ocupacion(), franja, partes)

    def solapadas(self, franja, partes):
        resultado = []
        for r in self._reservas.values():
            if r.activa() and not franja_libre([(r.franja, r.partes)], franja, partes):
                resultado.append(r.vista(self._id))
        return tuple(resultado)

    def suscribir(self, evento, funcion):
        self._observadores[evento].append(funcion)

    def _avisar(self, evento, vista):
        for funcion in self._observadores[evento]:
            funcion(vista)

    def validar_reserva(self, estudiante_id, franja, partes):
        if franja.fecha != self._fecha:
            raise ReservaRechazada("la franja no pertenece a este calendario", 422)
        if not self.esta_libre(franja, partes):
            raise ReservaRechazada("hora ocupada: la franja se solapa con otra reserva")
        cuantas = 0
        for r in self._reservas.values():
            if r.activa() and r.estudiante_id == estudiante_id:
                cuantas += 1
        if cuantas >= MAX_RESERVAS_POR_DIA:
            raise ReservaRechazada(f"límite alcanzado: {estudiante_id} ya tiene {cuantas} reservas en este recurso el {self._fecha}")

    def reservar(self, reserva_id, codigo_recurso, estudiante_id, rol_creador, franja, partes, requiere_garantia):
        self.validar_reserva(estudiante_id, franja, partes)
        estado = PENDIENTE_GARANTIA if requiere_garantia else CONFIRMADA
        nueva = _Reserva(reserva_id, codigo_recurso, estudiante_id, rol_creador, franja, partes, estado, requiere_garantia)
        self._reservas[reserva_id] = nueva
        vista = nueva.vista(self._id)
        self._avisar("ocupada", vista)
        return vista

    def confirmar_garantia(self, reserva_id):
        r = self._reservas.get(reserva_id)
        if r is None:
            raise ReservaRechazada("la reserva no existe", 404)
        if r.estado == CONFIRMADA:
            return r.vista(self._id)
        if r.estado != PENDIENTE_GARANTIA:
            raise ReservaRechazada("la reserva ya no espera garantía")
        r.estado = CONFIRMADA
        return r.vista(self._id)

    def cancelar(self, reserva_id, resultado):
        r = self._reservas.get(reserva_id)
        if r is None:
            raise ReservaRechazada("la reserva no existe", 404)
        if not r.activa():
            raise ReservaRechazada("la reserva ya no está activa")
        r.estado = CANCELADA
        r.resultado = resultado
        vista = r.vista(self._id)
        self._avisar("liberada", vista)
        return vista

    def registrar_no_show(self, reserva_id):
        r = self._reservas.get(reserva_id)
        if r is None:
            raise ReservaRechazada("la reserva no existe", 404)
        if r.estado != CONFIRMADA:
            raise ReservaRechazada("solo una reserva confirmada puede terminar en no-show")
        r.estado = NO_SHOW
        r.resultado = "no_show"
        return r.vista(self._id)

    def aplicar_bloqueo(self, bloqueo_id, codigo_recurso, franja, partes, administrador_id):
        if franja.fecha != self._fecha:
            raise ReservaRechazada("el bloqueo no pertenece a este calendario", 422)
        anuladas = []
        for r in self._reservas.values():
            if r.activa() and r.estado != BLOQUEADA and not franja_libre([(r.franja, r.partes)], franja, partes):
                r.estado = CANCELADA
                r.resultado = "anulacion"
                anuladas.append(r.vista(self._id))
        nuevo = _Reserva(bloqueo_id, codigo_recurso, administrador_id, "admin", franja, partes, BLOQUEADA, False)
        self._reservas[bloqueo_id] = nuevo
        self._avisar("ocupada", nuevo.vista(self._id))
        return tuple(anuladas)

    def anular_para_reasignar(self, reserva_id):
        r = self._reservas.get(reserva_id)
        if r is None or not r.activa() or r.estado == BLOQUEADA:
            raise ReservaRechazada("la reserva ya no está activa")
        r.estado = CANCELADA
        r.resultado = "anulacion"
        return r.vista(self._id)

    def filas(self):
        return [(r.id, r.codigo_recurso, r.estudiante_id, r.rol_creador, r.franja.inicio, r.franja.duracion, ",".join(r.partes), r.estado, r.requiere_garantia, r.resultado) for r in self._reservas.values()]

    def marcar_guardado(self, nueva_version):
        self._version = nueva_version

    @classmethod
    def reconstruir(cls, calendario_id, fecha, version, filas):
        calendario = cls(calendario_id, fecha, version)
        for (id, codigo, estudiante, rol, inicio, duracion, partes, estado, garantia, resultado) in filas:
            franja = FranjaHoraria(fecha, inicio, duracion)
            calendario._reservas[id] = _Reserva(id, codigo, estudiante, rol, franja, partes.split(","), estado, bool(garantia), resultado)
        return calendario