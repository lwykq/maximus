"""Makes Maximus-Setup.exe out of Maximus-Windows.zip, so both hold exactly the same files. Needs Inno Setup 6.

    python tools/make_setup.py [folder]     the folder with the zip, ../publish/maximus if you leave it out
"""

import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT.parent / "publish" / "maximus").resolve()

compiler = shutil.which("iscc") or r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if not Path(compiler).is_file():
    sys.exit("Inno Setup 6 isn't on this computer: https://jrsoftware.org/isinfo.php")
version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
with tempfile.TemporaryDirectory() as folder:
    zipfile.ZipFile(OUT / "Maximus-Windows.zip").extractall(folder)
    subprocess.run([compiler, "/Qp", f"/DVersion={version}", f"/DFiles={Path(folder) / 'Maximus for Windows'}", f"/O{OUT}",
                    str(ROOT / "installer" / "maximus.iss")], check=True)
made = OUT / "Maximus-Setup.exe"
print(f"Made {made} ({made.stat().st_size / 1024 / 1024:.0f} MB)")
