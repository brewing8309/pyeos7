"""Command line interface: ``pyeos7 --host HOST {info,sensors,get,dump}``."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from . import __version__
from .client import Gecan
from .exceptions import Eos7Error
from .lexicon import Lexicon, load_lexicon
from .protocol import DEFAULT_PORT, s16
from .sensors import (
    EOS7_NODE,
    PHASE_LABELS,
    PROBE_FUNCTION_LABELS,
    STATUS_LABELS,
    read_status,
    read_probe_functions,
    read_sensors,
)


def _parse_addr(s: str) -> tuple[int, int, int]:
    try:
        m, i, p = (int(x, 0) for x in s.split("."))
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"expected MODULE.INSTANCE.PARA, got {s!r}") from e
    return m, i, p


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="pyeos7", description="Read-only Brunner EOS 7 client")
    ap.add_argument("--version", action="version", version=f"pyeos7 {__version__}")
    ap.add_argument("--host", required=True, help="controller IP / hostname")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--node", type=int, default=EOS7_NODE, help="CAN node (default 23)")
    ap.add_argument("--timeout", type=float, default=8.0)
    ap.add_argument("--json", action="store_true", help="JSON output")
    ap.add_argument("--lexicon", help="path to para_export.xml for names/units")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info", help="version, login level, online nodes")
    sub.add_parser("sensors", help="read live sensors (module 3)")
    g = sub.add_parser("get", help="read raw parameters")
    g.add_argument("addr", nargs="+", type=_parse_addr, metavar="M.I.P")
    d = sub.add_parser("dump", help="read a range of parameters of one module/instance")
    d.add_argument("--module", type=int, default=3)
    d.add_argument("--instance", type=int, default=0)
    d.add_argument("--first", type=int, default=0)
    d.add_argument("--last", type=int, default=31)
    return ap


def _out(args: argparse.Namespace, data: object, lines: list[str]) -> None:
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print("\n".join(lines))


def _read_rows(dev: Gecan, node: int, addrs: list[tuple[int, int, int]],
               lex: Lexicon | None) -> tuple[list[dict[str, object]], list[str]]:
    rows: list[dict[str, object]] = []
    lines: list[str] = []
    for m, i, p in addrs:
        try:
            raw: int | None = dev.get_para(node, m, i, p)
        except Eos7Error as e:
            raw, err = None, str(e)
        else:
            err = None
        d = lex.get((m, i, p)) if lex else None
        row: dict[str, object] = {"address": f"{m}.{i}.{p}", "raw": raw}
        if err:
            row["error"] = err
        if d is not None:
            row.update(name=d.name, unit=d.unit)
            if raw is not None:
                row["value"] = d.describe(raw)
        rows.append(row)
        desc = f"  {d.name} = {row.get('value')} {d.unit}" if d is not None else ""
        shown = err if err else f"{raw} (s16 {s16(raw)})" if raw is not None else "-"
        lines.append(f"{m}.{i}.{p:<4} {shown}{desc}")
    return rows, lines


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    lex = load_lexicon(args.lexicon, node=args.node) if args.lexicon else None
    try:
        with Gecan(args.host, args.port, args.timeout) as dev:
            if args.cmd == "info":
                nodes = dev.online_nodes()
                types = {n: dev.node_system_type(n) for n in nodes}
                data = {"version": dev.version, "level": dev.level,
                        "online_nodes": nodes, "system_types": types}
                _out(args, data, [f"version: {dev.version}", f"level:   {dev.level}",
                                  "nodes:   " + ", ".join(f"{n} (type {t})" for n, t in types.items())])
            elif args.cmd == "sensors":
                rs = read_sensors(dev, args.node)
                funcs = read_probe_functions(dev, args.node)
                st = read_status(dev, args.node)
                phase = st.phase

                def _name(key: str, name: str) -> str:
                    f = funcs.get(key)
                    return f"{name} ({PROBE_FUNCTION_LABELS[f]})" if f else name

                data: dict[str, object] = {
                    "phase": phase, "system_status": st.system_status,
                    "wood_type": st.wood_type, "season": st.season,
                    "air_flap_k1_setpoint": st.air_flap_k1_setpoint,
                    "air_flap_k2_setpoint": st.air_flap_k2_setpoint,
                    "faults": st.faults, "notices": st.notices}
                data.update({k: {"name": _name(k, r.sensor.name), "value": r.value,
                                 "unit": r.sensor.unit, "raw": r.raw,
                                 **({"function": funcs[k]} if k in funcs else {})}
                             for k, r in rs.items()})
                def _lbl(k: str | None) -> str:
                    return STATUS_LABELS.get(k or "", "?")

                lines = [f"{'Phase':<28} {PHASE_LABELS.get(phase or '', '?')}",
                         f"{'System status':<28} {_lbl(st.system_status)}",
                         f"{'Faults':<28} {st.faults or 'none'}",
                         f"{'Notices':<28} {st.notices or 'none'}",
                         f"{'Air flap K1 setpoint':<28} {st.air_flap_k1_setpoint:>8} %",
                         f"{'Air flap K2 setpoint':<28} {st.air_flap_k2_setpoint:>8} %",
                         f"{'Wood type':<28} {_lbl(st.wood_type)}",
                         f"{'Season':<28} {_lbl(st.season)}"]
                lines += [f"{_name(k, r.sensor.name):<28} "
                          f"{'n/c' if r.value is None else r.value:>8} {r.sensor.unit}"
                          for k, r in rs.items()]
                _out(args, data, lines)
            elif args.cmd == "get":
                rows, lines = _read_rows(dev, args.node, args.addr, lex)
                _out(args, rows, lines)
            elif args.cmd == "dump":
                addrs = [(args.module, args.instance, p) for p in range(args.first, args.last + 1)]
                rows, lines = _read_rows(dev, args.node, addrs, lex)
                _out(args, rows, lines)
    except (OSError, Eos7Error) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
