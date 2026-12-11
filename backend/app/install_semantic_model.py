"""Install MarkWise's pinned local grading model with checksum verification."""
import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from .semantic import MODEL_FILES, REVISION, model_directory

BASE = "https://huggingface.co/onnx-community/nli-deberta-v3-xsmall-ONNX/resolve/" + REVISION


def main():
    directory = model_directory()
    directory.mkdir(parents=True, exist_ok=True)
    for remote, (name, expected) in MODEL_FILES.items():
        destination = directory / name
        if destination.exists():
            with destination.open("rb") as existing:
                if hashlib.file_digest(existing, "sha256").hexdigest() == expected:
                    continue
        with NamedTemporaryFile(dir=directory, delete=False) as file:
            partial = Path(file.name)
        try:
            digest = hashlib.sha256()
            with urlopen(f"{BASE}/{remote}", timeout=60) as response, partial.open("wb") as output:
                while chunk := response.read(1024 * 1024):
                    digest.update(chunk)
                    output.write(chunk)
            if digest.hexdigest() != expected:
                raise RuntimeError(f"Checksum failed for {name}")
            partial.replace(destination)
        finally:
            partial.unlink(missing_ok=True)
    print(f"Local grading model installed in {directory}")


if __name__ == "__main__":
    main()
