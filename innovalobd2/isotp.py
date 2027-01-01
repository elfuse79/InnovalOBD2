"""ISO 15765-2 (ISO-TP) minimo per richieste OBD-II su CAN classico."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class IsoTpMessage:
    can_id: int
    payload: bytes


@dataclass
class _Assembly:
    total: int
    data: bytearray = field(default_factory=bytearray)
    next_seq: int = 1


class IsoTpReassembler:
    """Ricostruisce i payload ISO-TP. Non invia nulla: chi riceve decide il flow control."""

    def __init__(self) -> None:
        self._pending: dict[int, _Assembly] = {}

    def feed(self, can_id: int, data: bytes) -> tuple[IsoTpMessage | None, bool]:
        """Restituisce (messaggio completo o None, serve flow control)."""
        if not data:
            return None, False
        pci_type = data[0] >> 4
        if pci_type == 0x0:
            length = data[0] & 0x0F
            if length == 0 or length > 7 or len(data) < 1 + length:
                return None, False
            return IsoTpMessage(can_id, bytes(data[1 : 1 + length])), False
        if pci_type == 0x1:
            if len(data) < 2:
                return None, False
            total = ((data[0] & 0x0F) << 8) | data[1]
            if total < 8:
                return None, False
            chunk = bytes(data[2:8])
            self._pending[can_id] = _Assembly(total=total, data=bytearray(chunk), next_seq=1)
            return None, True
        if pci_type == 0x2:
            state = self._pending.get(can_id)
            if state is None:
                return None, False
            seq = data[0] & 0x0F
            if seq != (state.next_seq & 0x0F):
                self._pending.pop(can_id, None)
                return None, False
            state.data.extend(data[1:8])
            state.next_seq += 1
            if len(state.data) >= state.total:
                payload = bytes(state.data[: state.total])
                self._pending.pop(can_id, None)
                return IsoTpMessage(can_id, payload), False
            return None, False
        return None, False

    def reset(self) -> None:
        self._pending.clear()


def single_frame(payload: bytes, pad: int = 0x00) -> bytes:
    if not payload or len(payload) > 7:
        raise ValueError("Il payload di un single frame deve avere da 1 a 7 byte")
    frame = bytes([len(payload)]) + payload
    if len(frame) < 8:
        frame = frame + bytes([pad] * (8 - len(frame)))
    return frame


def flow_control_frame(pad: int = 0x00) -> bytes:
    # CTS, block size 0, STmin 0
    return bytes([0x30, 0x00, 0x00, pad, pad, pad, pad, pad])


def physical_request_id(response_id: int, extended: bool) -> int:
    """Indirizzo fisico a cui inviare il flow control per una risposta OBD."""
    if extended:
        # 0x18DAF1xx -> 0x18DAxxF1
        ecu = response_id & 0xFF
        return 0x18DA00F1 | (ecu << 8)
    # 0x7E8 -> 0x7E0
    return response_id - 8
