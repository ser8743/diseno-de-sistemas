from dataclasses import dataclass
from dominio.valores import ValorInvalido


@dataclass(frozen=True)
class Disponible:
    codigo: str
    nombre: str


class NodoEspacio:
    def __init__(self, codigo, nombre):
        self.codigo = codigo
        self.nombre = nombre

    def buscar_libres(self, franja, esta_libre):
        raise NotImplementedError

    def reservables(self):
        raise NotImplementedError


class Agrupacion(NodoEspacio):
    def __init__(self, nivel, codigo, nombre):
        super().__init__(codigo, nombre)
        self.nivel = nivel
        self._hijos = []

    def agregar(self, hijo):
        self._hijos.append(hijo)
        return hijo

    def buscar_libres(self, franja, esta_libre):
        resultado = []
        for hijo in self._hijos:
            resultado = resultado + hijo.buscar_libres(franja, esta_libre)
        return resultado

    def reservables(self):
        resultado = []
        for hijo in self._hijos:
            resultado = resultado + hijo.reservables()
        return resultado


class RecursoReservable(NodoEspacio):
    def __init__(self, codigo, nombre, tipo, sede, regla, horario, calendario_id=None, partes=("unica",)):
        super().__init__(codigo, nombre)
        self.tipo = tipo
        self.sede = sede
        self.regla = regla
        self.horario = horario
        self.calendario_id = calendario_id or codigo
        self.partes = tuple(partes)
        self._accesorios = []

    def agregar(self, accesorio):
        self._accesorios.append(accesorio)
        return accesorio

    def admite(self, franja):
        return self.regla.admite(franja) and self.horario.admite(franja)

    def validar_franja(self, franja):
        if not self.regla.admite(franja):
            raise ValorInvalido(f"{self.nombre} no admite la franja {franja.texto()}")
        if not self.horario.admite(franja):
            raise ValorInvalido(f"fuera del horario permitido: {self.horario.texto()}")

    def buscar_libres(self, franja, esta_libre):
        resultado = []
        if self.admite(franja) and esta_libre(self.calendario_id, self.partes, franja):
            resultado.append(Disponible(self.codigo, self.nombre))
        for accesorio in self._accesorios:
            resultado = resultado + accesorio.buscar_libres(franja, esta_libre)
        return resultado

    def reservables(self):
        resultado = [self]
        for accesorio in self._accesorios:
            resultado = resultado + accesorio.reservables()
        return resultado


class CanchaDivisible(NodoEspacio):
    def __init__(self, codigo, nombre, sede, regla, horario):
        super().__init__(codigo, nombre)
        self.completa = RecursoReservable(codigo, nombre + " (completa)", "cancha", sede, regla, horario, codigo, ("A", "B"))
        self.mitad_a = RecursoReservable(codigo + "-A", nombre + " (mitad A)", "cancha", sede, regla, horario, codigo, ("A",))
        self.mitad_b = RecursoReservable(codigo + "-B", nombre + " (mitad B)", "cancha", sede, regla, horario, codigo, ("B",))

    def buscar_libres(self, franja, esta_libre):
        return self.completa.buscar_libres(franja, esta_libre) + self.mitad_a.buscar_libres(franja, esta_libre) + self.mitad_b.buscar_libres(franja, esta_libre)

    def reservables(self):
        return [self.completa, self.mitad_a, self.mitad_b]