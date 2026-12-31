#!/usr/bin/env python3
"""Machine 6 description rule (contract term 5, restated by Nour 2026-12-31).

The approved affiliate link appears in the first comment only, never in the
description. The description carries the disclosure as its LAST line and no link.
"""
import json


def disclosure(path="content/machine6-links.json"):
    data = json.load(open(path, encoding="utf-8"))
    text = str(data.get("disclosure") or "").strip()
    if not text:
        raise ValueError("no disclosure in %s" % path)
    if "http" in text.lower():
        raise ValueError("the description disclosure carries a link")
    return text


def add_disclosure(desc, path="content/machine6-links.json"):
    """desc with the disclosure appended as its last line."""
    return str(desc).rstrip() + "\n\n" + disclosure(path)
