# pyeos7

Unofficial, **read-only** Python client for the local Ethernet interface
("gecan" protocol, Ginzinger TCP-RPC) of **Brunner EOS 7** wood stove controllers.

> **UNOFFICIAL — not affiliated with, authorized or endorsed by Brunner GmbH.**
> All product names and trademarks belong to their respective owners.
> Use at your own risk.

## Why

Brunner is moving the EOS 7 to cloud-only access (myBRUNNER). This library lets
you read your own controller's data directly over your local network — no cloud
involved — as long as the firmware still provides the local interface.

## Firmware compatibility

| Firmware | Local access |
|---|---|
| Brunner_rel_Anlage-2.6.61 (build 8562, libgecan-1.3) | ✅ tested |
| Release 7.125 (September 2026) and later | ❌ according to the release notes, local access is no longer supported (switch to myBRUNNER online access) |

**If you want to keep local access, do not update to 7.125 or later.**

## ⚠️ Safety: read-only by design

The EOS 7 drives real stove air dampers. This library implements **only read
RPCs** and ships **only the level-1 (read) credential**. It contains no write or
service functions, and none should be added for use against a live stove.
Wrong parameters on a combustion appliance can cause incorrect combustion,
damage or fire.

## Install

```bash
pip install git+https://github.com/brewing8309/pyeos7
```

Requires Python ≥ 3.10, no runtime dependencies.

## Quickstart

Replace `192.0.2.24` (documentation example address) with your controller's IP.

```python
from pyeos7 import Gecan, read_sensors

with Gecan("192.0.2.24") as dev:          # connect, version check, login (level 1)
    print(dev.version, dev.level)        # libgecan-1.3 1
    for key, r in read_sensors(dev).items():
        print(r.sensor.name, r.value, r.sensor.unit)   # None = probe not connected
    raw = dev.get_para(23, 3, 0, 1)      # node, module, instance, parameter
```

### CLI

```bash
pyeos7 --host 192.0.2.24 info                 # version, level, online nodes
pyeos7 --host 192.0.2.24 sensors              # live sensors
pyeos7 --host 192.0.2.24 --json sensors
pyeos7 --host 192.0.2.24 get 3.0.0 3.0.1      # raw values
pyeos7 --host 192.0.2.24 dump --module 3 --first 0 --last 31
pyeos7 --host 192.0.2.24 --lexicon para_export.xml dump --module 5
```

## Sensors (node 23, module 3, instance 0)

| Param | Key | Name | Controller label | Scaling |
|---|---|---|---|---|
| 0 | `combustion_chamber` | Combustion chamber | Brennraum | s16 / 10 °C |
| 1 | `boiler` | Boiler | Kessel | s16 / 10 °C |
| 2 | `chimney` | Chimney | Schornstein | s16 / 10 °C |
| 3 | `t4` | T4 | T4 | s16 / 10 °C |
| 4 | `room` | Room (T5) | PELL_T5 | s16 / 10 °C |
| 5 | `t6` | T6 | T6 | s16 / 10 °C |
| 6 | `t7` | T7 | T7 | s16 / 10 °C |
| 16 | `battery_voltage` | Battery voltage | VBAT | raw / 10 V |
| 17 | `tkty` | Board temperature | T_Kty (control board) | s16 / 10 °C |
| 18 | `prozk2` | Air flap K2 position | PROZK2 (secondary air, actual) | % |

T4, T6 and T7 are configurable probes; what they measure is set in the
controller (see below).

## Combustion phase and probe functions

```python
from pyeos7 import Gecan, read_phase, read_probe_functions, PHASE_LABELS

with Gecan("192.0.2.24") as dev:
    phase = read_phase(dev)              # e.g. "stage_1_heating_up"
    print(PHASE_LABELS[phase])           # "Stage 1 - Heating up"
    print(read_probe_functions(dev))     # {"t4": "buffer_bottom", "t6": "buffer_middle", "t7": "buffer_top"}
```

| Value | Address | Meaning |
|---|---|---|
| Combustion phase | 5.0.20 | none, door open, stage 1 heating up … stage 5 embers, idle, ignition, burning, burn-out, pellet finished |
| Function of T4 | 5.0.14 | unused, buffer bottom, buffer middle |
| Function of T6 | 5.0.15 | unused, room, buffer top, buffer middle, buffer bottom |
| Function of T7 | 5.0.16 | unused, outdoor, buffer top, buffer middle, buffer bottom |

## Status values

`read_status(dev)` returns phase, system status, settings, air flap setpoints and
active fault/notice bits in one call:

| Value | Address | Meaning |
|---|---|---|
| System status | 1.0.9 | ok, sensor fault, emergency program, stop, corrosion protection |
| Air flap K1 / K2 setpoint | 4.0.4 / 4.0.5 | % (primary / secondary air) |
| Wood type | 6.0.13 | softwood, mixed wood, hardwood |
| Season | 6.0.21 | winter, summer |
| Faults | 5.0.27 – 5.0.30 | bitfields; set bits = active faults |
| Notices | 5.0.21 – 5.0.24 | bitfields; set bits = active notices / pop-ups |

The texts of the individual fault and notice bits are part of the vendor's
`para_export.xml` and are not included.
A disconnected temperature probe reports raw `13500` (1350.0 °C); pyeos7 returns `None`.

## Reading other parameters

Every value is addressed as `module.instance.parameter` on a CAN node
(the EOS 7 itself is node 23). The device returns raw 32-bit integers only —
names, units and scaling are not transmitted.

**CLI**

```bash
pyeos7 --host 192.0.2.24 get 3.0.7 5.0.12          # any addresses
pyeos7 --host 192.0.2.24 dump --module 5 --first 0 --last 63
pyeos7 --host 192.0.2.24 --node 23 get 6.0.1       # other node
```

**Python — raw value**

```python
from pyeos7 import Gecan, s16

with Gecan("192.0.2.24") as dev:
    raw = dev.get_para(23, 3, 0, 7)     # node, module, instance, parameter
    print(s16(raw) / 10)                # signed, factor 0.1
```

**Python — own sensor set**

`read_sensors()` accepts any list of `SensorDef`, so you can replace or extend
the built-in set (e.g. different names or probe assignment):

```python
from pyeos7 import Gecan, SensorDef, SENSORS, read_sensors
from pyeos7.sensors import Kind

mine = SENSORS + (
    SensorDef("flue_gas", "Flue gas", 7, Kind.TEMPERATURE, "°C"),  # module 3 param 7
)
with Gecan("192.0.2.24") as dev:
    for r in read_sensors(dev, sensors=mine).values():
        print(r.sensor.name, r.value, r.sensor.unit)
```

`SensorDef` currently covers module 3 / instance 0; for other modules use
`get_para()` directly.

## Requirements

- Network access to TCP port 5434 of the controller.
- **Correct system clock.** The login key is derived from the current UTC hour;
  the controller accepts roughly ±1 hour. If the clock is off by more, login
  fails. Use NTP.

## Known limitations

- Tested with one EOS 7 (firmware 2.6.61, libgecan-1.3, node 23) only.

## Parameter lexicon

The full parameter list (`para_export.xml`) is part of the vendor firmware
package and is **not** bundled. If you have it, `load_lexicon(path)` maps
`(module, instance, parameter)` to name, unit, limits, divisor and option texts:

```python
from pyeos7 import Gecan, load_lexicon

lex = load_lexicon("para_export.xml")
d = lex[(5, 0, 27)]                     # fault register ERROR1
with Gecan("192.0.2.24") as dev:
    print(d.name, d.describe(dev.get_para(23, *d.address)))   # list of active fault texts
```

`describe()` returns the text for enums, the texts of all set bits for bitfields
and the scaled value (raw / divisor, signed if the minimum is negative) otherwise.

## Protocol

TCP port 5434. Request and response frames:

```
[rpc:1][len:1][payload:len][cksum:1]    cksum = (rpc + len + sum(payload)) & 0xFF
```

| RPC | Purpose | Payload → Response |
|---|---|---|
| `0x00` | version | – → `libgecan-1.x\0` |
| `0x05` | login | `sha1("libgecan-1_<secret>_YYYY_MM_DD_HH")` hex + `\0` (current UTC hour) → u32 BE level |
| `0x0F` | online node mask | – → u32 BE |
| `0x27` | node system type | `[node]` → u32 BE |
| `0x3B` | get parameter | `[node][module][instance][para_hi][para_lo]` → u32 BE |

## Documentation

- [Reverse engineering & protocol details](docs/REVERSE-ENGINEERING.md) — how the
  gecan protocol was reconstructed, data model, addresses, value interpretation and
  the structure of `para_export.xml`.
  German version: [REVERSE-ENGINEERING.de.md](docs/REVERSE-ENGINEERING.de.md).

## Development

```bash
python -m venv .venv && .venv/bin/pip install -e .
.venv/bin/python -m unittest discover -s tests
PYEOS7_HOST=192.0.2.24 .venv/bin/python -m unittest discover -s tests   # + live smoke test
```

## License

MIT — see [LICENSE](LICENSE).
