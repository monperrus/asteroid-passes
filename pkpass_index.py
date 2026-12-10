#!/usr/bin/env python3
"""Index the Wallet passes (.pkpass) in a folder for the Passes watch app.

    pkpass_index.py [--passes DIR] [--out DIR] [--json]

A QML app cannot unzip a .pkpass nor encode a barcode, so this does it: for
each pass in DIR (default ~/Passes) it reads pass.json (labels translated
through en.lproj/pass.strings when present), encodes the barcode message
(Aztec or QR) as a PNG with one pixel per module, copies the logo, and writes
OUT/index.qml (default ~/.cache/pkpass), a QtObject whose `passes` property
the app loads. Expired passes are indexed too, with their expiry: the app
hides them at display time, so a pass disappears at its expiry without a new
run. Silent when nothing changed; --json prints the index.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import struct
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "vendor"))

STYLES = ("boardingPass", "eventTicket", "coupon", "storeCard", "generic")
SECTIONS = ("headerFields", "primaryFields", "secondaryFields", "auxiliaryFields", "backFields")


def parse_date(value: object) -> float | None:
    """W3C/ISO 8601 date as in pass.json (seconds optional) -> epoch seconds."""
    if not isinstance(value, str) or not value:
        return None
    s = value.strip()
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.UTC)
    return d.timestamp()


def parse_strings(data: bytes) -> dict[str, str]:
    """Apple .strings ("key" = "value";), UTF-16 with BOM or UTF-8."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16")
    else:
        text = data.decode("utf-8-sig", errors="replace")
    out = {}
    pat = re.compile(r'"((?:[^"\\]|\\.)*)"\s*=\s*"((?:[^"\\]|\\.)*)"\s*;')
    for k, v in pat.findall(text):
        unesc = lambda x: x.replace('\\"', '"').replace("\\n", "\n").replace("\\\\", "\\")
        out[unesc(k)] = unesc(v)
    return out


def format_value(field: dict, tr: dict[str, str]) -> str:
    v = field.get("value", "")
    if (field.get("dateStyle") or field.get("timeStyle")) and isinstance(v, str):
        try:
            d = dt.datetime.fromisoformat(v)
        except ValueError:
            d = None
        if d is not None:
            date_on = field.get("dateStyle", "PKDateStyleNone") != "PKDateStyleNone"
            time_on = field.get("timeStyle", "PKDateStyleNone") != "PKDateStyleNone"
            parts = ([d.strftime("%d %b")] if date_on else []) + ([d.strftime("%H:%M")] if time_on else [])
            return " ".join(parts) or d.strftime("%d %b %H:%M")
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if field.get("currencyCode"):
        return f"{v} {field['currencyCode']}"
    s = str(v)
    return tr.get(s, s)


def fields(style: dict, section: str, tr: dict[str, str]) -> list[dict]:
    out = []
    for f in style.get(section, []) or []:
        label = str(f.get("label", "") or "")
        label = tr.get(label, label).strip(" -")
        out.append({"label": tr.get(label, label), "value": format_value(f, tr)})
    return out


def png_1bit(matrix: list[list[int]]) -> bytes:
    """Grayscale PNG, one pixel per module: 1 = dark."""
    h = len(matrix)
    w = len(matrix[0]) if h else 0
    raw = b"".join(b"\x00" + bytes(0 if m else 255 for m in row) for row in matrix)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def encode(fmt: str, message: bytes) -> list[list[int]] | None:
    """Module matrix for the barcode, or None when the format is not supported."""
    if fmt == "PKBarcodeFormatAztec":
        import aztec_code_generator as az
        code = az.AztecCode(message)
        return [list(row) for row in code.matrix]
    if fmt == "PKBarcodeFormatQR":
        import qrcodegen as qr
        q = qr.QrCode.encode_binary(message, qr.QrCode.Ecc.MEDIUM)
        n = q.get_size()
        return [[1 if q.get_module(x, y) else 0 for x in range(n)] for y in range(n)]
    return None


def color(value: object, default: str) -> str:
    m = re.fullmatch(r"\s*rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)\s*", str(value or ""))
    if m:
        r, g, b = (min(255, int(c)) for c in m.groups())
        return f"#{r:02x}{g:02x}{b:02x}"
    if re.fullmatch(r"#[0-9a-fA-F]{6}", str(value or "")):
        return str(value)
    return default


def read_pass(path: Path, out: Path) -> dict:
    data = path.read_bytes()
    pid = hashlib.sha256(data).hexdigest()[:16]
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        p = json.loads(z.read("pass.json").decode("utf-8-sig"))
        tr = parse_strings(z.read("en.lproj/pass.strings")) if "en.lproj/pass.strings" in names else {}
        logo = next((n for n in ("logo@2x.png", "logo.png") if n in names), None)
        if logo and not (out / f"{pid}-logo.png").exists():
            (out / f"{pid}-logo.png").write_bytes(z.read(logo))
    style_name = next((s for s in STYLES if s in p), "generic")
    style = p.get(style_name, {}) or {}
    bcs = p.get("barcodes") or ([p["barcode"]] if p.get("barcode") else [])
    barcode = None
    for bc in bcs:
        msg = str(bc.get("message", ""))
        enc = bc.get("messageEncoding", "iso-8859-1")
        try:
            raw = msg.encode(enc)
        except (LookupError, UnicodeEncodeError):
            raw = msg.encode("utf-8")
        png = out / f"{pid}-code.png"
        matrix = None if png.exists() else encode(bc.get("format", ""), raw)
        if png.exists() or matrix is not None:
            if matrix is not None:
                png.write_bytes(png_1bit(matrix))
            barcode = {"format": bc.get("format", "").replace("PKBarcodeFormat", ""),
                       "png": png.as_uri(), "altText": str(bc.get("altText", "") or "")}
            break
        barcode = {"format": bc.get("format", "").replace("PKBarcodeFormat", ""), "png": "",
                   "altText": str(bc.get("altText", "") or ""), "message": msg}
    title = str(p.get("logoText") or p.get("organizationName") or path.stem)
    return {
        "id": pid,
        "file": path.name,
        "title": tr.get(title, title),
        "description": str(p.get("description", "")),
        "style": style_name,
        "bg": color(p.get("backgroundColor"), "#202020"),
        "fg": color(p.get("foregroundColor"), "#ffffff"),
        "labelColor": color(p.get("labelColor"), "#aaaaaa"),
        "expires": parse_date(p.get("expirationDate")),
        "relevant": parse_date(p.get("relevantDate")),
        "voided": bool(p.get("voided", False)),
        "logo": (out / f"{pid}-logo.png").as_uri() if logo else "",
        "barcode": barcode,
        **{s.replace("Fields", ""): fields(style, s, tr) for s in SECTIONS},
    }


def build(passes: Path, out: Path) -> tuple[list[dict], list[str]]:
    out.mkdir(parents=True, exist_ok=True)
    items, errors = [], []
    for path in sorted(passes.glob("*.pkpass")):
        try:
            items.append(read_pass(path, out))
        except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
            errors.append(f"{path.name}: {e}")
    items.sort(key=lambda i: (i["relevant"] or i["expires"] or 4e9, i["file"]))
    return items, errors


def qml(items: list[dict]) -> str:
    js = json.dumps(items, ensure_ascii=False, indent=1).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return "// Written by pkpass_index.py; do not edit.\nimport QtQml\nQtObject {\n    readonly property var passes: " + js + "\n}\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--passes", type=Path, default=Path.home() / "Passes")
    ap.add_argument("--out", type=Path, default=Path.home() / ".cache/pkpass")
    ap.add_argument("--json", action="store_true", help="print the index")
    a = ap.parse_args(argv)
    a.passes.mkdir(parents=True, exist_ok=True)
    items, errors = build(a.passes, a.out)
    text = qml(items)
    index = a.out / "index.qml"
    if not index.exists() or index.read_text() != text:
        fd, tmp = tempfile.mkstemp(dir=a.out, suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, index)
    keep = {f"{i['id']}-{k}.png" for i in items for k in ("code", "logo")}
    for f in a.out.glob("*.png"):
        if f.name not in keep:
            f.unlink()
    if a.json:
        print(json.dumps(items, ensure_ascii=False, indent=1))
    for e in errors:
        print(f"skipped {e}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
