"""Fetch the EAGLE-I outage archive from Figshare, verifiably.

The article record is queried live rather than hardcoded, so the file ids and
checksums in the manifest are the ones Figshare served at retrieval time. Every
download is verified against the publisher's md5 before it is considered
present; a file that fails verification is deleted rather than kept, because a
truncated 1.2 GB CSV parses fine and silently drops December.

Idempotent: re-running skips files already present and verified.

    python ingest/download.py                 # metadata + all outage years
    python ingest/download.py --years 2023    # one year
    python ingest/download.py --meta-only
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import requests

ARTICLE_ID = 24237376  # EAGLE-I Recorded Electricity Outages 2014-2025
API = f"https://api.figshare.com/v2/articles/{ARTICLE_ID}"

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
MANIFEST = Path(__file__).resolve().parent / "eaglei_manifest.json"

CHUNK = 1 << 20


def fetch_article() -> dict:
    r = requests.get(API, timeout=60)
    r.raise_for_status()
    return r.json()


def md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def download(entry: dict, dest: Path) -> None:
    """Stream to a .part file, verify, then move into place."""
    part = dest.with_suffix(dest.suffix + ".part")
    expect = entry["size"]
    got = 0
    started = time.time()

    with requests.get(entry["download_url"], stream=True, timeout=(30, 300)) as r:
        r.raise_for_status()
        with part.open("wb") as fh:
            for block in r.iter_content(CHUNK):
                fh.write(block)
                got += len(block)
                if got % (64 << 20) < CHUNK:
                    pct = 100 * got / expect if expect else 0
                    rate = got / 1e6 / max(time.time() - started, 1e-9)
                    print(
                        f"    {got/1e6:8.0f} / {expect/1e6:.0f} MB  "
                        f"({pct:4.1f}%)  {rate:5.1f} MB/s",
                        flush=True,
                    )

    if expect and got != expect:
        part.unlink(missing_ok=True)
        raise IOError(f"{dest.name}: expected {expect} bytes, got {got}")

    digest = md5(part)
    if entry.get("supplied_md5") and digest != entry["supplied_md5"]:
        part.unlink(missing_ok=True)
        raise IOError(
            f"{dest.name}: md5 {digest} != published {entry['supplied_md5']}"
        )

    part.replace(dest)
    print(f"    verified md5 {digest}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int, help="outage years to fetch")
    ap.add_argument("--meta-only", action="store_true")
    args = ap.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)

    article = fetch_article()
    files = {f["name"]: f for f in article["files"]}
    print(f"figshare article {ARTICLE_ID} v{article['version']} — {len(files)} files")

    # The three small companions are always fetched: they are the published
    # coverage record this project has to reckon with before claiming anything
    # about missingness.
    wanted = [n for n in ("DQI.csv", "MCC.csv", "coverage_history.csv") if n in files]

    if not args.meta_only:
        years = args.years or list(range(2014, 2026))
        for y in years:
            name = f"eaglei_outages_{y}.csv"
            if name not in files:
                print(f"  ! no file for {y}", file=sys.stderr)
                continue
            wanted.append(name)

    prior = {}
    if MANIFEST.exists():
        prior = json.loads(MANIFEST.read_text()).get("files", {})

    records = {}
    for name in wanted:
        entry = files[name]
        dest = RAW / name
        if dest.exists() and dest.stat().st_size == entry["size"]:
            # Present at the right size still says nothing about content, so a
            # file that has never been checksummed here gets checksummed once.
            if prior.get(name, {}).get("md5_verified"):
                print(f"  = {name} ({entry['size']/1e6:.0f} MB) present, verified")
            else:
                print(f"  = {name} ({entry['size']/1e6:.0f} MB) present, hashing", flush=True)
                digest = md5(dest)
                if entry.get("supplied_md5") and digest != entry["supplied_md5"]:
                    dest.unlink()
                    raise IOError(
                        f"{name}: md5 {digest} != published {entry['supplied_md5']}; deleted"
                    )
                print(f"    verified md5 {digest}", flush=True)
        else:
            print(f"  + {name} ({entry['size']/1e6:.0f} MB)", flush=True)
            download(entry, dest)
        records[name] = {
            "figshare_file_id": entry["id"],
            "size_bytes": entry["size"],
            "md5": entry.get("supplied_md5"),
            "md5_verified": True,
            "download_url": entry["download_url"],
        }

    MANIFEST.write_text(
        json.dumps(
            {
                "article_id": ARTICLE_ID,
                "article_version": article["version"],
                "doi": article.get("doi"),
                "title": article.get("title"),
                "retrieved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "files": records,
            },
            indent=2,
        )
        + "\n"
    )
    print(f"manifest -> {MANIFEST.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
