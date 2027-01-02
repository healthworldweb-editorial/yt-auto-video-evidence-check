"""Fixture tests for the machine-6 tkhd geometry gate.

Runs the pure parser and the rule on hand-built boxes, then scans the committed
footage pool. Any failure exits non-zero so a broken gate can never go green.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.machine6_geometry import judge, parse_tkhd_bytes, scan  # noqa: E402

FAILS = []


def check(name, got, want):
    if got != want:
        FAILS.append("%s: got %r want %r" % (name, got, want))


def box(typ, payload):
    return struct.pack(">I", len(payload) + 8) + typ.encode("latin-1") + payload


def tkhd_payload(w, h, rotate90=False):
    if rotate90:
        matrix = (0, 65536, 0, -65536, 0, 0, 0, 0, 1073741824)
    else:
        matrix = (65536, 0, 0, 0, 65536, 0, 0, 0, 1073741824)
    head = bytes([0, 0, 0, 0])                      # version 0 + flags
    head += struct.pack(">IIIII", 0, 0, 1, 0, 0)     # created, modified, track_id, reserved, duration
    head += struct.pack(">IIHHHH", 0, 0, 0, 0, 0, 0)  # reserved, layer, alt, volume, reserved
    head += struct.pack(">9i", *matrix)
    head += struct.pack(">II", int(w * 65536), int(h * 65536))
    return head


def mp4(w, h, rotate90=False):
    ftyp = box("ftyp", b"isom" + struct.pack(">I", 512) + b"isomiso2mp41")
    tkhd = box("tkhd", tkhd_payload(w, h, rotate90))
    return ftyp + box("moov", box("trak", tkhd))


# 1. parser reads the stamp and the rotation
stamp = parse_tkhd_bytes(mp4(1280, 720))
check("parse 1280x720", (stamp["width"], stamp["height"], stamp["rotation"]), (1280.0, 720.0, 0))
stamp_rot = parse_tkhd_bytes(mp4(720, 1280, rotate90=True))
check("parse rotated", (stamp_rot["width"], stamp_rot["height"], stamp_rot["rotation"]), (720.0, 1280.0, 90))
check("no tkhd", parse_tkhd_bytes(box("ftyp", b"isom")), None)

# 2. the rule, case by case
ok, why, _ = judge(parse_tkhd_bytes(mp4(1280, 720)), {"width": 1280, "height": 720, "rotation": 0})
check("720p passes", (ok, why), (True, "ok"))
ok, why, _ = judge(parse_tkhd_bytes(mp4(854, 480)), {"width": 854, "height": 480, "rotation": 0})
check("480p rejected", (ok, why), (False, "stamp<720"))
ok, why, _ = judge(parse_tkhd_bytes(mp4(2560, 1440)), {"width": 2560, "height": 1440, "rotation": 0})
check("1440p passes", (ok, why), (True, "ok"))
ok, why, _ = judge(parse_tkhd_bytes(mp4(1280, 720)), {"width": 1280, "height": 1080, "rotation": 0})
check("wrong stamp rejected", (ok, why), (False, "stamp-mismatch"))
ok, why, _ = judge(parse_tkhd_bytes(mp4(0, 0)), {"width": 1280, "height": 720, "rotation": 0})
check("missing stamp rejected", (ok, why), (False, "stamp-missing"))
ok, why, _ = judge(parse_tkhd_bytes(mp4(1280, 720)), None)
check("no probe rejected", (ok, why), (False, "no-probe"))
ok, why, _ = judge(None, {"width": 1280, "height": 720, "rotation": 0})
check("no tkhd rejected", (ok, why), (False, "no-tkhd"))
ok, why, _ = judge(parse_tkhd_bytes(mp4(720, 1280, rotate90=True)), {"width": 720, "height": 1280, "rotation": 90})
check("rotated portrait passes", (ok, why), (True, "ok"))
ok, why, _ = judge(parse_tkhd_bytes(mp4(480, 640, rotate90=True)), {"width": 480, "height": 640, "rotation": 90})
check("rotated small rejected", (ok, why), (False, "stamp<720"))
ok, why, _ = judge(parse_tkhd_bytes(mp4(1280, 720)), {"width": 1280, "height": 360, "rotation": 0})
check("decoded under 720 rejected", (ok, why), (False, "decoded<720"))

# 3. the committed footage pool
pool = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "content", "clips")
rows = scan([pool])
print("pool: %d clips, %d rejected" % (len(rows), len([r for r in rows if not r["ok"]])))
for r in rows:
    print("  %-12s %-6s %s" % (os.path.basename(r["clip"]), "PASS" if r["ok"] else "REJECT", r["reason"]))
if not rows:
    FAILS.append("pool scan found no clips")

if FAILS:
    print("\nFAIL")
    for f in FAILS:
        print(" -", f)
    sys.exit(1)
print("\nALL PASS (%d checks + %d pool clips)" % (13, len(rows)))
