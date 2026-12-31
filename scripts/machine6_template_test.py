#!/usr/bin/env python3
"""Dry test for the machine 6 comment and description templates.

Renders both from the real content/machine6-links.json and checks the contract
order (term 5, restated by Nour 2026-12-31). No network, no upload, no comment:
this is the test that runs before any publish.

    python3 scripts/machine6_template_test.py
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from machine6_comment import comment_text          # noqa: E402
from machine6_description import add_disclosure, disclosure  # noqa: E402

LINKS = ROOT / "content" / "machine6-links.json"
fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((" :: " + detail) if detail and not cond else ""))
    if not cond:
        fails.append(name)


links = json.loads(LINKS.read_text(encoding="utf-8"))
showcase = links["showcase"]
disc = disclosure(str(LINKS))

# Case A: the product with no related article.
link_a = links["products"]["The Smoothie Diet"]["link"]
text_a = comment_text({"link": link_a, "showcase": showcase, "related_article": "", "disclosure": disc})
lines_a = text_a.split("\n\n")
print("\n--- case A: The Smoothie Diet ---\n" + text_a + "\n")
check("A first line is the link alone", lines_a[0] == link_a, repr(lines_a[0]))
check("A no 'Official website' prefix", "Official website" not in text_a)
check("A second block is the showcase", lines_a[1].endswith(showcase))
check("A last block is the disclosure", lines_a[-1] == disc)
check("A no article block", "related article" not in text_a.lower())
check("A exactly three blocks", len(lines_a) == 3, str(len(lines_a)))

# Case B: a product that carries a related article.
prod_b = next((k, v) for k, v in links["products"].items()
              if v.get("link") and v.get("related_article"))
if prod_b:
    name_b, meta_b = prod_b
    text_b = comment_text({"link": meta_b["link"], "showcase": showcase,
                           "related_article": meta_b["related_article"], "disclosure": disc})
    lines_b = text_b.split("\n\n")
    print("--- case B: %s ---\n%s\n" % (name_b, text_b))
    check("B first line is the link alone", lines_b[0] == meta_b["link"])
    check("B article comes after the showcase", lines_b[2].endswith(meta_b["related_article"]))
    check("B last block is the disclosure", lines_b[-1] == disc)
    check("B four blocks", len(lines_b) == 4, str(len(lines_b)))
else:
    print("SKIP case B: no product currently carries both a link and a related article")

# Case C: no link must refuse, not publish a comment without one.
try:
    comment_text({"link": "", "showcase": showcase, "disclosure": disc})
    check("C empty link refused", False, "no exception raised")
except ValueError as exc:
    check("C empty link refused", True)
    print("   refused with: %s" % exc)

# Description: base text, then the disclosure last, and no link anywhere in it.
base = "Three short lines of description.\n\nEducational only, not medical advice."
desc = add_disclosure(base, str(LINKS))
print("\n--- description ---\n" + desc + "\n")
check("D description ends with the disclosure", desc.rstrip().endswith(disc))
check("D description carries no link", "http" not in desc.lower())
check("D base text preserved", desc.startswith(base))

print("\nRESULT: %d checks, %d failed" % (4 + (4 if prod_b else 0) + 2 + 3, len(fails)))
if fails:
    print("FAILED: " + ", ".join(fails))
    sys.exit(1)
print("ALL PASS")
