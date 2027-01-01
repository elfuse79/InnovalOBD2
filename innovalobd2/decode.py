"""Decodifica PID OBD-II standard e codici di guasto (DTC)."""

from __future__ import annotations

from dataclasses import dataclass


UNAVAILABLE = "L'ECU non ha fornito il valore"

# PID standard usati dall'app. La pressione olio motore non ha un PID
# Mode 01 SAE J1979: non viene richiesta con un identificativo inventato.
PID_COOLANT = 0x05
PID_MAP = 0x0B
PID_RPM = 0x0C
PID_BARO = 0x33
PID_ACTUAL_TORQUE = 0x62
PID_REFERENCE_TORQUE = 0x63
PID_BOOST = 0x70

SUPPORT_PIDS = (0x00, 0x20, 0x40, 0x60, 0x80)


@dataclass(frozen=True)
class SignalReading:
    key: str
    label: str
    value: float | None
    unit: str
    detail: str
    source: str

    @property
    def available(self) -> bool:
        return self.value is not None

    def display(self) -> str:
        if self.value is None:
            return UNAVAILABLE
        if self.unit == "giri/min":
            return f"{self.value:.0f} {self.unit}"
        if self.unit == "°C":
            return f"{self.value:.0f} {self.unit}"
        if self.unit == "N·m":
            return f"{self.value:.1f} {self.unit}"
        if self.unit == "bar":
            return f"{self.value:.2f} {self.unit}"
        if self.unit == "%":
            return f"{self.value:.0f} {self.unit}"
        return f"{self.value:g} {self.unit}".strip()


def missing(key: str, label: str, unit: str, detail: str) -> SignalReading:
    return SignalReading(key, label, None, unit, detail, "")


def decode_rpm(data: bytes) -> float | None:
    if len(data) < 2:
        return None
    return ((data[0] << 8) | data[1]) / 4.0


def decode_coolant(data: bytes) -> float | None:
    if len(data) < 1:
        return None
    return float(data[0] - 40)


def decode_percent_torque(data: bytes) -> float | None:
    if len(data) < 1:
        return None
    return float(data[0] - 125)


def decode_reference_torque(data: bytes) -> float | None:
    if len(data) < 2:
        return None
    return float((data[0] << 8) | data[1])


def decode_boost_bar(data: bytes) -> tuple[float | None, str]:
    """Pressione turbo dal PID 0x70, sensore A, se il bit di supporto è attivo.

    Il valore SAE è in kPa assoluti, scala 0,03125 kPa/bit. Viene mostrato in bar.
    """
    if len(data) < 5:
        return None, "Risposta PID 0x70 incompleta"
    supported = data[0]
    sensor_a = bool(supported & 0x02)
    if not sensor_a:
        return None, "Il PID 0x70 non dichiara il sensore di pressione turbo A"
    raw = (data[3] << 8) | data[4]
    kpa = raw * 0.03125
    return kpa / 100.0, "PID 0x70 sensore A (pressione assoluta)"


def delivered_torque_nm(percent: float | None, reference_nm: float | None) -> float | None:
    if percent is None or reference_nm is None:
        return None
    return (percent / 100.0) * reference_nm


def supported_pids_from_bitmap(base_pid: int, data: bytes) -> set[int]:
    """base_pid è 0x00, 0x20, ... I 4 byte indicano i PID successivi."""
    found: set[int] = set()
    if len(data) < 4:
        return found
    bits = int.from_bytes(data[:4], "big")
    for index in range(32):
        if bits & (1 << (31 - index)):
            found.add(base_pid + index + 1)
    return found


def decode_dtc_pair(high: int, low: int) -> str | None:
    if high == 0 and low == 0:
        return None
    family = "PCBU"[(high >> 6) & 0x03]
    first = (high >> 4) & 0x03
    second = high & 0x0F
    return f"{family}{first:X}{second:X}{low:02X}"


def parse_dtc_payload(payload: bytes, positive_sid: int) -> list[str]:
    """Estrae i DTC da una risposta Mode 03 (0x43) o Mode 07 (0x47) su CAN.

    Su ISO 15765-4 il primo byte dopo il SID è il numero di codici.
    """
    if not payload or payload[0] != positive_sid:
        return []
    body = payload[1:]
    if not body:
        return []
    count = body[0]
    raw = body[1:]
    codes: list[str] = []
    # Se il conteggio non torna, si leggono comunque le coppie complete.
    pairs = len(raw) // 2
    limit = count if 0 < count <= pairs else pairs
    for i in range(limit):
        code = decode_dtc_pair(raw[2 * i], raw[2 * i + 1])
        if code:
            codes.append(code)
    return codes


DTC_DESCRIPTIONS = {
    "P0100": "Circuito del misuratore di massa d'aria",
    "P0101": "Misuratore di massa d'aria: valore fuori intervallo",
    "P0115": "Circuito del sensore temperatura liquido di raffreddamento",
    "P0128": "Termostato: temperatura sotto la soglia di regolazione",
    "P0130": "Circuito della sonda lambda, bancata 1 sensore 1",
    "P0171": "Miscela troppo povera, bancata 1",
    "P0172": "Miscela troppo ricca, bancata 1",
    "P0174": "Miscela troppo povera, bancata 2",
    "P0201": "Circuito iniettore cilindro 1",
    "P0234": "Sovralimentazione: pressione turbo oltre il limite",
    "P0299": "Sovralimentazione: pressione turbo insufficiente",
    "P0300": "Mancate accensioni casuali o su più cilindri",
    "P0301": "Mancata accensione cilindro 1",
    "P0302": "Mancata accensione cilindro 2",
    "P0303": "Mancata accensione cilindro 3",
    "P0304": "Mancata accensione cilindro 4",
    "P0325": "Circuito del sensore di detonazione",
    "P0335": "Circuito del sensore di giri albero motore",
    "P0340": "Circuito del sensore albero a camme",
    "P0401": "Ricircolo gas di scarico: flusso insufficiente",
    "P0420": "Efficienza del catalizzatore sotto soglia, bancata 1",
    "P0430": "Efficienza del catalizzatore sotto soglia, bancata 2",
    "P0442": "Perdita piccola nel sistema evaporativo",
    "P0500": "Sensore velocità veicolo",
    "P0507": "Regime minimo più alto del previsto",
    "P0562": "Tensione di sistema bassa",
    "P0700": "Richiesta spia dal controllo trasmissione",
}


def describe_dtc(code: str) -> str:
    return DTC_DESCRIPTIONS.get(code, "Descrizione non disponibile per questo codice")
