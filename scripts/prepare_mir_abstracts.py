"""Fetch just the missing source abstracts for MIR's public arXiv supplement.

This is an explicit network step. The benchmark itself is offline. No library,
settings, citation text, or reading records are used to make requests.
"""

import argparse
import csv
import json
import re
import time
from pathlib import Path
from xml.etree import ElementTree

import httpx


def missing_ids(rows):
    return sorted(
        {
            row["citing_paper_id"]
            for row in rows
            if not row["citing_paper_abstracts"].strip()
            and re.fullmatch(r"[0-9]{4}\.[0-9]{4,5}", row["citing_paper_id"])
        }
    )


def parse_response(raw, requested):
    abstracts = {}
    for entry in ElementTree.fromstring(raw).findall("{*}entry"):
        link = entry.findtext("{*}id", default="")
        key = re.sub(r"v\d+$", "", link.rsplit("/", 1)[-1])
        abstract = " ".join(entry.findtext("{*}summary", default="").split())
        if key in requested and len(abstract) >= 120:
            abstracts[key] = abstract
    return abstracts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.suffix.lower() != ".json":
        parser.error("Choose a new .json file")
    with (args.mir / "augmented_train_chronological.csv").open(
        encoding="utf-8-sig", newline=""
    ) as f:
        keys = missing_ids(csv.DictReader(f))
    if not keys:
        parser.error("No missing arXiv sources in this file")
    data = {}
    with httpx.Client(
        timeout=45, headers={"User-Agent": "PaperAgent-Offline-Research/1.0"}
    ) as client:
        for start in range(0, len(keys), 80):
            if start:
                time.sleep(4)
            part = keys[start : start + 80]
            response = client.get(
                "https://export.arxiv.org/api/query",
                params={"id_list": ",".join(part), "max_results": len(part)},
            )
            response.raise_for_status()
            data.update(parse_response(response.content, part))
            print(f"{len(data)} / {len(keys)}")
    if len(data) != len(keys):
        raise ValueError("Incomplete arXiv response, no cache written")
    with args.output.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, sort_keys=True)


if __name__ == "__main__":
    main()
