from dataclasses import dataclass
from datetime import date


class ValorInvalido(Exception):
    pass


def texto_hora(minutos):
    horas = minutos // 60
    resto = minutos % 60
    return f"{horas:02d}:{resto:02d}"


def minutos_desde_texto(texto):
    partes = texto.split(":")
    if len(partes) != 2 or not partes[0].isdigit() or not partes[1].isdigit():
        raise ValorInvalido(f"hora inválida: {texto}")
    return int(partes[0]) * 60 + int(partes[1])


@dataclass(frozen=True)
class FranjaHoraria:
    fecha: str
    inicio: int
    duracion: int

    def __post_init__(self):
        try:
            date.fromisoformat(self.fecha)
        except (ValueError, TypeError):
            raise ValorInvalido(f"fecha inválida: {self.fecha}")
        if not isinstance(self.inicio, int) or not isinstance(self.duracion, int):
            raise ValorInvalido("inicio y duración deben ser números enteros")
        if self.inicio < 0 or self.inicio % 30 != 0:
            raise ValorInvalido("la franja debe empezar en punto o a la media hora")
        if self.duracion <= 0 or self.duracion % 30 != 0:
            raise ValorInvalido("la duración debe ser un múltiplo positivo de 30 minutos")
        if self.inicio + self.duracion > 24 * 60:
            raise ValorInvalido("la franja no puede pasar de la medianoche")

    @property
    def fin(self):
        return self.inicio + self.duracion

    def se_solapa_con(self, otra):
        return self.fecha == otra.fecha and self.inicio < otra.fin and otra.inicio < self.fin

    def segundo_de_inicio(self):
        return date.fromisoformat(self.fecha).toordinal() * 86400 + self.inicio * 60

    def texto(self):
        return f"{self.fecha} {texto_hora(self.inicio)}-{texto_hora(self.fin)}"


@dataclass(frozen=True)
class Dinero:
    centavos: int
    moneda: str = "USD"

    def __post_init__(self):
        if not isinstance(self.centavos, int) or self.centavos < 0:
            raise ValorInvalido("el dinero se guarda en centavos enteros y no puede ser negativo")
        if self.moneda != "USD":
            raise ValorInvalido("ReservaU solo maneja dólares")

    def texto(self):
        return f"${self.centavos // 100}.{self.centavos % 100:02d}"


@dataclass(frozen=True)
class ReglaDeFranja:
    duraciones: tuple
    minutos_de_inicio: tuple

    def admite(self, franja):
        return franja.duracion in self.duraciones and (franja.inicio % 60) in self.minutos_de_inicio


@dataclass(frozen=True)
class HorarioDeSede:
    nombre_sede: str
    apertura: int
    cierre: int

    def admite(self, franja):
        return franja.inicio >= self.apertura * 60 and franja.fin <= self.cierre * 60

    def texto(self):
        return f"{self.nombre_sede} abre de {self.apertura}:00 a {self.cierre}:00"


def fecha_de_segundos(segundos):
    return date.fromordinal(segundos // 86400).isoformat()


POR_HORAS = ReglaDeFranja(duraciones=(60,), minutos_de_inicio=(0,))
POR_BLOQUES_DE_SALA = ReglaDeFranja(duraciones=(30, 60, 90), minutos_de_inicio=(0, 30))
HORARIO_NORTE = HorarioDeSede("Campus Norte", 6, 22)
HORARIO_SUR = HorarioDeSede("Campus Sur", 7, 23)