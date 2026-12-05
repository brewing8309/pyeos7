"""pyeos7 — unofficial, read-only client for Brunner EOS 7 controllers (gecan protocol).

Not affiliated with or endorsed by Brunner GmbH.
"""

from .client import Gecan
from .exceptions import AuthError, ChecksumError, Eos7Error, ProtocolError
from .lexicon import Lexicon, ParamDef, load_lexicon
from .protocol import s16
from .sensors import (
    EOS7_NODE,
    PHASE_LABELS,
    PHASES,
    PROBE_FUNCTION_LABELS,
    PROBE_FUNCTIONS,
    SENSORS,
    SENSORS_BY_KEY,
    STATUS_LABELS,
    Reading,
    SensorDef,
    Status,
    active_bits,
    enum_from_raw,
    phase_from_raw,
    probe_function_from_raw,
    read_phase,
    read_probe_functions,
    read_sensors,
    read_status,
)

__version__ = "0.3.0"

__all__ = [
    "AuthError", "ChecksumError", "EOS7_NODE", "Eos7Error", "Gecan", "Lexicon",
    "ParamDef", "ProtocolError", "Reading", "SENSORS", "SENSORS_BY_KEY", "SensorDef",
    "PHASES", "PHASE_LABELS", "PROBE_FUNCTIONS", "PROBE_FUNCTION_LABELS",
    "load_lexicon", "phase_from_raw", "probe_function_from_raw", "read_phase",
    "read_probe_functions", "read_sensors", "s16",
    "STATUS_LABELS", "Status", "active_bits", "enum_from_raw", "read_status",
]
