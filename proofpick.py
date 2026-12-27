#!/usr/bin/env python3
"""ProofPick RAW — turn proof filenames into a verified handoff for an editor."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

VERSION = "1.0.0"
RAW = frozenset(".3fr .arw .cr2 .cr3 .dng .erf .fff .iiq .mos .mrw .nef .nrw "
                ".orf .pef .raf .raw .rw2 .rwl .sr2 .srf .srw .x3f".split())
PROOF = frozenset(".jpg .jpeg .png .webp .avif .heic .heif .tif .tiff".split())
MANIFEST = "manifest.json"
PENDING = "INCOMPLETE.txt"
CHUNK = 1024 * 1024


class Problem(Exception):
    """An expected input or filesystem problem with a useful next step."""


def key(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def display(value: object) -> str:
    # Paths and error text may contain terminal control sequences.
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in str(value))


def folder(path: Path) -> Path:
    if not path.is_dir():
        raise Problem(f"Expected an existing folder: {path}")
    return path.resolve(strict=True)


def is_link(path: Path) -> bool:
    # Avoid following Windows junctions, including on Python before 3.12.
    return linked(path.lstat())


def linked(info) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def files(root: Path, *, strict: bool = False):
    """Yield regular files deterministically. Never silently skip scan errors."""
    def fail(error):
        raise error

    for current, dirs, names in os.walk(root, onerror=fail, followlinks=False):
        base = Path(current)
        subdirs = set(dirs)
        for name in sorted(dirs + names):
            path = base / name
            info = path.lstat()
            if linked(info):
                if strict:
                    raise Problem(f"Link in pack: {path.relative_to(root)}. Use a clean copy.")
                subdirs.discard(name)
                print(f"SKIP link  {display(path.relative_to(root))}", file=sys.stderr)
            elif name not in subdirs:
                if stat.S_ISREG(info.st_mode):
                    yield path
                elif strict:
                    raise Problem(f"Unexpected special file: {path.relative_to(root)}")
        dirs[:] = sorted(subdirs)


def requests(path: Path) -> list[str]:
    if path.is_dir():
        root = folder(path)
        # Selected JPEGs are often flattened into a single folder.
        picks = [p.relative_to(root).as_posix() for p in files(root)
                 if p.suffix.lower() in PROOF]
    elif path.is_file():
        try:
            with path.open(encoding="utf-8-sig", newline="") as stream:
                picks = [cell.strip() for row in csv.reader(stream, strict=True,
                                                           skipinitialspace=True)
                         for cell in row if cell.strip()]
        except (UnicodeError, csv.Error) as error:
            raise Problem("Save the picks as UTF-8 text or a headerless CSV "
                          "with quoted commas.") from error
    else:
        raise Problem(f"Choose a picks list or a folder of selected proofs: {path}")
    if not picks:
        raise Problem("No picks. Add a proof filename such as DSC_0012.jpg.")
    return picks


@dataclass(frozen=True)
class Asset:
    relative: str
    signature: tuple[int, int, int, int, int]

    @property
    def size(self):
        return self.signature[2]


def signature(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def asset(root: Path, path: Path) -> Asset:
    rel = path.relative_to(root).as_posix()
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not info.st_size:
        raise Problem(f"Empty or unavailable file: {rel}. Check the card copy.")
    if not rel.isprintable() or "\\" in rel:
        raise Problem(f"Rename the file with an unsupported path: {display(rel)}")
    return Asset(rel, signature(info))


class Index:
    def __init__(self, root: Path):
        self.root = root
        self.by_stem = defaultdict(list)
        self.xmp = defaultdict(list)
        for path in files(root):
            ext = path.suffix.lower()
            if ext in RAW:
                self.by_stem[key(path.stem)].append(path)
            elif ext == ".xmp":
                self.xmp[path.parent, key(path.stem)].append(path)

    def label(self, path):
        rel = path.relative_to(self.root).as_posix()
        return rel if "/" in rel else "./" + rel

    def match(self, token: str, suffix: str) -> Path:
        value = token.replace("\\", "/")
        if not value.isprintable() or PureWindowsPath(value).drive:
            raise Problem("Use a relative proof name, for example Card-A/IMG_0042.jpg.")
        scoped = "/" in value
        bits = value.removeprefix("./").split("/")
        if any(part in ("", ".", "..") for part in bits):
            raise Problem("Use a path inside ORIGINALS, without '..' or empty components.")
        name = Path(bits[-1])
        ext = name.suffix.lower()
        if ext and ext not in PROOF | RAW:
            raise Problem("Unknown extension. Use a proof filename or the exact RAW name.")
        stem = name.stem
        if suffix and ext not in RAW:
            if not stem.endswith(suffix) or stem == suffix:
                raise Problem(f"Expected the exact suffix {suffix!r}. Check --suffix.")
            stem = stem[:-len(suffix)]
        candidates = self.by_stem.get(key(stem), [])
        if scoped:
            parent = self.root.joinpath(*bits[:-1])
            candidates = [p for p in candidates if p.parent == parent]
        if ext in RAW:
            candidates = [p for p in candidates if p.suffix.lower() == ext]
        if not candidates:
            raise Problem("No RAW match. Check the full stem, folder case and proof suffix.")
        if len(candidates) > 1:
            choices = " | ".join(self.label(p) for p in candidates)
            raise Problem("Ambiguous. Choose a relative RAW path: " + choices)
        return candidates[0]

    def group(self, photo: Path) -> list[Asset]:
        group = [asset(self.root, photo)]
        for stem in (photo.stem, photo.name):
            matches = self.xmp.get((photo.parent, key(stem)), [])
            if len(matches) > 1:
                raise Problem(f"Multiple XMPs for {stem}. Separate duplicate sidecars.")
            if matches:
                if stem == photo.stem and sum(
                    p.parent == photo.parent for p in self.by_stem[key(stem)]
                ) > 1:
                    raise Problem(f"Shared {stem}.xmp. Separate the RAW variants first.")
                group.append(asset(self.root, matches[0]))
        return group


def plan(root: Path, picks: Path, suffix: str) -> list[Asset]:
    tokens = requests(picks)
    index = Index(root)
    selected = []
    seen = set()
    destinations = set()
    failures = repeats = 0
    for num, token in enumerate(tokens, 1):
        try:
            photo = index.match(token, suffix)
            if photo in seen:
                repeats += 1
                print(f"REPEAT {num:>3}  {display(token)}")
                continue
            group = index.group(photo)
            names = {key(item.relative) for item in group}
            if names & destinations:
                raise Problem("Conflicting output paths or shared XMP. Separate the files.")
            destinations.update(names)
        except Problem as error:
            failures += 1
            print(f"CHECK  {num:>3}  {display(token)}  |  {display(error)}")
        else:
            seen.add(photo)
            selected.extend(group)
            print(f"READY  {num:>3}  {display(group[0].relative)}"
                  + (f"  + {len(group)-1} XMP" if len(group) > 1 else ""))
    print(f"\n{len(seen)} RAW | {len(selected)-len(seen)} XMP | {repeats} repeated | "
          f"{failures} unresolved | {sum(item.size for item in selected):,} bytes")
    if failures:
        raise Problem("Resolve all CHECK lines before packing. Nothing copied.")
    return selected


def digest(stream, output=None):
    checksum = hashlib.sha256()
    while block := stream.read(CHUNK):
        checksum.update(block)
        if output is not None:
            output.write(block)
    return checksum.hexdigest()


def copy_one(root: Path, target: Path, item: Asset) -> dict:
    src = root / item.relative
    dst = target / "photos" / item.relative
    dst.parent.mkdir(parents=True, exist_ok=True)
    changed = Problem(f"Source changed: {item.relative}. Stop edits and rerun in a new folder.")
    if src.resolve(strict=True) != src or signature(src.lstat()) != item.signature:
        raise changed
    with src.open("rb") as source, dst.open("xb") as output:
        if signature(os.fstat(source.fileno())) != item.signature:
            raise changed
        checksum = digest(source, output)
        if signature(os.fstat(source.fileno())) != item.signature:
            raise changed
    if signature(src.lstat()) != item.signature or dst.stat().st_size != item.size:
        raise changed
    os.utime(dst, ns=(dst.stat().st_atime_ns, item.signature[3]))
    return {"path": item.relative, "bytes": item.size, "sha256": checksum}


def verify_photos(target: Path, records: list) -> None:
    photos = target / "photos"
    if not photos.is_dir() or is_link(photos):
        raise Problem("Missing or linked photos folder. Restore the complete pack.")
    # Only open files found by walking the local tree, never paths from JSON.
    present = {p.relative_to(photos).as_posix(): p for p in files(photos, strict=True)}
    if not isinstance(records, list) or not records:
        raise Problem("Missing manifest entries. Restore manifest.json.")
    bad = 0
    visited = set()
    for entry in records:
        if (not isinstance(entry, dict) or not isinstance(entry.get("path"), str)
                or entry["path"] in visited or type(entry.get("bytes")) is not int
                or entry["bytes"] <= 0 or not isinstance(entry.get("sha256"), str)
                or not re.fullmatch("[0-9a-f]{64}", entry["sha256"])):
            raise Problem("Invalid or repeated manifest entry. Restore manifest.json.")
        name = entry["path"]
        visited.add(name)
        path = present.pop(name, None)
        if path is None:
            print(f"MISSING  {display(name)}")
        elif path.stat().st_size != entry["bytes"]:
            print(f"SIZE     {display(name)}")
        else:
            with path.open("rb") as stream:
                if digest(stream) == entry["sha256"]:
                    continue
            print(f"CHANGED  {display(name)}")
        bad += 1
    for extra in present:
        print(f"EXTRA    {display(extra)}")
    if bad or present:
        raise Problem(f"{bad + len(present)} differences. Check the transfer or repack.")


def verify(target: Path) -> None:
    root = folder(target)
    manifest = root / MANIFEST
    if os.path.lexists(root / PENDING):
        raise Problem("Incomplete pack. Repack to a fresh folder.")
    if not manifest.is_file() or is_link(manifest):
        raise Problem("Choose the pack folder containing manifest.json and photos/.")
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (ValueError, RecursionError) as error:
        raise Problem("Unreadable manifest.json. Restore it from the original pack.") from error
    if not isinstance(data, dict) or data.get("format") != "proofpick-1":
        raise Problem("Expected a ProofPick v1 manifest.")
    verify_photos(root, data.get("files"))
    print(f"VERIFIED  {len(data['files'])} files match manifest.json.")


def fresh(path: Path) -> Path:
    if os.path.lexists(path):
        raise Problem(f"Destination exists: {path}. Choose a new folder name.")
    return folder(path.parent) / path.name


def pack(root: Path, picks: Path, dest: Path, suffix: str) -> None:
    target = fresh(dest)
    if target.is_relative_to(root) or (picks.is_dir() and target.is_relative_to(folder(picks))):
        raise Problem("Choose a destination outside the originals and proof folders.")
    chosen = plan(root, picks, suffix)
    if sum(item.size for item in chosen) > shutil.disk_usage(target.parent).free:
        raise Problem("Insufficient free space. Choose another drive. Nothing copied.")
    target.mkdir(mode=0o700)
    pending = target / PENDING
    with pending.open("x", encoding="utf-8") as stream:
        stream.write("This handoff did not finish. Repack to a new folder.\n")
    try:
        records = []
        for i, item in enumerate(chosen, 1):
            print(f"COPY {i}/{len(chosen)}  {display(item.relative)}", flush=True)
            records.append(copy_one(root, target, item))
        print("Checking copied bytes...", flush=True)
        verify_photos(target, records)
        with (target / MANIFEST).open("x", encoding="utf-8") as stream:
            json.dump({"format": "proofpick-1", "files": records}, stream,
                      ensure_ascii=False, indent=2)
            stream.write("\n")
        pending.unlink()
    except (OSError, Problem, KeyboardInterrupt):
        print(f"INCOMPLETE  Do not deliver {display(target)}. Retry with a new name.",
              file=sys.stderr)
        raise
    print(f"VERIFIED  {len(records)} files. Deliver the entire {display(target.name)} folder.")


def demo(path: Path):
    dest = fresh(path)
    dest.mkdir(mode=0o700)
    for name, body in {
        "cards/A/DSC_0042.ARW": "Test stand-in, frame A42",
        "cards/A/DSC_0042.xmp": "<example>Mock edits</example>",
        "cards/B/DSC_0042.NEF": "Test stand-in, frame B42",
        "cards/B/மாலை_07.CR3": "Test stand-in, evening",
        "review.txt": "DSC_0042.jpg, மாலை_07.jpg, மாலை_07.JPG",
        "approved-b.txt": "B/DSC_0042.jpg\nமாலை_07.jpg\nமாலை_07.JPG",
        "approved.txt": "A/DSC_0042.jpg\nமாலை_07.jpg\nமாலை_07.JPG",
    }.items():
        file = dest / name
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(body + "\n")
    print("Created text placeholders, not viewable photos. Inside the demo folder, "
          "use cards with review.txt to see a conflict or approved.txt to pack.")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="ProofPick RAW • Match JPEG picks to RAW originals and XMP sidecars.",
        epilog="Start with: python proofpick.py demo practice")
    parser.add_argument("--version", action="version", version=f"ProofPick RAW {VERSION}")
    commands = parser.add_subparsers(dest="action", required=True)
    for name, summary in [("plan", "preview matches without writing files"),
                          ("pack", "copy all resolved picks and verify the handoff")]:
        cmd = commands.add_parser(name, help=summary, description=summary)
        cmd.add_argument("originals", type=Path, help="root folder with camera originals")
        cmd.add_argument("picks", type=Path, help="UTF-8 list, headerless CSV or proof folder")
        if name == "pack":
            cmd.add_argument("destination", type=Path, help="new folder outside the inputs")
        cmd.add_argument("--suffix", default="", help="exact proof suffix, e.g. --suffix=-web")
    commands.add_parser("verify", help="check a delivered pack").add_argument("pack", type=Path)
    commands.add_parser("demo", help="create practice data").add_argument("destination", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == "demo":
            demo(args.destination)
        elif args.action == "verify":
            verify(args.pack)
        elif args.action == "plan":
            plan(folder(args.originals), args.picks, args.suffix)
            print("Preview only. No files written.")
        else:
            pack(folder(args.originals), args.picks, args.destination, args.suffix)
    except (OSError, Problem, RuntimeError, ValueError) as error:
        sys.stdout.flush()
        print(f"ERROR  {display(error)}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Cancelled.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    for channel in (sys.stdout, sys.stderr):
        if hasattr(channel, "reconfigure"):
            channel.reconfigure(errors="backslashreplace")
    sys.exit(main())
