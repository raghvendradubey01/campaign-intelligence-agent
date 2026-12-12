"""Download the official public December 2026 challenge starter pack.

Run: python scripts/bootstrap_dataset.py
This keeps the upstream dataset unmodified under ./starter/.
"""
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile
from io import BytesIO

URL = "https://github.com/interviewstreet/hackerrank-orchestrate-december26/archive/refs/heads/main.zip"
ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "starter"

def main():
    if (DEST / "dataset" / "marketing_requests.csv").exists():
        print(f"Starter dataset already present: {DEST}")
        return
    print("Downloading official HackerRank starter repository...")
    with urlopen(URL, timeout=90) as response:
        archive = BytesIO(response.read())
    with ZipFile(archive) as zf:
        prefix = "hackerrank-orchestrate-december26-main/"
        for member in zf.infolist():
            if not member.filename.startswith(prefix):
                continue
            relative = member.filename[len(prefix):]
            if not relative:
                continue
            target = DEST / relative
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as src, target.open("wb") as dst:
                    dst.write(src.read())
    required = DEST / "dataset" / "marketing_requests.csv"
    if not required.exists():
        raise RuntimeError("Download completed but marketing_requests.csv is missing.")
    print(f"Starter pack ready: {DEST}")
    print("Dataset files are kept separate from our solution code.")

if __name__ == "__main__":
    main()
