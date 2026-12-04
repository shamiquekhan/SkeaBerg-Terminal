"""Create and restore a reproducible local backup.

The local terminal's state is: reference data (holidays, corporate actions),
versioned regime models, scored news, the committed fundamentals dataset and the
bar store. Raw NSE archives are excluded by default because they are
re-fetchable; include them with ``--include-raw`` when a network-free restore
matters.

Archives are plain ``tar.gz`` files so they can be inspected without this script.
Restore validates every member path and refuses symlinks/hardlinks, so a hostile
archive cannot write outside the repository.
"""

from __future__ import annotations

import argparse
import tarfile
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGETS = (
    "data/reference",
    "data/models",
    "data/fundamentals",
    "data/processed/news",
    "data/sample",
    "config",
    "artifacts",
)
ALLOWED_ROOTS = {"data", "config", "artifacts"}


def _members(root: Path, include_raw: bool) -> list[Path]:
    targets = [root / p for p in DEFAULT_TARGETS]
    if include_raw:
        targets.append(root / "data/raw")
    return [p for p in targets if p.exists()]


def create_backup(
    root: Path | str = REPO_ROOT,
    destination: Path | str | None = None,
    *,
    include_raw: bool = False,
) -> Path:
    root = Path(root)
    if destination is None:
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        destination = root / "artifacts" / "backups" / f"skeaberg-{stamp}.tar.gz"
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)

    with tarfile.open(destination, "w:gz") as tar:
        for path in _members(root, include_raw):
            tar.add(path, arcname=str(path.relative_to(root)))

    return destination


def _validate(tar: tarfile.TarFile) -> None:
    for member in tar.getmembers():
        path = Path(member.name)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError(f"unsafe archive member: {member.name}")
        if not path.parts or path.parts[0] not in ALLOWED_ROOTS:
            raise ValueError(f"archive member outside allowed roots: {member.name}")
        if member.issym() or member.islnk():
            raise ValueError(f"links are not allowed in a backup: {member.name}")


def restore_backup(archive: Path | str, root: Path | str = REPO_ROOT) -> list[str]:
    archive = Path(archive)
    root = Path(root)
    if not archive.exists():
        raise FileNotFoundError(archive)

    with tarfile.open(archive, "r:gz") as tar:
        _validate(tar)
        names = [m.name for m in tar.getmembers()]
        # Python 3.12+ can apply the stdlib data filter; 3.11 cannot. Our own
        # validation already rejects traversal and links.
        kwargs = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
        tar.extractall(root, **kwargs)  # noqa: S202 - validated above
    return names


def main() -> int:
    parser = argparse.ArgumentParser(description="Back up or restore local Skeaberg state")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--create", nargs="?", const="", metavar="PATH")
    group.add_argument("--restore", metavar="PATH")
    parser.add_argument("--include-raw", action="store_true", help="include cached NSE archives")
    args = parser.parse_args()

    if args.restore:
        names = restore_backup(args.restore)
        print(f"restored {len(names)} entries from {args.restore}")
        return 0

    destination = args.create or None
    path = create_backup(destination=destination, include_raw=args.include_raw)
    print(f"backup -> {path} ({path.stat().st_size / 1024 / 1024:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
