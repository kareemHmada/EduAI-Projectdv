"""Download a (public) Google Drive folder, then ingest new/changed files.

This project uses RAG indexing (extract -> chunk -> embed -> vector DB), not LLM
fine-tuning. "Training on files" here means indexing them so the assistant can
retrieve and cite them.

Comparison with existing files is content-based (SHA-256): files already indexed
are SKIPPED; new files are indexed; failed files are retried. Use --force to
re-index everything.

Usage:
  # Public Google Drive folder (requires: pip install gdown)
  python scripts/sync_drive_and_ingest.py --url "https://drive.google.com/drive/folders/<ID>"

  # Local folder (e.g. Google Drive for Desktop synced folder) - no gdown needed
  python scripts/sync_drive_and_ingest.py --root "G:/My Drive/UniversityDocs"

  # See what would happen
  python scripts/sync_drive_and_ingest.py --root "./data" --dry-run

Notes:
- The Drive link must be shared as "Anyone with the link" for download to work.
- Private Drive links cannot be accessed by this script without your own Google auth.
- Run while the API server is stopped/idle.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def download_drive_folder(url: str, dest: Path) -> Path:
    try:
        import gdown  # type: ignore
    except Exception:
        print("ERROR: gdown is required to download from Google Drive.")
        print("Install it with:  pip install gdown")
        print("Or sync the folder locally with Google Drive for Desktop and use --root.")
        raise SystemExit(2)
    dest.mkdir(parents=True, exist_ok=True)
    print(f"Downloading Drive folder to: {dest}")
    # quiet=False shows progress; use_cookies=False works for public folders
    files = gdown.download_folder(url=url, output=str(dest), quiet=False, use_cookies=False, remaining_ok=True)
    if files is None:
        print("ERROR: download failed. Make sure the folder is shared as 'Anyone with the link'.")
        raise SystemExit(2)
    print(f"Downloaded/verified {len(files)} file(s).")
    return dest


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Sync Google Drive folder (or local folder) and ingest into the knowledge base.")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--url", help="Public Google Drive folder URL.")
    src.add_argument("--root", help="Local folder path (e.g. a Google Drive for Desktop synced folder).")
    p.add_argument("--dest", default="data/drive_sync", help="Where to download Drive files (default: data/drive_sync).")
    p.add_argument("--doc-type", default=None, help="Force doc type (regulation/course_specification/...).")
    p.add_argument("--access-level", default="public")
    p.add_argument("--force", action="store_true", help="Re-index even if content already exists.")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)

    if args.url:
        dest = Path(args.dest)
        if not dest.is_absolute():
            dest = ROOT / dest
        root = download_drive_folder(args.url, dest.resolve())
    else:
        root = Path(args.root)
        if not root.is_absolute():
            root = (ROOT / root).resolve()

    cmd = [sys.executable, str(ROOT / "scripts" / "ingest_folder.py"), "--root", str(root), "--access-level", args.access_level]
    if args.doc_type:
        cmd += ["--doc-type", args.doc_type]
    if args.force:
        cmd += ["--force"]
    if args.dry_run:
        cmd += ["--dry-run"]
    print("Running:", " ".join(cmd))
    return subprocess.call(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
