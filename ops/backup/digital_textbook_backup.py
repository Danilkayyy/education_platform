#!/usr/bin/env python3
"""Create a local, root-only PostgreSQL and media backup."""

import datetime as dt
import grp
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path


BACKUP_ROOT = Path(os.environ.get(
    "DIGITAL_TEXTBOOK_BACKUP_ROOT", "/var/backups/digital-textbook"
))
STATUS_FILE = Path(os.environ.get(
    "DIGITAL_TEXTBOOK_BACKUP_STATUS_FILE", "/var/lib/digital-textbook/backup-status.json"
))
MEDIA_ROOT = Path(os.environ.get(
    "DIGITAL_TEXTBOOK_MEDIA_ROOT", "/home/obuhov/backend/media"
))
RETENTION_COUNT = 14
MIN_FREE_BYTES = 2 * 1024**3


def _utc_now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def _read_previous_success():
    try:
        previous = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError):
        return None
    return previous.get("last_success")


def _write_status(state, last_success, error=None):
    STATUS_FILE.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
    group_id = grp.getgrnam("www-data").gr_gid
    os.chown(STATUS_FILE.parent, 0, group_id)
    os.chmod(STATUS_FILE.parent, 0o750)

    payload = {
        "state": state,
        "last_run": _utc_now().isoformat(),
        "last_success": last_success,
        "last_error": error,
    }
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".backup-status-", dir=STATUS_FILE.parent
    )
    try:
        os.fchmod(descriptor, 0o640)
        os.fchown(descriptor, 0, group_id)
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            json.dump(payload, output)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary_name, STATUS_FILE)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def _run(command, *, env=None):
    result = subprocess.run(
        command,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"backup subprocess failed with exit code {result.returncode}")


def _prune_old_backups():
    backups = sorted(
        (
            path for path in BACKUP_ROOT.iterdir()
            if path.is_dir() and not path.is_symlink() and path.name.startswith("backup-")
        ),
        key=lambda path: path.name,
        reverse=True,
    )
    for old_backup in backups[RETENTION_COUNT:]:
        shutil.rmtree(old_backup)


def create_backup():
    required = ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")
    if any(not os.environ.get(key) for key in required):
        raise RuntimeError("database backup configuration is incomplete")
    if not MEDIA_ROOT.is_dir():
        raise RuntimeError("media directory is missing")

    BACKUP_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(BACKUP_ROOT, 0o700)
    if shutil.disk_usage(BACKUP_ROOT).free < MIN_FREE_BYTES:
        raise RuntimeError("less than 2 GiB of free disk space remains")

    timestamp = _utc_now().strftime("%Y%m%dT%H%M%SZ")
    final_dir = BACKUP_ROOT / f"backup-{timestamp}"
    staging_dir = Path(tempfile.mkdtemp(prefix=".backup-staging-", dir=BACKUP_ROOT))
    os.chmod(staging_dir, 0o700)
    db_dump = staging_dir / "database.dump"
    media_archive = staging_dir / "media.tar.gz"
    child_env = os.environ.copy()
    child_env["PGPASSWORD"] = os.environ["POSTGRES_PASSWORD"]

    try:
        command = [
            "pg_dump", "--format=custom", "--no-owner", "--no-privileges",
            "--host", os.environ.get("POSTGRES_HOST", "127.0.0.1"),
            "--port", os.environ.get("POSTGRES_PORT", "5432"),
            "--username", os.environ["POSTGRES_USER"],
            "--dbname", os.environ["POSTGRES_DB"],
            "--file", str(db_dump),
        ]
        _run(command, env=child_env)
        _run(["pg_restore", "--list", str(db_dump)])

        with tarfile.open(media_archive, mode="w:gz", compresslevel=3) as archive:
            archive.add(MEDIA_ROOT, arcname="media", recursive=True)
        with tarfile.open(media_archive, mode="r:gz") as archive:
            archive.getmembers()

        manifest = {
            "created_at": _utc_now().isoformat(),
            "database": os.environ["POSTGRES_DB"],
            "database_dump_bytes": db_dump.stat().st_size,
            "media_archive_bytes": media_archive.stat().st_size,
            "media_source_bytes": sum(
                item.stat(follow_symlinks=False).st_size
                for item in MEDIA_ROOT.rglob("*")
                if item.is_file() and not item.is_symlink()
            ),
        }
        manifest_path = staging_dir / "manifest.json"
        with manifest_path.open("w", encoding="utf-8") as output:
            json.dump(manifest, output, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())

        if final_dir.exists():
            raise RuntimeError("backup directory already exists")
        os.replace(staging_dir, final_dir)
        _prune_old_backups()
        return _utc_now().isoformat()
    finally:
        if staging_dir.exists():
            shutil.rmtree(staging_dir)


def main():
    last_success = _read_previous_success()
    try:
        _write_status("running", last_success)
        last_success = create_backup()
        _write_status("ok", last_success)
        print("Digital textbook backup completed successfully.")
    except Exception as exc:  # Do not write command output or environment into logs.
        _write_status("failed", last_success, type(exc).__name__)
        print("Digital textbook backup failed; inspect the unit status and logs.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
