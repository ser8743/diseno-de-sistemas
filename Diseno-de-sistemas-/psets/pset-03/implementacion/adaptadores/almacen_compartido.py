import copy
import threading
from casos_de_uso.puertos import Bloqueos, GeneradorDeIds, RegistroDeConducta, RepositorioDeListas, RepositorioDeGarantias, RepositorioDeConflictos
from dominio.lista_espera import ListaDeEspera
from dominio.conducta import HistorialDeConducta


class AlmacenCompartido:
    def __init__(self):
        self.datos = {}
        self.cerrojos = {}
        self.mutex = threading.Lock()


class BloqueosCompartidos(Bloqueos):
    def __init__(self, almacen):
        self.almacen = almacen

    def bloquear(self, clave):
        with self.almacen.mutex:
            if clave not in self.almacen.cerrojos:
                self.almacen.cerrojos[clave] = threading.RLock()
            return self.almacen.cerrojos[clave]


class IdsCompartidos(GeneradorDeIds):
    def __init__(self, almacen):
        self.almacen = almacen

    def siguiente(self, prefijo):
        with self.almacen.mutex:
            clave = "contador:" + prefijo
            numero = self.almacen.datos.get(clave, 0) + 1
            self.almacen.datos[clave] = numero
        return f"{prefijo}-{numero:04d}"


class ConductaCompartida(RegistroDeConducta):
    def __init__(self, almacen):
        self.almacen = almacen

    def obtener(self, estudiante_id):
        guardado = self.almacen.datos.get("conducta:" + estudiante_id)
        if guardado is None:
            return HistorialDeConducta(estudiante_id)
        return copy.deepcopy(guardado)

    def guardar(self, historial):
        self.almacen.datos["conducta:" + historial.estudiante_id] = copy.deepcopy(historial)


class ConflictosCompartidos(RepositorioDeConflictos):
    def __init__(self, almacen):
        self.almacen = almacen

    def obtener(self, conflicto_id):
        return copy.deepcopy(self.almacen.datos.get("conflicto:" + conflicto_id))

    def guardar(self, conflicto):
        self.almacen.datos["conflicto:" + conflicto.id] = copy.deepcopy(conflicto)


class ListasCompartidas(RepositorioDeListas):
    def __init__(self, almacen):
        self.almacen = almacen

    def _todas(self):
        return self.almacen.datos.setdefault("listas", {})

    def buscar(self, codigo_recurso, franja):
        lista = self._todas().get(ListaDeEspera.clave_de(codigo_recurso, franja))
        return copy.deepcopy(lista)

    def obtener(self, codigo_recurso, franja):
        lista = self.buscar(codigo_recurso, franja)
        return lista if lista is not None else ListaDeEspera(codigo_recurso, franja)

    def por_oferta(self, oferta_id):
        for lista in self._todas().values():
            if lista.tiene_oferta(oferta_id):
                return copy.deepcopy(lista)
        return None

    def con_oferta_abierta(self):
        return [copy.deepcopy(l) for l in self._todas().values() if l.oferta_abierta() is not None]

    def guardar(self, lista):
        self._todas()[lista.clave] = copy.deepcopy(lista)


class IdempotenciaCompartida:
    EN_PROCESO = "EN_PROCESO"

    def __init__(self, almacen):
        self.almacen = almacen

    def consultar(self, clave):
        return self.almacen.datos.get("idem:" + clave)

    def reservar(self, clave, huella):
        with self.almacen.mutex:
            if ("idem:" + clave) in self.almacen.datos:
                return False
            self.almacen.datos["idem:" + clave] = (huella, self.EN_PROCESO)
            return True

    def guardar_respuesta(self, clave, huella, respuesta):
        self.almacen.datos["idem:" + clave] = (huella, respuesta)

    def liberar(self, clave):
        self.almacen.datos.pop("idem:" + clave, None)


class GarantiasEnMemoria(RepositorioDeGarantias):
    def __init__(self):
        self._por_reserva = {}

    def por_reserva(self, reserva_id):
        return copy.deepcopy(self._por_reserva.get(reserva_id))

    def guardar(self, garantia):
        self._por_reserva[garantia.reserva_id] = copy.deepcopy(garantia)