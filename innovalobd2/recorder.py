"""Registrazione sessione, grafico e salvataggio su file scelti dall'utente."""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime

from innovalobd2.decode import SignalReading


SIGNAL_ORDER = (
    ("rpm", "Giri motore", "giri/min"),
    ("torque", "Coppia erogata", "N·m"),
    ("boost", "Pressione turbo", "bar"),
    ("coolant", "Temperatura liquido raffreddamento", "°C"),
    ("oil", "Pressione olio motore", "bar"),
)


def chart_limits(values: list[float]) -> tuple[float, float]:
    """Limiti dell'asse verticale. I valori possono stare sotto 0 e sopra 1."""
    low = min(values)
    high = max(values)
    if low == high:
        pad = max(abs(low) * 0.05, 0.5)
        return low - pad, high + pad
    pad = (high - low) * 0.08
    return low - pad, high + pad


@dataclass
class Sample:
    elapsed_s: float
    mode: str
    readings: dict[str, SignalReading]


@dataclass
class SessionRecorder:
    mode: str = "veicolo"
    samples: list[Sample] = field(default_factory=list)
    recording: bool = False
    started_at: datetime | None = None

    def start(self, mode: str) -> None:
        self.mode = mode
        self.samples = []
        self.recording = True
        self.started_at = datetime.now()

    def stop(self) -> None:
        self.recording = False

    def add(self, elapsed_s: float, readings: dict[str, SignalReading]) -> None:
        if not self.recording:
            return
        self.samples.append(Sample(elapsed_s, self.mode, readings))

    def save_csv(self, path: str) -> None:
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle, delimiter=";")
            header = ["tempo_s", "modalita"]
            for key, label, unit in SIGNAL_ORDER:
                header.append(f"{label} [{unit}]")
                header.append(f"{label} stato")
            writer.writerow(header)
            for sample in self.samples:
                row: list[str] = [f"{sample.elapsed_s:.3f}", sample.mode]
                for key, _label, _unit in SIGNAL_ORDER:
                    reading = sample.readings.get(key)
                    if reading is None or reading.value is None:
                        row.append("")
                        row.append(reading.detail if reading else "L'ECU non ha fornito il valore")
                    else:
                        row.append(f"{reading.value:.4f}".replace(".", ","))
                        row.append(reading.detail)
                writer.writerow(row)

    def save_chart(self, path: str) -> None:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure

        fig = Figure(figsize=(10.5, 11.5), dpi=120)
        FigureCanvasAgg(fig)
        axes = fig.subplots(5, 1, sharex=True)
        title = "InnovalOBD2 — sessione registrata"
        if self.mode == "simulazione":
            title += " — SIMULAZIONE, dati non reali"
        fig.suptitle(title, fontsize=13)
        times = [sample.elapsed_s for sample in self.samples]
        for axis, (key, label, unit) in zip(axes, SIGNAL_ORDER):
            values = []
            xs = []
            for sample in self.samples:
                reading = sample.readings.get(key)
                if reading is not None and reading.value is not None:
                    xs.append(sample.elapsed_s)
                    values.append(reading.value)
            axis.set_ylabel(unit)
            axis.grid(True, alpha=0.35)
            if values:
                axis.plot(xs, values, color="#0b6e4f", linewidth=1.6)
                axis.set_ylim(*chart_limits(values))
                axis.set_title(label, loc="left", fontsize=10)
            else:
                axis.set_title(f"{label} — l'ECU non ha fornito il valore", loc="left", fontsize=10)
                axis.set_yticks([])
                axis.text(
                    0.5,
                    0.5,
                    "Nessun dato",
                    transform=axis.transAxes,
                    ha="center",
                    va="center",
                    color="#8a1c1c",
                )
            if not times:
                axis.set_xlim(0, 1)
        axes[-1].set_xlabel("Tempo (s)")
        fig.tight_layout()
        fig.savefig(path)
