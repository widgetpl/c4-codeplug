#!/usr/bin/env python3
"""
BrandMeister Poland Codeplug Generator
Anytone AT-D878UV II Plus — Channel.CSV, Zone.CSV, TalkGroups.CSV

API base: https://api.brandmeister.network/v2/

Usage:
    python generate_codeplug.py                  # use cached data (if exists)
    python generate_codeplug.py --no-cache       # force fresh API fetch
    python generate_codeplug.py --fetch-tg       # also fetch static TGs per repeater (slow)
    python generate_codeplug.py --region 7       # only SP7 region
    python generate_codeplug.py --output-dir /path/to/dir
"""

import csv
import json
import time
import argparse
import sys
from pathlib import Path

try:
    import requests
except ImportError:
    print("Brak modułu 'requests'. Zainstaluj: pip install requests")
    sys.exit(1)

# ─── Konfiguracja ────────────────────────────────────────────────────────────

BM_API_BASE  = "https://api.brandmeister.network/v2"
POLAND_CC    = "260"          # prefix DMR dla Polski (6-cyfrowe ID repeaterów)
POLAND_MASTERS = [2601, 2602] # BM master serwery dla Polski

SCRIPT_DIR   = Path(__file__).parent
CACHE_FILE   = SCRIPT_DIR / "bm_cache.json"
OUTPUT_DIR   = SCRIPT_DIR.parent / "C4_Codeplug"

MAX_NAME_LEN = 16   # maks. długość nazwy kanału Anytone AT-D878UV II Plus
MAX_ZONE_CH  = 250  # maks. liczba kanałów w strefie
API_DELAY    = 0.4  # sekund przerwy między wywołaniami API

# ─── Standardowe grupy rozmów (TG) dla każdego repeatera ─────────────────────
# Format: (suffix_kanału, tg_id, slot, typ_połączenia, nazwa_kontaktu)
# Kolejność wyznacza kolejność kanałów w strefie dla każdego repeatera.
STANDARD_TGS = [
    ("Local",  9,      2, "Group Call",   "TG 9 Local"),
    ("PL",     260,    1, "Group Call",   "TG 260 Poland"),
    ("Polo",   2600,   1, "Group Call",   "TG 2600 Polonia"),
    ("Echo",   260097, 1, "Private Call", "Echo"),
]

# Regionalne TG (wstawiane po "Local"), klucz = numer SP (1-9)
REGIONAL_TGS = {
    1: (2601, "SP1",  2, "Group Call", "TG 2601 SP1"),
    2: (2602, "SP2",  2, "Group Call", "TG 2602 SP2"),
    3: (2603, "SP3",  2, "Group Call", "TG 2603 SP3"),
    4: (2604, "SP4",  2, "Group Call", "TG 2604 SP4"),
    5: (2605, "SP5",  2, "Group Call", "TG 2605 SP5"),
    6: (2606, "SP6",  2, "Group Call", "TG 2606 SP6"),
    7: (2607, "SP7",  2, "Group Call", "TG 2607 SP7"),
    8: (2608, "SP8",  2, "Group Call", "TG 2608 SP8"),
    9: (2609, "SP9",  2, "Group Call", "TG 2609 SP9"),
}

# Standardowe TG które zawsze powinny być w TalkGroups.CSV
BASE_TALKGROUPS = {
    "TG 9 Local":      (9,      "Group Call"),
    "World-wide":      (91,     "Group Call"),
    "Europe":          (92,     "Group Call"),
    "TG 99 Simplex":   (99,     "Group Call"),
    "TG 260 Poland":   (260,    "Group Call"),
    "TG 2600 Polonia": (2600,   "Group Call"),
    "TG 2601 SP1":     (2601,   "Group Call"),
    "TG 2602 SP2":     (2602,   "Group Call"),
    "TG 2603 SP3":     (2603,   "Group Call"),
    "TG 2604 SP4":     (2604,   "Group Call"),
    "TG 2605 SP5":     (2605,   "Group Call"),
    "TG 2606 SP6":     (2606,   "Group Call"),
    "TG 2607 SP7":     (2607,   "Group Call"),
    "TG 2608 SP8":     (2608,   "Group Call"),
    "TG 2609 SP9":     (2609,   "Group Call"),
    "Echo":            (260097, "Private Call"),
    "APRS/RRS":        (260099, "Private Call"),
    "Unlink":          (4000,   "Group Call"),
}

# ─── Kolumny CSV (dokładny format Anytone AT-D878UV II Plus) ──────────────────

CHANNEL_COLS = [
    "No.", "Channel Name", "Receive Frequency", "Transmit Frequency",
    "Channel Type", "Transmit Power", "Band Width", "CTCSS/DCS Decode",
    "CTCSS/DCS Encode", "Contact", "Contact Call Type", "Contact TG/DMR ID",
    "Radio ID", "Busy Lock/TX Permit", "Squelch Mode", "Optional Signal",
    "DTMF ID", "2Tone ID", "5Tone ID", "PTT ID", "RX Color Code", "Slot",
    "Scan List", "Receive Group List", "PTT Prohibit", "Reverse",
    "Simplex TDMA", "Slot Suit", "AES Digital Encryption",
    "Digital Encryption", "Call Confirmation", "Talk Around(Simplex)",
    "Work Alone", "Custom CTCSS", "2TONE Decode", "Ranging", "Through Mode",
    "APRS RX", "Analog APRS PTT Mode", "Digital APRS PTT Mode",
    "APRS Report Type", "Digital APRS Report Channel",
    "Correct Frequency[Hz]", "SMS Confirmation",
    "Exclude channel from roaming", "DMR MODE", "DataACK Disable",
    "R5toneBot", "R5ToneEot", "Auto Scan", "Ana Aprs Mute",
    "Send Talker Alias", "AnaAprsTxPath", "ARC4", "ex_emg_kind", "TxCC",
]

ZONE_COLS = [
    "No.", "Zone Name", "Zone Channel Member",
    "Zone Channel Member RX Frequency", "Zone Channel Member TX Frequency",
    "A Channel", "A Channel RX Frequency", "A Channel TX Frequency",
    "B Channel", "B Channel RX Frequency", "B Channel TX Frequency",
    "Zone Hide ",   # trailing space — zgodnie z oryginałem
]

TG_COLS = ["No.", "Radio ID", "Name", "Call Type", "Call Alert"]

# ─── Funkcje pomocnicze ───────────────────────────────────────────────────────

def get_sp_region(callsign: str) -> int:
    """
    Odczytuje numer okręgu SP (1-9) ze znaku wywoławczego.
    SP1xxx→1, SQ2xxx→2, SR7xxx→7, 3Z5xxx→5, HF100→0, itp.
    Zwraca 0 jeśli nie można ustalić okręgu.
    """
    cs = callsign.upper().strip()
    prefixes_2char = ("SP", "SQ", "SR", "3Z", "HF", "SN", "SO", "SY", "SI")
    for p in prefixes_2char:
        if cs.startswith(p):
            rest = cs[len(p):]
            if rest and rest[0].isdigit():
                d = int(rest[0])
                if 1 <= d <= 9:
                    return d
    return 0


def get_band(freq_mhz: float) -> str:
    """Zwraca pasmo: 'VHF', 'UHF' lub 'Other'."""
    if 144.0 <= freq_mhz <= 148.0:
        return "VHF"
    if 430.0 <= freq_mhz <= 440.0:
        return "UHF"
    return "Other"


def fmt_freq(freq) -> str:
    """Formatuje częstotliwość do 5 miejsc po przecinku."""
    if not freq:
        return "0.00000"
    try:
        return f"{float(freq):.5f}"
    except (ValueError, TypeError):
        return "0.00000"


def is_valid_repeater(dev: dict) -> bool:
    """
    Sprawdza czy urządzenie jest repeaterem z poprawnymi częstotliwościami
    w polskich pasmach amatorskich.

    Uwaga: W API BrandMeister pola tx/rx są z perspektywy repeatera:
      dev['tx'] = częstotliwość TX repeatera = radio ODBIERA na tym
      dev['rx'] = częstotliwość RX repeatera = radio NADAJE na tym
    """
    try:
        tx = float(dev.get("tx") or 0)  # repeater TX = radio RX
        rx = float(dev.get("rx") or 0)  # repeater RX = radio TX
    except (ValueError, TypeError):
        return False

    if tx <= 0 or rx <= 0:
        return False

    band_tx = get_band(tx)
    band_rx = get_band(rx)

    # Oba muszą być w tym samym paśmie amatorskim
    if band_tx == "Other" or band_rx == "Other":
        return False
    if band_tx != band_rx:
        return False

    # Sprawdź offset: dla VHF ±600 kHz, dla UHF ±7600 kHz (±7.6 MHz)
    offset = abs(tx - rx) * 1000  # w kHz
    if band_tx == "VHF" and not (550 <= offset <= 650):
        # Niektóre repeatery mają niestandardowy offset lub są simplex (offset=0)
        # Akceptujemy simplex (tx==rx) lub standardowy offset
        if offset > 1:  # nie simplex
            return False
    if band_tx == "UHF" and not (7400 <= offset <= 7800):
        if offset > 1:  # nie simplex
            return False

    return True


def truncate(name: str, max_len: int = MAX_NAME_LEN) -> str:
    return name[:max_len]


# ─── Pobieranie danych z API ──────────────────────────────────────────────────

def _make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "Accept": "application/json",
        "User-Agent": "codeplug-generator/2.0 (Anytone AT-D878UV II+)",
    })
    return s


def fetch_by_masters(session: requests.Session, master_ids: list) -> list:
    """Pobiera repeatery podłączone do podanych master serwerów."""
    result = []
    for mid in master_ids:
        print(f"  [api] /device/byMaster/{mid} ...", end=" ", flush=True)
        try:
            resp = session.get(
                f"{BM_API_BASE}/device/byMaster/{mid}", timeout=30
            )
            resp.raise_for_status()
            devices = resp.json()
            polish = [
                d for d in devices
                if str(d.get("id", "")).startswith(POLAND_CC)
                and len(str(d.get("id", ""))) == 6
            ]
            print(f"{len(polish)} polskich repeaterów")
            result.extend(polish)
            time.sleep(API_DELAY)
        except Exception as e:
            print(f"błąd: {e}")
    return result


def fetch_from_database(session: requests.Session) -> list:
    """Pobiera wszystkie repeatery z /database/repeaters."""
    print("  [api] /database/repeaters ...", end=" ", flush=True)
    try:
        resp = session.get(f"{BM_API_BASE}/database/repeaters", timeout=60)
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list):
            polish = [
                d for d in data
                if str(d.get("id", "")).startswith(POLAND_CC)
                and len(str(d.get("id", ""))) == 6
            ]
            print(f"znaleziono {len(polish)} polskich z {len(data)} łącznie")
            return polish
    except Exception as e:
        print(f"błąd: {e}")
    return []


def fetch_paginated(session: requests.Session) -> list:
    """Pobiera wszystkie repeatery przez paginowane /device?repeater=true."""
    result = []
    page = 1
    while True:
        print(f"  [api] /device?page={page}&repeater=true ...", end=" ", flush=True)
        try:
            resp = session.get(
                f"{BM_API_BASE}/device",
                params={"page": page, "repeater": "true"},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            print(f"błąd: {e}")
            break

        # Obsługuj zarówno listę jak i odpowiedź z paginacją
        if isinstance(data, dict):
            devices  = data.get("data", [])
            total    = data.get("total", 0)
            per_page = data.get("per_page", 25)
        else:
            devices  = data
            total    = 0
            per_page = len(data)

        if not devices:
            print("pusta strona, koniec.")
            break

        polish_on_page = [
            d for d in devices
            if str(d.get("id", "")).startswith(POLAND_CC)
            and len(str(d.get("id", ""))) == 6
        ]
        result.extend(polish_on_page)
        print(f"{len(devices)} urządzeń, {len(polish_on_page)} polskich, łącznie: {len(result)}")

        # Sprawdź czy to ostatnia strona
        if total and page * per_page >= total:
            break
        if len(devices) < per_page:
            break

        page += 1
        time.sleep(API_DELAY)

    return result


def deduplicate(devices: list) -> list:
    """Usuwa duplikaty na podstawie ID urządzenia."""
    seen = {}
    for d in devices:
        did = d.get("id")
        if did and did not in seen:
            seen[did] = d
    return list(seen.values())


def fetch_polish_repeaters(use_cache: bool = True) -> list:
    """
    Pobiera polskie repeatery z BrandMeister.
    Kolejność prób:
      1. Lokalny cache (jeśli use_cache=True)
      2. /database/repeaters  (pełna baza)
      3. /device/byMaster/{2601,2602}  (aktywne połączenia)
      4. Paginowane /device?repeater=true  (fallback)
    """
    if use_cache and CACHE_FILE.exists():
        print(f"[cache] Ładowanie z {CACHE_FILE}")
        repeaters = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        print(f"[cache] {len(repeaters)} repeaterów")
        return repeaters

    print("[api] Pobieranie polskich repeaterów z BrandMeister API...")
    session = _make_session()
    repeaters = []

    # Próba 1: baza repeaterów
    repeaters = fetch_from_database(session)

    # Próba 2: przez master serwery (uzupełnienie)
    if not repeaters:
        repeaters = fetch_by_masters(session, POLAND_MASTERS)

    # Próba 3: paginacja (ostateczny fallback)
    if not repeaters:
        print("  [api] Fallback: paginowane /device ...")
        repeaters = fetch_paginated(session)

    repeaters = deduplicate(repeaters)
    print(f"[api] Łącznie {len(repeaters)} unikalnych polskich repeaterów")

    CACHE_FILE.write_text(json.dumps(repeaters, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[cache] Zapisano do {CACHE_FILE}")
    return repeaters


def fetch_device_talkgroups(device_id: int, session: requests.Session) -> list:
    """Pobiera statyczne TG dla danego repeatera."""
    try:
        resp = session.get(
            f"{BM_API_BASE}/device/{device_id}/talkgroup", timeout=15
        )
        resp.raise_for_status()
        return resp.json() or []
    except Exception as e:
        print(f"    [warn] TG dla {device_id}: {e}")
        return []


# ─── Generowanie kanałów i stref ─────────────────────────────────────────────

def make_channel_row(no: int, name: str, rx: str, tx: str,
                     contact: str, call_type: str, tg_id: int,
                     color_code: int, slot: int) -> dict:
    """Tworzy słownik reprezentujący wiersz Channel.CSV."""
    return {
        "No.":                          str(no),
        "Channel Name":                 truncate(name),
        "Receive Frequency":            rx,
        "Transmit Frequency":           tx,
        "Channel Type":                 "D-Digital",
        "Transmit Power":               "High",
        "Band Width":                   "12.5K",
        "CTCSS/DCS Decode":             "Off",
        "CTCSS/DCS Encode":             "Off",
        "Contact":                      contact,
        "Contact Call Type":            call_type,
        "Contact TG/DMR ID":            str(tg_id),
        "Radio ID":                     "",
        "Busy Lock/TX Permit":          "Always",
        "Squelch Mode":                 "Carrier",
        "Optional Signal":              "Off",
        "DTMF ID":                      "1",
        "2Tone ID":                     "1",
        "5Tone ID":                     "1",
        "PTT ID":                       "Off",
        "RX Color Code":                str(color_code),
        "Slot":                         str(slot),
        "Scan List":                    "None",
        "Receive Group List":           "None",
        "PTT Prohibit":                 "Off",
        "Reverse":                      "Off",
        "Simplex TDMA":                 "Off",
        "Slot Suit":                    "Off",
        "AES Digital Encryption":       "Normal Encryption",
        "Digital Encryption":           "Off",
        "Call Confirmation":            "Off",
        "Talk Around(Simplex)":         "Off",
        "Work Alone":                   "Off",
        "Custom CTCSS":                 "251.1",
        "2TONE Decode":                 "1",
        "Ranging":                      "Off",
        "Through Mode":                 "Off",
        "APRS RX":                      "Off",
        "Analog APRS PTT Mode":         "Off",
        "Digital APRS PTT Mode":        "Off",
        "APRS Report Type":             "Off",
        "Digital APRS Report Channel":  "1",
        "Correct Frequency[Hz]":        "0",
        "SMS Confirmation":             "Off",
        "Exclude channel from roaming": "0",
        "DMR MODE":                     "1",
        "DataACK Disable":              "0",
        "R5toneBot":                    "0",
        "R5ToneEot":                    "0",
        "Auto Scan":                    "0",
        "Ana Aprs Mute":                "0",
        "Send Talker Alias":            "0",
        "AnaAprsTxPath":                "0",
        "ARC4":                         "0",
        "ex_emg_kind":                  "0",
        "TxCC":                         str(color_code),
    }


def generate_channels(repeaters: list, fetch_tg: bool = False,
                      region_filter: int = None) -> tuple:
    """
    Generuje listę kanałów i słownik stref ze wszystkich polskich repeaterów.

    Zwraca:
        (channels: list[dict], zones: dict[str, list[dict]], talkgroups: dict)
    """
    channels   = []
    zones      = {}      # zone_name → [{"name", "rx", "tx"}, ...]
    talkgroups = {}      # contact_name → (tg_id, call_type)

    session = _make_session() if fetch_tg else None

    # Filtruj repeatery z poprawnymi częstotliwościami
    valid = [r for r in repeaters if is_valid_repeater(r)]
    invalid_count = len(repeaters) - len(valid)
    if invalid_count:
        print(f"[gen] Pominięto {invalid_count} repeaterów z błędnymi/brakującymi częstotliwościami")

    # Opcjonalny filtr regionu
    if region_filter:
        valid = [r for r in valid if get_sp_region(r.get("callsign", "")) == region_filter]
        print(f"[gen] Po filtrze SP{region_filter}: {len(valid)} repeaterów")

    # Sortuj: okrąg → pasmo (VHF najpierw) → znak wywoławczy
    def sort_key(dev):
        cs     = (dev.get("callsign") or "").upper()
        region = get_sp_region(cs)
        try:
            tx = float(dev.get("tx") or 0)
        except (ValueError, TypeError):
            tx = 0
        band   = 0 if get_band(tx) == "VHF" else 1
        return (region, band, cs)

    valid.sort(key=sort_key)

    ch_no = 1
    for dev in valid:
        callsign   = (dev.get("callsign") or "").upper().strip()
        city       = (dev.get("city") or "").strip()
        # Uwaga: tx API = TX repeatera = RX radia, rx API = RX repeatera = TX radia
        radio_rx   = fmt_freq(dev.get("tx"))   # radio odbiera na TX repeatera
        radio_tx   = fmt_freq(dev.get("rx"))   # radio nadaje na RX repeatera
        try:
            cc     = int(dev.get("colorcode") or 1)
        except (ValueError, TypeError):
            cc     = 1
        region     = get_sp_region(callsign)

        if not callsign:
            continue

        try:
            tx_mhz = float(dev.get("tx") or 0)
        except (ValueError, TypeError):
            tx_mhz = 0
        band = get_band(tx_mhz)

        # Nazwa strefy: SP{n} VHF / SP{n} UHF / Other DMR
        if region:
            zone_name = f"SP{region} {band}" if band != "Other" else f"SP{region} DMR"
        else:
            zone_name = f"Other {band}" if band != "Other" else "Other DMR"

        if zone_name not in zones:
            zones[zone_name] = []

        # Zbuduj listę TG dla tego repeatera
        rep_tgs = list(STANDARD_TGS)  # kopia standardowych TG

        # Wstaw regionalny TG po "Local" (pozycja 1)
        if region in REGIONAL_TGS:
            reg = REGIONAL_TGS[region]
            rep_tgs.insert(1, (reg[1], reg[0], reg[2], reg[3], reg[4]))

        # Opcjonalnie pobierz statyczne TG z API
        if fetch_tg and session:
            existing_ids = {tg[1] for tg in rep_tgs}
            api_tgs = fetch_device_talkgroups(dev["id"], session)
            time.sleep(API_DELAY)
            for entry in api_tgs:
                tg_id = entry.get("talkgroup") or entry.get("group")
                slot  = entry.get("slot", 1)
                if tg_id and tg_id not in existing_ids and slot in (1, 2):
                    name_tg = f"TG {tg_id}"
                    rep_tgs.append((str(tg_id), tg_id, slot, "Group Call", name_tg))
                    existing_ids.add(tg_id)

        # Wygeneruj kanały dla każdego TG
        for suffix, tg_id, slot, call_type, contact_name in rep_tgs:
            # Skróć callsign jeśli potrzeba (maks. 10 znaków + spacja + suffix)
            cs_part   = callsign[:10]
            ch_name   = truncate(f"{cs_part} {suffix}")

            row = make_channel_row(
                no=ch_no, name=ch_name,
                rx=radio_rx, tx=radio_tx,
                contact=contact_name, call_type=call_type,
                tg_id=tg_id, color_code=cc, slot=slot,
            )
            channels.append(row)
            zones[zone_name].append({"name": ch_name, "rx": radio_rx, "tx": radio_tx})
            talkgroups[contact_name] = (tg_id, call_type)
            ch_no += 1

    total_skipped_ch = sum(
        max(0, len(chs) - MAX_ZONE_CH) for chs in zones.values()
    )
    if total_skipped_ch:
        print(f"[warn] {total_skipped_ch} kanałów przekroczy limit {MAX_ZONE_CH}/strefę — strefy zostaną podzielone")

    print(f"[gen] {len(channels)} kanałów, {len(zones)} stref (przed ewentualnym podziałem)")
    return channels, zones, talkgroups


# ─── Generowanie stref ────────────────────────────────────────────────────────

def split_zone_if_needed(zone_name: str, channels: list) -> list:
    """
    Jeśli strefa ma >MAX_ZONE_CH kanałów, podziel ją na SP7a, SP7b, ...
    Zwraca listę (zone_name, channels) po ewentualnym podziale.
    """
    if len(channels) <= MAX_ZONE_CH:
        return [(zone_name, channels)]

    parts = []
    suffixes = "abcdefghij"
    for i, start in enumerate(range(0, len(channels), MAX_ZONE_CH)):
        chunk = channels[start:start + MAX_ZONE_CH]
        suffix = suffixes[i] if i < len(suffixes) else str(i + 1)
        new_name = truncate(f"{zone_name}{suffix}", 16)
        parts.append((new_name, chunk))
    return parts


def generate_zone_rows(zones: dict) -> list:
    """Generuje wiersze Zone.CSV."""
    zone_rows = []

    # Sortuj strefy: SP1 VHF, SP1 UHF, SP2 VHF, SP2 UHF, ..., Other
    def zone_sort_key(name: str):
        n = name.strip()
        if n.startswith("SP") and len(n) > 2 and n[2].isdigit():
            region = int(n[2])
            band   = 0 if "VHF" in n else (1 if "UHF" in n else 2)
            return (0, region, band, n)
        return (1, 0, 0, n)

    all_zones = []
    for zone_name, chs in zones.items():
        all_zones.extend(split_zone_if_needed(zone_name, chs))

    all_zones.sort(key=lambda x: zone_sort_key(x[0]))

    for i, (zone_name, chs) in enumerate(all_zones, 1):
        if not chs:
            continue

        # Maks. MAX_ZONE_CH kanałów w strefie
        chs = chs[:MAX_ZONE_CH]

        members_names = "|".join(ch["name"] for ch in chs)
        members_rx    = "|".join(ch["rx"]   for ch in chs)
        members_tx    = "|".join(ch["tx"]   for ch in chs)

        # A Channel: pierwszy (Local TG pierwszego repeatera)
        # B Channel: drugi kanał lub ten sam
        a_ch = chs[0]
        b_ch = chs[1] if len(chs) > 1 else chs[0]

        zone_rows.append({
            "No.":                               str(i),
            "Zone Name":                         truncate(zone_name, 16),
            "Zone Channel Member":               members_names,
            "Zone Channel Member RX Frequency":  members_rx,
            "Zone Channel Member TX Frequency":  members_tx,
            "A Channel":                         a_ch["name"],
            "A Channel RX Frequency":            a_ch["rx"],
            "A Channel TX Frequency":            a_ch["tx"],
            "B Channel":                         b_ch["name"],
            "B Channel RX Frequency":            b_ch["rx"],
            "B Channel TX Frequency":            b_ch["tx"],
            "Zone Hide ":                        "0",
        })

    return zone_rows


# ─── Generowanie TalkGroups.CSV ───────────────────────────────────────────────

def generate_tg_rows(extra_talkgroups: dict) -> list:
    """Generuje wiersze TalkGroups.CSV."""
    merged = {**BASE_TALKGROUPS, **extra_talkgroups}
    sorted_tgs = sorted(merged.items(), key=lambda x: x[1][0])

    rows = []
    for i, (name, (tg_id, call_type)) in enumerate(sorted_tgs, 1):
        rows.append({
            "No.":       str(i),
            "Radio ID":  str(tg_id),
            "Name":      name,
            "Call Type": call_type,
            "Call Alert": "None",
        })
    return rows


# ─── Zapis CSV ────────────────────────────────────────────────────────────────

def write_csv(rows: list, columns: list, path: Path) -> None:
    """Zapisuje listę słowników do pliku CSV."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print(f"[out] {len(rows):>5} wierszy → {path}")


# ─── Raport ──────────────────────────────────────────────────────────────────

def print_summary(channels: list, zone_rows: list, tg_rows: list,
                  repeaters: list, output_dir: Path) -> None:
    valid = [r for r in repeaters if is_valid_repeater(r)]
    by_region = {}
    for r in valid:
        rg = get_sp_region((r.get("callsign") or "").upper())
        key = f"SP{rg}" if rg else "Other"
        by_region[key] = by_region.get(key, 0) + 1

    print("\n" + "="*50)
    print("PODSUMOWANIE")
    print("="*50)
    print(f"  Repeatery ogółem:  {len(repeaters)}")
    print(f"  Poprawne:          {len(valid)}")
    print(f"  Kanały:            {len(channels)}")
    print(f"  Strefy:            {len(zone_rows)}")
    print(f"  Grupy rozmów:      {len(tg_rows)}")
    print()
    print("  Repeatery według okręgów:")
    for k in sorted(by_region.keys()):
        print(f"    {k}: {by_region[k]}")
    print()
    print(f"  Pliki wyjściowe w: {output_dir}")
    print("="*50)


# ─── Główna funkcja ──────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Generator codeplug Anytone AT-D878UV II Plus z danych BrandMeister Polska"
    )
    parser.add_argument(
        "--no-cache", action="store_true",
        help="Ignoruj cache, pobierz świeże dane z API"
    )
    parser.add_argument(
        "--fetch-tg", action="store_true",
        help="Pobierz statyczne TG dla każdego repeatera z API (wolne — N wywołań API)"
    )
    parser.add_argument(
        "--region", type=int, choices=range(1, 10), metavar="1-9",
        help="Generuj tylko dla wybranego okręgu SP (np. --region 7 dla SP7)"
    )
    parser.add_argument(
        "--output-dir", type=Path, default=OUTPUT_DIR,
        help=f"Katalog wyjściowy (domyślnie: {OUTPUT_DIR})"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Tylko wyświetl podsumowanie, nie zapisuj plików"
    )
    args = parser.parse_args()

    out_dir = args.output_dir
    if not args.dry_run:
        out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Pobierz repeatery
    repeaters = fetch_polish_repeaters(use_cache=not args.no_cache)
    if not repeaters:
        print("[błąd] Nie znaleziono żadnych polskich repeaterów!")
        sys.exit(1)

    # 2. Generuj kanały i strefy
    channels, zones, talkgroups = generate_channels(
        repeaters,
        fetch_tg=args.fetch_tg,
        region_filter=args.region,
    )

    # 3. Generuj wiersze stref
    zone_rows = generate_zone_rows(zones)

    # 4. Generuj TG
    tg_rows = generate_tg_rows(talkgroups)

    # 5. Podsumowanie
    print_summary(channels, zone_rows, tg_rows, repeaters, out_dir)

    if args.dry_run:
        print("[dry-run] Pliki nie zostały zapisane.")
        return

    # 6. Zapis plików
    write_csv(channels,  CHANNEL_COLS, out_dir / "Channel.CSV")
    write_csv(zone_rows, ZONE_COLS,    out_dir / "Zone.CSV")
    write_csv(tg_rows,   TG_COLS,      out_dir / "TalkGroups.CSV")

    print("\nGotowe!")


if __name__ == "__main__":
    main()
