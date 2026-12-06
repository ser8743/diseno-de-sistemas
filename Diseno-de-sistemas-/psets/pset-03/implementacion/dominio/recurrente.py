from datetime import date, timedelta
from dominio.valores import FranjaHoraria, ValorInvalido
from dominio.reglas import MIN_SEMANAS_RECURRENTE, MAX_SEMANAS_RECURRENTE


class SerieSemanal:
    def __init__(self):
        self.codigo_recurso = None
        self.fecha_inicio = None
        self.inicio = None
        self.duracion = None
        self.estudiante_id = None
        self.rol = None
        self.semanas = None
        self.equipo_prestado = []
        self.notas = ""

    def franjas(self):
        primera = date.fromisoformat(self.fecha_inicio)
        resultado = []
        for i in range(self.semanas):
            dia = primera + timedelta(weeks=i)
            resultado.append(FranjaHoraria(dia.isoformat(), self.inicio, self.duracion))
        return resultado


class ConstructorDeSerie:
    def __init__(self):
        self._serie = SerieSemanal()

    def para(self, codigo_recurso, fecha_inicio, inicio, duracion, estudiante_id, rol):
        self._serie.codigo_recurso = codigo_recurso
        self._serie.fecha_inicio = fecha_inicio
        self._serie.inicio = inicio
        self._serie.duracion = duracion
        self._serie.estudiante_id = estudiante_id
        self._serie.rol = rol
        return self

    def con_numero_semanas(self, semanas):
        if semanas < MIN_SEMANAS_RECURRENTE or semanas > MAX_SEMANAS_RECURRENTE:
            raise ValorInvalido(f"el número de semanas debe estar entre {MIN_SEMANAS_RECURRENTE} y {MAX_SEMANAS_RECURRENTE}")
        self._serie.semanas = semanas
        return self

    def con_equipo_prestado(self, equipo):
        self._serie.equipo_prestado = list(equipo)
        return self

    def con_notas(self, notas):
        self._serie.notas = notas
        return self

    def construir(self):
        if self._serie.codigo_recurso is None or self._serie.semanas is None:
            raise ValorInvalido("faltan datos obligatorios: recurso o número de semanas")
        return self._serie