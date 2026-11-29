#!/usr/bin/env bash
# Node.js 22 do ~/.local bez sudo (Linux). Pouští ho krok Počítač v appce
# (hub/vybava.py): distribuce mají často Node starší než 20, který prohlížeč
# pro Clauda (Playwright MCP) nepustí, a sudo se z okna appky zeptat neumí.
# Stažený archiv se ověří proti SHASUMS256.txt z nodejs.org.
set -eu
case "$(uname -m)" in
    x86_64|amd64) arch=x64 ;;
    aarch64|arm64) arch=arm64 ;;
    *) echo "chyba: nepodporovaný procesor $(uname -m)"; exit 1 ;;
esac
base="https://nodejs.org/dist/latest-v22.x"
echo "zjišťuju poslední Node.js 22…"
sums="$(curl -fsSL "$base/SHASUMS256.txt")"
file="$(printf '%s\n' "$sums" | grep -o "node-v[0-9.]*-linux-$arch\.tar\.xz" | head -1)"
[ -n "$file" ] || { echo "chyba: na nodejs.org jsem nenašel balík pro $arch"; exit 1; }
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
echo "stahuju $file…"
curl -fsSL "$base/$file" -o "$tmp/$file"
(cd "$tmp" && printf '%s\n' "$sums" | grep " $file\$" | sha256sum -c - >/dev/null) \
    || { echo "chyba: kontrolní součet nesedí"; exit 1; }
rm -rf "${HOME:?}/.local/lib/nodejs"
mkdir -p "$HOME/.local/lib/nodejs" "$HOME/.local/bin"
tar -xJf "$tmp/$file" -C "$HOME/.local/lib/nodejs" --strip-components=1
for b in node npm npx corepack; do
    ln -sf "$HOME/.local/lib/nodejs/bin/$b" "$HOME/.local/bin/$b"
done
echo "Node.js $("$HOME/.local/bin/node" -v) je v ~/.local/bin"
