"""Utility per immagini firmware ESP32 (merged/full e app-only)."""
import struct

# offset del bootloader nell'immagine completa, per famiglia di chip
BOOT_OFFSET = {"ESP32": 0x1000, "ESP32-S2": 0x1000, "ESP32-S3": 0x0, "ESP32-C3": 0x0,
               "ESP32-C6": 0x0, "ESP32-P4": 0x2000}
PART_TABLE = 0x8000

def is_app_image(b: bytes, off: int = 0) -> bool:
    return len(b) > off + 24 and b[off] == 0xE9

def app_image_length(b: bytes, off: int) -> int:
    """Lunghezza reale di un'app ESP a partire da `off` (header+segmenti+checksum+hash)."""
    if b[off] != 0xE9:
        raise ValueError("magic 0xE9 non trovato all'offset 0x%x" % off)
    nseg = b[off + 1]
    hash_appended = b[off + 23]
    pos = off + 24
    for _ in range(nseg):
        _addr, ln = struct.unpack_from("<II", b, pos)
        pos += 8 + ln
        if pos > len(b):
            raise ValueError("segmento oltre la fine del file")
    rel = pos - off + 1           # + byte di checksum
    rel = (rel + 15) & ~15        # allineamento a 16
    if hash_appended == 1:
        rel += 32
    return rel

def partitions(b: bytes):
    """Legge la tabella partizioni a 0x8000. Ritorna lista di dict."""
    out = []
    for i in range(0, 0xC00, 32):
        e = b[PART_TABLE + i: PART_TABLE + i + 32]
        if len(e) < 32 or e[0:2] != b"\xAA\x50":
            break
        typ, sub, off, size = e[2], e[3], *struct.unpack_from("<II", e, 4)
        name = e[12:28].split(b"\0")[0].decode("ascii", "replace")
        out.append(dict(name=name, type=typ, subtype=sub, offset=off, size=size))
    return out

def check_full_image(b: bytes, chip: str) -> list:
    """Controlla che sia un'immagine completa (merged). Ritorna la lista partizioni."""
    bo = BOOT_OFFSET.get(chip)
    if bo is None:
        raise ValueError("chip non gestito: %s" % chip)
    if len(b) <= PART_TABLE or b[bo] != 0xE9:
        raise ValueError("non è un'immagine completa per %s: manca il bootloader a 0x%x "
                         "(forse hai caricato il .bin solo-app?)" % (chip, bo))
    parts = partitions(b)
    if not parts:
        raise ValueError("tabella partizioni non trovata a 0x8000")
    return parts

def extract_app(b: bytes, parts: list) -> bytes:
    apps = [p for p in parts if p["type"] == 0]
    if not apps:
        raise ValueError("nessuna partizione app")
    # factory (subtype 0) se c'è, altrimenti ota_0 (subtype 0x10), altrimenti la prima
    app = next((p for p in apps if p["subtype"] == 0), None) or \
          next((p for p in apps if p["subtype"] == 0x10), apps[0])
    off = app["offset"]
    ln = app_image_length(b, off)
    return b[off: off + ln]

def trim(b: bytes) -> bytes:
    t = b.rstrip(b"\xff")
    return t + b"\xff" * ((-len(t)) % 16)
