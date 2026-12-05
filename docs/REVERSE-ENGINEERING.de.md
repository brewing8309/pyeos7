# Reverse Engineering des Brunner EOS 7 (gecan-Protokoll)

🇬🇧 [English version](REVERSE-ENGINEERING.md)

Dieses Dokument beschreibt von Anfang bis Ende, wie der lokale Lesezugriff auf
die Brunner-**EOS 7**-Abbrandsteuerung erarbeitet wurde: Ausgangslage, Vorgehen,
das rekonstruierte **gecan**-TCP-RPC-Protokoll, das Datenmodell der Steuerung
und die Nutzung der Bibliothek `pyeos7`.

Es richtet sich an alle, die ihren eigenen EOS 7 (oder verwandte
Ginzinger-/Brunner-Geräte) lokal auslesen möchten, ohne Hersteller-Cloud.

> **Umfang.** Es wird ausschließlich auf das eigene Gerät zugegriffen, und zwar
> **nur lesend**. Schreib- und Service-Funktionen des Protokolls werden bewusst
> **nicht** veröffentlicht oder genutzt (siehe [Sicherheit & Umfang](#14-sicherheit--umfang)).
>
> **Inoffiziell** — nicht mit der Brunner GmbH verbunden, von ihr autorisiert oder unterstützt.

---

## Inhalt

1. [Hintergrund & Ziel](#1-hintergrund--ziel)
2. [Das Gerät](#2-das-gerät)
3. [Vorgehen: woher das Wissen stammt](#3-vorgehen-woher-das-wissen-stammt)
4. [Firmware beschaffen und entpacken](#4-firmware-beschaffen-und-entpacken)
5. [Reverse Engineering der libgecan](#5-reverse-engineering-der-libgecan)
6. [Das gecan-Protokoll im Detail](#6-das-gecan-protokoll-im-detail)
7. [Der entscheidende Fehler: die Prüfsumme](#7-der-entscheidende-fehler-die-prüfsumme)
8. [Datenmodell: Node · Modul · Instanz · Parameter](#8-datenmodell-node--modul--instanz--parameter)
9. [Wichtige Adressen der EOS 7](#9-wichtige-adressen-der-eos-7)
10. [Werte interpretieren](#10-werte-interpretieren)
11. [Das Parameter-Lexikon (para_export.xml)](#11-das-parameter-lexikon-para_exportxml)
12. [pyeos7 verwenden](#12-pyeos7-verwenden)
13. [Home-Assistant-Integration](#13-home-assistant-integration)
14. [Sicherheit & Umfang](#14-sicherheit--umfang)
15. [Sackgassen & Erkenntnisse](#15-sackgassen--erkenntnisse)
16. [Glossar](#16-glossar)

---

## 1. Hintergrund & Ziel

Der Brunner **EOS 7** ist eine Abbrandsteuerung für Kaminöfen und Heizkamine:
ein eingebetteter Linux-Rechner (das „Bediendisplay Touch“), der Temperaturen
misst und den Abbrand über Luftklappen regelt.

Brunner stellt den EOS 7 auf **reinen Cloud-Zugriff (myBRUNNER)** um: Ab
Firmware-Release 7.125 wird der lokale Zugriff nicht mehr unterstützt (siehe
[Abschnitt 2](#2-das-gerät)).

**Ziel:** dauerhafter, lokaler **Lesezugriff** über Ethernet im Heimnetz als
Grundlage für eine Home-Assistant-Integration — ohne Cloud, ohne zusätzliche VM,
ohne Eingriff in die Regelung.

Daraus sind zwei Repositories entstanden:

- **`pyeos7`** — eine kleine, wiederverwendbare Python-Bibliothek (reiner Client).
- **`hacs-eos7`** — eine darauf aufbauende Home-Assistant-Integration (HACS).

---

## 2. Das Gerät

| Eigenschaft | Wert |
|---|---|
| Produkt | Brunner EOS 7 Abbrandsteuerung / Bediendisplay Touch |
| Plattform | Eingebettetes Linux (BusyBox/udhcp), ARM (armhf) |
| Netzwerk | DHCP; Hersteller-OUI Ginzinger (`00:24:96:xx:xx:xx`) |
| Offene Ports | **23** (Telnet-Login), **5433** (gecan-Broadcast), **5434** (gecan-RPC) |
| Getestete Firmware | Anlagen-Release `Brunner_rel_Anlage-2.6.61` (Build 8562), gecan-Bibliothek **1.3** |

**Hinweise zum Netzwerk:**

- Das Gerät bezieht seine Adresse per DHCP. Eine **DHCP-Reservierung** hält die
  IP stabil. Dieses Dokument verwendet den Platzhalter `192.0.2.10`
  (Dokumentationsnetz, RFC 5737) — stattdessen die IP des eigenen Geräts einsetzen.
- Das Gerät braucht nur das LAN, keinen Internetzugang.

> **Firmware-Warnung.** Laut Release-Notes (Abschnitt „Umstellung auf
> myBRUNNER Online-Zugriff“) stellt Firmware-Release **7.125** (September 2026)
> auf **reinen Cloud-Betrieb** um und **entfernt den lokalen Zugriff**. Wer sein
> Gerät lokal auslesen will, bleibt auf einem Release vor 7.125.

---

## 3. Vorgehen: woher das Wissen stammt

Nichts wurde geraten. Der gesamte Ablauf wurde aus den Artefakten des Herstellers
rekonstruiert:

1. **Firmware** aus dem myBRUNNER-Downloadbereich laden (Software-Paket als ZIP).
2. Die verschachtelten **SquashFS**-Images entpacken → vollständiges ARM-Root-Dateisystem.
3. Die Protokoll-Bibliothek **`libgecan.so`** und die Hersteller-Tools
   (`gecan_tool`, `gecan_netsrv`) statisch analysieren (Disassembly).
4. Das Protokoll in Python nachbauen und gegen das echte Gerät verifizieren.

Jeder Schritt ist damit nachprüfbar und reproduzierbar.

---

## 4. Firmware beschaffen und entpacken

Das myBRUNNER-Software-ZIP enthält mehrere `.bin`-Dateien, u. a.:

- `Brunner_rel_BSH_*.bin` — die offizielle **gecan↔Modbus-Bridge** (BSH).
- `Brunner_rel_Anlage_*.bin` — die Anlagen-/Display-Firmware.

Jede `.bin` ist ein **verschachteltes SquashFS** (LZO-komprimiert). Entpacken (Beispiel BSH):

```bash
# 1) äußeres SquashFS entpacken
unsquashfs -d bsh_outer Brunner_rel_BSH_3_1_107.bin

# 2) das innere Rootfs ist in mehrere Teile aufgeteilt -> zusammenfügen
cat bsh_outer/update/rootfs.img/0 \
    bsh_outer/update/rootfs.img/1 \
    bsh_outer/update/rootfs.img/2 \
    bsh_outer/update/rootfs.img/3 \
    bsh_outer/update/rootfs.img/4 > rootfs.sqsh

# 3) inneres Rootfs entpacken -> vollständiges armhf-Dateisystem
unsquashfs -d bsh_root rootfs.sqsh
```

Das entpackte Rootfs enthält unter anderem:

- `opt/brunner/.../libgecan.so.1.5` — die Protokoll-Bibliothek,
- `gecan_tool`, `gecan_netsrv` — Referenz-Client/-Server,
- `opt/brunner/nodes/bsh_ndef.xml` — Zuordnung Node.Modul.Instanz.Parameter →
  Name/Einheit/Faktor/Min/Max **und Modbus-Register** (auf der BSH),
- `opt/brunner/parametersets/1/00_EOS7/para_export.xml` — das
  **Parameter-Lexikon der EOS 7** (siehe [Abschnitt 11](#11-das-parameter-lexikon-para_exportxml)).

> Entpackte Firmware ist **nicht vertrauenswürdige Eingabe**: in ein eigenes,
> leeres Verzeichnis entpacken, Analyse-Skripte woanders ablegen und Pfade als
> Argumente übergeben.

---

## 5. Reverse Engineering der libgecan

`libgecan.so` wurde mit `radare2`/`rabin2` (ARM) analysiert. Relevante Funktionen:

- `ge_tcprpccli_call` — baut den Transport-Frame und verschickt ihn (Framing + Prüfsumme).
- `gecan_rpccli_connect` — TCP-Verbindung + Versions-Handshake.
- `gecan_rpccli_s_v` — Login/Set-Version (sendet den Schlüssel).
- `gecan_get_security_level` — Schlüsselableitung (SHA-1 über API-Version, Secret, Zeitstempel).

Das Disassembly lieferte **Frame-Aufbau**, **Prüfsummenformel**, **Handshake**
und **Schlüsselableitung** (siehe unten). Die Hersteller-Tools bestätigten die
RPC-Nummern (z. B. `module_get_para`).

---

## 6. Das gecan-Protokoll im Detail

### 6.1 Transport-Frame (Port 5434 = RPC)

Anfragen und Antworten haben denselben Rahmen:

```
[rpc_nr : 1 Byte][len : 1 Byte][payload : len Bytes][cksum : 1 Byte]
```

- `rpc_nr` — RPC-Nummer (Funktions-ID). Die Antwort **spiegelt** dieselbe `rpc_nr`.
- `len` — Länge der Payload in Bytes.
- `payload` — Argumente / Daten.
- `cksum` — 8-Bit-Additionsprüfsumme (siehe unten).

### 6.2 Prüfsumme

```
cksum = (rpc_nr + len + sum(payload)) & 0xFF
```

Die **`rpc_nr` geht in die Prüfsumme ein** — das entscheidende Detail
(siehe [Abschnitt 7](#7-der-entscheidende-fehler-die-prüfsumme)).

### 6.3 Handshake

1. **Version abfragen — RPC `0x00`** (keine Payload). Antwort = Versionsstring
   des Servers, z. B. `libgecan-1.3`. Jeder String mit Präfix `libgecan-1` wird akzeptiert.
2. **Login — RPC `0x05`.** Payload = Schlüssel-String + `NUL`. Antwort = **4 Byte
   Big-Endian** = gewährtes Security-Level (1 = lesen).

### 6.4 Schlüsselableitung (Login)

Der Schlüssel ist ein SHA-1-Hash (hex) über API-Version, Secret und die
**aktuelle UTC-Stunde**:

```
key = sha1( "libgecan-1" + "_" + <secret> + "_" + "YYYY_MM_DD_HH" ).hexdigest()
```

- `YYYY_MM_DD_HH` ist die aktuelle **UTC**-Zeit, auf die Stunde abgeschnitten.
- Die API-Version im Schlüssel ist immer `libgecan-1` (nicht `-1.3`/`-1.5`).
- Der Server probiert selbst ein **±1-h-Fenster × Level 1–3** durch; es genügt,
  **einen** Schlüssel für die aktuelle UTC-Stunde zu senden. Die Uhr des Clients
  muss deshalb auf etwa eine Stunde genau stimmen.

**Lese-Secret (Level 1):**

```
66hFy68V_read_L2KjkB3y
```

Das Lese-Secret ist auf **Firmware 1.3 und 1.5 identisch**. Es erlaubt nur
**lesende** RPCs. (Schreib- und Service-Secrets existieren im Protokoll, werden
aber bewusst nicht dokumentiert — siehe [Sicherheit & Umfang](#14-sicherheit--umfang).)

### 6.5 Lese-RPCs

| RPC | Name | Payload | Antwort |
|---|---|---|---|
| `0x00` | get_version | — | Versionsstring |
| `0x05` | login | `key + NUL` | 4 B BE = Level |
| `0x0A` | get_system_version | — | Software-/Systemversion |
| `0x0F` | net_online_mask | — | 4 B BE Bitmaske der Online-Nodes |
| `0x20` | node_gecan_version | `[node]` | 4 B BE |
| `0x27` | node_system_type | `[node]` | 4 B BE |
| `0x3B` | module_get_para | `[node][module][instance][para_hi][para_lo]` | 4 B BE |

`net_online_mask` liefert eine 32-Bit-Maske; Bit *i* gesetzt ⇒ Node *i* ist online.

---

## 7. Der entscheidende Fehler: die Prüfsumme

Die halbe Untersuchung hing an einem einzigen Detail. Eine frühe Version
berechnete die Prüfsumme **ohne** `rpc_nr`:

```python
# FALSCH
cksum = (len + sum(payload)) & 0xFF
```

Folge: Die Versionsabfrage (RPC `0x00`) funktionierte **zufällig** — weil
`rpc_nr = 0` nichts zur Summe beiträgt. Der **Login (RPC `0x05`)** wurde vom
Gerät wegen der falschen Prüfsumme dagegen **stillschweigend verworfen**: kein
Fehler, die Verbindung hing einfach. Das sah nach einem Timing- oder
Secret-Problem aus und kostete viel Zeit.

**Richtig:**

```python
# RICHTIG
cksum = (rpc_nr + len + sum(payload)) & 0xFF
```

Verifiziert an der echten Antwort auf RPC `0x00`: Frame
`00 0d <13 Byte Payload> 01`, und `(0 + 13 + sum(payload)) & 0xFF == 0x01` ✓.
Nach der Korrektur gelang der Login sofort auf Level 1.

**Erkenntnis:** Funktioniert genau die eine Funktion mit `rpc_nr = 0` und alle
anderen hängen, liegt ein Prüfsummen-Term nahe, der mit der RPC-Nummer skaliert.

---

## 8. Datenmodell: Node · Modul · Instanz · Parameter

Jeder Wert hat eine vierstufige Adresse:

```
Node . Modul . Instanz . Parameter
```

- **Node** — ein Gerät am gecan-Bus. Die **EOS 7 ist Node 23**, `system_type = 20`.
- **Modul** — eine Funktionsgruppe (z. B. 3 = Sensoren, 4 = Luftklappen, 5 = Common/Fehler, 6 = Ofen).
- **Instanz** — meist `0`.
- **Parameter** — der eigentliche Wert innerhalb des Moduls.

Ein Parameter wird mit RPC `0x3B` (`module_get_para`) gelesen; die Antwort sind 4 Byte Big-Endian.

---

## 9. Wichtige Adressen der EOS 7

Alle Adressen beziehen sich auf **Node 23** (Format Modul.Instanz.Parameter).

### 9.1 Sensoren (Modul 3) — Temperaturen in °C, Teiler 10, vorzeichenbehaftet 16 Bit

| Adresse | Wert |
|---|---|
| 3.0.0 | Brennraum (Thermoelement) |
| 3.0.1 | Kessel (T2) |
| 3.0.2 | Schornstein (Thermoelement) |
| 3.0.3 | T4 — konfigurierbarer Fühler (Funktion in 5.0.14) |
| 3.0.4 | Raum (T5) |
| 3.0.5 | T6 — konfigurierbarer Fühler (Funktion in 5.0.15) |
| 3.0.6 | T7 — konfigurierbarer Fühler (Funktion in 5.0.16) |
| 3.0.16 | Batteriespannung (Teiler 10, V) |
| 3.0.17 | Platinentemperatur der Steuerung (TKTY) |
| 3.0.18 | Luftklappe K2 Ist-Stellung (%) |

> Ein **nicht angeschlossener Temperaturfühler** meldet den Sentinel-Wert
> **13500** (= 1350,0 °C). Das ist keine echte Temperatur, sondern „Fühler
> offen“ — als „nicht verfügbar“ behandeln.

### 9.2 Konfigurierbare Fühler T4/T6/T7

| Adresse | Fühler | Werte |
|---|---|---|
| 5.0.14 | T4 | 0 ungenutzt · 1 Puffer unten · 2 Puffer mitte |
| 5.0.15 | T6 | 0 ungenutzt · 1 Raum · 2 Puffer oben · 3 Puffer mitte · 4 Puffer unten |
| 5.0.16 | T7 | 0 ungenutzt · 1 Außen (Wetter) · 2 Puffer oben · 3 Puffer mitte · 4 Puffer unten |

### 9.3 Abbrandphase — 5.0.20 (`EOS7_COM_MSG_ABBRAND`), Enum

| Wert | Bedeutung (Text der Steuerung) |
|---|---|
| 0 | — |
| 1 | Ofentür offen |
| 2 | Stufe 1 – Anheizen |
| 3 | Stufe 2 – Abbrand |
| 4 | Stufe 3 – Abbrand |
| 5 | Stufe 4 – Ausbrand |
| 6 | Stufe 5 – Glut |
| 7 | Ruhe |
| 8 | Zündung |
| 9 | Abbrand |
| 10 | Ausbrand |
| 11 | Pellet beendet |

### 9.4 Luftklappen & Status

| Adresse | Wert |
|---|---|
| 4.0.4 | Luftklappe K1 Soll (Primärluft, %) |
| 4.0.5 | Luftklappe K2 Soll (Sekundärluft, %) |
| 1.0.9 | Systemstatus (Enum: OK, Sensorfehler, Notprogramm, Sensorfehler, Stopp, Korrosionsschutz) |
| 6.0.13 | Holzart (Enum: Nadelholz, Mischholz, Hartholz) |
| 6.0.21 | Sommer/Winter (Enum: Winter, Sommer) |
| 8.0.55 | Pellet-Status (Enum: Aus, Bereit, Aktiv, Frost) |

### 9.5 Störungen & Hinweise (Bitfelder)

| Adresse | Wert |
|---|---|
| 5.0.27 | ERROR1 (Bitfeld, F-Codes) |
| 5.0.28 | ERROR2 (Bitfeld) |
| 5.0.29 | ERROR3 (Bitfeld) |
| 5.0.30 | ERROR4 (Bitfeld, nur Platzhalter — siehe unten) |
| 5.0.21 / 5.0.22 | Hinweise |
| 5.0.23 / 5.0.24 | Popups |

Zur Auswertung siehe [Abschnitt 10.2](#102-bitfelder-störungen--hinweise).

---

## 10. Werte interpretieren

`module_get_para` liefert immer **4 Byte Big-Endian** (u32). Das Lexikon
(`para_export.xml`) legt die Interpretation pro Parameter fest.

### 10.1 Skalare Werte (Temperaturen, Spannungen, Prozent)

- **Faktor:** echter Wert = Rohwert / `<factor>` (z. B. Faktor 10 ⇒ `760 → 76,0 °C`).
- **Vorzeichen:** Ist `<minValue>` **< 0** (z. B. −300 bei Temperaturen), den
  Wert **vorzeichenbehaftet** interpretieren, sonst vorzeichenlos.
  (Temperaturen sind effektiv 16 Bit vorzeichenbehaftet.)
- **Sentinel 13500** bei Temperaturen = Fühler nicht angeschlossen → nicht verfügbar.

### 10.2 Bitfelder (Störungen & Hinweise)

- `unitSymbol = BITFELD`, `maxValue = 32767` (0x7FFF) ⇒ **16 nutzbare Bits** pro
  Parameter (Bits 0..15; gelesen wird der u32, die oberen Bits sind ungenutzt).
- Für jedes **gesetzte Bit b** im Lexikon `<option id="b">` nachschlagen — das ist der Text.
- Belegte Bits: ERROR1 0..15, ERROR2 0..15, ERROR3 0..7, ERROR4 0..10.
- **F-Codes folgen keiner Formel.** `F = 16·n + bit + 1` gilt **nicht**. Die
  F-Nummer steht wörtlich am Anfang des Options-Textes und ist frei vergeben
  (mit Lücken und Sprüngen). Beispiele:
  - ERROR1: Bit 0 = F01, Bit 2 = F03, Bit 15 = F22
  - ERROR2: Bit 0 = F23, Bit 1 = F24, **Bit 2 = F51**, **Bit 3 = F60**, Bit 15 = F88
  - ERROR3: Bit 0 = F70, Bit 1 = F71, Bit 3 = F30
  - ERROR4: Bits 0..10 sind nur **Platzhalter** („Fehlertextx1“ …) und praktisch
    ungenutzt → neutral als „5.0.30 bit n“ anzeigen oder weglassen.
- Folglich: den Options-Text **wörtlich** übernehmen (oder `^F\d+` vom Anfang
  parsen), **nicht** berechnen.

### 10.3 Enums

- `unitSymbol = ENUM`: Der gelesene Wert entspricht `<option id="wert">`; der Text
  kommt von dort (z. B. Abbrandphase, Holzart, Sommer/Winter, Systemstatus).

---

## 11. Das Parameter-Lexikon (para_export.xml)

Die EOS 7 bringt ein eigenes Parameter-Lexikon mit:
`opt/brunner/parametersets/1/00_EOS7/para_export.xml` (etwa 249 Parameter).
Es liefert pro Parameter Name, Einheit, Faktor, Grenzen und die Texte für
Enums/Bitfelder. Es sind Herstellerdaten und deshalb **nicht** in diesem Repository enthalten.

### 11.1 Hierarchie

IDs sind **Attribute** (es gibt **keine** Punkt-ID im XML). Die Adresse
`node.module.instance.parameter` setzt sich aus den `id`-Attributen der vier Ebenen zusammen:

```xml
<gecanNetwork>
  <node id="23" system_type="20" online=".." app_major=".." app_minor=".." app_rev="..">
    <module id="3" num_para="21" num_dfield="0">
      <name>Sensor</name>
      <instance id="0">
        <name>..</name>
        <parameter id="1"> ... </parameter>
```

### 11.2 Einfacher Parameter (3.0.1 Kessel)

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

### 11.3 Bitfeld-Parameter (5.0.27 ERROR1, gekürzt)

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

### 11.4 Feld-Referenz (für Parser)

| XML-Feld | Bedeutung |
|---|---|
| `<module id>` / `<instance id>` / `<parameter id>` | Adress-IDs (Attribute, keine Punkt-ID) |
| `<name>` (direktes Kind) | **Symbolname** (z. B. `EOS7_SENSOR_T2`), kein Klartext |
| `<view><longName>` / `<view><name>` / `<view><shortName>` | lesbare Bezeichnung |
| `<factor>` | Teiler für den Rohwert |
| `<minValue>` / `<maxValue>` | Grenzen; `minValue < 0` ⇒ vorzeichenbehaftet |
| `<unitSymbol>` | Einheit/Typ (`UNIT_CELSIUS`, `BITFELD`, `ENUM`, …) |
| `<unit nr>` | Einheitentext (z. B. „ °C“) |
| `<view><options><option id="n">Text</option>` | Enum-Wert (id = Wert) bzw. Bitfeld (id = Bit-Index) |

> Häufiger Parser-Fehler: Die Felder heißen `minValue`/`maxValue` (nicht
> `min`/`max`), und `<name>` ist der Symbolname — die Bezeichnung steht in `<view>`.

`pyeos7.load_lexicon()` setzt genau diese Struktur um.

---

## 12. pyeos7 verwenden

### 12.1 Grundidee

`pyeos7` ist ein reiner Lese-Client: verbinden, Handshake (Level 1), Parameter
lesen. Er bringt das Lese-Secret mit und kennt die wichtigen Adressen und Enums.

```python
from pyeos7 import Gecan, read_sensors, read_status, read_probe_functions

with Gecan("192.0.2.10") as dev:          # verbinden, Versionsprüfung, Login (Level 1)
    sensors = read_sensors(dev)           # Temperaturen, Batterie, ... (None = Fühler offen)
    status = read_status(dev)             # Phase, Systemstatus, Luftklappen, Störungen, ...
    probes = read_probe_functions(dev)    # wofür T4/T6/T7 eingesetzt sind
```

### 12.2 Protokollkern (vereinfacht)

Damit das Verfahren nachvollziehbar ist, hier der Protokollkern ohne die Bibliothek:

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
        return int.from_bytes(reply, "big")  # gewährtes Level

    def get_para(self, node, module, instance, para):
        p = bytes([node, module, instance, (para >> 8) & 0xFF, para & 0xFF])
        return struct.unpack(">I", self.call(0x3B, p))[0]


g = Gecan("192.0.2.10")   # IP des eigenen Geräts
g.connect()
assert g.get_version().startswith(API_VERSION)
assert g.login() == 1     # Level 1 = lesen

raw = g.get_para(23, 3, 0, 1)                                   # 3.0.1 Kessel
boiler_c = struct.unpack(">i", struct.pack(">I", raw))[0] / 10  # vorzeichenbehaftet, Teiler 10
print(f"Kessel: {boiler_c:.1f} °C")
```

### 12.3 Installation

Die Bibliothek wird **nur über GitHub** verteilt (nicht über PyPI), z. B.:

```bash
pip install git+https://github.com/brewing8309/pyeos7
```

---

## 13. Home-Assistant-Integration

[`hacs-eos7`](https://github.com/brewing8309/hacs-eos7) ist eine
HACS-Custom-Integration auf Basis von `pyeos7` (Config-Flow,
`DataUpdateCoordinator`, Options-Flow). Sie bietet unter anderem:

- Temperatursensoren (mit passendem `device_class`/`state_class`), T4/T6/T7
  benannt nach ihrer eingestellten Funktion,
- die **Abbrandphase** als Textsensor (z. B. „Stufe 1 - Anheizen“),
- **K1/K2-Sollwerte** (%), Systemstatus, Holzart und Sommer/Winter als Enum-Sensoren,
- **Störung/Hinweis** als `binary_sensor` (`device_class = problem`) mit den
  Texten der aktiven Bits als Attribute,
- eigene Parameter per Adresse oder, mit `para_export.xml`, per Name.

Auch sie wird nur über GitHub/HACS verteilt.

---

## 14. Sicherheit & Umfang

- **Nur lesend.** Gegen das echte Gerät werden ausschließlich Lese-RPCs verwendet.
  Das Gerät steuert echte Luftklappen — Schreibzugriffe könnten den Abbrand beeinflussen.
- **Nur das Lese-Secret** (`66hFy68V_read_L2KjkB3y`, Level 1) ist Teil dieses
  Repositorys. Schreib- und Service-Secrets werden bewusst **nicht** veröffentlicht oder genutzt.
- **Keine Zugangsdaten, Geräte-IPs oder persönlichen Daten** im Repository. Die IP
  in diesem Dokument (`192.0.2.10`) ist ein Platzhalter aus dem Dokumentationsnetz (RFC 5737).
- **Firmware nicht** auf 7.125 oder neuer **aktualisieren** (siehe
  [Abschnitt 2](#2-das-gerät)): Sie entfernt den lokalen Zugriff.

---

## 15. Sackgassen & Erkenntnisse

- **Prüfsumme ohne `rpc_nr`** — der teuerste Fehler. RPC 0 funktionierte
  zufällig, der Login hing stillschweigend. → Siehe [Abschnitt 7](#7-der-entscheidende-fehler-die-prüfsumme).
- **„1350 °C“ ist kein Großbrand** — der Schornsteinfühler meldete 13500, den
  Sentinel für „Fühler nicht angeschlossen“, keine echte Temperatur.
- **F-Codes sind keine Formel** — Fehlernummern sind frei vergeben; verlässlich
  ist nur der Options-Text im Lexikon.
- **Gerät beim ersten Scan nicht gefunden** — es steckte mitten in DHCP/Boot.
  Mit DHCP-Reservierung stabil.
- **Der Server löst das Zeitfenster selbst auf** — es muss nur der Schlüssel für
  die aktuelle UTC-Stunde gesendet werden; der Server probiert ±1 h und Level 1–3.

---

## 16. Glossar

| Begriff | Bedeutung |
|---|---|
| **gecan** | Ginzinger-TCP-RPC-Protokoll (Bibliothek `libgecan`) |
| **Node** | Gerät am gecan-Bus; EOS 7 = Node 23 |
| **Modul.Instanz.Parameter** | Adresse innerhalb eines Nodes |
| **BSH** | Brunner System Hub, die offizielle gecan↔Modbus-Bridge |
| **SquashFS** | komprimiertes, schreibgeschütztes Dateisystem der Firmware-Images |
| **Sentinel 13500** | „Temperaturfühler nicht angeschlossen“ |
| **Security-Level** | 1 = lesen (hier genutzt), 2 = schreiben, 3 = Service (nicht genutzt) |

---

*Dieses Dokument beschreibt den Zugriff auf das **eigene** Gerät. Es nutzt nur
Lesefunktionen und veröffentlicht keine Schreib-/Service-Secrets.*
