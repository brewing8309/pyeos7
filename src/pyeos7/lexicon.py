"""Loader for the vendor parameter lexicon (``para_export.xml``).

The file ships inside the Brunner firmware archive
(``opt/brunner/parametersets/1/00_EOS7/para_export.xml``) and is NOT bundled
here. Structure::

    <gecanNetwork>
      <node id="23">
        <module id="3">
          <instance id="0">
            <parameter id="1">
              <name>EOS7_SENSOR_T2</name>          symbol
              <minValue>-300</minValue>             raw limits (negative -> signed)
              <maxValue>1200</maxValue>
              <factor>10</factor>                   value = raw / factor
              <unit nr="0"> °C</unit>
              <unitSymbol>UNIT_CELSIUS</unitSymbol> also ENUM, BITFELD, ...
              <view id="0">
                <name>T2</name><longName>Kessel</longName><shortName>..</shortName>
                <options><option id="0">text</option>...</options>
              </view>
            </parameter>
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from os import PathLike
from typing import IO

from .protocol import s16


@dataclass(frozen=True)
class ParamDef:
    """One parameter of the lexicon."""

    node: int
    module: int
    instance: int
    parameter: int
    symbol: str = ""
    name: str = ""
    divisor: float = 1.0
    unit: str = ""
    unit_symbol: str = ""
    min: int | None = None
    max: int | None = None
    #: Enum values (ENUM) or bit texts (BITFELD), keyed by value / bit index.
    options: dict[int, str] = field(default_factory=dict)

    @property
    def address(self) -> tuple[int, int, int]:
        return (self.module, self.instance, self.parameter)

    @property
    def signed(self) -> bool:
        """Raw values are signed if the lower limit is negative."""
        return self.min is not None and self.min < 0

    @property
    def multiplier(self) -> float:
        """Factor to multiply the raw value with (1 / divisor)."""
        return 1.0 / self.divisor if self.divisor else 1.0

    @property
    def is_bitfield(self) -> bool:
        return self.unit_symbol.upper() == "BITFELD"

    @property
    def is_enum(self) -> bool:
        return self.unit_symbol.upper() == "ENUM"

    def scale(self, raw: int) -> float:
        """Raw value -> physical value."""
        return (s16(raw) if self.signed else raw) / (self.divisor or 1.0)

    def describe(self, raw: int) -> str | list[str] | float:
        """Text for enums, list of texts for bitfields, scaled value otherwise."""
        if self.is_bitfield:
            return [self.options.get(b, f"bit {b}") for b in range(32) if raw >> b & 1]
        if self.is_enum and raw in self.options:
            return self.options[raw]
        return self.scale(raw)


def _text(el: ET.Element | None, tag: str) -> str:
    if el is None:
        return ""
    child = el.find(tag)
    return (child.text or "").strip() if child is not None else ""


def _int(s: str) -> int | None:
    try:
        return int(s)
    except ValueError:
        return None


def _float(s: str, default: float) -> float:
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return default


def _param(node: int, module: int, instance: int, el: ET.Element) -> ParamDef | None:
    pid = _int(el.get("id", ""))
    if pid is None:
        return None
    view = el.find("view")
    options: dict[int, str] = {}
    if view is not None:
        for opt in view.iterfind("options/option"):
            oid = _int(opt.get("id", ""))
            if oid is not None:
                options[oid] = (opt.text or "").strip()
    name = _text(view, "longName") or _text(view, "shortName") or _text(view, "name")
    return ParamDef(
        node=node,
        module=module,
        instance=instance,
        parameter=pid,
        symbol=_text(el, "name"),
        name=name or _text(el, "name"),
        divisor=_float(_text(el, "factor"), 1.0) or 1.0,
        unit=_text(el, "unit"),
        unit_symbol=_text(el, "unitSymbol"),
        min=_int(_text(el, "minValue")),
        max=_int(_text(el, "maxValue")),
        options=options,
    )


class Lexicon(dict[tuple[int, int, int], ParamDef]):
    """Mapping ``(module, instance, parameter) -> ParamDef`` for one node."""

    def by_module(self, module: int) -> list[ParamDef]:
        return sorted((d for d in self.values() if d.module == module), key=lambda d: d.address)


def load_lexicon(source: str | PathLike[str] | IO[bytes], node: int | None = None) -> Lexicon:
    """Parse ``para_export.xml`` (path or binary file object).

    Only parameters of ``node`` are loaded; by default the first node in the file.
    """
    root = ET.parse(source).getroot()
    lex = Lexicon()
    nodes = [root] if root.tag == "node" else root.findall("node")
    for n in nodes:
        nid = _int(n.get("id", ""))
        if nid is None:
            continue
        if node is None:
            node = nid
        if nid != node:
            continue
        for m in n.findall("module"):
            mid = _int(m.get("id", ""))
            for i in m.findall("instance"):
                iid = _int(i.get("id", ""))
                if mid is None or iid is None:
                    continue
                for p in i.findall("parameter"):
                    d = _param(nid, mid, iid, p)
                    if d is not None:
                        lex.setdefault(d.address, d)
    return lex
