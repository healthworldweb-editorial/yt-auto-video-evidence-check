#!/usr/bin/env python3
"""Write out/spec.json for the release backup (machine 6).

Every release before Dec 29 carried spec.json next to video.mp4 and
thumb.jpg. The new chain dropped it. This rebuilds it from the run's own
output so the backup is self-describing: which question, which product,
which video, which run.

Reads out/machine6-run.json (written by make_video.py) and, when present,
the bank row that names this video. Writes out/spec.json. Never fails the
run: on any missing piece it writes what it has and exits 0.
"""
import json
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "out"
REPO = "healthworldweb-editorial/yt-auto-video-evidence-check"


def load(path):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def bank_row(video_id):
    bank = load(ROOT / "content" / "machine6-bank.json")
    rows = (bank.get("items") or bank.get("entries")) if isinstance(bank, dict) else bank
    if not isinstance(rows, list):
        return {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        blob = json.dumps(row)
        if video_id and video_id in blob:
            return row
    return {}


def main():
    run = load(OUT / "machine6-run.json")
    video_id = str(run.get("video_id", "")).strip()
    row = bank_row(video_id)

    spec = {
        "video_id": video_id,
        "url": f"https://youtu.be/{video_id}" if video_id else "",
        "repo": REPO,
        "privacy": "public",
        "run": os.environ.get("GITHUB_RUN_NUMBER", ""),
        "workflow": os.environ.get("GITHUB_WORKFLOW", ""),
        "question": row.get("question") or run.get("question") or "",
        "product": row.get("product") or run.get("product") or "",
        "item_id": row.get("item_id") or row.get("id") or run.get("item_id") or "",
        "title": run.get("title") or row.get("title") or "",
        "affiliate_link": run.get("affiliate_link") or row.get("affiliate_link") or "",
        "commit": os.environ.get("GITHUB_SHA", ""),
    }
    spec = {k: v for k, v in spec.items() if v != ""}

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "spec.json").write_text(json.dumps(spec, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"MACHINE6 SPEC written for {video_id or 'unknown video'} ({len(spec)} fields)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
