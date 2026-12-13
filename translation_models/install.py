"""Install the two Argos English/Persian translation models for offline use."""
import hashlib
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PACKAGES = {
    "translate-en_fa-1_5": "9960466e7c3ea1732ef8a2260e8f25581498e9b4c3319b442ee1ea8ba0264466",
    "translate-fa_en-1_5": "ee79b584708fefff1cf61181fcb89b9c207b3bfeb2287c5610c3399dd034074c",
}


def install(name, archive):
    with archive.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != PACKAGES[name]:
            raise ValueError(f"Checksum mismatch for {name}")
    with zipfile.ZipFile(archive) as package:
        for member in package.namelist():
            if "/stanza/" not in member:
                package.extract(member, ROOT)


if __name__ == "__main__":
    for name in PACKAGES:
        folder = ROOT / name
        if all((folder / path).is_file() for path in ("sentencepiece.model", "model/model.bin", "model/shared_vocabulary.txt")):
            continue
        print(f"Downloading {name}...")
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "model.zip"
            url = f"https://data.argosopentech.com/argospm/v1/{name}.argosmodel"
            with urllib.request.urlopen(url, timeout=120) as response, archive.open("wb") as file:
                shutil.copyfileobj(response, file)
            install(name, archive)
