"""Exception hierarchy for pyeos7."""


class Eos7Error(Exception):
    """Base class for all pyeos7 errors."""


class ProtocolError(Eos7Error):
    """Malformed or unexpected frame received from the device."""


class ChecksumError(ProtocolError):
    """Frame checksum did not match."""


class AuthError(Eos7Error):
    """Handshake or login was rejected."""
