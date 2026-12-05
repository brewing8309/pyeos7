"""Loader for the vendor parameter lexicon (``para_export.xml``).

The file ships inside the Brunner firmware archive
(``opt/brunner/parametersets/1/00_EOS7/para_export.xml``) and is NOT bundled
here. The parser is deliberately schema-tolerant: every element that carries
module/instance/parameter information (as attributes or child elements, or as
a dotted ``"3.0.1"`` id) becomes a :class:`ParamDef`.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from os import PathLike
from typing import IO

_DOTTED = re.compile(r"^\s*(\d+)\.(\d+)\.(\d+)\s*$")

_ALIASES: dict[str, tuple[str, ...]] = {
    "module": ("module", "mod", "moduleid", "module_id"),
    "instance": ("instance", "inst", "instanceid", "instance_id"),
    "parameter": ("parameter", "para", "param", "parameterid", "parameter_id", "paraid"),
    "name": ("name", "label", "text", "description"),
    "factor": ("factor", "scale", "multiplier"),
    "unit": ("unitsymbol", "unit_symbol", "unit"),
    "min": ("min", "minimum", "minvalue"),
    "max": ("max", "maximum", "maxvalue"),
    "dotted": ("id", "key", "address", "number"),
}


@dataclass(frozen=True)
class ParamDef:
    module: int
    instance: int
    parameter: int
    name: str = ""
    factor: float = 1.0
    unit: str = ""
    min: float | None = None
    max: float | None = None

    @property
    def address(self) -> tuple[int, int, int]:
        return (self.module, self.instance, self.parameter)

    def scale(self, raw: int, signed: bool = False) -> float:
        from .protocol import s16
        return (s16(raw) if signed else raw) * self.factor


def _fields(el: ET.Element) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in el.attrib.items():
        out[_local(k).lower()] = v
    for child in el:
        if len(child) == 0 and child.text and child.text.strip():
            out.setdefault(_local(child.tag).lower(), child.text.strip())
    return out


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _pick(f: dict[str, str], what: str) -> str | None:
    for alias in _ALIASES[what]:
        if alias in f:
            return f[alias]
    return None


def _num(s: str | None) -> float | None:
    if s is None:
        return None
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return None


def _int(s: str | None) -> int | None:
    if s is None:
        return None
    try:
        return int(s, 0)
    except ValueError:
        return None


def _parse_element(el: ET.Element) -> ParamDef | None:
    f = _fields(el)
    mod, inst, par = (_int(_pick(f, k)) for k in ("module", "instance", "parameter"))
    if None in (mod, inst, par):
        dotted = _pick(f, "dotted")
        m = _DOTTED.match(dotted) if dotted else None
        if not m:
            return None
        mod, inst, par = (int(g) for g in m.groups())
    factor = _num(_pick(f, "factor"))
    return ParamDef(
        module=mod, instance=inst, parameter=par,  # type: ignore[arg-type]
        name=_pick(f, "name") or "",
        factor=1.0 if factor is None else factor,
        unit=_pick(f, "unit") or "",
        min=_num(_pick(f, "min")),
        max=_num(_pick(f, "max")),
    )


class Lexicon(dict[tuple[int, int, int], ParamDef]):
    """Mapping ``(module, instance, parameter) -> ParamDef``."""

    def by_module(self, module: int) -> list[ParamDef]:
        return sorted((d for d in self.values() if d.module == module), key=lambda d: d.address)


def load_lexicon(source: str | PathLike[str] | IO[bytes]) -> Lexicon:
    """Parse a ``para_export.xml`` file (path or binary file object)."""
    root = ET.parse(source).getroot()
    lex = Lexicon()
    for el in root.iter():
        d = _parse_element(el)
        if d is not None:
            lex.setdefault(d.address, d)
    return lex
