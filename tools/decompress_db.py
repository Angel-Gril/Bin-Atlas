#!/usr/bin/env python3
"""Restore data/bin.db from the compressed data/bin.db.gz archive."""
from pathlib import Path
import gzip, shutil

ROOT = Path(__file__).resolve().parents[1]
src = ROOT / 'data' / 'bin.db.gz'
dst = ROOT / 'data' / 'bin.db'
if not src.exists():
    raise SystemExit(f'missing {src}')
if dst.exists():
    raise SystemExit(f'{dst} already exists; remove it first to rebuild')
with gzip.open(src, 'rb') as i, open(dst, 'wb') as o:
    shutil.copyfileobj(i, o, 1024 * 1024)
print(f'restored {dst} ({dst.stat().st_size / 1024 / 1024:.1f} MB)')
