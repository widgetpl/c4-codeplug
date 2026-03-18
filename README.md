# BrandMeister Poland — Codeplug Generator

Skrypty do automatycznego generowania wsadu dla **Anytone AT-D878UV II Plus**
na podstawie danych repeaterów DMR z sieci BrandMeister dla Polski.

## Pliki

| Plik | Opis |
|---|---|
| `generate_codeplug.py` | Główny skrypt — pobiera dane z API i generuje CSV |
| `inspect_cache.py` | Podgląd i analiza pobranych danych (cache) |
| `bm_cache.json` | Cache danych z API (tworzony automatycznie) |
| `requirements.txt` | Zależności Python |

## Wymagania

- Python 3.8+
- Biblioteka `requests`

```bash
pip install -r scripts/requirements.txt
```

## Szybki start

```bash
cd /Users/mike/Documents/C4/radia

# 1. Pobierz dane z BrandMeister i wygeneruj pliki
python3 scripts/generate_codeplug.py --no-cache

# 2. Zaimportuj wygenerowane CSV do Anytone CPS
#    Pliki znajdują się w C4_Codeplug/
```

## Wygenerowane pliki

Skrypt nadpisuje następujące pliki w katalogu `C4_Codeplug/`:

- **Channel.CSV** — wszystkie kanały DMR
- **Zone.CSV** — strefy pogrupowane po okręgach i pasmach
- **TalkGroups.CSV** — lista grup rozmów (TG)

## Użycie

### Pierwsze uruchomienie (pobierz świeże dane z API)

```bash
python3 scripts/generate_codeplug.py --no-cache
```

### Kolejne uruchomienia (z cache, znacznie szybciej)

```bash
python3 scripts/generate_codeplug.py
```

### Tylko wybrany okrąg SP

```bash
python3 scripts/generate_codeplug.py --region 7   # tylko SP7 (Łódź, Mazowsze)
python3 scripts/generate_codeplug.py --region 3   # tylko SP3 (Wielkopolska)
```

### Podgląd bez zapisu plików

```bash
python3 scripts/generate_codeplug.py --dry-run
```

### Z pobieraniem statycznych TG per repeater (wolne)

Domyślnie skrypt przypisuje każdemu repeaterowi standardowy zestaw TG.
Opcja `--fetch-tg` pobiera dodatkowo statycznie skonfigurowane TG bezpośrednio
z API BrandMeister (wymaga osobnego wywołania API dla każdego repeatera).

```bash
python3 scripts/generate_codeplug.py --fetch-tg
```

### Niestandardowy katalog wyjściowy

```bash
python3 scripts/generate_codeplug.py --output-dir /ścieżka/do/katalogu
```

### Podgląd danych w cache

```bash
python3 scripts/inspect_cache.py              # statystyki ogólne
python3 scripts/inspect_cache.py --region 7   # lista repeaterów SP7
python3 scripts/inspect_cache.py --list-all   # wszystkie poprawne repeatery
```

## Struktura kanałów

Dla każdego repeatera generowanych jest 5 kanałów (lub 4 jeśli okrąg nieznany):

| Suffix | TG | Slot | Typ |
|---|---|---|---|
| `Local` | 9 | TS2 | Group Call |
| `SP{n}` | 2601–2609 | TS2 | Group Call — regionalny okrąg |
| `PL` | 260 | TS1 | Group Call — ogólnopolski |
| `Polo` | 2600 | TS1 | Group Call — Polonia za granicą |
| `Echo` | 260097 | TS1 | Private Call — echo test |

Przykład dla repeatera SR7LL (okrąg 7):

```
SR7LL Local    145.71250  145.11250  TG 9       TS2
SR7LL SP7      145.71250  145.11250  TG 2607    TS2
SR7LL PL       145.71250  145.11250  TG 260     TS1
SR7LL Polo     145.71250  145.11250  TG 2600    TS1
SR7LL Echo     145.71250  145.11250  TG 260097  TS1
```

## Struktura stref

Strefy tworzone są według schematu **SP{okrąg} {pasmo}**:

```
SP1 VHF  — repeatery okręgu 1 na paśmie 2 m
SP1 UHF  — repeatery okręgu 1 na paśmie 70 cm
SP2 VHF
SP2 UHF
...
SP9 VHF
SP9 UHF
Other VHF / Other UHF  — repeatery z niezidentyfikowanym okręgiem
```

Jeśli strefa przekroczy 250 kanałów (limit Anytone), zostaje automatycznie
podzielona na `SP7 VHFa`, `SP7 VHFb`, itd.

## Pobieranie danych z API

Skrypt próbuje pobrać dane w kolejności:

1. **`/v2/database/repeaters`** — pełna baza statyczna (najszybsze, zalecane)
2. **`/v2/device/byMaster/2601`** i **`/v2/device/byMaster/2602`** — repeatery
   podłączone do polskich master serwerów BM
3. **`/v2/device?repeater=true`** (paginowane) — ostateczny fallback

Wyniki są cachowane w `scripts/bm_cache.json`. Odświeżaj cache co kilka tygodni
lub gdy pojawią się nowe repeatery w regionie.

## Uwagi techniczne

**Mapowanie częstotliwości:**
API BrandMeister podaje częstotliwości z perspektywy repeatera:
- `tx` = TX repeatera → wpisywany jako **Receive Frequency** w CSV (radio słucha)
- `rx` = RX repeatera → wpisywany jako **Transmit Frequency** w CSV (radio nadaje)

**Filtrowanie repeaterów:**
Skrypt akceptuje tylko repeatery z poprawnym offsetem:
- VHF: offset ±600 kHz (pasmo 144–148 MHz)
- UHF: offset ±7600 kHz (pasmo 430–440 MHz)

**Znaki wywoławcze i okręgi:**
Okrąg SP wyznaczany jest z cyfry po prefiksie znaku (SP, SQ, SR, 3Z):
`SR7LL` → okrąg 7, `SQ3OOL` → okrąg 3, `SP5PBE` → okrąg 5.
