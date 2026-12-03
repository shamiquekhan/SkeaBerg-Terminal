from __future__ import annotations

import io
import tarfile

import pytest

from scripts.backup import _validate, create_backup, restore_backup


def make_tree(root):
    (root / "data/reference").mkdir(parents=True)
    (root / "data/reference/corporate_actions.csv").write_text("symbol,ex_date\n")
    (root / "data/models/regime").mkdir(parents=True)
    (root / "data/models/regime/NIFTY50.json").write_text("{}")
    (root / "config").mkdir()
    (root / "config/feeds.txt").write_text("A|https://example.invalid/rss\n")
    (root / "data/raw").mkdir(parents=True)
    (root / "data/raw/cache.zip").write_bytes(b"raw")


def test_create_and_restore_roundtrip(tmp_path):
    source = tmp_path / "source"
    make_tree(source)
    archive = create_backup(source, tmp_path / "backup.tar.gz")

    target = tmp_path / "target"
    target.mkdir()
    names = restore_backup(archive, target)

    assert "data/reference/corporate_actions.csv" in names
    assert (target / "data/reference/corporate_actions.csv").exists()
    assert (target / "data/models/regime/NIFTY50.json").exists()
    # Raw archives are excluded unless requested.
    assert not (target / "data/raw/cache.zip").exists()


def test_include_raw_is_opt_in(tmp_path):
    source = tmp_path / "source"
    make_tree(source)
    archive = create_backup(source, tmp_path / "backup.tar.gz", include_raw=True)
    target = tmp_path / "target"
    target.mkdir()
    restore_backup(archive, target)
    assert (target / "data/raw/cache.zip").read_bytes() == b"raw"


def test_restore_rejects_path_traversal_and_links(tmp_path):
    archive = tmp_path / "evil.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo("../outside.txt")
        payload = b"x"
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))

    with pytest.raises(ValueError, match="unsafe archive member"):
        restore_backup(archive, tmp_path / "target")

    link_archive = tmp_path / "link.tar.gz"
    with tarfile.open(link_archive, "w:gz") as tar:
        info = tarfile.TarInfo("data/link")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/passwd"
        tar.addfile(info)

    with pytest.raises(ValueError, match="links are not allowed"):
        with tarfile.open(link_archive, "r:gz") as tar:
            _validate(tar)
