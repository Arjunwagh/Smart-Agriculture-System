"""
Download PlantVillage images from the public GitHub dataset repository.
This script downloads the repository and copies its RGB class folders to
backend/dataset/color, ready for train_model.py.

Requires Git installed and several GB of free disk space.
"""
from pathlib import Path
import shutil
import subprocess
import sys

BACKEND = Path(__file__).resolve().parents[1]
DEST = BACKEND / "dataset" / "color"
REPO = BACKEND / "dataset" / "_PlantVillage-Dataset"

def main():
    if shutil.which("git") is None:
        print("Git was not found. Install Git for Windows, reopen VS Code, and run this again.")
        sys.exit(1)

    BACKEND.joinpath("dataset").mkdir(parents=True, exist_ok=True)
    if not REPO.exists():
        print("Downloading PlantVillage from https://github.com/spMohanty/PlantVillage-Dataset")
        subprocess.run(
            ["git", "clone", "--depth", "1", "https://github.com/spMohanty/PlantVillage-Dataset.git", str(REPO)],
            check=True,
        )
    source = REPO / "raw" / "color"
    if not source.is_dir():
        print(f"Could not find expected image folder: {source}")
        print("Check the downloaded repository structure and try again.")
        sys.exit(2)

    DEST.mkdir(parents=True, exist_ok=True)
    copied = 0
    for class_dir in source.iterdir():
        if not class_dir.is_dir():
            continue
        target = DEST / class_dir.name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(class_dir, target)
        copied += sum(1 for p in target.rglob("*") if p.is_file())
        print(f"Copied class: {class_dir.name}")
    print(f"\nDone. Copied {copied} files into: {DEST}")
    print("Train from the backend folder with:")
    print('  python train_model.py --data_dir "dataset/color"')

if __name__ == "__main__":
    main()
