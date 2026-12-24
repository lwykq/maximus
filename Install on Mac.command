#!/bin/bash
# Double-click on a Mac. It builds "Maximus" in your own Applications folder. Run it again to update.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

if [ "$(uname)" != "Darwin" ]; then echo "This installer is for a Mac."; exit 1; fi
if ! command -v uv >/dev/null; then
  echo "Maximus needs uv, a small free tool by Astral that gets the right Python for him: https://docs.astral.sh/uv"
  read -r -p "Install uv now? [y/n] " yes
  case "$yes" in [yY]*) curl -LsSf https://astral.sh/uv/install.sh | sh ;; esac
  if ! command -v uv >/dev/null; then echo "Without uv he can't set himself up."; exit 1; fi
fi

support="$HOME/Library/Application Support/Maximus"
app="$HOME/Applications/Maximus.app"
work="$(mktemp -d)"
trap 'rm -rf "${work:?}"' EXIT
mkdir -p "$support/code" "$app/Contents/MacOS" "$app/Contents/Resources"

echo "Copying Maximus..."
rsync -a --delete --exclude __pycache__ maximus pyproject.toml uv.lock .python-version "$support/code/"
echo "Installing what he needs. The first time takes a few minutes..."
if ! UV_PROJECT_ENVIRONMENT="$support/venv" uv sync --no-dev --locked --project "$support/code"; then
  echo "That didn't work. Check your internet, then run me again."
  exit 1
fi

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
