class ProveedorNoDisponible(Exception):
    pass


class RepositorioDeReservas:
    def obtener_calendario(self, calendario_id, fecha):
        raise NotImplementedError

    def guardar(self, calendario):
        raise NotImplementedError

    def ubicar_reserva(self, reserva_id):
        raise NotImplementedError

    def reservas_de_estudiante(self, estudiante_id):
        raise NotImplementedError

    def ocupacion(self, calendario_id, fecha):
        raise NotImplementedError


class LectorDeOcupacion:
    def ocupacion(self, calendario_id, fecha):
        raise NotImplementedError


class Reloj:
    def ahora(self):
        raise NotImplementedError

    def texto_de(self, segundos):
        raise NotImplementedError


class Notificador:
    def enviar(self, destinatario, mensaje):
        raise NotImplementedError


class PasarelaDePagos:
    def cobrar(self, clave_idempotencia, pagador_id, monto):
        raise NotImplementedError

    def reembolsar(self, clave_idempotencia, cargo_id, monto):
        raise NotImplementedError


class ColaDeMensajes:
    def publicar(self, cola, mensaje):
        raise NotImplementedError


class Bloqueos:
    def bloquear(self, clave):
        raise NotImplementedError


class GeneradorDeIds:
    def siguiente(self, prefijo):
        raise NotImplementedError


class RepositorioDeListas:
    def obtener(self, codigo_recurso, franja):
        raise NotImplementedError

    def buscar(self, codigo_recurso, franja):
        raise NotImplementedError

    def por_oferta(self, oferta_id):
        raise NotImplementedError

    def con_oferta_abierta(self):
        raise NotImplementedError

    def guardar(self, lista):
        raise NotImplementedError


class RepositorioDeGarantias:
    def por_reserva(self, reserva_id):
        raise NotImplementedError

    def guardar(self, garantia):
        raise NotImplementedError


class RegistroDeConducta:
    def obtener(self, estudiante_id):
        raise NotImplementedError

    def guardar(self, historial):
        raise NotImplementedError


class RepositorioDeConflictos:
    def obtener(self, conflicto_id):
        raise NotImplementedError

    def guardar(self, conflicto):
        raise NotImplementedError


class Catalogo:
    def nodo(self, codigo):
        raise NotImplementedError

    def recurso(self, codigo):
        raise NotImplementedError


class Bitacora:
    def paso(self, texto):
        raise NotImplementedError