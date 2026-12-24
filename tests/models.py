"""Fetch only the speech files checked by the Beta 4 installer."""

import hashlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / ".models"


def verified(path, expected):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == expected


def provision():
    MODELS.mkdir(exist_ok=True)
    for line in (ROOT / "iris1/models.sha256").read_text().splitlines():
        digest, name = line.split()
        path = MODELS / name
        if path.exists() and verified(path, digest):
            continue
        repo = (
            "vad/resolve/main"
            if name == "silero_vad.onnx"
            else "sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8/resolve/84b478d541cdbf0c296a7ab5f1e20a6f8f998114"
        )
        url = f"https://huggingface.co/csukuangfj/{repo}/{name}"
        temp = path.with_suffix(".part")
        subprocess.run(["curl", "-qfsSL", "--retry", "2", url, "-o", temp], check=True)
        if not verified(temp, digest):
            raise SystemExit(f"Bad checksum for {name}")
        temp.replace(path)


if __name__ == "__main__":
    provision()
