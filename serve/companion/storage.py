"""Manage completed recipe downloads, never the surrounding user directories."""

from __future__ import annotations

import hashlib
import os
import re
import stat
import tempfile
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path

from .jobs import Job, JobFailed
from .profiles import Catalog


def space(size: int) -> str:
    for unit, scale in (("GB", 10**9), ("MB", 10**6), ("KB", 1000)):
        if size >= scale:
            return f"{size / scale:.1f} {unit}"
    return f"{size} bytes"


@dataclass(frozen=True)
class File:
    device: int
    inode: int
    size: int
    modified: int
    allocated: int
    digest: str = ""

    def unchanged(self, path: Path) -> bool:
        try:
            return self.read(path, self.digest) == self
        except (OSError, ValueError, RuntimeError):
            return False

    @classmethod
    def read(cls, path: Path, digest: str = "") -> File:
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or path.resolve(strict=True) != path:
            raise ValueError
        return cls(st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_blocks * 512, digest)


def small(path: Path) -> str:
    if File.read(path).size > 4096:
        raise ValueError
    return path.read_text().strip()


def files(folder: Path, item: dict) -> dict[Path, File]:
    """Radiance pins one SHA-256. hf download records a revision and ETag for each local file."""
    stamp = folder / ".download-complete"
    marker = small(stamp)
    pin = item.get("storage_marker") or item["marker"]
    allowed = {pin, *(pin.split("@")[0] + "@" + rev for rev in item.get("previous_revisions", []))}
    if marker not in allowed:
        raise ValueError
    result = {stamp: File.read(stamp)}
    if " " in pin:
        model = folder / item["needs"][0]
        result[model] = File.read(model, pin.split()[1])
        if result[model].size != item["bytes"]:
            raise ValueError
        return result

    cache = folder / ".cache/huggingface/download"
    if cache.resolve(strict=True) != cache:
        raise ValueError
    for info in sorted(cache.rglob("*.metadata")):
        revision, etag, *_ = small(info).splitlines()
        if revision != marker.split("@")[1] or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", etag):
            raise ValueError
        model = folder / info.relative_to(cache).with_suffix("")
        if model.is_relative_to(folder / ".cache") or model == stamp:
            raise ValueError
        result[info] = File.read(info)
        result[model] = File.read(model, etag)
        if result[model].modified > result[stamp].modified:
            raise ValueError
    if any(path not in result for path in folder.rglob("*.safetensors")):
        raise ValueError
    if len(result) == 1 or any(folder / name not in result for name in item["needs"]):
        raise ValueError
    return result


class Library:
    def __init__(self, root: Path, catalog: Catalog):
        self.root = root.resolve()
        self.groups = {}
        self.parts = {}
        for profile in catalog.profiles:
            main = profile["files"][0]["dir"]
            if not os.path.lexists(self.root / main / ".download-complete"):
                continue
            self.groups.setdefault(main, []).append(profile)
            for item in profile["files"]:
                name = item["dir"]
                if name not in self.parts:
                    try:
                        self.parts[name] = files(self.root / name, item)
                    except (OSError, ValueError, RuntimeError):
                        self.parts[name] = {}

    def plan(self, target: str | None) -> dict[Path, File]:
        """Presets sharing a quant are one download. Keep a drafter until its last quant goes."""
        keep = set()
        take = set()
        for group in self.groups.values():
            selected = target is None or any(p.id == target for p in group)
            for item in group[0]["files"]:
                if ("unless_draft" in item or "only_draft" in item) and not os.path.lexists(self.root / item["dir"]):
                    continue  # a complete main-only download with MTP or no drafter
                (take if selected else keep).add(item["dir"])
        if not take or any(not self.parts[name] for name in take - keep):
            return {}
        return {path: file for name in sorted(take - keep) for path, file in self.parts[name].items()}

    def view(self) -> dict:
        rows = []
        for group in self.groups.values():
            profile = group[0]
            plan = self.plan(profile.id)
            rows.append({"id": profile.id, "names": [p.name for p in group],
                         "bytes": sum(f.allocated for f in plan.values()), "managed": bool(plan)})
        return {"downloads": rows, "move_bytes": sum(f.size for f in self.plan(None).values())}


def transfer(job: Job, root: Path, plan: dict[Path, File], destination: Path | None, check, publish) -> None:
    """Check every original and any new copy before committing. A failed copy never removes a source."""
    total = sum(f.size for f in plan.values())
    done = 0
    job.update(phase="moving" if destination else "checking_weights", total_bytes=total, done_bytes=0, message="Checking files")
    copies = {}
    staging = tempfile.TemporaryDirectory(prefix=".rdna4-", dir=destination) if destination else nullcontext()
    with staging as tmp:
        stage = Path(tmp) if tmp else None
        for path, file in plan.items():
            job.check_cancelled()
            if not file.unchanged(path):
                raise JobFailed("A model file changed. Refresh storage and try again.")
            # Git uses a blob header for small files. Large files have a plain SHA-256 ETag.
            digest = hashlib.sha1(f"blob {file.size}\0".encode()) if len(file.digest) == 40 else hashlib.sha256()
            if destination:
                copy = stage / path.relative_to(root)
                copy.parent.mkdir(parents=True, exist_ok=True)
            with path.open("rb") as src, (copy.open("xb") if destination else nullcontext()) as dst:
                while chunk := src.read(8 * 1024**2):
                    job.check_cancelled()
                    digest.update(chunk)
                    if destination:
                        dst.write(chunk)
                    done += len(chunk)
                    if done - job.done_bytes >= 128 * 1024**2 or done == total:
                        job.update(done_bytes=done)
                if destination:
                    dst.flush()
                    os.fsync(dst.fileno())
            if file.digest and file.digest != digest.hexdigest():
                raise JobFailed(f"{path.name} differs from the download. Your files were left in place.")
            if destination:
                with copy.open("rb") as saved:
                    other = hashlib.sha1(f"blob {file.size}\0".encode()) if len(file.digest) == 40 else hashlib.sha256()
                    while chunk := saved.read(8 * 1024**2):
                        job.check_cancelled()
                        other.update(chunk)
                if other.digest() != digest.digest():
                    raise JobFailed("The copy failed verification. Your files were left in place.")
                os.utime(copy, ns=(file.modified, file.modified))
                copies[destination / path.relative_to(root)] = File.read(copy)

        check()
        job.commit()
        if destination:
            # Publish only into an empty directory. A mount point can't be replaced, so use its children.
            if any(p != stage for p in destination.iterdir()):
                raise JobFailed("Choose an empty folder.")
            placed = set()
            try:
                for child in list(stage.iterdir()):
                    child.rename(destination / child.name)
                    placed.add(child.name)
                if any(not expected.unchanged(path) for path, expected in copies.items()):
                    raise JobFailed("A copied file changed. The originals are still in place.")
                publish(destination)
            except Exception:
                # Roll back only unchanged copies we placed, never a folder now open to other writers.
                remove(destination, {path: file for path, file in copies.items()
                                     if path.relative_to(destination).parts[0] in placed and file.unchanged(path)})
                raise
        try:
            remove(root, plan)
        except Exception as exc:
            if destination:
                raise JobFailed(f"Now using {destination}. Some original files could not be removed from {root}.") from exc
            raise


def remove(root: Path, plan: dict[Path, File]) -> None:
    """Keep originals recoverable until the last rename succeeds. Never recursively remove a model folder."""
    holding = Path(tempfile.mkdtemp(prefix=".rdna4-remove-", dir=root))
    moved = {}
    try:
        for path, file in plan.items():
            if not file.unchanged(path):
                raise JobFailed("A file changed during the operation.")
            staged = holding / str(len(moved))
            path.rename(staged)
            moved[path] = staged
            if not file.unchanged(staged):
                raise JobFailed("A file changed during the operation.")
    except Exception:
        for path, staged in moved.items():
            if not os.path.lexists(path):
                staged.rename(path)
        raise
    else:
        for staged in moved.values():
            staged.unlink()
        for parent in sorted({p for path in plan for p in path.parents if p.is_relative_to(root) and p != root}, reverse=True):
            try:
                if parent.resolve() == parent:
                    parent.rmdir()
            except OSError:
                pass  # cache locks, notes and other unrelated files stay in place
    finally:
        if not any(holding.iterdir()):
            holding.rmdir()
