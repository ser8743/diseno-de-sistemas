from dominio.reglas import VENTANA_CANCELACION_ESTUDIANTE_HORAS, VENTANA_CANCELACION_CAPITAN_HORAS


class PoliticaDeCancelacion:
    def resultado(self, segundos_antes_del_inicio):
        raise NotImplementedError


class PoliticaConPlazo(PoliticaDeCancelacion):
    def __init__(self, nombre, horas_de_anticipacion):
        self.nombre = nombre
        self.horas = horas_de_anticipacion

    def resultado(self, segundos_antes_del_inicio):
        if segundos_antes_del_inicio >= self.horas * 3600:
            return "a_tiempo"
        return "no_show"


class PoliticaAdministrativa(PoliticaDeCancelacion):
    nombre = "administrativa"

    def resultado(self, segundos_antes_del_inicio):
        return "anulacion"


POLITICA_ESTUDIANTE = PoliticaConPlazo("estudiante (2 h)", VENTANA_CANCELACION_ESTUDIANTE_HORAS)
POLITICA_CAPITAN = PoliticaConPlazo("capitán (24 h)", VENTANA_CANCELACION_CAPITAN_HORAS)
POLITICA_ADMINISTRATIVA = PoliticaAdministrativa()


def politica_para(rol_creador, rol_solicitante):
    if rol_solicitante == "admin":
        return POLITICA_ADMINISTRATIVA
    if rol_creador == "capitan":
        return POLITICA_CAPITAN
    return POLITICA_ESTUDIANTE