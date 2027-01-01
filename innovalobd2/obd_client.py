"""Client OBD-II su CAN tramite PCAN-Basic."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from innovalobd2.decode import (
    PID_ACTUAL_TORQUE,
    PID_BOOST,
    PID_COOLANT,
    PID_REFERENCE_TORQUE,
    PID_RPM,
    SUPPORT_PIDS,
    SignalReading,
    decode_boost_bar,
    decode_coolant,
    decode_percent_torque,
    decode_reference_torque,
    decode_rpm,
    delivered_torque_nm,
    missing,
    parse_dtc_payload,
    supported_pids_from_bitmap,
)
from innovalobd2.isotp import (
    IsoTpReassembler,
    flow_control_frame,
    physical_request_id,
    single_frame,
)
from innovalobd2.pcan_basic import PCAN_BAUD_250K, PCAN_BAUD_500K, PcanBasic


BAUD_CHOICES = (
    (PCAN_BAUD_500K, "500 kbit/s"),
    (PCAN_BAUD_250K, "250 kbit/s"),
)


@dataclass
class LinkInfo:
    channel_label: str
    baud_label: str
    extended: bool
    ecu_ids: list[int] = field(default_factory=list)

    def summary(self) -> str:
        ids = "11 bit" if not self.extended else "29 bit"
        ecu = ", ".join(f"0x{item:X}" for item in self.ecu_ids) or "ECU"
        return f"{self.channel_label}, {self.baud_label}, {ids}, risposta {ecu}"


class ObdClient:
    def __init__(self, pcan: PcanBasic | None = None) -> None:
        self.pcan = pcan or PcanBasic()
        self.link: LinkInfo | None = None
        self.supported: set[int] = set()
        self._extended = False
        self._lock = threading.Lock()

    @property
    def connected(self) -> bool:
        return self.link is not None

    def disconnect(self) -> None:
        with self._lock:
            self._disconnect_locked()

    def _disconnect_locked(self) -> None:
        self.pcan.close()
        self.link = None
        self.supported = set()

    def connect(self) -> tuple[bool, str]:
        with self._lock:
            return self._connect_locked()

    def _connect_locked(self) -> tuple[bool, str]:
        status = self.pcan.probe()
        if not status.adapter_present:
            self._disconnect_locked()
            return False, status.message

        last_error = "Nessuna risposta OBD-II dal veicolo."
        for handle, label in status.channels:
            for baud, baud_label in BAUD_CHOICES:
                ok, message = self.pcan.initialize(handle, baud)
                if not ok:
                    last_error = message
                    continue
                for extended in (False, True):
                    ecu_ids = self._discover(extended)
                    if ecu_ids:
                        self._extended = extended
                        self.link = LinkInfo(label, baud_label, extended, ecu_ids)
                        self.supported = self._read_supported()
                        return True, "Collegato: " + self.link.summary()
                self.pcan.close()
        self._disconnect_locked()
        return (
            False,
            "Adattatore PEAK collegato, ma nessuna risposta OBD-II. "
            "Verificare che il quadro sia acceso, che il cavo sia inserito nella presa OBD "
            "e che il veicolo usi CAN a 500 o 250 kbit/s. "
            f"Dettaglio: {last_error}",
        )

    def read_dtcs(self) -> tuple[list[str], list[str], str]:
        with self._lock:
            return self._read_dtcs_locked()

    def _read_dtcs_locked(self) -> tuple[list[str], list[str], str]:
        if not self.connected:
            return [], [], "Nessun collegamento al veicolo."
        stored = self._read_dtc_mode(0x03, 0x43)
        pending = self._read_dtc_mode(0x07, 0x47)
        if stored is None or pending is None:
            return [], [], "L'ECU non ha risposto alla lettura dei codici."
        return stored, pending, ""

    def clear_dtcs(self) -> tuple[bool, str]:
        with self._lock:
            return self._clear_dtcs_locked()

    def _clear_dtcs_locked(self) -> tuple[bool, str]:
        if not self.connected:
            return False, "Nessun collegamento al veicolo."
        responses = self.request(bytes([0x04]), timeout=1.5)
        if not responses:
            return False, "L'ECU non ha confermato la cancellazione."
        if any(payload and payload[0] == 0x44 for payload in responses.values()):
            return True, "Cancellazione confermata dall'ECU."
        if any(payload and payload[0] == 0x7F for payload in responses.values()):
            return False, "L'ECU ha rifiutato la cancellazione."
        return False, "Risposta di cancellazione non riconosciuta."

    def read_live(self) -> dict[str, SignalReading]:
        with self._lock:
            return self._read_live_locked()

    def _read_live_locked(self) -> dict[str, SignalReading]:
        if not self.connected:
            reason = "Nessun collegamento al veicolo"
            return {
                "rpm": missing("rpm", "Giri motore", "giri/min", reason),
                "torque": missing("torque", "Coppia erogata", "N·m", reason),
                "boost": missing("boost", "Pressione turbo", "bar", reason),
                "coolant": missing("coolant", "Temperatura liquido di raffreddamento", "°C", reason),
                "oil": missing("oil", "Pressione olio motore", "bar", reason),
            }

        rpm = self._pid_value(PID_RPM, decode_rpm)
        coolant = self._pid_value(PID_COOLANT, decode_coolant)
        percent = self._pid_raw(PID_ACTUAL_TORQUE)
        reference = self._pid_raw(PID_REFERENCE_TORQUE)
        boost_raw = self._pid_raw(PID_BOOST)

        readings: dict[str, SignalReading] = {}
        if rpm is None:
            readings["rpm"] = missing(
                "rpm",
                "Giri motore",
                "giri/min",
                "PID 0x0C non supportato o senza risposta",
            )
        else:
            readings["rpm"] = SignalReading(
                "rpm", "Giri motore", rpm, "giri/min", "PID standard 0x0C", "PID 0x0C"
            )

        percent_value = decode_percent_torque(percent) if percent is not None else None
        reference_value = decode_reference_torque(reference) if reference is not None else None
        torque_nm = delivered_torque_nm(percent_value, reference_value)
        if torque_nm is not None:
            readings["torque"] = SignalReading(
                "torque",
                "Coppia erogata",
                torque_nm,
                "N·m",
                f"PID 0x62 ({percent_value:.0f} %) × PID 0x63 ({reference_value:.0f} N·m)",
                "PID 0x62 e 0x63",
            )
        elif percent_value is not None:
            readings["torque"] = SignalReading(
                "torque",
                "Coppia erogata",
                percent_value,
                "%",
                "L'ECU ha fornito solo la coppia percentuale (PID 0x62). "
                "La coppia di riferimento (PID 0x63) non è disponibile, quindi i N·m non sono calcolati.",
                "PID 0x62",
            )
        else:
            readings["torque"] = missing(
                "torque",
                "Coppia erogata",
                "N·m",
                "PID 0x62 non supportato o senza risposta",
            )

        if boost_raw is None:
            readings["boost"] = missing(
                "boost",
                "Pressione turbo",
                "bar",
                "PID 0x70 non supportato o senza risposta",
            )
        else:
            boost, detail = decode_boost_bar(boost_raw)
            if boost is None:
                readings["boost"] = missing("boost", "Pressione turbo", "bar", detail)
            else:
                readings["boost"] = SignalReading(
                    "boost", "Pressione turbo", boost, "bar", detail, "PID 0x70"
                )

        if coolant is None:
            readings["coolant"] = missing(
                "coolant",
                "Temperatura liquido di raffreddamento",
                "°C",
                "PID 0x05 non supportato o senza risposta",
            )
        else:
            readings["coolant"] = SignalReading(
                "coolant",
                "Temperatura liquido di raffreddamento",
                coolant,
                "°C",
                "PID standard 0x05",
                "PID 0x05",
            )

        readings["oil"] = missing(
            "oil",
            "Pressione olio motore",
            "bar",
            "Nessun PID OBD-II standard fornisce la pressione olio. "
            "Serve un PID del costruttore, che questa app non inventa e non interroga.",
        )
        return readings

    def request(self, payload: bytes, timeout: float = 0.4) -> dict[int, bytes]:
        if self.pcan.channel is None:
            return {}
        self._drain_quiet()
        request_id = 0x18DB33F1 if self._extended else 0x7DF
        ok, _ = self.pcan.write(request_id, single_frame(payload), self._extended)
        if not ok:
            return {}
        return self._collect(timeout)

    def _discover(self, extended: bool) -> list[int]:
        self._extended = extended
        self._drain_quiet()
        request_id = 0x18DB33F1 if extended else 0x7DF
        ok, _ = self.pcan.write(request_id, single_frame(bytes([0x01, 0x00])), extended)
        if not ok:
            return []
        responses = self._collect(0.5)
        found = []
        for can_id, payload in responses.items():
            if payload and payload[0] == 0x41:
                found.append(can_id)
        return sorted(found)

    def _read_supported(self) -> set[int]:
        supported: set[int] = set()
        for base in SUPPORT_PIDS:
            if base != 0x00 and base not in supported:
                break
            raw = self._pid_raw(base, ignore_support=True)
            if raw is None:
                break
            supported |= supported_pids_from_bitmap(base, raw)
        return supported

    def _pid_supported(self, pid: int) -> bool:
        if not self.supported:
            return True
        return pid in self.supported

    def _pid_raw(self, pid: int, ignore_support: bool = False) -> bytes | None:
        if not ignore_support and not self._pid_supported(pid):
            return None
        responses = self.request(bytes([0x01, pid]), timeout=0.35)
        chosen = self._prefer_engine(responses)
        if chosen is None:
            return None
        payload = chosen
        if len(payload) >= 2 and payload[0] == 0x7F:
            return None
        if len(payload) < 2 or payload[0] != 0x41 or payload[1] != pid:
            return None
        return payload[2:]

    def _pid_value(self, pid: int, decoder) -> float | None:
        raw = self._pid_raw(pid)
        if raw is None:
            return None
        return decoder(raw)

    def _read_dtc_mode(self, mode: int, positive: int) -> list[str] | None:
        responses = self.request(bytes([mode]), timeout=1.2)
        if not responses:
            return None
        codes: list[str] = []
        saw_positive = False
        for payload in responses.values():
            if payload and payload[0] == positive:
                saw_positive = True
                for code in parse_dtc_payload(payload, positive):
                    if code not in codes:
                        codes.append(code)
        if not saw_positive:
            return None
        return codes

    def _prefer_engine(self, responses: dict[int, bytes]) -> bytes | None:
        if not responses:
            return None
        preferred = (0x7E8, 0x18DAF110)
        for can_id in preferred:
            if can_id in responses:
                return responses[can_id]
        # Prima risposta utile, ordine stabile.
        for can_id in sorted(responses):
            return responses[can_id]
        return None

    def _collect(self, timeout: float) -> dict[int, bytes]:
        reasm = IsoTpReassembler()
        done: dict[int, bytes] = {}
        deadline = time.monotonic() + timeout
        idle_deadline = deadline
        while time.monotonic() < idle_deadline:
            frame = self.pcan.read()
            if frame is None:
                time.sleep(0.002)
                continue
            if not self._is_obd_response(frame.can_id, frame.extended):
                continue
            message, need_fc = reasm.feed(frame.can_id, frame.data)
            if need_fc:
                flow_id = physical_request_id(frame.can_id, frame.extended)
                self.pcan.write(flow_id, flow_control_frame(), frame.extended)
                idle_deadline = min(deadline + 0.4, time.monotonic() + 0.5)
            if message is not None:
                payload = message.payload
                # Risposta negativa con codice 0x78: richiesta ancora in corso.
                if len(payload) >= 3 and payload[0] == 0x7F and payload[2] == 0x78:
                    idle_deadline = min(deadline + 1.0, time.monotonic() + 1.0)
                    continue
                done[message.can_id] = payload
                idle_deadline = min(deadline, time.monotonic() + 0.05)
        return done

    def _is_obd_response(self, can_id: int, extended: bool) -> bool:
        if extended != self._extended:
            return False
        if extended:
            return (can_id & 0xFFFFFF00) == 0x18DAF100
        return 0x7E8 <= can_id <= 0x7EF

    def _drain_quiet(self) -> None:
        end = time.monotonic() + 0.02
        while time.monotonic() < end:
            if self.pcan.read() is None:
                break
