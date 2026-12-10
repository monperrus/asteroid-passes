"""Tests for pkpass_index.py on synthetic passes (no real pass data in the repo)."""
from __future__ import annotations

import importlib.util
import json
import sys
import zipfile
import zlib
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("pkpass_index", HERE / "pkpass_index.py")
pi = importlib.util.module_from_spec(spec)
sys.modules["pkpass_index"] = pi
spec.loader.exec_module(pi)

MESSAGE = "M1DOE/JANE            EABC123 OSLLHRAU 0418 345Y014A0042 100"


def make_pass(path: Path, *, fmt="PKBarcodeFormatAztec", expires="2099-01-01T10:00+00:00",
              relevant="2098-12-31T09:00+01:00", voided=False, strings=True, message=MESSAGE) -> Path:
    p = {
        "formatVersion": 1, "organizationName": "Example Air", "description": "boarding pass",
        "backgroundColor": "rgb(10, 20, 30)", "foregroundColor": "rgb(255,255,255)",
        "labelColor": "#aabbcc", "voided": voided,
        "barcode": {"format": fmt, "message": message, "messageEncoding": "iso-8859-1", "altText": "ABC123"},
        "boardingPass": {
            "transitType": "PKTransitTypeAir",
            "headerFields": [{"key": "dep", "label": "- Departure", "value": "20/12 09:40"}],
            "primaryFields": [{"key": "from", "label": "OSLO", "value": "OSL"},
                              {"key": "to", "label": "LONDON", "value": "LHR"}],
            "auxiliaryFields": [{"key": "b", "label": "Boarding closing", "value": "09:10"},
                                {"key": "d", "label": "Date", "value": "2098-12-31T11:55+01:00",
                                 "dateStyle": "PKDateStyleShort", "timeStyle": "PKDateStyleShort"}],
            "backFields": [{"key": "pnr", "label": "Booking reference", "value": "ABC123"}],
        },
    }
    if expires:
        p["expirationDate"] = expires
    if relevant:
        p["relevantDate"] = relevant
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("pass.json", json.dumps(p))
        if strings:
            z.writestr("en.lproj/pass.strings",
                       '"Boarding closing" = "Boarding";\n"Departure" = "Departure";\n'.encode("utf-16"))
        z.writestr("logo.png", b"\x89PNG fake")
    return path


def decode_png(data: bytes) -> list[list[int]]:
    """Inverse of png_1bit: 1 = dark."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, w = 8, b"", 0
    while pos < len(data):
        n = int.from_bytes(data[pos:pos + 4], "big")
        tag, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + n]
        if tag == b"IHDR":
            w = int.from_bytes(body[:4], "big")
        elif tag == b"IDAT":
            idat += body
        pos += 12 + n
    raw = zlib.decompress(idat)
    rows = [raw[i + 1:i + 1 + w] for i in range(0, len(raw), w + 1)]
    return [[1 if b == 0 else 0 for b in r] for r in rows]


def run(tmp: Path) -> list[dict]:
    items, errors = pi.build(tmp / "Passes", tmp / "out")
    assert errors == []
    return items


@pytest.fixture
def tmp_passes(tmp_path: Path) -> Path:
    (tmp_path / "Passes").mkdir()
    return tmp_path


def test_fields_dates_and_colors(tmp_passes: Path) -> None:
    make_pass(tmp_passes / "Passes" / "a.pkpass")
    [i] = run(tmp_passes)
    assert i["title"] == "Example Air"
    assert i["bg"] == "#0a141e" and i["labelColor"] == "#aabbcc"
    assert i["expires"] == 4070944800.0
    assert i["relevant"] == 4070851200.0
    assert i["header"] == [{"label": "Departure", "value": "20/12 09:40"}]
    assert i["auxiliary"][0] == {"label": "Boarding", "value": "09:10"}
    assert i["auxiliary"][1]["value"] == "31 Dec 11:55"
    assert i["primary"][1] == {"label": "LONDON", "value": "LHR"}
    assert i["back"] == [{"label": "Booking reference", "value": "ABC123"}]
    assert i["logo"].endswith("-logo.png")


def test_aztec_png_matches_encoder(tmp_passes: Path) -> None:
    make_pass(tmp_passes / "Passes" / "a.pkpass")
    [i] = run(tmp_passes)
    assert i["barcode"]["format"] == "Aztec"
    got = decode_png(Path(i["barcode"]["png"].removeprefix("file://")).read_bytes())
    want = pi.encode("PKBarcodeFormatAztec", MESSAGE.encode("latin-1"))
    assert got == want
    assert len(got) == len(got[0]) and len(got) % 2 == 1  # Aztec: square, odd size
    assert pi.encode("PKBarcodeFormatAztec", (MESSAGE + "x").encode()) != want  # negative


def test_qr_and_unsupported(tmp_passes: Path) -> None:
    make_pass(tmp_passes / "Passes" / "q.pkpass", fmt="PKBarcodeFormatQR", message="hello")
    make_pass(tmp_passes / "Passes" / "p.pkpass", fmt="PKBarcodeFormatPDF417", message="hello",
              relevant="2098-01-01T00:00Z")
    items = run(tmp_passes)
    assert [i["file"] for i in items] == ["p.pkpass", "q.pkpass"]  # by relevant date
    pdf, qr = items
    assert pdf["barcode"]["png"] == "" and pdf["barcode"]["message"] == "hello"
    m = decode_png(Path(qr["barcode"]["png"].removeprefix("file://")).read_bytes())
    assert len(m) == 21  # version 1


def test_expired_voided_kept_with_flags(tmp_passes: Path) -> None:
    make_pass(tmp_passes / "Passes" / "old.pkpass", expires="2001-01-01T00:00Z")
    make_pass(tmp_passes / "Passes" / "void.pkpass", voided=True)
    make_pass(tmp_passes / "Passes" / "none.pkpass", expires=None, relevant=None, strings=False)
    items = {i["file"]: i for i in run(tmp_passes)}
    assert items["old.pkpass"]["expires"] == 978307200.0
    assert items["void.pkpass"]["voided"] is True
    assert items["none.pkpass"]["expires"] is None
    assert items["none.pkpass"]["auxiliary"][0]["label"] == "Boarding closing"


def test_main_writes_qml_silently_and_prunes(tmp_passes: Path, capsys) -> None:
    make_pass(tmp_passes / "Passes" / "a.pkpass")
    bad = tmp_passes / "Passes" / "broken.pkpass"
    bad.write_bytes(b"not a zip")
    args = ["--passes", str(tmp_passes / "Passes"), "--out", str(tmp_passes / "out")]
    assert pi.main(args) == 1
    out = capsys.readouterr()
    assert out.out == "" and "broken.pkpass" in out.err
    text = (tmp_passes / "out" / "index.qml").read_text()
    assert text.startswith("// Written by pkpass_index.py") and "QtObject" in text
    body = text.split("passes: ", 1)[1].rsplit("\n}", 1)[0]
    assert json.loads(body)[0]["file"] == "a.pkpass"
    bad.unlink()
    (tmp_passes / "Passes" / "a.pkpass").unlink()
    assert pi.main(args) == 0
    assert list((tmp_passes / "out").glob("*.png")) == []
    assert "passes: []" in (tmp_passes / "out" / "index.qml").read_text()
