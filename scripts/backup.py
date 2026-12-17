#!/usr/bin/env python3
"""Back up, check and restore everything the application stores.

    python scripts/backup.py create                      # -> backups/legal-ai-<time>.tar.gz
    python scripts/backup.py verify  backups/<file>      # is it complete and intact?
    python scripts/backup.py restore backups/<file>      # stop the app first

Everything lives under data/: users, the audit log, usage analytics, the
document registry and matters, the vector store and the inbox files. SQLite
databases are copied with SQLite's backup API, so they are consistent even
while the app is running; for a guaranteed consistent vector index, stop the
app before backing up.

The archive is NOT encrypted. It holds client documents and password hashes:
keep it somewhere as protected as the data itself. `.env` (which holds
SECRET_KEY) is deliberately left out.
"""

import argparse
import hashlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

MANIFEST = "manifest.json"
FORMAT = 1
SQLITE_SUFFIXES = (".db", ".sqlite3")
SIDE_FILES = ("-wal", "-shm", "-journal")  # folded into the copy by the backup API
# Restore works inside the data directory: in Docker that is the only place that
# outlives the container. These folders are never part of a backup.
KEPT_PREFIX, STAGING_PREFIX = ".before-restore-", ".restoring-"


class BackupError(Exception):
    pass


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _copy_sqlite(source: str, target: str) -> None:
    origin = sqlite3.connect(source)
    copy = sqlite3.connect(target)
    try:
        origin.backup(copy)
    finally:
        copy.close()
        origin.close()


def create(data_dir: str, out_dir: str) -> str:
    """Snapshot `data_dir` into a timestamped archive and return its path."""
    data_dir = os.path.abspath(data_dir)
    if not os.path.isdir(data_dir):
        raise BackupError(f"No data directory at {data_dir}")
    os.makedirs(out_dir, exist_ok=True)
    archive = os.path.join(out_dir, f"legal-ai-{datetime.now().strftime('%Y%m%d-%H%M%S')}.tar.gz")
    if os.path.exists(archive):
        raise BackupError(f"{archive} already exists; try again in a second")

    with tempfile.TemporaryDirectory() as staging:
        files = {}
        for folder, subfolders, names in os.walk(data_dir):
            subfolders[:] = [d for d in subfolders if not d.startswith((KEPT_PREFIX, STAGING_PREFIX))]
            # The archives themselves must not be swept into the next one.
            if os.path.abspath(folder).startswith(os.path.abspath(out_dir) + os.sep) \
                    or os.path.abspath(folder) == os.path.abspath(out_dir):
                continue
            for name in names:
                source = os.path.join(folder, name)
                if name.endswith(SIDE_FILES) or os.path.islink(source):
                    continue
                relative = os.path.relpath(source, data_dir)
                target = os.path.join(staging, "data", relative)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                if name.endswith(SQLITE_SUFFIXES):
                    _copy_sqlite(source, target)
                else:
                    try:
                        shutil.copy2(source, target)
                    except FileNotFoundError:
                        continue  # the inbox watcher moved it while we were copying
                files[relative.replace(os.sep, "/")] = _sha256(target)

        manifest = json.dumps({"format": FORMAT, "created_at": datetime.now().isoformat(timespec="seconds"),
                               "files": files}, indent=2).encode()
        # Created private from the first byte: the archive holds client documents.
        descriptor = os.open(archive, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as handle, tarfile.open(fileobj=handle, mode="w:gz") as tar:
            info = tarfile.TarInfo(MANIFEST)
            info.size = len(manifest)
            tar.addfile(info, io.BytesIO(manifest))
            if os.path.isdir(os.path.join(staging, "data")):
                tar.add(os.path.join(staging, "data"), arcname="data")
    return archive


def _unpack(archive: str, into: str) -> dict:
    """Extract an archive and confirm every file matches the manifest."""
    try:
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(into, filter="data")  # refuses paths that escape the folder
        with open(os.path.join(into, MANIFEST), encoding="utf-8") as handle:
            manifest = json.load(handle)
    except (OSError, tarfile.TarError, ValueError) as e:
        raise BackupError(f"Not a readable backup: {e}")
    if manifest.get("format") != FORMAT:
        raise BackupError(f"Unsupported backup format {manifest.get('format')}")
    present = set()
    for folder, _, names in os.walk(os.path.join(into, "data")):
        present.update(os.path.relpath(os.path.join(folder, n), os.path.join(into, "data")).replace(os.sep, "/")
                       for n in names)
    missing = sorted(set(manifest["files"]) - present)
    extra = sorted(present - set(manifest["files"]))
    changed = sorted(name for name, digest in manifest["files"].items()
                     if name in present and _sha256(os.path.join(into, "data", name)) != digest)
    if missing or extra or changed:
        raise BackupError(f"Backup is damaged: missing {missing[:3]}, unexpected {extra[:3]}, changed {changed[:3]}")
    return manifest


def _check_contents(data_dir: str) -> dict:
    """Open what was restored: databases, accounts and the audit hash chain."""
    report = {}
    for folder, _, names in os.walk(data_dir):
        for name in names:
            if name.endswith(SQLITE_SUFFIXES):
                conn = sqlite3.connect(os.path.join(folder, name))
                try:
                    result = conn.execute("PRAGMA quick_check").fetchone()[0]
                except sqlite3.DatabaseError as e:
                    result = str(e)
                finally:
                    conn.close()
                if result != "ok":
                    raise BackupError(f"{name} fails its integrity check: {result}")

    users = os.path.join(data_dir, "users.json")
    if os.path.exists(users):
        with open(users, encoding="utf-8") as handle:
            report["users"] = len(json.load(handle))
    app_db = os.path.join(data_dir, "app.db")
    if os.path.exists(app_db):
        conn = sqlite3.connect(app_db)
        for table in ("documents", "matters"):
            try:
                report[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.OperationalError:
                pass  # a backup from before that table existed
        conn.close()
    audit_db = os.path.join(data_dir, "audit.db")
    if os.path.exists(audit_db):
        from security.audit_log import AuditLogger

        chain = AuditLogger(audit_db).verify_chain()
        report["audit_events"] = chain["checked"]
        report["audit_chain_valid"] = chain["valid"]
    return report


def verify(archive: str) -> dict:
    with tempfile.TemporaryDirectory() as staging:
        manifest = _unpack(archive, staging)
        report = _check_contents(os.path.join(staging, "data"))
    return {"created_at": manifest["created_at"], "files": len(manifest["files"]), **report}


def _move_contents(source: str, target: str, skip: tuple = ()) -> None:
    """Move everything in `source` into `target`, descending into folders that
    can't be moved whole: mount points (Docker binds data/inbox) and folders
    that already exist on the other side."""
    os.makedirs(target, exist_ok=True)
    for name in os.listdir(source):
        if skip and name.startswith(skip):
            continue
        origin, destination = os.path.join(source, name), os.path.join(target, name)
        if os.path.isdir(origin) and (os.path.ismount(origin) or os.path.isdir(destination)):
            _move_contents(origin, destination)
        else:
            shutil.move(origin, destination)


def restore(archive: str, data_dir: str) -> str:
    """Replace the contents of `data_dir` with the backup.

    Returns where the previous data was kept, or "" if there was none. The
    archive is fully checked before anything is touched.
    """
    data_dir = os.path.abspath(data_dir)
    os.makedirs(data_dir, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=data_dir, prefix=STAGING_PREFIX) as staging:
        _unpack(archive, staging)
        _check_contents(os.path.join(staging, "data"))
        previous = ""
        own = (KEPT_PREFIX, STAGING_PREFIX)
        if any(not name.startswith(own) for name in os.listdir(data_dir)):
            previous = os.path.join(data_dir, KEPT_PREFIX + datetime.now().strftime("%Y%m%d-%H%M%S"))
            _move_contents(data_dir, previous, skip=own)
        _move_contents(os.path.join(staging, "data"), data_dir)
    return previous


def _app_is_running(url: str) -> bool:
    import urllib.request

    try:
        with urllib.request.urlopen(f"{url.rstrip('/')}/health", timeout=2) as response:
            return b"chromadb" in response.read()
    except Exception:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("create", help="write a new backup")
    make.add_argument("--data", default="data")
    make.add_argument("--out", default="backups")
    check = sub.add_parser("verify", help="check a backup without restoring it")
    check.add_argument("archive")
    put = sub.add_parser("restore", help="replace the data directory with a backup")
    put.add_argument("archive")
    put.add_argument("--data", default="data")
    put.add_argument("--backend", default=os.getenv("BACKEND_URL", "http://127.0.0.1:8000"),
                     help="checked so a running app is not restored underneath")
    put.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    args = parser.parse_args()

    try:
        if args.command == "create":
            archive = create(args.data, args.out)
            print(f"Wrote {archive} ({os.path.getsize(archive) / 1e6:.1f} MB)")
            print("It is not encrypted and holds client documents: store it accordingly.")
        elif args.command == "verify":
            report = verify(args.archive)
            for key, value in report.items():
                print(f"{key:18} {value}")
            if report.get("audit_chain_valid") is False:
                print("WARNING: the audit log in this backup has been altered.")
                return 1
        else:
            if _app_is_running(args.backend):
                raise BackupError(f"The app is running at {args.backend}; stop it before restoring")
            if not args.yes and input(f"Replace {os.path.abspath(args.data)} with {args.archive}? [y/N] ").lower() != "y":
                print("Nothing changed.")
                return 1
            previous = restore(args.archive, args.data)
            print(f"Restored {args.archive}")
            if previous:
                print(f"The previous data is kept at {previous}; delete it once you're satisfied.")
    except BackupError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
