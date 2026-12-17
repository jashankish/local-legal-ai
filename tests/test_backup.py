"""A backup is only worth something if it restores."""

import os
import shutil
import sqlite3
import stat
import tarfile

import pytest

from tests.test_api import upload


def test_backup_verify_and_restore(client, admin_headers, tmp_path):
    from scripts import backup

    document_id = upload(client, admin_headers, name="backup-me.txt").json()["document_id"]
    try:
        archive = backup.create("data", str(tmp_path / "out"))
        assert stat.S_IMODE(os.stat(archive).st_mode) == 0o600
        report = backup.verify(archive)
        assert report["users"] >= 1 and report["documents"] >= 1
        assert report["audit_chain_valid"] and report["audit_events"] > 0

        target = tmp_path / "restored"
        target.mkdir()
        (target / "stale.txt").write_text("from before")
        previous = backup.restore(archive, str(target))
        assert open(os.path.join(previous, "stale.txt")).read() == "from before"
        assert not (target / "stale.txt").exists()
        assert (target / "users.json").exists() and (target / "chroma_db" / "chroma.sqlite3").exists()
        row = sqlite3.connect(target / "app.db").execute(
            "SELECT filename FROM documents WHERE document_id = ?", (document_id,)).fetchone()
        assert row == ("backup-me.txt",)

        # The restored vector store opens and still holds the document's passages.
        import chromadb

        copy = chromadb.PersistentClient(path=str(target / "chroma_db"))
        collection = copy.get_collection(copy.list_collections()[0].name)
        assert collection.get(where={"document_id": document_id}, include=[])["ids"]
    finally:
        client.delete(f"/documents/{document_id}", headers=admin_headers)


def test_kept_copies_stay_out_of_later_backups(client, tmp_path):
    from scripts import backup

    data = tmp_path / "data"
    (data / "inbox").mkdir(parents=True)
    (data / "inbox" / "scan.pdf").write_text("original")
    first = backup.create(str(data), str(tmp_path / "one"))
    (data / "inbox" / "scan.pdf").write_text("edited")
    previous = backup.restore(first, str(data))
    assert os.path.dirname(previous) == str(data), "kept inside data/, so it survives in a volume"
    assert (data / "inbox" / "scan.pdf").read_text() == "original"
    assert open(os.path.join(previous, "inbox", "scan.pdf")).read() == "edited"
    assert backup.verify(backup.create(str(data), str(tmp_path / "two")))["files"] == 1


def test_retention_deletes_only_old_analytics(client, tmp_path):
    from datetime import datetime, timedelta

    from backend.analytics import AnalyticsManager

    manager = AnalyticsManager(str(tmp_path / "analytics.db"))
    with sqlite3.connect(manager.db_path) as conn:
        for query_id, age in (("old", 40), ("new", 5)):
            conn.execute("INSERT INTO query_analytics (query_id, query_text, timestamp, processing_time, "
                         "documents_retrieved) VALUES (?, 'q', ?, 0, 0)",
                         (query_id, datetime.now() - timedelta(days=age)))
    manager.cleanup_old_data(30)
    with sqlite3.connect(manager.db_path) as conn:
        assert [r[0] for r in conn.execute("SELECT query_id FROM query_analytics")] == ["new"]


def test_a_damaged_backup_changes_nothing(client, admin_headers, tmp_path):
    from scripts import backup

    source = tmp_path / "data"
    source.mkdir()
    (source / "users.json").write_text("{}")
    archive = backup.create(str(source), str(tmp_path / "out"))

    unpacked = tmp_path / "unpacked"
    with tarfile.open(archive) as tar:
        tar.extractall(unpacked, filter="data")
    (unpacked / "data" / "users.json").write_text('{"intruder": {}}')
    tampered = str(tmp_path / "tampered.tar.gz")
    with tarfile.open(tampered, "w:gz") as tar:
        for name in ("manifest.json", "data"):
            tar.add(unpacked / name, arcname=name)

    target = tmp_path / "live"
    shutil.copytree(source, target)
    with pytest.raises(backup.BackupError, match="damaged"):
        backup.restore(tampered, str(target))
    assert (target / "users.json").read_text() == "{}"
    with pytest.raises(backup.BackupError):
        backup.verify(str(source / "users.json"))
