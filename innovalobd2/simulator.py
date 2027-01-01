"""Sorgente dimostrativa, separata dall'adattatore reale.

I valori prodotti qui non provengono dal veicolo e vanno mostrati solo
con la modalità simulazione chiaramente attiva.
"""

from __future__ import annotations

import math
import time

from innovalobd2.decode import SignalReading


class DemoSource:
    mode_name = "simulazione"

    def __init__(self) -> None:
        self._t0 = time.monotonic()
        self.stored = ["P0300", "P0171"]
        self.pending = ["P0420"]

    def reset_clock(self) -> None:
        self._t0 = time.monotonic()

    def elapsed(self) -> float:
        return time.monotonic() - self._t0

    def read_live(self) -> dict[str, SignalReading]:
        t = self.elapsed()
        rpm = 850 + 1400 * (0.5 + 0.5 * math.sin(t / 3.2)) + 180 * math.sin(t * 1.7)
        torque = 40 + 90 * (0.5 + 0.5 * math.sin(t / 3.2 + 0.4))
        boost = 0.98 + 0.55 * max(0.0, math.sin(t / 3.2))
        coolant = min(92.0, 68.0 + t * 0.35)
        oil = 1.4 + 1.8 * (rpm / 4000.0)
        return {
            "rpm": SignalReading(
                "rpm", "Giri motore", rpm, "giri/min", "Valore simulato", "simulazione"
            ),
            "torque": SignalReading(
                "torque", "Coppia erogata", torque, "N·m", "Valore simulato", "simulazione"
            ),
            "boost": SignalReading(
                "boost", "Pressione turbo", boost, "bar", "Valore simulato", "simulazione"
            ),
            "coolant": SignalReading(
                "coolant",
                "Temperatura liquido di raffreddamento",
                coolant,
                "°C",
                "Valore simulato",
                "simulazione",
            ),
            "oil": SignalReading(
                "oil",
                "Pressione olio motore",
                oil,
                "bar",
                "Valore simulato. Sul veicolo questo dato non ha un PID OBD-II standard.",
                "simulazione",
            ),
        }

    def read_dtcs(self) -> tuple[list[str], list[str], str]:
        return list(self.stored), list(self.pending), ""

    def clear_dtcs(self) -> tuple[bool, str]:
        self.stored = []
        self.pending = []
        return True, "Simulazione: i codici dimostrativi sono stati cancellati."
