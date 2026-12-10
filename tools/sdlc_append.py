#!/usr/bin/env python3
"""Append an entry to the living SDLC documents (THE RULE, one command).

Whenever any new thing happens in the app, run:

    python tools/sdlc_append.py "what changed, one line" \
        [--ref "PR #43 / commit / author"] [--files 01_PRD.md 04_DATABASE_DESIGN.md]

It appends the SAME formatted line (``YYYY-MM-DD · what · ref · files``):

1. to the end of ``SDLC/10_CHANGELOG.md`` (master append-only log), and
2. to the end of every SDLC file listed in ``--files`` (their
   *Change log (append-only)* footers are the last section of each file).

Entries are only ever appended — never edited or deleted. Pure stdlib.
"""
from __future__ import annotations

import argparse
import datetime
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SDLC = ROOT / "SDLC"
MASTER = SDLC / "10_CHANGELOG.md"
ENTRY_RE = re.compile(r"^\d{4}-\d{2}-\d{2} · .+ · .+ · .+$")


def append_entry(path: Path, entry: str, dry_run: bool = False) -> None:
    if not path.is_file():
        raise SystemExit(f"ERROR: {path} does not exist")
    current = path.read_text(encoding="utf-8")
    if not current.endswith("\n"):
        current += "\n"
    if not dry_run:
        path.write_text(current + entry + "\n", encoding="utf-8")
    print(f"{'would append' if dry_run else 'appended'} -> {path.relative_to(ROOT)}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", help="one line describing what changed")
    parser.add_argument("--ref", default="unspecified",
                        help="PR / commit / author (default: unspecified)")
    parser.add_argument("--files", nargs="*", default=[],
                        help="SDLC files touched (e.g. 01_PRD.md 04_DATABASE_DESIGN.md)")
    parser.add_argument("--dry-run", action="store_true", help="print without writing")
    args = parser.parse_args(argv)

    what = " ".join(str(args.what).split())  # collapse whitespace
    if " · " in what:
        raise SystemExit("ERROR: '·' is reserved as the field separator")
    files = []
    for name in args.files:
        p = Path(name)
        if p.is_absolute() or ".." in p.parts:
            raise SystemExit(f"ERROR: file must be a plain SDLC file name: {name}")
        if not (SDLC / p.name).is_file():
            raise SystemExit(f"ERROR: unknown SDLC file: {p.name}")
        files.append(p.name)
    today = datetime.date.today().isoformat()
    entry = f"{today} · {what} · {args.ref} · {', '.join(files) if files else '(no SDLC file listed)'}"
    if not ENTRY_RE.match(entry):
        raise SystemExit(f"ERROR: entry does not match the required format: {entry}")

    append_entry(MASTER, entry, dry_run=args.dry_run)
    for name in files:
        if (SDLC / name).resolve() == MASTER.resolve():
            continue  # master already got the entry above; never double-append
        append_entry(SDLC / name, entry, dry_run=args.dry_run)

    print("\nReviewer checklist:")
    print("  [ ] 10_CHANGELOG.md appended (never edited)")
    print("  [ ] affected SDLC docs updated to match the code")
    print("  [ ] new table / route / env var / module listed in the right doc")
    return 0


if __name__ == "__main__":
    sys.exit(main())
