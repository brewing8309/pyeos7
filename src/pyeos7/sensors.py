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
    SensorDef("tkty", "TKTY", 17, Kind.TEMPERATURE, "°C"),
    SensorDef("prozk2", "PROZK2", 18, Kind.PERCENT, "%", factor=1.0),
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
