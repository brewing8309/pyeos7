"""pyeos7 — unofficial, read-only client for Brunner EOS 7 controllers (gecan protocol).

Not affiliated with or endorsed by Brunner GmbH.
"""

from .client import Gecan
from .exceptions import AuthError, ChecksumError, Eos7Error, ProtocolError
from .lexicon import Lexicon, ParamDef, load_lexicon
from .protocol import s16
from .sensors import (
    EOS7_NODE,
    SENSORS,
    SENSORS_BY_KEY,
    Reading,
    SensorDef,
    read_sensors,
)

__version__ = "0.1.0"

__all__ = [
    "AuthError", "ChecksumError", "EOS7_NODE", "Eos7Error", "Gecan", "Lexicon",
    "ParamDef", "ProtocolError", "Reading", "SENSORS", "SENSORS_BY_KEY", "SensorDef",
    "load_lexicon", "read_sensors", "s16",
]
