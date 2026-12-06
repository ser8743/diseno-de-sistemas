from dominio.reglas import LIMITE_NO_SHOWS_MES, DIAS_SUSPENSION
from dominio.valores import fecha_de_segundos


class HistorialDeConducta:
    def __init__(self, estudiante_id):
        self.estudiante_id = estudiante_id
        self._fechas_no_show = []
        self._suspendido_hasta = None

    def esta_suspendido(self, ahora):
        return self._suspendido_hasta is not None and ahora < self._suspendido_hasta

    def suspendido_hasta(self):
        return self._suspendido_hasta

    def no_shows_del_mes(self, ahora):
        mes = fecha_de_segundos(ahora)[:7]
        cuantos = 0
        for fecha in self._fechas_no_show:
            if fecha[:7] == mes:
                cuantos += 1
        return cuantos

    def registrar_no_show(self, ahora):
        self._fechas_no_show.append(fecha_de_segundos(ahora))
        if self.no_shows_del_mes(ahora) >= LIMITE_NO_SHOWS_MES and not self.esta_suspendido(ahora):
            self._suspendido_hasta = ahora + DIAS_SUSPENSION * 86400
            return True
        return False