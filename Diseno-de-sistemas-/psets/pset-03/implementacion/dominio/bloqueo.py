import copy
from dominio.valores import FranjaHoraria


class PlantillaDeBloqueo:
    def __init__(self, motivo, inicio, duracion, equipo_montaje):
        self.motivo = motivo
        self.inicio = inicio
        self.duracion = duracion
        self.equipo_montaje = list(equipo_montaje)
        self.id = None
        self.codigo_recurso = None
        self.fecha = None

    def clonar(self, bloqueo_id, codigo_recurso, fecha):
        copia = copy.deepcopy(self)
        copia.id = bloqueo_id
        copia.codigo_recurso = codigo_recurso
        copia.fecha = fecha
        return copia

    def franja(self):
        return FranjaHoraria(self.fecha, self.inicio, self.duracion)