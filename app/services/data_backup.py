"""v1.46.2 one-time safety backup before the "Real data only" release.

On the first start of v1.46.2 the app copies the owner's data - ``creators.db`` (+ its ``-wal`` / ``-shm`` side files
when present), ``creator_photos/`` and ``asset_photos/`` - to ``<data dir>/backups/pre_v1462_<timestamp>/``.

* Copy only: nothing in the data folder is changed, moved or deleted (the database is not even opened).
* Once: any existing ``backups/pre_v1462_*`` folder means it already ran; later starts do nothing.
* Missing items are skipped (a fresh install just gets the folder with its ``BACKUP_INFO.txt``).
* Never fatal: ``run_pre_v1462_backup`` swallows every error, so a failed copy can not stop the app from starting.

Called from ``main.py`` only (before MainWindow opens the database), never from MainWindow or tests.
"""

import shutil
from datetime import datetime
from pathlib import Path

BACKUP_PREFIX = "pre_v1462_"
DB_FILES = ("creators.db", "creators.db-wal", "creators.db-shm")
FOLDERS = ("creator_photos", "asset_photos")


def existing_backup(data_dir: Path) -> Path | None:
    root = Path(data_dir) / "backups"
    if not root.is_dir():
        return None
    return next((p for p in sorted(root.glob(BACKUP_PREFIX + "*")) if p.is_dir()), None)


def backup_pre_v1462(data_dir: Path, now: datetime | None = None) -> Path | None:
    """Copy the data once; returns the new backup folder, or None when a pre_v1462 backup already exists."""
    data_dir = Path(data_dir)
    if existing_backup(data_dir) is not None:
        return None
    stamp = (now or datetime.now()).strftime("%Y%m%d_%H%M%S")
    target = data_dir / "backups" / f"{BACKUP_PREFIX}{stamp}"
    target.mkdir(parents=True, exist_ok=False)
    copied, skipped = [], []
    for name in DB_FILES:
        source = data_dir / name
        if source.is_file():
            shutil.copy2(source, target / name)
            copied.append(name)
        else:
            skipped.append(name)
    for name in FOLDERS:
        source = data_dir / name
        if source.is_dir():
            shutil.copytree(source, target / name)
            copied.append(name + "/")
        else:
            skipped.append(name + "/")
    (target / "BACKUP_INFO.txt").write_text(
        "Creator Manager Pro - safety copy made before v1.46.2 (Real data only).\n"
        f"Made: {stamp}\nFrom: {data_dir}\n"
        f"Copied: {', '.join(copied) or '(nothing - no data yet)'}\n"
        f"Not present (skipped): {', '.join(skipped) or '-'}\n"
        "Nothing in the data folder was changed. To restore, close the app and copy these files back.\n",
        encoding="utf-8")
    return target


def run_pre_v1462_backup() -> Path | None:
    """App start hook: back up the real data folder once. Never raises."""
    try:
        from app.storage.creator_store import data_dir

        return backup_pre_v1462(data_dir())
    except Exception:  # noqa: BLE001 - a backup problem must never stop the app
        return None
