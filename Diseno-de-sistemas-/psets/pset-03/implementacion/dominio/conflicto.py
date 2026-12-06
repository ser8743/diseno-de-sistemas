from dominio.reglas import HORA_LIMITE_PRIORIDAD

PENDIENTE = "PENDIENTE"
REASIGNADO = "REASIGNADO"
MANTENIDO = "MANTENIDO"


class ConflictoInvalido(Exception):
    def __init__(self, motivo, codigo_http=409):
        super().__init__(motivo)
        self.motivo = motivo
        self.codigo_http = codigo_http


def tiene_prioridad(rol, franja):
    return rol == "capitan" and franja.inicio < HORA_LIMITE_PRIORIDAD * 60


class ConflictoDePrioridad:
    def __init__(self, id, codigo_recurso, franja, capitan_id, reservas_afectadas):
        self.id = id
        self.codigo_recurso = codigo_recurso
        self.franja = franja
        self.capitan_id = capitan_id
        self.reservas_afectadas = tuple(reservas_afectadas)
        self.estado = PENDIENTE

    def resolver(self, decision):
        if self.estado != PENDIENTE:
            raise ConflictoInvalido("el conflicto ya fue resuelto")
        if decision == "reasignar":
            self.estado = REASIGNADO
        elif decision == "mantener":
            self.estado = MANTENIDO
        else:
            raise ConflictoInvalido("decisión no reconocida: use 'reasignar' o 'mantener'", 422)
        return self.estado