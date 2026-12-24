#!/bin/bash
# Double-click on a Mac. It builds "Maximus" in your own Applications folder. Run it again to update.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

if [ "$(uname)" != "Darwin" ]; then echo "This installer is for a Mac."; exit 1; fi
support="$HOME/Library/Application Support/Maximus"
app="$HOME/Applications/Maximus.app"
work="$(mktemp -d)"
trap 'rm -rf "${work:?}"' EXIT
mkdir -p "$support/code" "$app/Contents/MacOS" "$app/Contents/Resources"

# uv is the free tool by Astral that gets the right Python and his parts. Nobody has to install it, he uses his own copy.
if ! command -v uv >/dev/null; then
  echo "Getting uv, the tool that sets him up..."
  if [ "$(uname -m)" = arm64 ]; then
    kind=aarch64-apple-darwin sum=9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1
  else
    kind=x86_64-apple-darwin sum=07fdb9ee2c47f75a690aa112499a47795d16f4d4c6003e1fb039d129a7f75f45
  fi
  if ! curl -fsSL --retry 3 -o "$work/uv.tar.gz" "https://github.com/astral-sh/uv/releases/download/0.14.0/uv-$kind.tar.gz" ||
     ! echo "$sum  $work/uv.tar.gz" | shasum -a 256 -c - >/dev/null; then
    echo "That didn't work. Check your internet, then run me again."
    exit 1
  fi
  tar -xzf "$work/uv.tar.gz" -C "$work"
  export PATH="$work/uv-$kind:$PATH" UV_CACHE_DIR="$support/parts" UV_PYTHON_INSTALL_DIR="$support/python"
fi

echo "Copying Maximus..."
rsync -a --delete --exclude __pycache__ maximus pyproject.toml uv.lock .python-version "$support/code/"
echo "Installing what he needs. The first time takes a few minutes..."
if ! UV_PROJECT_ENVIRONMENT="$support/venv" uv sync --no-dev --locked --project "$support/code"; then
  echo "That didn't work. Check your internet, then run me again."
  exit 1
fi
rm -rf "${support:?}/parts"

mkdir "$work/icon.iconset"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" maximus/web/icon.png --out "$work/icon.iconset/icon_${size}x${size}.png" >/dev/null
done
iconutil -c icns "$work/icon.iconset" -o "$app/Contents/Resources/icon.icns"
cp mac/Info.plist "$app/Contents/Info.plist"
cp mac/maximus "$app/Contents/MacOS/maximus"
chmod +x "$app/Contents/MacOS/maximus"

echo "Done. Opening Maximus. When macOS asks about Screen Recording, allow it, then quit and reopen him."
open "$app"
