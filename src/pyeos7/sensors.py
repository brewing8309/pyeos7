"""Verified live-sensor map of the EOS 7 (node 23, module 3 "Sensor", instance 0)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from .protocol import s16

if TYPE_CHECKING:
    from .client import Gecan

EOS7_NODE = 23
EOS7_SYSTEM_TYPE = 20
SENSOR_MODULE = 3
SENSOR_INSTANCE = 0

#: Raw value an unconnected temperature probe reports (1350.0 °C).
DISCONNECTED_SENTINEL = 13500


class Kind(str, Enum):
    TEMPERATURE = "temperature"
    VOLTAGE = "voltage"
    PERCENT = "percent"


@dataclass(frozen=True)
class SensorDef:
    key: str
    name: str
    para: int
    kind: Kind
    unit: str
    factor: float = 0.1
    signed: bool = True

    def convert(self, raw: int) -> float | None:
        """Scale a raw value; ``None`` for a disconnected temperature probe."""
        if self.kind is Kind.TEMPERATURE and (raw & 0xFFFF) == DISCONNECTED_SENTINEL:
            return None
        v = s16(raw) if self.signed else raw
        return round(v * self.factor, 3)


SENSORS: tuple[SensorDef, ...] = (
    SensorDef("combustion_chamber", "Combustion chamber", 0, Kind.TEMPERATURE, "°C"),
    SensorDef("boiler", "Boiler", 1, Kind.TEMPERATURE, "°C"),
    SensorDef("chimney", "Chimney", 2, Kind.TEMPERATURE, "°C"),
    SensorDef("t4", "T4", 3, Kind.TEMPERATURE, "°C"),
    SensorDef("room", "Room (T5)", 4, Kind.TEMPERATURE, "°C"),
    SensorDef("t6", "T6", 5, Kind.TEMPERATURE, "°C"),
    SensorDef("t7", "T7", 6, Kind.TEMPERATURE, "°C"),
    SensorDef("battery_voltage", "Battery voltage", 16, Kind.VOLTAGE, "V", signed=False),
    SensorDef("tkty", "Board temperature", 17, Kind.TEMPERATURE, "°C"),
    SensorDef("prozk2", "Air flap K2 position", 18, Kind.PERCENT, "%", factor=1.0),
)

SENSORS_BY_KEY: dict[str, SensorDef] = {s.key: s for s in SENSORS}


@dataclass(frozen=True)
class Reading:
    sensor: SensorDef
    raw: int

    @property
    def value(self) -> float | None:
        return self.sensor.convert(self.raw)


def read_sensors(dev: "Gecan", node: int = EOS7_NODE,
                 sensors: tuple[SensorDef, ...] = SENSORS) -> dict[str, Reading]:
    """Read all ``sensors`` from ``node`` via an already logged-in client."""
    return {
        s.key: Reading(s, dev.get_para(node, SENSOR_MODULE, SENSOR_INSTANCE, s.para))
        for s in sensors
    }


# -- combustion phase -------------------------------------------------------

#: Address (module, instance, parameter) of the combustion phase (EOS7_COM_MSG_ABBRAND).
PHASE_ADDRESS = (5, 0, 20)

#: Phase key per raw value (index = raw value).
PHASES: tuple[str, ...] = (
    "none",
    "door_open",
    "stage_1_heating_up",
    "stage_2_burning",
    "stage_3_burning",
    "stage_4_burn_out",
    "stage_5_embers",
    "idle",
    "ignition",
    "burning",
    "burn_out",
    "pellet_finished",
)

#: English labels for :data:`PHASES`.
PHASE_LABELS: dict[str, str] = {
    "none": "-",
    "door_open": "Stove door open",
    "stage_1_heating_up": "Stage 1 - Heating up",
    "stage_2_burning": "Stage 2 - Burning",
    "stage_3_burning": "Stage 3 - Burning",
    "stage_4_burn_out": "Stage 4 - Burn-out",
    "stage_5_embers": "Stage 5 - Embers",
    "idle": "Idle",
    "ignition": "Ignition",
    "burning": "Burning",
    "burn_out": "Burn-out",
    "pellet_finished": "Pellet finished",
}


def phase_from_raw(raw: int) -> str | None:
    """Phase key for a raw value, ``None`` if unknown."""
    return PHASES[raw] if 0 <= raw < len(PHASES) else None


def read_phase(dev: "Gecan", node: int = EOS7_NODE) -> str | None:
    """Read the current combustion phase key."""
    return phase_from_raw(dev.get_para(node, *PHASE_ADDRESS))


# -- configurable probes (T4/T6/T7) -----------------------------------------

#: Function parameter (module, instance, parameter) per configurable probe.
PROBE_FUNCTION_ADDRESS: dict[str, tuple[int, int, int]] = {
    "t4": (5, 0, 14),
    "t6": (5, 0, 15),
    "t7": (5, 0, 16),
}

#: Function key per raw value of the probe's function parameter.
PROBE_FUNCTIONS: dict[str, tuple[str, ...]] = {
    "t4": ("unused", "buffer_bottom", "buffer_middle"),
    "t6": ("unused", "room", "buffer_top", "buffer_middle", "buffer_bottom"),
    "t7": ("unused", "outdoor", "buffer_top", "buffer_middle", "buffer_bottom"),
}

#: English labels for probe functions.
PROBE_FUNCTION_LABELS: dict[str, str] = {
    "unused": "Unused",
    "buffer_top": "Buffer top",
    "buffer_middle": "Buffer middle",
    "buffer_bottom": "Buffer bottom",
    "room": "Room",
    "outdoor": "Outdoor",
}


def probe_function_from_raw(probe: str, raw: int) -> str | None:
    """Function key of ``probe`` for a raw value, ``None`` if unknown."""
    funcs = PROBE_FUNCTIONS[probe]
    return funcs[raw] if 0 <= raw < len(funcs) else None


def read_probe_functions(dev: "Gecan", node: int = EOS7_NODE) -> dict[str, str | None]:
    """Read what the configurable probes T4/T6/T7 are used for."""
    return {
        probe: probe_function_from_raw(probe, dev.get_para(node, *addr))
        for probe, addr in PROBE_FUNCTION_ADDRESS.items()
    }


# -- status values ------------------------------------------------------------

#: Air flap setpoints in % (module, instance, parameter).
AIR_FLAP_K1_SETPOINT_ADDRESS = (4, 0, 4)
AIR_FLAP_K2_SETPOINT_ADDRESS = (4, 0, 5)

#: System status (1.0.9). Index = raw value; 1 and 3 both mean "sensor fault".
SYSTEM_STATUS_ADDRESS = (1, 0, 9)
SYSTEM_STATUS: tuple[str, ...] = (
    "ok",
    "sensor_fault",
    "emergency_program",
    "sensor_fault",
    "stop",
    "corrosion_protection",
)

#: Wood type setting (6.0.13).
WOOD_TYPE_ADDRESS = (6, 0, 13)
WOOD_TYPES: tuple[str, ...] = ("softwood", "mixed_wood", "hardwood")

#: Summer/winter mode (6.0.21).
SEASON_ADDRESS = (6, 0, 21)
SEASONS: tuple[str, ...] = ("winter", "summer")

#: Fault bitfields ERROR1..ERROR4 and notice/popup bitfields.
FAULT_ADDRESSES: tuple[tuple[int, int, int], ...] = ((5, 0, 27), (5, 0, 28), (5, 0, 29), (5, 0, 30))
NOTICE_ADDRESSES: tuple[tuple[int, int, int], ...] = ((5, 0, 21), (5, 0, 22), (5, 0, 23), (5, 0, 24))

#: English labels for the enum values above.
STATUS_LABELS: dict[str, str] = {
    "ok": "OK",
    "sensor_fault": "Sensor fault",
    "emergency_program": "Emergency program",
    "stop": "Stop",
    "corrosion_protection": "Corrosion protection",
    "softwood": "Softwood",
    "mixed_wood": "Mixed wood",
    "hardwood": "Hardwood",
    "winter": "Winter",
    "summer": "Summer",
}


def enum_from_raw(values: tuple[str, ...], raw: int) -> str | None:
    """Key for ``raw`` in an enum table, ``None`` if out of range."""
    return values[raw] if 0 <= raw < len(values) else None


def active_bits(raw: int) -> list[int]:
    """Indices of the set bits of a 32-bit bitfield."""
    return [b for b in range(32) if raw >> b & 1]


@dataclass(frozen=True)
class Status:
    """Snapshot of the controller's status values."""

    phase: str | None
    system_status: str | None
    wood_type: str | None
    season: str | None
    air_flap_k1_setpoint: int
    air_flap_k2_setpoint: int
    #: ``{"5.0.27": [0, 2], ...}`` — set bits per fault register (empty if none)
    faults: dict[str, list[int]]
    notices: dict[str, list[int]]

    @property
    def fault_active(self) -> bool:
        return any(self.faults.values())

    @property
    def notice_active(self) -> bool:
        return any(self.notices.values())


def _bits(dev: "Gecan", node: int, addrs: tuple[tuple[int, int, int], ...]) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    for m, i, p in addrs:
        bits = active_bits(dev.get_para(node, m, i, p))
        if bits:
            out[f"{m}.{i}.{p}"] = bits
    return out


def read_status(dev: "Gecan", node: int = EOS7_NODE) -> Status:
    """Read phase, system status, settings, air flap setpoints and fault/notice bits."""
    return Status(
        phase=read_phase(dev, node),
        system_status=enum_from_raw(SYSTEM_STATUS, dev.get_para(node, *SYSTEM_STATUS_ADDRESS)),
        wood_type=enum_from_raw(WOOD_TYPES, dev.get_para(node, *WOOD_TYPE_ADDRESS)),
        season=enum_from_raw(SEASONS, dev.get_para(node, *SEASON_ADDRESS)),
        air_flap_k1_setpoint=dev.get_para(node, *AIR_FLAP_K1_SETPOINT_ADDRESS),
        air_flap_k2_setpoint=dev.get_para(node, *AIR_FLAP_K2_SETPOINT_ADDRESS),
        faults=_bits(dev, node, FAULT_ADDRESSES),
        notices=_bits(dev, node, NOTICE_ADDRESSES),
    )
