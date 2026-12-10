#!/bin/sh
# push-pass.sh — copy .pkpass files to ~/Passes on the watch over USB adb;
# pkpass-index.path reindexes them. Usage: push-pass.sh <file.pkpass>...
set -eu
[ $# -gt 0 ] || { echo "usage: $0 <file.pkpass>..." >&2; exit 2; }
wsh() {
    out=$(adb shell "$1; echo __rc=\$?" < /dev/null | tr -d '\r')
    printf '%s\n' "$out" | sed '$d'
    return "${out##*__rc=}"
}
wsh 'mkdir -p /home/ceres/Passes && chown ceres:ceres /home/ceres/Passes'
for f in "$@"; do
    b=$(basename "$f")
    adb push -q "$f" "/home/ceres/Passes/.$b.part" >/dev/null
    # Renamed into place whole, so the indexer never reads a half-copied file.
    wsh "chown ceres:ceres '/home/ceres/Passes/.$b.part' && chmod 644 '/home/ceres/Passes/.$b.part' && mv '/home/ceres/Passes/.$b.part' '/home/ceres/Passes/$b'"
done
