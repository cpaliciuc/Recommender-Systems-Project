"""Download the catalogue dataset from Kaggle.

The CSV is 330 MB, which is well past GitHub's 100 MB per-file limit, so
it is not committed to the repository. This script fetches it instead:

    .venv\\Scripts\\python.exe backend\\scripts\\fetch_dataset.py

It downloads the archive from Kaggle's public API (no account needed for
this dataset), extracts ``tracks_features.csv`` into ``dataset/`` and
then builds the vectorised cache.

Source: Kaggle "Spotify 1.2M+ Songs" by Rodolfo Figueroa
        https://www.kaggle.com/datasets/rodolfofigueroa/spotify-12m-songs
"""

from __future__ import annotations

import argparse
import shutil
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = PROJECT_ROOT / "dataset"
CSV_NAME = "tracks_features.csv"
CSV_PATH = DATASET_DIR / CSV_NAME

KAGGLE_REPO = "rodolfofigueroa/spotify-12m-songs"
KAGGLE_DOWNLOAD_URL = f"https://www.kaggle.com/api/v1/datasets/download/{KAGGLE_REPO}"
KAGGLE_PAGE_URL = f"https://www.kaggle.com/datasets/{KAGGLE_REPO}"


def _report(message: str) -> None:
    print(message, flush=True)


def _download(archive_path: Path) -> None:
    _report(f"Downloading {KAGGLE_REPO} …")
    request = urllib.request.Request(
        KAGGLE_DOWNLOAD_URL,
        headers={"User-Agent": "VinylCrate/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            total = response.headers.get("Content-Length")
            size = int(total) if total else 0
            done = 0
            with archive_path.open("wb") as handle:
                while True:
                    chunk = response.read(1 << 20)
                    if not chunk:
                        break
                    handle.write(chunk)
                    done += len(chunk)
                    if size:
                        percent = done * 100 // size
                        _report(f"  {percent:3d}%  {done // (1 << 20)} MB")
    except urllib.error.HTTPError as error:
        raise SystemExit(
            f"Download failed: HTTP {error.code}.\n"
            f"If Kaggle asks for sign-in, download the archive by hand from\n"
            f"{KAGGLE_PAGE_URL}\n"
            f"and unzip tracks_features.csv into dataset/."
        ) from error
    except urllib.error.URLError as error:
        raise SystemExit(
            f"Download failed: {error.reason}.\n"
            f"You can also fetch it by hand from {KAGGLE_PAGE_URL}."
        ) from error


def _extract(archive_path: Path) -> Path:
    _report("Extracting …")
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        # The archive holds the CSV under a directory named after the repo.
        target = next(
            (name for name in names if name.endswith(CSV_NAME)),
            None,
        )
        if target is None:
            _report(f"  archive holds: {', '.join(names)}")
            raise SystemExit(f"{CSV_NAME} is not in the downloaded archive.")
        with archive.open(target) as source, CSV_PATH.open("wb") as destination:
            shutil.copyfileobj(source, destination)
    return CSV_PATH


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force",
        action="store_true",
        help="download again even if the CSV is already there",
    )
    parser.add_argument(
        "--skip-cache",
        action="store_true",
        help="do not build the vectorised cache afterwards",
    )
    args = parser.parse_args()

    DATASET_DIR.mkdir(parents=True, exist_ok=True)

    if CSV_PATH.exists() and not args.force:
        size_mb = CSV_PATH.stat().st_size / (1 << 20)
        _report(f"{CSV_PATH.name} is already there ({size_mb:.0f} MB).")
    else:
        archive_path = DATASET_DIR / "dataset.zip"
        try:
            _download(archive_path)
            _extract(archive_path)
        finally:
            archive_path.unlink(missing_ok=True)
        size_mb = CSV_PATH.stat().st_size / (1 << 20)
        _report(f"Saved dataset/{CSV_NAME} ({size_mb:.0f} MB).")

    if not args.skip_cache:
        _report("Building the vectorised cache …")
        # Run as a file, this script's own folder is on sys.path but the
        # repository root is not, so `backend` must be made importable first.
        sys.path.insert(0, str(PROJECT_ROOT))
        from backend.app.services.data import DATASET_PATH  # noqa: PLC0415

        if not DATASET_PATH.exists():
            raise SystemExit("The CSV is missing, so the cache cannot be built.")
        from backend.scripts.build_cache import build  # noqa: PLC0415

        return build()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
