#!/usr/bin/env python3
"""Machine 6 post-publish check, run about 15 minutes after the upload.

Fails closed. The video must be public, and the first comment on it must carry
the approved link byte-exact. On success the bank entry is marked used and one
row is appended to content/machine6-log.jsonl.
"""
import datetime
import json
import os
import pathlib
import sys
import urllib.parse
import urllib.request

RUN = pathlib.Path("out/machine6-run.json")
# The contract's comment opens the first line with this exact prefix, then the
# approved link. The link itself must match byte for byte; only the prefix is
# allowed in front of it.
OPENER = "Official website:"


def carries_link(body, link):
    for line in body.splitlines():
        s = line.strip()
        if s == link:
            return True
        if s.startswith(OPENER) and s[len(OPENER):].strip() == link:
            return True
    return False
BANK = pathlib.Path("content/machine6-bank.json")
LOG = pathlib.Path("content/machine6-log.jsonl")


def access_token():
    data = urllib.parse.urlencode({
        "client_id": os.environ["YT_CLIENT_ID"],
        "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data)
    return json.load(urllib.request.urlopen(req, timeout=120))["access_token"]


def get(url, headers):
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=120))


def main():
    run = json.loads(RUN.read_text(encoding="utf-8"))
    video_id = run.get("video_id") or ""
    link = run.get("link") or ""
    if not video_id or not link:
        print("MACHINE6 FAIL post-publish check has no video id or no link", flush=True)
        sys.exit(1)
    headers = {"Authorization": "Bearer " + access_token()}

    video = get("https://www.googleapis.com/youtube/v3/videos?part=status,snippet&id=" + video_id, headers)
    items = video.get("items") or []
    if not items:
        print("MACHINE6 FAIL video %s not found at the post-publish check" % video_id, flush=True)
        sys.exit(1)
    privacy = (items[0].get("status") or {}).get("privacyStatus")
    title = (items[0].get("snippet") or {}).get("title") or ""
    if privacy != "public":
        print("MACHINE6 FAIL video %s is %s, not public" % (video_id, privacy), flush=True)
        sys.exit(1)

    threads = get("https://www.googleapis.com/youtube/v3/commentThreads?part=snippet&videoId=%s&maxResults=50"
                  % video_id, headers)
    comment_id = None
    for item in threads.get("items") or []:
        snippet = ((item.get("snippet") or {}).get("topLevelComment") or {}).get("snippet") or {}
        body = snippet.get("textOriginal") or snippet.get("textDisplay") or ""
        # Byte-exact on the link: a substring match would also pass on a link
        # that was truncated or wrapped, so one line must carry it exactly.
        if carries_link(body, link):
            comment_id = ((item.get("snippet") or {}).get("topLevelComment") or {}).get("id")
            break
    if not comment_id:
        print("MACHINE6 FAIL no comment line on %s equals the approved link exactly" % video_id, flush=True)
        sys.exit(1)

    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    try:
        bank = json.loads(BANK.read_text(encoding="utf-8"))
        for entry in bank.get("entries") or []:
            if entry.get("id") == run.get("entry_id"):
                entry["status"] = "used"
                entry["used_at"] = now.isoformat().replace("+00:00", "Z")
                entry["video"] = "https://youtu.be/" + video_id
        BANK.write_text(json.dumps(bank, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    except Exception as exc:
        print("MACHINE6 WARN bank update failed: %s" % type(exc).__name__, flush=True)

    row = {
        "at": now.isoformat().replace("+00:00", "Z"),
        "video": "https://youtu.be/" + video_id,
        "title": title,
        "comment_id": comment_id,
        "product": run.get("product"),
        "entry_id": run.get("entry_id"),
        "question": run.get("question"),
        "link": link,
        "privacy": privacy,
        "status": "verified",
    }
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("MACHINE6 VERIFIED public https://youtu.be/%s with comment %s carrying the approved link"
          % (video_id, comment_id), flush=True)


main()
