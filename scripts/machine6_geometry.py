"""Fail-closed tkhd geometry gate for the machine-6 footage pool.

A clip is rejected when:
  * the tkhd stamp is missing or unreadable,
  * the stamped height is below 720 (after a rotation swap, when one applies),
  * the stamped size disagrees with the decoded frame size,
  * the decoded height itself is below 720,
  * ffprobe cannot read the file.

Anything the parser cannot establish is a reject, never a pass.
"""
import json
import os
import struct
import subprocess
import sys

MIN_HEIGHT = 720


def _boxes(data, start, end):
    i = start
    while i + 8 <= end:
        size = struct.unpack(">I", data[i:i + 4])[0]
        typ = data[i + 4:i + 8].decode("latin-1", "replace")
        hdr = 8
        if size == 1:
            if i + 16 > end:
                return
            size = struct.unpack(">Q", data[i + 8:i + 16])[0]
            hdr = 16
        elif size == 0:
            size = end - i
        if size < hdr or i + size > end:
            return
        yield typ, i + hdr, i + size
        i += size


def _find(data, start, end, path):
    for typ, ps, pe in _boxes(data, start, end):
        if typ == path[0]:
            if len(path) == 1:
                return ps, pe
            hit = _find(data, ps, pe, path[1:])
            if hit:
                return hit
    return None


def parse_tkhd_bytes(data):
    """Return {"width", "height", "rotation"} from the first tkhd box, or None."""
    hit = _find(data, 0, len(data), ["moov", "trak", "tkhd"])
    if not hit:
        return None
    ps, _pe = hit
    if ps + 4 > len(data):
        return None
    version = data[ps]
    if version == 1:
        off = 4 + 8 + 8 + 4 + 4 + 8 + 8 + 2 + 2 + 2 + 2
    else:
        off = 4 + 4 + 4 + 4 + 4 + 4 + 8 + 2 + 2 + 2 + 2
    m = ps + off
    if m + 44 > len(data):
        return None
    matrix = struct.unpack(">9i", data[m:m + 36])
    width = struct.unpack(">I", data[m + 36:m + 40])[0] / 65536.0
    height = struct.unpack(">I", data[m + 40:m + 44])[0] / 65536.0
    rotation = 90 if abs(matrix[0]) < 32768 and abs(matrix[1]) > 32768 else 0
    return {"width": width, "height": height, "rotation": rotation, "matrix": matrix}


def parse_tkhd_file(path):
    with open(path, "rb") as fh:
        return parse_tkhd_bytes(fh.read())


def probe(path):
    """Decoded first video stream: {"width", "height", "rotation"} or None."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height:stream_side_data=rotation", "-of", "json", path],
            capture_output=True, text=True, timeout=120,
        )
        if out.returncode != 0 or not out.stdout.strip():
            return None
        data = json.loads(out.stdout)
        stream = (data.get("streams") or [{}])[0]
        if not stream.get("width") or not stream.get("height"):
            return None
        rotation = 0
        for side in stream.get("side_data_list") or []:
            if "rotation" in side:
                try:
                    rotation = int(side["rotation"]) % 360
                except (TypeError, ValueError):
                    rotation = 0
        return {"width": int(stream["width"]), "height": int(stream["height"]), "rotation": rotation}
    except Exception:
        return None


def judge(stamp, decoded):
    """Apply the rule to a parsed tkhd stamp and a decoded frame size."""
    if stamp is None:
        return False, "no-tkhd", {}
    sw, sh = float(stamp.get("width") or 0), float(stamp.get("height") or 0)
    if sw <= 0 or sh <= 0:
        return False, "stamp-missing", {"stamp": [sw, sh]}
    eff_stamp_h = sw if stamp.get("rotation") == 90 else sh
    detail = {"stamp": [sw, sh], "stamp_rotation": stamp.get("rotation", 0), "effective_stamp_height": eff_stamp_h}
    if eff_stamp_h < MIN_HEIGHT:
        return False, "stamp<720", detail
    if decoded is None:
        return False, "no-probe", detail
    dw, dh = int(decoded["width"]), int(decoded["height"])
    eff_real_h = dw if decoded.get("rotation") in (90, 270) else dh
    detail.update({"decoded": [dw, dh], "decoded_rotation": decoded.get("rotation", 0), "effective_decoded_height": eff_real_h})
    if eff_real_h < MIN_HEIGHT:
        return False, "decoded<720", detail
    if abs(sh - dh) > 0.5 or abs(sw - dw) > 0.5:
        return False, "stamp-mismatch", detail
    return True, "ok", detail


def verdict(path):
    """(ok, reason, detail) for one clip. Unreadable input is a reject."""
    try:
        stamp = parse_tkhd_file(path)
    except Exception as exc:
        return False, "unreadable: %s" % str(exc)[:80], {}
    return judge(stamp, probe(path))


def clips_in(paths):
    found = []
    for p in paths:
        if os.path.isdir(p):
            for name in sorted(os.listdir(p)):
                if name.lower().endswith((".mp4", ".mov", ".m4v")):
                    found.append(os.path.join(p, name))
        elif os.path.exists(p):
            found.append(p)
    return found


def scan(paths):
    rows = []
    for path in clips_in(paths):
        ok, reason, detail = verdict(path)
        rows.append({"clip": path, "ok": ok, "reason": reason, "detail": detail})
    return rows


def main(argv):
    as_json = "--json" in argv
    targets = [a for a in argv if not a.startswith("--")] or ["content/clips"]
    rows = scan(targets)
    if as_json:
        print(json.dumps({"rows": rows, "clips": len(rows), "rejected": [r["clip"] for r in rows if not r["ok"]]}, indent=2))
    else:
        for r in rows:
            d = r["detail"]
            print("%-34s %-6s %-15s stamp=%sx%s decoded=%sx%s" % (
                os.path.basename(r["clip"]), "PASS" if r["ok"] else "REJECT", r["reason"],
                int(d.get("stamp", [0, 0])[0]), int(d.get("stamp", [0, 0])[1]),
                d.get("decoded", ["-", "-"])[0], d.get("decoded", ["-", "-"])[1]))
        bad = [r for r in rows if not r["ok"]]
        print("\nclips=%d pass=%d reject=%d" % (len(rows), len(rows) - len(bad), len(bad)))
        if bad:
            print("rejected:", ", ".join(os.path.basename(r["clip"]) for r in bad))
    return 1 if any(not r["ok"] for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
