"""Accesso all'API PCAN-Basic di PEAK-System.

Su Windows la DLL è PCANBasic.dll, installata con i driver PEAK.
Se la libreria o l'hardware mancano, le funzioni restituiscono uno stato
chiaro e non simulano il bus.
"""

from __future__ import annotations

import os
import platform
import ctypes
from ctypes import (
    POINTER,
    Structure,
    byref,
    c_ubyte,
    c_uint,
    c_ushort,
    c_void_p,
    sizeof,
)
from ctypes.util import find_library
from dataclasses import dataclass


TPCANHandle = c_ushort

PCAN_NONEBUS = 0x00
PCAN_USBBUS1 = 0x51
PCAN_PCIBUS1 = 0x41

PCAN_BAUD_500K = 0x001C
PCAN_BAUD_250K = 0x011C

PCAN_ERROR_OK = 0x00000
PCAN_ERROR_BUSLIGHT = 0x00004
PCAN_ERROR_BUSHEAVY = 0x00008
PCAN_ERROR_BUSOFF = 0x00010
PCAN_ERROR_ANYBUSERR = PCAN_ERROR_BUSLIGHT | PCAN_ERROR_BUSHEAVY | PCAN_ERROR_BUSOFF
PCAN_ERROR_QRCVEMPTY = 0x00020
PCAN_ERROR_NODRIVER = 0x00200
PCAN_ERROR_ILLHW = 0x01400
PCAN_ERROR_CAUTION = 0x2000000
PCAN_ERROR_INITIALIZE = 0x4000000

PCAN_MESSAGE_STANDARD = 0x00
PCAN_MESSAGE_EXTENDED = 0x02
PCAN_MESSAGE_STATUS = 0x80
PCAN_MESSAGE_ERRFRAME = 0x40

PCAN_CHANNEL_CONDITION = 0x0D
PCAN_CHANNEL_UNAVAILABLE = 0x00
PCAN_CHANNEL_AVAILABLE = 0x01
PCAN_CHANNEL_OCCUPIED = 0x02
PCAN_CHANNEL_PCANVIEW = PCAN_CHANNEL_AVAILABLE | PCAN_CHANNEL_OCCUPIED

PCAN_BUSOFF_AUTORESET = 0x07
PCAN_PARAMETER_ON = 0x01


class TPCANMsg(Structure):
    # La documentazione PCAN-Basic indica allineamento sequenziale dei membri.
    _pack_ = 1
    _fields_ = [
        ("ID", c_uint),
        ("MSGTYPE", c_ubyte),
        ("LEN", c_ubyte),
        ("DATA", c_ubyte * 8),
    ]


class TPCANTimestamp(Structure):
    _pack_ = 1
    _fields_ = [
        ("millis", c_uint),
        ("millis_overflow", c_ushort),
        ("micros", c_ushort),
    ]


def _usb_handles() -> list[tuple[int, str]]:
    handles = []
    for index in range(16):
        if index < 8:
            handle = 0x51 + index
        else:
            handle = 0x509 + (index - 8)
        handles.append((handle, f"PCAN-USB canale {index + 1}"))
    return handles


def _pci_handles() -> list[tuple[int, str]]:
    handles = []
    for index in range(16):
        if index < 8:
            handle = 0x41 + index
        else:
            handle = 0x409 + (index - 8)
        handles.append((handle, f"PCAN-PCI canale {index + 1}"))
    return handles


CHANNEL_CANDIDATES = _usb_handles() + _pci_handles()


@dataclass
class AdapterStatus:
    library_loaded: bool
    adapter_present: bool
    message: str
    channels: list[tuple[int, str]]


@dataclass
class CanFrame:
    can_id: int
    data: bytes
    extended: bool


class PcanBasic:
    def __init__(self) -> None:
        self._dll = None
        self._load_error = ""
        self._channel: int | None = None
        self._load()

    @property
    def loaded(self) -> bool:
        return self._dll is not None

    @property
    def channel(self) -> int | None:
        return self._channel

    def _candidate_paths(self) -> list[str]:
        names: list[str] = []
        system = platform.system()
        if system == "Windows":
            names.extend(["PCANBasic.dll", "PCANBasic"])
            windir = os.environ.get("WINDIR", r"C:\Windows")
            names.append(os.path.join(windir, "System32", "PCANBasic.dll"))
            names.append(os.path.join(windir, "SysWOW64", "PCANBasic.dll"))
        else:
            found = find_library("pcanbasic")
            if found:
                names.append(found)
            names.extend(["libpcanbasic.so", "libpcanbasic.so.4"])
        # Mantieni l'ordine senza duplicati.
        unique: list[str] = []
        for name in names:
            if name not in unique:
                unique.append(name)
        return unique

    def _load(self) -> None:
        last_error = "Libreria PCAN-Basic non trovata"
        loader = ctypes.WinDLL if platform.system() == "Windows" else ctypes.CDLL
        for path in self._candidate_paths():
            try:
                dll = loader(path)
            except OSError as exc:
                last_error = str(exc)
                continue
            try:
                self._bind(dll)
            except AttributeError as exc:
                last_error = f"PCAN-Basic incompleta: {exc}"
                continue
            self._dll = dll
            self._load_error = ""
            return
        self._dll = None
        self._load_error = last_error

    def _bind(self, dll) -> None:
        dll.CAN_Initialize.argtypes = [TPCANHandle, c_ushort, c_ubyte, c_uint, c_ushort]
        dll.CAN_Initialize.restype = c_uint
        dll.CAN_Uninitialize.argtypes = [TPCANHandle]
        dll.CAN_Uninitialize.restype = c_uint
        dll.CAN_Read.argtypes = [TPCANHandle, POINTER(TPCANMsg), POINTER(TPCANTimestamp)]
        dll.CAN_Read.restype = c_uint
        dll.CAN_Write.argtypes = [TPCANHandle, POINTER(TPCANMsg)]
        dll.CAN_Write.restype = c_uint
        dll.CAN_GetValue.argtypes = [TPCANHandle, c_ubyte, c_void_p, c_uint]
        dll.CAN_GetValue.restype = c_uint
        dll.CAN_SetValue.argtypes = [TPCANHandle, c_ubyte, c_void_p, c_uint]
        dll.CAN_SetValue.restype = c_uint
        dll.CAN_Reset.argtypes = [TPCANHandle]
        dll.CAN_Reset.restype = c_uint

    def probe(self) -> AdapterStatus:
        if self._dll is None:
            if platform.system() == "Windows":
                message = (
                    "Driver PCAN-Basic non trovato. L'adattatore PEAK non è utilizzabile. "
                    "Installare il pacchetto driver PEAK-System e riavviare InnovalOBD2."
                )
            else:
                message = (
                    "Adattatore PEAK non collegato. "
                    "PCAN-Basic non è disponibile su questo computer."
                )
            return AdapterStatus(False, False, message, [])

        present: list[tuple[int, str]] = []
        driver_missing = False
        for handle, label in CHANNEL_CANDIDATES:
            condition = c_uint(0)
            status = self._dll.CAN_GetValue(
                TPCANHandle(handle),
                c_ubyte(PCAN_CHANNEL_CONDITION),
                byref(condition),
                sizeof(condition),
            )
            if status == PCAN_ERROR_NODRIVER:
                driver_missing = True
                break
            if status != PCAN_ERROR_OK:
                continue
            value = condition.value & 0x0F
            if value in (PCAN_CHANNEL_AVAILABLE, PCAN_CHANNEL_OCCUPIED, PCAN_CHANNEL_PCANVIEW):
                present.append((handle, label))

        if driver_missing:
            return AdapterStatus(
                True,
                False,
                "Driver PEAK non caricato. L'adattatore non è collegato o il driver non è installato.",
                [],
            )
        if not present:
            return AdapterStatus(
                True,
                False,
                "Adattatore PEAK non collegato.",
                [],
            )
        labels = ", ".join(label for _, label in present)
        return AdapterStatus(
            True,
            True,
            f"Adattatore PEAK rilevato: {labels}.",
            present,
        )

    def initialize(self, handle: int, baud: int) -> tuple[bool, str]:
        if self._dll is None:
            return False, "PCAN-Basic non disponibile"
        self.close()
        status = self._dll.CAN_Initialize(
            TPCANHandle(handle),
            c_ushort(baud),
            c_ubyte(0),
            c_uint(0),
            c_ushort(0),
        )
        if status not in (PCAN_ERROR_OK, PCAN_ERROR_CAUTION):
            return False, self._status_text(status)
        self._channel = handle
        autoreset = c_uint(PCAN_PARAMETER_ON)
        self._dll.CAN_SetValue(
            TPCANHandle(handle),
            c_ubyte(PCAN_BUSOFF_AUTORESET),
            byref(autoreset),
            sizeof(autoreset),
        )
        return True, "Canale CAN inizializzato"

    def close(self) -> None:
        if self._dll is None or self._channel is None:
            self._channel = None
            return
        self._dll.CAN_Uninitialize(TPCANHandle(self._channel))
        self._channel = None

    def write(self, can_id: int, data: bytes, extended: bool) -> tuple[bool, str]:
        if self._dll is None or self._channel is None:
            return False, "Canale CAN non aperto"
        msg = TPCANMsg()
        msg.ID = can_id
        msg.MSGTYPE = PCAN_MESSAGE_EXTENDED if extended else PCAN_MESSAGE_STANDARD
        msg.LEN = len(data)
        for i, byte in enumerate(data[:8]):
            msg.DATA[i] = byte
        status = self._dll.CAN_Write(TPCANHandle(self._channel), byref(msg))
        if status != PCAN_ERROR_OK and (status & PCAN_ERROR_ANYBUSERR) == 0:
            return False, self._status_text(status)
        if status != PCAN_ERROR_OK:
            return False, self._status_text(status)
        return True, ""

    def read(self) -> CanFrame | None:
        if self._dll is None or self._channel is None:
            return None
        msg = TPCANMsg()
        stamp = TPCANTimestamp()
        status = self._dll.CAN_Read(TPCANHandle(self._channel), byref(msg), byref(stamp))
        if status == PCAN_ERROR_QRCVEMPTY:
            return None
        if status != PCAN_ERROR_OK and (status & PCAN_ERROR_ANYBUSERR) == 0:
            return None
        if msg.MSGTYPE & (PCAN_MESSAGE_STATUS | PCAN_MESSAGE_ERRFRAME):
            return None
        length = min(int(msg.LEN), 8)
        data = bytes(msg.DATA[i] for i in range(length))
        extended = bool(msg.MSGTYPE & PCAN_MESSAGE_EXTENDED)
        return CanFrame(int(msg.ID), data, extended)

    def drain(self) -> None:
        for _ in range(10000):
            if self.read() is None:
                # read() restituisce None anche a coda vuota; un secondo tentativo
                # evita di fermarsi su un frame di stato.
                if self._queue_empty():
                    return

    def _queue_empty(self) -> bool:
        if self._dll is None or self._channel is None:
            return True
        msg = TPCANMsg()
        stamp = TPCANTimestamp()
        status = self._dll.CAN_Read(TPCANHandle(self._channel), byref(msg), byref(stamp))
        return status == PCAN_ERROR_QRCVEMPTY

    @staticmethod
    def _status_text(status: int) -> str:
        mapping = {
            PCAN_ERROR_NODRIVER: "Driver PEAK non caricato",
            PCAN_ERROR_ILLHW: "Hardware PCAN non valido",
            0x00400: "Hardware PCAN già in uso",
            PCAN_ERROR_INITIALIZE: "Canale PCAN non inizializzato o già aperto",
            0x01400: "Canale PCAN non disponibile",
        }
        return mapping.get(status, f"Errore PCAN-Basic 0x{status:X}")
