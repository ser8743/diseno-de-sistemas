import sqlite3
from casos_de_uso.puertos import RepositorioDeReservas
from dominio.calendario import CalendarioDeRecurso


class VersionDesactualizada(Exception):
    pass


class RepositorioEnMemoria(RepositorioDeReservas):
    def __init__(self):
        self._calendarios = {}
        self._ubicacion = {}
        self.lecturas_de_ocupacion = 0

    def obtener_calendario(self, calendario_id, fecha):
        version, filas = self._calendarios.get((calendario_id, fecha), (0, []))
        return CalendarioDeRecurso.reconstruir(calendario_id, fecha, version, list(filas))

    def guardar(self, calendario):
        clave = (calendario.id, calendario.fecha)
        version_actual = self._calendarios.get(clave, (0, []))[0]
        if version_actual != calendario.version:
            raise VersionDesactualizada(f"{clave} cambió mientras se modificaba")
        filas = calendario.filas()
        self._calendarios[clave] = (version_actual + 1, filas)
        for fila in filas:
            self._ubicacion[fila[0]] = clave
        calendario.marcar_guardado(version_actual + 1)

    def ubicar_reserva(self, reserva_id):
        return self._ubicacion.get(reserva_id)

    def reservas_de_estudiante(self, estudiante_id):
        resultado = []
        for (calendario_id, fecha) in self._calendarios:
            for vista in self.obtener_calendario(calendario_id, fecha).reservas():
                if vista.estudiante_id == estudiante_id:
                    resultado.append(vista)
        return resultado

    def ocupacion(self, calendario_id, fecha):
        self.lecturas_de_ocupacion += 1
        return self.obtener_calendario(calendario_id, fecha).ocupacion()


class RepositorioSQLite(RepositorioDeReservas):
    def __init__(self, ruta=":memory:"):
        self.conexion = sqlite3.connect(ruta, check_same_thread=False)
        self.conexion.execute('CREATE TABLE IF NOT EXISTS calendarios (\n            calendario_id TEXT, fecha TEXT, version INTEGER,\n            PRIMARY KEY (calendario_id, fecha))')
        self.conexion.execute('CREATE TABLE IF NOT EXISTS reservas (\n            id TEXT PRIMARY KEY, calendario_id TEXT, fecha TEXT, codigo_recurso TEXT,\n            estudiante_id TEXT, rol_creador TEXT, inicio INTEGER, duracion INTEGER,\n            partes TEXT, estado TEXT, requiere_garantia INTEGER, resultado TEXT)')
        self.conexion.execute("CREATE INDEX IF NOT EXISTS idx_estudiante ON reservas (estudiante_id)")
        self.conexion.commit()
        self.lecturas_de_ocupacion = 0

    def obtener_calendario(self, calendario_id, fecha):
        fila = self.conexion.execute("SELECT version FROM calendarios WHERE calendario_id = ? AND fecha = ?", (calendario_id, fecha)).fetchone()
        version = fila[0] if fila else 0
        filas = self.conexion.execute('SELECT id, codigo_recurso, estudiante_id, rol_creador, inicio, duracion, partes,\n                      estado, requiere_garantia, resultado\n               FROM reservas WHERE calendario_id = ? AND fecha = ? ORDER BY id', (calendario_id, fecha)).fetchall()
        return CalendarioDeRecurso.reconstruir(calendario_id, fecha, version, filas)

    def guardar(self, calendario):
        cursor = self.conexion.cursor()
        if calendario.version == 0:
            try:
                cursor.execute("INSERT INTO calendarios VALUES (?, ?, 1)", (calendario.id, calendario.fecha))
            except sqlite3.IntegrityError:
                self.conexion.rollback()
                raise VersionDesactualizada("otro proceso creó este calendario primero")
        else:
            cursor.execute('UPDATE calendarios SET version = version + 1\n                              WHERE calendario_id = ? AND fecha = ? AND version = ?', (calendario.id, calendario.fecha, calendario.version))
            if cursor.rowcount != 1:
                self.conexion.rollback()
                raise VersionDesactualizada("el calendario cambió mientras se modificaba")
        for (id, codigo, estudiante, rol, inicio, duracion, partes, estado, garantia, resultado) in calendario.filas():
            cursor.execute("INSERT OR REPLACE INTO reservas VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (id, calendario.id, calendario.fecha, codigo, estudiante, rol, inicio, duracion, partes, estado, int(garantia), resultado))
        self.conexion.commit()
        calendario.marcar_guardado(calendario.version + 1)

    def ubicar_reserva(self, reserva_id):
        fila = self.conexion.execute("SELECT calendario_id, fecha FROM reservas WHERE id = ?", (reserva_id,)).fetchone()
        return (fila[0], fila[1]) if fila else None

    def reservas_de_estudiante(self, estudiante_id):
        claves = self.conexion.execute("SELECT DISTINCT calendario_id, fecha FROM reservas WHERE estudiante_id = ?", (estudiante_id,)).fetchall()
        resultado = []
        for calendario_id, fecha in claves:
            for vista in self.obtener_calendario(calendario_id, fecha).reservas():
                if vista.estudiante_id == estudiante_id:
                    resultado.append(vista)
        return resultado

    def ocupacion(self, calendario_id, fecha):
        self.lecturas_de_ocupacion += 1
        return self.obtener_calendario(calendario_id, fecha).ocupacion()