#!/bin/sh
# deploy.sh — install Passes on an AsteroidOS watch over USB adb (adb runs as
# root on the watch): the indexer, its vendored encoders and user units, the
# app and its launcher entry under /home/ceres, one index run, then a launcher
# restart so the tile shows. Usage: ./deploy.sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
home=/home/ceres
lib=$home/.local/share/pkpass
units=$home/.config/systemd/user
entry=$home/.local/share/applications/passes.desktop

# `adb shell` on older adbd always exits 0: carry the remote status back.
wsh() {
    out=$(adb shell "$1; echo __rc=\$?" < /dev/null | tr -d '\r')
    printf '%s\n' "$out" | sed '$d'
    return "${out##*__rc=}"
}
user() { wsh "su ceres -c 'export XDG_RUNTIME_DIR=/run/user/1000; $1'"; }

wsh "mkdir -p $lib/vendor $units $home/Passes $home/.local/share/applications $home/.local/bin && chmod 755 $home/Passes"
adb push -q "$here/pkpass_index.py" "$here/passes.qml" "$lib/" >/dev/null
adb push -q "$here/vendor/aztec_code_generator.py" "$here/vendor/qrcodegen.py" "$lib/vendor/" >/dev/null
adb push -q "$here/systemd/pkpass-index.service" "$here/systemd/pkpass-index.path" "$units/" >/dev/null
wsh "[ -x $home/.local/bin/qml-run ] || printf '#!/bin/sh\nexport QT_QPA_PLATFORM=wayland\nexec /usr/bin/qml \"\$1\"\n' > $home/.local/bin/qml-run; chmod 755 $home/.local/bin/qml-run"
# An earlier install through asteroid-app-deploy left a symlinked entry and its own tree.
wsh "rm -f $entry && rm -rf $home/.local/share/asteroid-deploy/apps/passes"
wsh "printf '[Desktop Entry]\nType=Application\nName=Passes\nIcon=ios-barcode-outline\nExec=$home/.local/bin/qml-run $lib/passes.qml\n' > $entry"
wsh "chown -R ceres:ceres $lib $home/Passes $entry $home/.local/bin/qml-run $units/pkpass-index.service $units/pkpass-index.path"
user "systemctl --user daemon-reload && systemctl --user enable --now pkpass-index.path pkpass-index.service"
user "systemctl --user restart asteroid-launcher"
echo "installed: Passes"
