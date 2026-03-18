#!/usr/bin/env python3
"""
Podgląd i analiza danych z cache BrandMeister.
Uruchom po generate_codeplug.py (z cache) żeby zobaczyć co zostanie wygenerowane.

Użycie:
    python inspect_cache.py
    python inspect_cache.py --region 7
    python inspect_cache.py --list-all
"""

import json
import argparse
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
CACHE_FILE = SCRIPT_DIR / "bm_cache.json"

# Importuj pomocnicze funkcje z głównego skryptu
import sys
sys.path.insert(0, str(SCRIPT_DIR))
from generate_codeplug import (
    get_sp_region, get_band, is_valid_repeater, fmt_freq
)


def load_cache() -> list:
    if not CACHE_FILE.exists():
        print(f"Brak cache: {CACHE_FILE}")
        print("Najpierw uruchom: python generate_codeplug.py --no-cache")
        sys.exit(1)
    return json.loads(CACHE_FILE.read_text(encoding="utf-8"))


def print_stats(repeaters: list) -> None:
    valid   = [r for r in repeaters if is_valid_repeater(r)]
    invalid = [r for r in repeaters if not is_valid_repeater(r)]

    by_region = {}
    by_band   = {}
    for r in valid:
        cs     = (r.get("callsign") or "").upper()
        region = get_sp_region(cs)
        key    = f"SP{region}" if region else "Other"
        by_region[key] = by_region.get(key, 0) + 1

        try:
            tx = float(r.get("tx") or 0)
        except (ValueError, TypeError):
            tx = 0
        band = get_band(tx)
        by_band[band] = by_band.get(band, 0) + 1

    print(f"\n{'='*55}")
    print(f"  REPEATERÓW W CACHE:   {len(repeaters)}")
    print(f"  Poprawne (VHF/UHF):   {len(valid)}")
    print(f"  Pominięte (błędne f): {len(invalid)}")
    print(f"{'='*55}")

    print("\n  Według okręgów:")
    for k in sorted(by_region.keys()):
        bar = "█" * by_region[k]
        print(f"    {k:6s} {by_region[k]:4d}  {bar}")

    print("\n  Według pasma:")
    for band, cnt in sorted(by_band.items()):
        print(f"    {band:6s} {cnt:4d}")


def list_repeaters(repeaters: list, region_filter: int = None) -> None:
    valid = [r for r in repeaters if is_valid_repeater(r)]
    if region_filter:
        valid = [r for r in valid
                 if get_sp_region((r.get("callsign") or "").upper()) == region_filter]

    valid.sort(key=lambda r: (
        get_sp_region((r.get("callsign") or "").upper()),
        (r.get("callsign") or "").upper()
    ))

    print(f"\n{'ID':>8}  {'Znak':12} {'RX radia':12} {'TX radia':12} {'CC':>3} {'Miasto'}")
    print("-" * 70)
    for r in valid:
        did      = r.get("id", "?")
        cs       = (r.get("callsign") or "").upper()
        # radio_rx = repeater tx, radio_tx = repeater rx
        radio_rx = fmt_freq(r.get("tx"))
        radio_tx = fmt_freq(r.get("rx"))
        cc       = r.get("colorcode") or "?"
        city     = (r.get("city") or "")[:20]
        region   = get_sp_region(cs)
        rg_str   = f"SP{region}" if region else "??"
        print(f"  {did:>8}  {cs:12} {radio_rx:12} {radio_tx:12} {str(cc):>3}  [{rg_str}] {city}")

    print(f"\nŁącznie: {len(valid)} repeaterów")


def main():
    parser = argparse.ArgumentParser(
        description="Analiza cache BrandMeister Poland"
    )
    parser.add_argument("--region", type=int, choices=range(1, 10), metavar="1-9",
                        help="Pokaż tylko repetery z danego okręgu")
    parser.add_argument("--list-all", action="store_true",
                        help="Wylistuj wszystkie poprawne repeatery")
    args = parser.parse_args()

    repeaters = load_cache()
    print_stats(repeaters)

    if args.list_all or args.region:
        list_repeaters(repeaters, region_filter=args.region)


if __name__ == "__main__":
    main()
