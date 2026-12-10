# Passes — Wallet passes (.pkpass) on an AsteroidOS watch

Boarding passes, tickets and cards on the wrist, for
[AsteroidOS](https://asteroidos.org) watches (made on a Huawei Watch 2,
390×390 round screen). Drop `.pkpass` files in `/home/ceres/Passes`; the app
shows the ones that are not expired (`expirationDate` in the future, or none)
nor voided, soonest first (`relevantDate`).

<img src="doc/list.png" width="230" alt="The list: two boarding passes, OSL to LHR and back"> <img src="doc/details.png" width="230" alt="Details: departure, route, passenger, seat, zone, class, flight, boarding"> <img src="doc/code.png" width="230" alt="The Aztec code on white, with its text below">

(Screenshots from made-up passes.)

- **List**: one card per pass (organisation, primary fields, date). Tap a card.
- **Details**: header, primary, secondary, auxiliary and back fields, in the
  pass's colours; scroll up and down. Tap or swipe left for the code; swipe
  right for the list.
- **Code**: the barcode on white, one whole number of pixels per module (a
  41×41 Aztec code is drawn 246 px wide), the display kept on while it shows.
  Tap or swipe right to go back.

Aztec and QR codes are drawn; PDF417 and Code 128 show their message as text.

## How it works

A QML app cannot unzip a `.pkpass` nor encode a barcode, so
`pkpass_index.py` does both on the watch: it reads `pass.json` (labels
through `en.lproj/pass.strings`), encodes the barcode message with the
vendored pure-Python encoders (`vendor/`, MIT) into a PNG with one pixel per
module, copies the logo, and writes `~/.cache/pkpass/index.qml`, a `QtObject`
the app loads with a `Loader` and reloads when the file changes.
`pkpass-index.path` (a systemd user unit) runs it whenever `~/Passes`
changes; it is silent when nothing changed. Expired passes stay in the index
with their expiry: the app filters every minute, so a pass leaves the list at
its expiry.

The code was checked against real boarding passes: a screenshot of the code
page taken on the watch decodes with zxing-cpp to the pass's message, byte
for byte.

## Install and add passes (USB adb)

```sh
./deploy.sh                          # indexer, user units, app and launcher entry; restarts the launcher
./push-pass.sh BoardingPass.pkpass   # into ~/Passes; the index follows within a second
```

The watch needs `python3`; nothing else.

## Tests

```sh
python3 -m pytest -q tests     # synthetic passes
```

## License

MIT (see `LICENSE`); the vendored encoders keep their own MIT notices
(`vendor/README.md`).
