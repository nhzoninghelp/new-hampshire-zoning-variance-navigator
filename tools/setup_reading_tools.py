"""One-time setup of the plugin's reading tools, in a private environment of its own.

Creates a Python virtual environment in the plugin's data folder and installs exact versions of:
pypdfium2 (read and render PDF pages), Pillow (crop images), pypdf (merge and label PDFs),
reportlab (write PDFs) and python-docx (write Word files). About 90 MB. Nothing is installed
system-wide and nothing else on the computer is changed. Uninstalling the plugin removes it.

Usage: setup_reading_tools.py DATA_DIR [--transcription]
  --transcription also installs faster-whisper (local speech-to-text; about 150 MB more, plus a
                  speech model of about 150 MB downloaded the first time it is used).
"""

import subprocess
import sys
import venv
from pathlib import Path

BASE = [
    "pypdfium2==5.15.2",
    "pillow==13.0.0",
    "pypdf==7.3.1",
    "reportlab==5.1.3",
    "python-docx==1.2.0",
]
TRANSCRIPTION = [
    "faster-whisper==1.2.1",
    "ctranslate2==4.9.1",
    "av==18.1.1",  # tested 2026-12-09; PyAV 19 broke transcription in testing
]


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    data = Path(sys.argv[1]).expanduser()
    target = data / "venv"
    if not (target / ("Scripts" if sys.platform == "win32" else "bin")).exists():
        print(f"Creating environment in {target} ...", flush=True)
        venv.EnvBuilder(with_pip=True).create(target)
    py = target / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    pkgs = BASE + (TRANSCRIPTION if "--transcription" in sys.argv else [])
    print("Installing: " + ", ".join(pkgs), flush=True)
    subprocess.run([str(py), "-m", "pip", "install", "--disable-pip-version-check", "-q", *pkgs], check=True)
    check = "import pypdfium2, PIL, pypdf, reportlab, docx; print('reading tools ready')"
    subprocess.run([str(py), "-c", check], check=True)


if __name__ == "__main__":
    main()
