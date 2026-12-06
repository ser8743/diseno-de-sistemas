import json
from dataclasses import dataclass, field
from dominio.valores import FranjaHoraria, ValorInvalido, minutos_desde_texto, texto_hora
from casos_de_uso.reservas import SolicitudRechazada, ConflictoDerivado


@dataclass
class Solicitud:
    metodo: str
    ruta: str
    cuerpo: dict = field(default_factory=dict)
    cabeceras: dict = field(default_factory=dict)


@dataclass
class Respuesta:
    codigo: int
    cuerpo: dict


class ConexionPerdida(Exception):
    pass


def como_v1(vista):
    datos = {"id": vista.id, "recurso": vista.codigo_recurso, "fecha": vista.franja.fecha, "hora": vista.franja.inicio // 60, "estado": vista.estado}
    if vista.franja.inicio % 60 != 0 or vista.franja.duracion != 60:
        datos["detalle"] = f"{texto_hora(vista.franja.inicio)}-{texto_hora(vista.franja.fin)}"
    return datos


def como_v2(vista):
    return {"id": vista.id, "recurso": vista.codigo_recurso, "fecha": vista.franja.fecha, "inicio": texto_hora(vista.franja.inicio), "duracion_min": vista.franja.duracion, "estado": vista.estado, "garantia": "$5.00" if vista.requiere_garantia else None}


class InstanciaAPI:
    def __init__(self, nombre, reservas, lista_espera, pagos, idempotencia, bitacora):
        self.nombre = nombre
        self.reservas = reservas
        self.lista_espera = lista_espera
        self.pagos = pagos
        self.idempotencia = idempotencia
        self.bitacora = bitacora
        self.sana = True
        self.caer_al_responder = False

    def salud(self):
        return self.sana

    def atender(self, solicitud):
        if not self.sana:
            raise ConexionPerdida(f"{self.nombre} no responde")
        clave = solicitud.cabeceras.get("Idempotency-Key")
        idempotente = solicitud.metodo == "POST" and solicitud.ruta in ("/v2/reservas", "/v2/pagos", "/v2/reservas-recurrentes")
        if idempotente:
            respuesta = self._con_idempotencia(clave, solicitud)
        else:
            respuesta = self._despachar(solicitud)
        if self.caer_al_responder:
            self.sana = False
            self.bitacora.paso(f"    !! {self.nombre} se cae justo después de procesar, antes de responder")
            raise ConexionPerdida(f"{self.nombre} se cayó")
        return respuesta

    def _con_idempotencia(self, clave, solicitud):
        uc = {"/v2/pagos": "UC-13", "/v2/reservas-recurrentes": "UC-21"}.get(solicitud.ruta, "UC-12")
        if not clave:
            if solicitud.ruta == "/v2/pagos":
                return Respuesta(400, {"error": "POST /v2/pagos exige la cabecera Idempotency-Key"})
            return self._despachar(solicitud)
        huella = json.dumps(solicitud.cuerpo, sort_keys=True)
        guardado = self.idempotencia.consultar(clave)
        if guardado is not None:
            huella_guardada, respuesta = guardado
            if huella_guardada != huella:
                self.bitacora.paso(f"[{uc} · 3b] {self.nombre}: la clave {clave} ya se usó con OTRO cuerpo -> 422")
                return Respuesta(422, {"error": "Idempotency-Key reutilizada con otro cuerpo"})
            if respuesta == self.idempotencia.EN_PROCESO:
                return Respuesta(409, {"error": "la solicitud original todavía se está procesando"})
            self.bitacora.paso(f"[{uc} · 3a] {self.nombre}: la clave {clave} ya existe con el mismo cuerpo -> devuelve la respuesta guardada SIN volver a procesar")
            return respuesta
        self.idempotencia.reservar(clave, huella)
        self.bitacora.paso(f"[{uc} · 3] {self.nombre}: clave {clave} nueva, queda 'en proceso' en el almacén compartido")
        respuesta = self._despachar(solicitud)
        if respuesta.codigo >= 500:
            self.idempotencia.liberar(clave)
        else:
            self.idempotencia.guardar_respuesta(clave, huella, respuesta)
            if solicitud.ruta == "/v2/pagos":
                self.bitacora.paso(f"[UC-13 · 8] Respuesta {respuesta.codigo} guardada con la clave {clave}")
        return respuesta

    def _despachar(self, s):
        partes = [p for p in s.ruta.split("/") if p]
        try:
            if s.ruta == "/health":
                return Respuesta(200, {"estado": "ok"})
            if partes[0] == "v1":
                return self._v1(s, partes[1:])
            if partes[0] == "v2":
                return self._v2(s, partes[1:])
            return Respuesta(404, {"error": "ruta desconocida"})
        except ConflictoDerivado as derivado:
            return Respuesta(202, {"conflicto": derivado.conflicto_id, "estado": "derivado al administrador (prioridad del capitán antes de las 18:00)"})
        except SolicitudRechazada as error:
            return Respuesta(error.codigo_http, {"error": error.motivo})
        except ValorInvalido as error:
            return Respuesta(422, {"error": str(error)})
        except (KeyError, ValueError, TypeError) as error:
            return Respuesta(400, {"error": f"cuerpo inválido: {error}"})

    def _v1(self, s, p):
        if s.metodo == "POST" and p == ["reservas"]:
            franja = FranjaHoraria(s.cuerpo["fecha"], int(s.cuerpo["hora"]) * 60, 60)
            vista = self.reservas.reservar(s.cuerpo["estudiante"], s.cuerpo.get("rol", "estudiante"), s.cuerpo["recurso"], franja)
            return Respuesta(201, como_v1(vista))
        if s.metodo == "GET" and len(p) == 2 and p[0] == "reservas":
            return Respuesta(200, como_v1(self.reservas.consultar(p[1])))
        if s.metodo == "DELETE" and len(p) == 2 and p[0] == "reservas":
            vista = self.reservas.cancelar(p[1], s.cuerpo["estudiante"], s.cuerpo.get("rol", "estudiante"))
            return Respuesta(200, como_v1(vista))
        return Respuesta(404, {"error": "ruta desconocida en /v1"})

    def _franja_v2(self, cuerpo):
        return FranjaHoraria(cuerpo["fecha"], minutos_desde_texto(cuerpo["inicio"]), int(cuerpo["duracion_min"]))

    def _v2(self, s, p):
        if s.metodo == "GET" and p == ["disponibilidad"]:
            franja = self._franja_v2(s.cuerpo)
            self.bitacora.paso(f"[UC-11 · 3] {self.nombre}: franja {franja.texto()} válida")
            libres = self.reservas.buscar_disponibles(s.cuerpo["nodo"], franja)
            return Respuesta(200, {"nodo": s.cuerpo["nodo"], "libres": [d.nombre for d in libres]})

        if s.metodo == "POST" and p == ["reservas"]:
            vista = self.reservas.reservar(s.cuerpo["estudiante"], s.cuerpo.get("rol", "estudiante"), s.cuerpo["recurso"], self._franja_v2(s.cuerpo))
            return Respuesta(201, como_v2(vista))

        if s.metodo == "GET" and len(p) == 2 and p[0] == "reservas":
            return Respuesta(200, como_v2(self.reservas.consultar(p[1])))

        if s.metodo == "GET" and len(p) == 3 and p[0] == "estudiantes" and p[2] == "reservas":
            return Respuesta(200, {"reservas": [como_v2(v) for v in self.reservas.mis_reservas(p[1])]})

        if s.metodo == "POST" and len(p) == 3 and p[0] == "reservas" and p[2] == "cancelacion":
            vista = self.reservas.cancelar(p[1], s.cuerpo["solicitante"], s.cuerpo.get("rol", "estudiante"))
            return Respuesta(200, {"id": vista.id, "estado": vista.estado, "resultado": vista.resultado})

        if s.metodo == "POST" and len(p) == 3 and p[0] == "reservas" and p[2] == "no-show":
            if s.cuerpo.get("rol") != "admin":
                return Respuesta(403, {"error": "solo un administrador registra no-shows"})
            vista = self.reservas.registrar_no_show(p[1])
            return Respuesta(200, {"id": vista.id, "estado": vista.estado})

        if s.metodo == "POST" and p == ["lista-espera"]:
            franja = self._franja_v2(s.cuerpo)
            self.bitacora.paso(f"[UC-15 · 3] {self.nombre}: franja {franja.texto()} válida")
            posicion = self.lista_espera.unirse(s.cuerpo["estudiante"], s.cuerpo["recurso"], franja)
            return Respuesta(201, {"posicion": posicion})

        if s.metodo == "POST" and len(p) == 3 and p[0] == "ofertas" and p[2] == "aceptacion":
            vista = self.lista_espera.aceptar(p[1], s.cuerpo["estudiante"])
            return Respuesta(201, como_v2(vista))

        if s.metodo == "POST" and p == ["reservas-recurrentes"]:
            vistas = self.reservas.reservar_recurrente(s.cuerpo["estudiante"], s.cuerpo.get("rol", "estudiante"), s.cuerpo["recurso"], s.cuerpo["fecha_inicio"], s.cuerpo["inicio"], int(s.cuerpo["duracion_min"]), int(s.cuerpo["semanas"]), s.cuerpo.get("equipo_prestado", []), s.cuerpo.get("notas", ""))
            return Respuesta(201, {"semanas": len(vistas), "reservas": [v.id for v in vistas]})

        if s.metodo == "POST" and p == ["bloqueos"]:
            if s.cuerpo.get("rol") != "admin":
                return Respuesta(403, {"error": "solo un administrador define bloqueos"})
            destinos = [(d["recurso"], d["fecha"]) for d in s.cuerpo["destinos"]]
            clones = self.reservas.bloquear(s.cuerpo["solicitante"], s.cuerpo["motivo"], s.cuerpo["inicio"], int(s.cuerpo["duracion_min"]), s.cuerpo.get("equipo_montaje", []), destinos)
            return Respuesta(201, {"bloqueos": [{"id": c.id, "recurso": c.codigo_recurso, "fecha": c.fecha, "equipo_montaje": c.equipo_montaje} for c in clones]})

        if s.metodo == "POST" and len(p) == 3 and p[0] == "conflictos" and p[2] == "resolucion":
            if s.cuerpo.get("rol") != "admin":
                return Respuesta(403, {"error": "solo un administrador resuelve conflictos"})
            nueva = self.reservas.resolver_conflicto(p[1], s.cuerpo["decision"])
            if nueva is None:
                return Respuesta(200, {"conflicto": p[1], "estado": "MANTENIDO"})
            return Respuesta(200, {"conflicto": p[1], "estado": "REASIGNADO", "reserva": como_v2(nueva)})

        if s.metodo == "POST" and p == ["pagos"]:
            garantia = self.pagos.cobrar_garantia(s.cuerpo["reserva_id"], s.cuerpo["pagador"], s.cuerpo["monto_centavos"])
            self.reservas.confirmar_garantia_pagada(s.cuerpo["reserva_id"])
            return Respuesta(201, {"garantia": garantia.id, "estado": garantia.estado, "cargo": garantia.cargo_id, "monto": garantia.monto.texto()})

        return Respuesta(404, {"error": "ruta desconocida en /v2"})


class BalanceadorDeCarga:
    def __init__(self, instancias, bitacora):
        self.instancias = instancias
        self.bitacora = bitacora
        self._siguiente = 0
        self.respuestas_a_perder = 0

    def _revisar_salud(self):
        sanas = []
        for instancia in self.instancias:
            if instancia.salud():
                sanas.append(instancia)
        return sanas

    def enviar(self, solicitud, uc=""):
        sanas = self._revisar_salud()
        if not sanas:
            raise ConexionPerdida("no hay instancias sanas")
        instancia = sanas[self._siguiente % len(sanas)]
        self._siguiente += 1
        etiqueta = f"[{uc} · 2] " if uc else ""
        self.bitacora.paso(f"{etiqueta}Balanceador (round robin, {len(sanas)} sanas) -> {instancia.nombre}")
        respuesta = instancia.atender(solicitud)
        if self.respuestas_a_perder > 0:
            self.respuestas_a_perder -= 1
            self.bitacora.paso(f"    !! la red pierde la respuesta {respuesta.codigo} de {instancia.nombre}")
            raise ConexionPerdida("respuesta perdida en la red")
        return respuesta