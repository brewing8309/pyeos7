# Reverse engineering the Brunner EOS 7 (gecan protocol)

🇩🇪 [Deutsche Fassung](REVERSE-ENGINEERING.de.md)

This document describes, from start to finish, how local read access to the
Brunner **EOS 7** combustion controller was worked out: the starting point, the
approach, the reconstructed **gecan** TCP-RPC protocol, the controller's data
model and how to use the `pyeos7` library.

It is meant for anyone who wants to read their own EOS 7 (or related
Ginzinger/Brunner devices) locally, without the vendor cloud.

> **Scope.** Only the owner's own device is accessed, and **read-only**. Write and
> service functions of the protocol are deliberately **not** published or used
> (see [Safety & scope](#14-safety--scope)).
>
> **Unofficial** — not affiliated with, authorized or endorsed by Brunner GmbH.

---

## Contents

1. [Background & goal](#1-background--goal)
2. [The device](#2-the-device)
3. [Approach: where the knowledge comes from](#3-approach-where-the-knowledge-comes-from)
4. [Obtaining and unpacking the firmware](#4-obtaining-and-unpacking-the-firmware)
5. [Reverse engineering libgecan](#5-reverse-engineering-libgecan)
6. [The gecan protocol in detail](#6-the-gecan-protocol-in-detail)
7. [The decisive bug: the checksum](#7-the-decisive-bug-the-checksum)
8. [Data model: node · module · instance · parameter](#8-data-model-node--module--instance--parameter)
9. [Important EOS 7 addresses](#9-important-eos-7-addresses)
10. [Interpreting values](#10-interpreting-values)
11. [The parameter lexicon (para_export.xml)](#11-the-parameter-lexicon-para_exportxml)
12. [Using pyeos7](#12-using-pyeos7)
13. [Home Assistant integration](#13-home-assistant-integration)
14. [Safety & scope](#14-safety--scope)
15. [Dead ends & lessons learned](#15-dead-ends--lessons-learned)
16. [Glossary](#16-glossary)

---

## 1. Background & goal

The Brunner **EOS 7** is a combustion controller for wood stoves and boiler
stoves: an embedded Linux computer (the "Bediendisplay Touch") that measures
temperatures and controls combustion via air flaps.

Brunner is moving the EOS 7 to **cloud-only access (myBRUNNER)**: from firmware
release 7.125 on, local access is no longer supported (see
[section 2](#2-the-device)).

**Goal:** permanent, local **read access** over Ethernet in the home network as
the basis for a Home Assistant integration — no cloud, no additional VM, no
interference with the control loop.

This resulted in two repositories:

- **`pyeos7`** — a small, reusable Python library (pure client).
- **`hacs-eos7`** — a Home Assistant integration (HACS) built on top of it.

---

## 2. The device

| Property | Value |
|---|---|
| Product | Brunner EOS 7 combustion controller / Bediendisplay Touch |
| Platform | Embedded Linux (BusyBox/udhcp), ARM (armhf) |
| Network | DHCP; vendor OUI Ginzinger (`00:24:96:xx:xx:xx`) |
| Open ports | **23** (telnet login), **5433** (gecan broadcast), **5434** (gecan RPC) |
| Tested firmware | System release `Brunner_rel_Anlage-2.6.61` (build 8562), gecan library **1.3** |

**Network notes:**

- The device obtains its address via DHCP. A **DHCP reservation** keeps the IP
  stable. This document uses the placeholder `192.0.2.10` (documentation network,
  RFC 5737) — use your own device's IP instead.
- The device only needs the LAN; it does not need internet access.

> **Firmware warning.** According to its release notes (section "Umstellung auf
> myBRUNNER Online-Zugriff"), firmware release **7.125** (September 2026)
> switches to **cloud-only** and **removes local access**. If you want to read
> your device locally, stay on a release before 7.125.

---

## 3. Approach: where the knowledge comes from

Nothing was guessed. The whole flow was reconstructed from the vendor's own
artifacts:

1. Download the **firmware** from the myBRUNNER download area (software package as ZIP).
2. Unpack the nested **SquashFS** images → complete ARM root filesystem.
3. Statically analyse the protocol library **`libgecan.so`** and the vendor tools
   (`gecan_tool`, `gecan_netsrv`) (disassembly).
4. Re-implement the protocol in Python and verify it against the real device.

Every step is therefore verifiable and reproducible.

---

## 4. Obtaining and unpacking the firmware

The myBRUNNER software ZIP contains several `.bin` files, among them:

- `Brunner_rel_BSH_*.bin` — the official **gecan↔Modbus bridge** (BSH).
- `Brunner_rel_Anlage_*.bin` — the system/display firmware.

Each `.bin` is a **nested SquashFS** (LZO-compressed). Unpacking (BSH example):

```bash
# 1) unpack the outer SquashFS
unsquashfs -d bsh_outer Brunner_rel_BSH_3_1_107.bin

# 2) the inner rootfs is split into several parts -> concatenate
cat bsh_outer/update/rootfs.img/0 \
    bsh_outer/update/rootfs.img/1 \
    bsh_outer/update/rootfs.img/2 \
    bsh_outer/update/rootfs.img/3 \
    bsh_outer/update/rootfs.img/4 > rootfs.sqsh

# 3) unpack the inner rootfs -> complete armhf filesystem
unsquashfs -d bsh_root rootfs.sqsh
```

The unpacked rootfs contains, among others:

- `opt/brunner/.../libgecan.so.1.5` — the protocol library,
- `gecan_tool`, `gecan_netsrv` — reference client/server,
- `opt/brunner/nodes/bsh_ndef.xml` — mapping node.module.instance.parameter →
  name/unit/factor/min/max **and Modbus register** (on the BSH),
- `opt/brunner/parametersets/1/00_EOS7/para_export.xml` — the **EOS 7 parameter
  lexicon** (see [section 11](#11-the-parameter-lexicon-para_exportxml)).

> Unpacked firmware is **untrusted input**: unpack it into its own empty
> directory, keep analysis scripts elsewhere and pass paths as arguments.

---

## 5. Reverse engineering libgecan

`libgecan.so` was analysed with `radare2`/`rabin2` (ARM). Relevant functions:

- `ge_tcprpccli_call` — builds and sends the transport frame (framing + checksum).
- `gecan_rpccli_connect` — TCP connection + version handshake.
- `gecan_rpccli_s_v` — login/set version (sends the key).
- `gecan_get_security_level` — key derivation (SHA-1 over API version, secret, timestamp).

The disassembly revealed the **frame layout**, the **checksum formula**, the
**handshake** and the **key derivation** (see below). The vendor tools confirmed
the RPC numbers (e.g. `module_get_para`).

---

## 6. The gecan protocol in detail

### 6.1 Transport frame (port 5434 = RPC)

Requests and responses share the same frame:

```
[rpc_nr : 1 byte][len : 1 byte][payload : len bytes][cksum : 1 byte]
```

- `rpc_nr` — RPC number (function ID). The response **mirrors** the same `rpc_nr`.
- `len` — payload length in bytes.
- `payload` — arguments / data.
- `cksum` — 8-bit additive checksum (see below).

### 6.2 Checksum

```
cksum = (rpc_nr + len + sum(payload)) & 0xFF
```

The **`rpc_nr` is part of the checksum** — the decisive detail
(see [section 7](#7-the-decisive-bug-the-checksum)).

### 6.3 Handshake

1. **Get version — RPC `0x00`** (no payload). Response = server version string,
   e.g. `libgecan-1.3`. Any string starting with `libgecan-1` is accepted.
2. **Login — RPC `0x05`.** Payload = key string + `NUL`. Response = **4 bytes
   big-endian** = granted security level (1 = read).

### 6.4 Key derivation (login)

The key is a SHA-1 hash (hex) over API version, secret and the **current UTC hour**:

```
key = sha1( "libgecan-1" + "_" + <secret> + "_" + "YYYY_MM_DD_HH" ).hexdigest()
```

- `YYYY_MM_DD_HH` is the current **UTC** time, truncated to the hour.
- The API version in the key is always `libgecan-1` (not `-1.3`/`-1.5`).
- The server itself tries a **±1 h window × levels 1–3**, so sending **one** key
  for the current UTC hour is enough. The client's clock must therefore be
  correct to within about an hour.

**Read secret (level 1):**

```
66hFy68V_read_L2KjkB3y
```

The read secret is **identical on firmware 1.3 and 1.5**. It only allows **read**
RPCs. (Write and service secrets exist in the protocol but are deliberately not
documented — see [Safety & scope](#14-safety--scope).)

### 6.5 Read RPCs

| RPC | Name | Payload | Response |
|---|---|---|---|
| `0x00` | get_version | — | version string |
| `0x05` | login | `key + NUL` | 4 B BE = level |
| `0x0A` | get_system_version | — | software/system version string |
| `0x0F` | net_online_mask | — | 4 B BE bitmask of online nodes |
| `0x20` | node_gecan_version | `[node]` | 4 B BE |
| `0x27` | node_system_type | `[node]` | 4 B BE |
| `0x3B` | module_get_para | `[node][module][instance][para_hi][para_lo]` | 4 B BE |

`net_online_mask` returns a 32-bit mask; bit *i* set ⇒ node *i* is online.

---

## 7. The decisive bug: the checksum

Half of the investigation hinged on a single detail. An early version computed
the checksum **without** `rpc_nr`:

```python
# WRONG
cksum = (len + sum(payload)) & 0xFF
```

Result: the version request (RPC `0x00`) worked **by accident** — because
`rpc_nr = 0` adds nothing to the sum. The **login (RPC `0x05`)**, however, was
**silently dropped** by the device because of the wrong checksum: no error, the
connection simply hung. It looked like a timing or secret problem and cost a lot
of time.

**Correct:**

```python
# RIGHT
cksum = (rpc_nr + len + sum(payload)) & 0xFF
```

Verified against the real response to RPC `0x00`: frame
`00 0d <13 byte payload> 01`, and `(0 + 13 + sum(payload)) & 0xFF == 0x01` ✓.
After the fix, login succeeded immediately at level 1.

**Lesson:** if exactly the one function with `rpc_nr = 0` works and all others
hang, suspect a checksum term that scales with the RPC number.

---

## 8. Data model: node · module · instance · parameter

Every value has a four-level address:

```
node . module . instance . parameter
```

- **Node** — a device on the gecan bus. The **EOS 7 is node 23**, `system_type = 20`.
- **Module** — a functional group (e.g. 3 = sensors, 4 = air flaps, 5 = common/errors, 6 = stove).
- **Instance** — usually `0`.
- **Parameter** — the actual value within the module.

A parameter is read with RPC `0x3B` (`module_get_para`); the response is 4 bytes big-endian.

---

## 9. Important EOS 7 addresses

All addresses refer to **node 23** (format module.instance.parameter).

### 9.1 Sensors (module 3) — temperatures in °C, divisor 10, signed 16-bit

| Address | Value |
|---|---|
| 3.0.0 | Combustion chamber (thermocouple) |
| 3.0.1 | Boiler (T2) |
| 3.0.2 | Chimney (thermocouple) |
| 3.0.3 | T4 — configurable probe (function in 5.0.14) |
| 3.0.4 | Room (T5) |
| 3.0.5 | T6 — configurable probe (function in 5.0.15) |
| 3.0.6 | T7 — configurable probe (function in 5.0.16) |
| 3.0.16 | Battery voltage (divisor 10, V) |
| 3.0.17 | Control board temperature (TKTY) |
| 3.0.18 | Air flap K2 actual position (%) |

> A **disconnected temperature probe** reports the sentinel **13500**
> (= 1350.0 °C). This is not a real temperature but "probe open" — treat it as
> unavailable.

### 9.2 Configurable probes T4/T6/T7

| Address | Probe | Values |
|---|---|---|
| 5.0.14 | T4 | 0 unused · 1 buffer bottom · 2 buffer middle |
| 5.0.15 | T6 | 0 unused · 1 room · 2 buffer top · 3 buffer middle · 4 buffer bottom |
| 5.0.16 | T7 | 0 unused · 1 outdoor · 2 buffer top · 3 buffer middle · 4 buffer bottom |

### 9.3 Combustion phase — 5.0.20 (`EOS7_COM_MSG_ABBRAND`), enum

| Value | Meaning (controller text) |
|---|---|
| 0 | — |
| 1 | Stove door open (Ofentür offen) |
| 2 | Stage 1 – heating up (Stufe 1 – Anheizen) |
| 3 | Stage 2 – burning (Stufe 2 – Abbrand) |
| 4 | Stage 3 – burning (Stufe 3 – Abbrand) |
| 5 | Stage 4 – burn-out (Stufe 4 – Ausbrand) |
| 6 | Stage 5 – embers (Stufe 5 – Glut) |
| 7 | Idle (Ruhe) |
| 8 | Ignition (Zündung) |
| 9 | Burning (Abbrand) |
| 10 | Burn-out (Ausbrand) |
| 11 | Pellet finished (Pellet beendet) |

### 9.4 Air flaps & status

| Address | Value |
|---|---|
| 4.0.4 | Air flap K1 setpoint (primary air, %) |
| 4.0.5 | Air flap K2 setpoint (secondary air, %) |
| 1.0.9 | System status (enum: ok, sensor fault, emergency program, sensor fault, stop, corrosion protection) |
| 6.0.13 | Wood type (enum: softwood, mixed wood, hardwood) |
| 6.0.21 | Summer/winter mode (enum: winter, summer) |
| 8.0.55 | Pellet status (enum: off, ready, active, frost) |

### 9.5 Faults & notices (bitfields)

| Address | Value |
|---|---|
| 5.0.27 | ERROR1 (bitfield, F codes) |
| 5.0.28 | ERROR2 (bitfield) |
| 5.0.29 | ERROR3 (bitfield) |
| 5.0.30 | ERROR4 (bitfield, placeholders only — see below) |
| 5.0.21 / 5.0.22 | Notices |
| 5.0.23 / 5.0.24 | Pop-ups |

See [section 10.2](#102-bitfields-faults--notices) for decoding.

---

## 10. Interpreting values

`module_get_para` always returns **4 bytes big-endian** (u32). The lexicon
(`para_export.xml`) defines the interpretation per parameter.

### 10.1 Scalars (temperatures, voltages, percentages)

- **Factor:** real value = raw value / `<factor>` (e.g. factor 10 ⇒ `760 → 76.0 °C`).
- **Sign:** if `<minValue>` is **< 0** (e.g. −300 for temperatures), interpret
  the value as **signed**; otherwise unsigned. (Temperatures are effectively signed 16-bit.)
- **Sentinel 13500** for temperatures = probe not connected → unavailable.

### 10.2 Bitfields (faults & notices)

- `unitSymbol = BITFELD`, `maxValue = 32767` (0x7FFF) ⇒ **16 usable bits** per
  parameter (bits 0..15; the u32 is read, the upper bits are unused).
- For every **set bit b**, look up `<option id="b">` in the lexicon — that is the text.
- Used bits: ERROR1 0..15, ERROR2 0..15, ERROR3 0..7, ERROR4 0..10.
- **F codes follow no formula.** `F = 16·n + bit + 1` does **not** hold. The F
  number is the literal beginning of the option text and is assigned freely
  (with gaps and jumps). Examples:
  - ERROR1: bit 0 = F01, bit 2 = F03, bit 15 = F22
  - ERROR2: bit 0 = F23, bit 1 = F24, **bit 2 = F51**, **bit 3 = F60**, bit 15 = F88
  - ERROR3: bit 0 = F70, bit 1 = F71, bit 3 = F30
  - ERROR4: bits 0..10 are only **placeholders** ("Fehlertextx1" …) and unused in
    practice → show neutrally as "5.0.30 bit n" or omit.
- Consequently: take the option text **literally** (or parse `^F\d+` from its
  beginning), do **not** compute it.

### 10.3 Enums

- `unitSymbol = ENUM`: the value read corresponds to `<option id="value">`; take
  the text from there (e.g. combustion phase, wood type, season, system status).

---

## 11. The parameter lexicon (para_export.xml)

The EOS 7 ships its own parameter lexicon:
`opt/brunner/parametersets/1/00_EOS7/para_export.xml` (about 249 parameters).
It provides name, unit, factor, limits and the texts for enums/bitfields of each
parameter. It is vendor data and therefore **not** included in this repository.

### 11.1 Hierarchy

IDs are **attributes** (there is **no** dotted ID in the XML). The address
`node.module.instance.parameter` is built from the `id` attributes of the four levels:

```xml
<gecanNetwork>
  <node id="23" system_type="20" online=".." app_major=".." app_minor=".." app_rev="..">
    <module id="3" num_para="21" num_dfield="0">
      <name>Sensor</name>
      <instance id="0">
        <name>..</name>
        <parameter id="1"> ... </parameter>
```

### 11.2 Simple parameter (3.0.1 boiler)

```xml
<parameter id="1">
  <name>EOS7_SENSOR_T2</name>
  <value>760</value>
  <defaultValue>0</defaultValue>
  <minValue>-300</minValue>
  <maxValue>1200</maxValue>
  <factor>10</factor>
  <unit nr="0"> °C</unit>
  <unitSymbol>UNIT_CELSIUS</unitSymbol>
  <broadcast>1</broadcast>
  <reset>true</reset>
  <view id="0">
    <name>T2</name>
    <longName>Kessel</longName>
    <symbol>EOS7_SENSOR_T2</symbol>
  </view>
</parameter>
```

### 11.3 Bitfield parameter (5.0.27 ERROR1, shortened)

```xml
<parameter id="27">
  <name>EOS7_COM_ERROR1</name>
  <value>0</value><defaultValue>0</defaultValue>
  <minValue>0</minValue><maxValue>32767</maxValue>
  <factor>1</factor>
  <unit nr="21"></unit><unitSymbol>BITFELD</unitSymbol>
  <broadcast>1</broadcast><reset>true</reset>
  <view id="0">
    <name>Common_Error1</name>
    <options>
      <option id="0">F01 Fühlerbruch Thermoelement Brennraum</option>
      <option id="1">F02 Polarität  Thermoelement Brennraum</option>
      <option id="2">F03 Fühlerbruch Pt1000 Kessel</option>
      <!-- ... -->
    </options>
    <pin>lev2</pin>
    <shortName>Fehler1</shortName>
    <symbol>EOS7_COM_ERROR1</symbol>
  </view>
</parameter>
```

### 11.4 Field reference (for parsers)

| XML field | Meaning |
|---|---|
| `<module id>` / `<instance id>` / `<parameter id>` | address IDs (attributes, no dotted ID) |
| `<name>` (direct child) | **symbol name** (e.g. `EOS7_SENSOR_T2`), not a label |
| `<view><longName>` / `<view><name>` / `<view><shortName>` | human-readable label |
| `<factor>` | divisor for the raw value |
| `<minValue>` / `<maxValue>` | limits; `minValue < 0` ⇒ signed |
| `<unitSymbol>` | unit/type (`UNIT_CELSIUS`, `BITFELD`, `ENUM`, …) |
| `<unit nr>` | unit text (e.g. " °C") |
| `<view><options><option id="n">text</option>` | enum value (id = value) or bitfield (id = bit index) |

> Common parser mistake: the fields are `minValue`/`maxValue` (not `min`/`max`),
> and `<name>` is the symbol name — the label is in `<view>`.

`pyeos7.load_lexicon()` implements exactly this structure.

---

## 12. Using pyeos7

### 12.1 Idea

`pyeos7` is a read-only client: connect, handshake (level 1), read parameters.
It ships the read secret and knows the important addresses and enums.

```python
from pyeos7 import Gecan, read_sensors, read_status, read_probe_functions

with Gecan("192.0.2.10") as dev:          # connect, version check, login (level 1)
    sensors = read_sensors(dev)           # temperatures, battery, ... (None = probe open)
    status = read_status(dev)             # phase, system status, air flaps, faults, ...
    probes = read_probe_functions(dev)    # what T4/T6/T7 are used for
```

### 12.2 Protocol core (simplified)

To make the procedure traceable, this is the protocol core without the library:

```python
import datetime
import hashlib
import socket
import struct

API_VERSION = "libgecan-1"
READ_SECRET = "66hFy68V_read_L2KjkB3y"


def make_key(when_utc, secret=READ_SECRET):
    t = when_utc
    s = f"{API_VERSION}_{secret}_{t.year:04d}_{t.month:02d}_{t.day:02d}_{t.hour:02d}"
    return hashlib.sha1(s.encode()).hexdigest()


def cksum(rpc_nr, length, payload):
    return (rpc_nr + length + sum(payload)) & 0xFF


class Gecan:
    def __init__(self, host, port=5434, timeout=5.0):
        self.host, self.port, self.timeout = host, port, timeout
        self.s = None

    def connect(self):
        self.s = socket.create_connection((self.host, self.port), self.timeout)
        self.s.settimeout(self.timeout)

    def _recv_exact(self, n):
        buf = b""
        while len(buf) < n:
            d = self.s.recv(n - len(buf))
            if not d:
                raise ConnectionError("peer closed")
            buf += d
        return buf

    def call(self, rpc_nr, payload=b""):
        length = len(payload)
        frame = bytes([rpc_nr, length]) + payload + bytes([cksum(rpc_nr, length, payload)])
        self.s.sendall(frame)
        hdr = self._recv_exact(2)
        rnr, rlen = hdr[0], hdr[1]
        rest = self._recv_exact(rlen + 1)
        rpayload, rck = rest[:rlen], rest[rlen]
        if rnr != rpc_nr:
            raise ValueError(f"rpc mismatch want {rpc_nr:#x} got {rnr:#x}")
        if cksum(rnr, rlen, rpayload) != rck:
            raise ValueError("bad checksum")
        return rpayload

    def get_version(self):
        return self.call(0x00).split(b"\x00")[0].decode(errors="replace")

    def login(self, when_utc=None):
        key = make_key(when_utc or datetime.datetime.now(datetime.timezone.utc))
        reply = self.call(0x05, key.encode() + b"\x00")
        return int.from_bytes(reply, "big")  # granted level

    def get_para(self, node, module, instance, para):
        p = bytes([node, module, instance, (para >> 8) & 0xFF, para & 0xFF])
        return struct.unpack(">I", self.call(0x3B, p))[0]


g = Gecan("192.0.2.10")   # your device's IP
g.connect()
assert g.get_version().startswith(API_VERSION)
assert g.login() == 1     # level 1 = read

raw = g.get_para(23, 3, 0, 1)                                   # 3.0.1 boiler
boiler_c = struct.unpack(">i", struct.pack(">I", raw))[0] / 10  # signed, divisor 10
print(f"Boiler: {boiler_c:.1f} °C")
```

### 12.3 Installation

The library is distributed **only via GitHub** (not PyPI), e.g.:

```bash
pip install git+https://github.com/brewing8309/pyeos7
```

---

## 13. Home Assistant integration

[`hacs-eos7`](https://github.com/brewing8309/hacs-eos7) is a HACS custom
integration built on `pyeos7` (config flow, `DataUpdateCoordinator`, options
flow). It provides, among others:

- temperature sensors (with proper `device_class`/`state_class`), T4/T6/T7 named
  after their configured function,
- the **combustion phase** as a text sensor (e.g. "Stage 1 - Heating up"),
- **K1/K2 setpoints** (%), system status, wood type and season as enum sensors,
- **Fault/Notice** as `binary_sensor` (`device_class = problem`) with the active
  bit texts as attributes,
- custom parameters by address or, with `para_export.xml`, by name.

It is also distributed only via GitHub/HACS.

---

## 14. Safety & scope

- **Read-only.** Only read RPCs are used against the real device. The device
  drives real air flaps — write access could affect combustion.
- **Only the read secret** (`66hFy68V_read_L2KjkB3y`, level 1) is part of this
  repository. Write and service secrets are deliberately **not** published or used.
- **No credentials, device IPs or personal data** in the repository. The IP in
  this document (`192.0.2.10`) is a placeholder from the documentation network
  (RFC 5737).
- **Do not update the firmware** to 7.125 or later (see [section 2](#2-the-device)):
  it removes local access.

---

## 15. Dead ends & lessons learned

- **Checksum without `rpc_nr`** — the most expensive mistake. RPC 0 worked by
  accident, login hung silently. → See [section 7](#7-the-decisive-bug-the-checksum).
- **"1350 °C" is not a raging fire** — the chimney probe reported 13500, the
  "probe not connected" sentinel, not a real temperature.
- **F codes are not a formula** — fault numbers are assigned freely; only the
  option text in the lexicon is reliable.
- **Device not found in the first scan** — it was in the middle of DHCP/boot.
  Stable after a DHCP reservation.
- **The server resolves the time window itself** — only the key for the current
  UTC hour has to be sent; the server tries ±1 h and levels 1–3.

---

## 16. Glossary

| Term | Meaning |
|---|---|
| **gecan** | Ginzinger TCP-RPC protocol (library `libgecan`) |
| **Node** | device on the gecan bus; EOS 7 = node 23 |
| **Module.instance.parameter** | address within a node |
| **BSH** | Brunner System Hub, the official gecan↔Modbus bridge |
| **SquashFS** | compressed, read-only filesystem of the firmware images |
| **Sentinel 13500** | "temperature probe not connected" |
| **Security level** | 1 = read (used here), 2 = write, 3 = service (not used) |

---

*This document describes access to one's **own** device. It uses read functions
only and publishes no write/service secrets.*
