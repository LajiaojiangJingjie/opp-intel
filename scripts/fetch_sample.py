"""Pull a small, real sample out of the public Amazon Reviews 2023 file.

The full category files are gigabytes (the Electronics file is 6.5 GB compressed,
roughly 25-30 GB of JSON once expanded). A gzip stream can be decompressed
incrementally, so this script reads only the first few megabytes, keeps the first
N usable reviews, and closes the connection. Same data as a full download,
roughly 0.5% of the bandwidth.

    python scripts/fetch_sample.py --category Electronics --limit 1200

The file it writes is the original Amazon format; ``oppintel.collect`` detects it
automatically, so nothing else needs to change.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
import zlib
from pathlib import Path

BASE = (
    "https://mcauleylab.ucsd.edu/public_datasets/data/amazon_2023/raw/"
    "review_categories/{category}.jsonl.gz"
)


def fetch(category: str, limit: int, max_bytes: int, min_chars: int, out: Path) -> int:
    url = BASE.format(category=category)
    out.parent.mkdir(parents=True, exist_ok=True)

    decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
    buffer = b""
    kept = 0
    downloaded = 0

    print(f"[fetch] {url}")
    print(f"[fetch] target {limit} reviews, byte cap {max_bytes / 1e6:.0f} MB")

    with urllib.request.urlopen(url, timeout=60) as response, out.open("w", encoding="utf-8") as handle:
        while kept < limit and downloaded < max_bytes:
            chunk = response.read(1 << 16)
            if not chunk:
                break
            downloaded += len(chunk)
            try:
                buffer += decompressor.decompress(chunk)
            except zlib.error as exc:
                print(f"[fetch] decompression stopped: {exc}", file=sys.stderr)
                break

            while b"\n" in buffer and kept < limit:
                raw_line, buffer = buffer.split(b"\n", 1)
                raw_line = raw_line.strip()
                if not raw_line:
                    continue
                try:
                    record = json.loads(raw_line)
                except json.JSONDecodeError:
                    continue

                text = (record.get("text") or "").strip()
                if len(text) < min_chars:
                    continue  # "works great" reviews carry no signal and waste label budget

                handle.write(raw_line.decode("utf-8") + "\n")
                kept += 1
                if kept % 250 == 0:
                    print(f"  {kept} reviews  ({downloaded / 1e6:.1f} MB downloaded)", flush=True)

            if decompressor.eof:
                break

    print(f"[fetch] wrote {kept} reviews to {out} ({downloaded / 1e6:.1f} MB downloaded)")
    if kept < limit:
        print("[fetch] stopped early: end of stream or byte cap reached")
    return kept


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--category", default="Electronics")
    parser.add_argument("--limit", type=int, default=1200)
    parser.add_argument("--max-bytes", type=int, default=30_000_000)
    parser.add_argument("--min-chars", type=int, default=80)
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    out = Path(args.out) if args.out else Path("data/raw") / f"{args.category.lower()}_sample.jsonl"
    kept = fetch(args.category, args.limit, args.max_bytes, args.min_chars, out)
    return 0 if kept else 1


if __name__ == "__main__":
    raise SystemExit(main())
