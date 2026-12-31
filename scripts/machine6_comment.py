#!/usr/bin/env python3
"""Machine 6 comment step.

Posts the first comment in the contract order:
  1. the approved link, alone and verbatim,
  2. the showcase,
  3. the related article (only when one exists),
  4. the disclosure last.
The description carries the disclosure as its last line and no link. A comment that cannot be posted is fatal:
the video is set private and the step exits non-zero with a literal FAIL line.
"""
import json
import os
import pathlib
import sys
import urllib.parse
import urllib.request

RUN = pathlib.Path("out/machine6-run.json")
OUT = pathlib.Path("out/machine6-comment.json")


def access_token():
    data = urllib.parse.urlencode({
        "client_id": os.environ["YT_CLIENT_ID"],
        "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data)
    return json.load(urllib.request.urlopen(req, timeout=120))["access_token"]


def api(url, body, headers, method="POST"):
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        method=method,
        headers=dict(headers, **{"Content-Type": "application/json"}),
    )
    return json.load(urllib.request.urlopen(req, timeout=120))


def comment_text(run):
    """The comment, in contract order (term 5, restated by Nour 2026-12-31).

    1. the approved link ALONE and verbatim - no label, no prefix, no wrapping,
    2. the showcase line,
    3. the related article, only when one exists,
    4. the disclosure, last.
    """
    link = (run.get("link") or "").strip()
    if not link:
        raise ValueError("no approved link: contract term 5 says no link means no publish")
    parts = [link]
    if run.get("showcase"):
        parts.append("See our full showcase of the products we cover here:\n" + run["showcase"])
    if run.get("related_article"):
        parts.append("Read our related article:\n" + run["related_article"])
    disclosure = run.get("disclosure") or (
        "This is an affiliate link: we earn a commission if you buy through it, "
        "at no extra cost to you. Not medical advice."
    )
    parts.append(disclosure)
    return "\n\n".join(parts)


def fail(msg, video_id, headers):
    print("MACHINE6 FAIL " + msg, flush=True)
    try:
        api("https://www.googleapis.com/youtube/v3/videos?part=status",
            {"id": video_id, "status": {"privacyStatus": "private"}},
            headers, method="PUT")
        print("MACHINE6 video %s set private after the failure" % video_id, flush=True)
    except Exception as exc:
        print("MACHINE6 could not set %s private: %s" % (video_id, type(exc).__name__), flush=True)
    sys.exit(1)


def main():
    run = json.loads(RUN.read_text(encoding="utf-8"))
    video_id = run.get("video_id") or ""
    if not video_id:
        fail("no video id to comment on", video_id, {})
    headers = {"Authorization": "Bearer " + access_token()}
    text = comment_text(run)

    try:
        api("https://www.googleapis.com/youtube/v3/videos?part=paidProductPlacementDetails",
            {"id": video_id, "paidProductPlacementDetails": {"hasPaidProductPlacement": True}},
            headers, method="PUT")
        print("MACHINE6 paid-promotion box set", flush=True)
    except Exception as exc:
        print("MACHINE6 paid-promotion box not set (%s); continuing" % type(exc).__name__, flush=True)

    try:
        result = api("https://www.googleapis.com/youtube/v3/commentThreads?part=snippet",
                     {"snippet": {"videoId": video_id,
                                  "topLevelComment": {"snippet": {"textOriginal": text}}}},
                     headers)
    except Exception as exc:
        fail("comment not posted on %s: %s: %s" % (video_id, type(exc).__name__, exc), video_id, headers)

    comment_id = ((result.get("snippet") or {}).get("topLevelComment") or {}).get("id") or ""
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"video_id": video_id, "comment_id": comment_id, "comment_text": text},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("MACHINE6 COMMENT POSTED %s on https://youtu.be/%s" % (comment_id, video_id), flush=True)


if __name__ == "__main__":
    main()
