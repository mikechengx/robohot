"""Validate a built edition and export the shared feed and publication status."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from urllib.request import urlopen

PUBLIC = "https://mikechengx.github.io/robohot/"


def due(status, now):
    try:
        updated = datetime.fromisoformat(status["updated"].replace("Z", "+00:00"))
        return not (0 <= (now - updated).total_seconds() < 50 * 60)
    except (KeyError, TypeError, ValueError):
        return True


def publish(source=Path("site"), destination=Path("_site")):
    html = (source / "index.html").read_text(encoding="utf-8")
    match = re.search(r'<script id="rh-data"[^>]*>(.*?)</script>', html, re.S)
    if not match:
        raise ValueError("Built news data is missing")
    data = json.loads(match[1])
    if not isinstance(data.get("items"), list) or not data["items"]:
        raise ValueError("Refusing to publish an empty edition")
    updated = datetime.fromisoformat(data["updated"].replace("Z", "+00:00"))
    age = (datetime.now(timezone.utc) - updated).total_seconds()
    if not 0 <= age <= 30 * 60:
        raise ValueError("Refusing to publish a stale or future-dated edition")
    destination.mkdir(parents=True, exist_ok=True)
    for filename in ("index.html", "knowledge.html"):
        (destination / filename).write_bytes((source / filename).read_bytes())
    (destination / ".nojekyll").touch()
    (destination / "feed.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    status = {
        "updated": data["updated"], "count": len(data["items"]),
        "schedule": "hourly", "repository": "https://github.com/mikechengx/robohot",
        "revision": os.environ.get("GITHUB_SHA", "local"),
        "run_url": f'https://github.com/mikechengx/robohot/actions/runs/{os.environ.get("GITHUB_RUN_ID", "")}',
    }
    (destination / "status.json").write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(status, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        try:
            with urlopen(PUBLIC + "status.json?run=" + os.environ.get("GITHUB_RUN_ID", "local"), timeout=15) as response:
                status = json.load(response)
        except Exception:
            status = {}
        needed = os.environ.get("GITHUB_EVENT_NAME") != "schedule" or due(status, datetime.now(timezone.utc))
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write(f"needed={str(needed).lower()}\n")
        print("Refresh needed" if needed else "Recent edition already published; skipping duplicate crawl")
    else:
        publish()
