from casos_de_uso.puertos import Catalogo
from dominio.espacios import Agrupacion, RecursoReservable, CanchaDivisible
from dominio.valores import POR_HORAS, POR_BLOQUES_DE_SALA, HORARIO_NORTE, HORARIO_SUR


class CatalogoEnMemoria(Catalogo):
    def __init__(self):
        self._nodos = {}
        self._recursos = {}
        self.raiz = self._armar()

    def _registrar(self, nodo):
        self._nodos[nodo.codigo] = nodo
        return nodo

    def _armar(self):
        r = self._registrar
        universidad = r(Agrupacion("universidad", "universidad", "Universidad"))

        norte = r(universidad.agregar(Agrupacion("campus", "campus-norte", "Campus Norte")))
        biblioteca = r(norte.agregar(Agrupacion("edificio", "biblioteca", "Biblioteca")))
        piso1 = r(biblioteca.agregar(Agrupacion("piso", "biblioteca-p1", "Biblioteca piso 1")))
        piso2 = r(biblioteca.agregar(Agrupacion("piso", "biblioteca-p2", "Biblioteca piso 2")))
        sala101 = r(piso1.agregar(RecursoReservable("sala-101", "Sala 101", "sala", "norte", POR_BLOQUES_DE_SALA, HORARIO_NORTE)))
        r(sala101.agregar(RecursoReservable("proyector-101", "Proyector de la sala 101", "proyector", "norte", POR_BLOQUES_DE_SALA, HORARIO_NORTE)))
        r(piso1.agregar(RecursoReservable("sala-102", "Sala 102", "sala", "norte", POR_BLOQUES_DE_SALA, HORARIO_NORTE)))
        sala201 = r(piso2.agregar(RecursoReservable("sala-201", "Sala 201", "sala", "norte", POR_BLOQUES_DE_SALA, HORARIO_NORTE)))
        r(sala201.agregar(RecursoReservable("proyector-201", "Proyector de la sala 201", "proyector", "norte", POR_BLOQUES_DE_SALA, HORARIO_NORTE)))
        r(piso2.agregar(RecursoReservable("sala-202", "Sala 202", "sala", "norte", POR_BLOQUES_DE_SALA, HORARIO_NORTE)))

        deportes = r(norte.agregar(Agrupacion("edificio", "complejo-norte", "Complejo deportivo Norte")))
        principal = r(deportes.agregar(CanchaDivisible("cancha-principal", "Cancha principal", "norte", POR_HORAS, HORARIO_NORTE)))
        r(principal.mitad_a)
        r(principal.mitad_b)
        r(deportes.agregar(RecursoReservable("cancha-2", "Cancha 2", "cancha", "norte", POR_HORAS, HORARIO_NORTE)))
        bodega = r(deportes.agregar(Agrupacion("piso", "bodega-norte", "Bodega de equipos")))
        r(bodega.agregar(RecursoReservable("balones-1", "Set de balones 1", "equipo", "norte", POR_HORAS, HORARIO_NORTE)))
        r(bodega.agregar(RecursoReservable("redes-1", "Juego de redes 1", "equipo", "norte", POR_HORAS, HORARIO_NORTE)))
        r(bodega.agregar(RecursoReservable("chalecos-1", "Chalecos 1", "equipo", "norte", POR_HORAS, HORARIO_NORTE)))

        sur = r(universidad.agregar(Agrupacion("campus", "campus-sur", "Campus Sur")))
        deportes_sur = r(sur.agregar(Agrupacion("edificio", "complejo-sur", "Complejo deportivo Sur")))
        r(deportes_sur.agregar(RecursoReservable("cancha-sur-1", "Cancha Sur 1", "cancha", "sur", POR_HORAS, HORARIO_SUR)))

        for recurso in universidad.reservables():
            self._recursos[recurso.codigo] = recurso
        return universidad

    def nodo(self, codigo):
        return self._nodos.get(codigo)

    def recurso(self, codigo):
        return self._recursos.get(codigo)