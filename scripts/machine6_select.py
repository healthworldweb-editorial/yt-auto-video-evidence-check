#!/usr/bin/env python3
"""Machine 6 select step.

Picks the next pending weight-loss question whose product has an exact saved
approved link, and prepares a one-topic content/topics.json for make_video.py.
Halts green (exit 0) with a literal MACHINE6 HALT line whenever something it
cannot back with an approved link is missing, so nothing is generated or
uploaded without one.
"""
import datetime
import json
import os
import re
import pathlib
import shutil
import sys

BANK = pathlib.Path("content/machine6-bank.json")
LINKS = pathlib.Path("content/machine6-links.json")
TOPICS = pathlib.Path("content/topics.json")
BACKUP = pathlib.Path("content/topics.json.machine6-backup")
RUN = pathlib.Path("out/machine6-run.json")
HALT = pathlib.Path("out/machine6-halt.txt")
TODAY = pathlib.Path("out-today-titles.txt")
LOG = pathlib.Path("content/machine6-log.jsonl")
RECENT = pathlib.Path("out-recent-titles.txt")
DEPOSIT = pathlib.Path("content/machine6-deposit.json")
RECENT_WINDOW_HOURS = 24

# Belt and braces on top of the bank's own fits flag: these shapes ask for a
# health outcome or an ingredient amount we cannot back without a label panel.
BANNED = (
    "side effect", "side-effect", "ingredient", "work for", "does it work",
    "effective", "efficacy", "results", "cure", "treat", "lower your",
    "blood sugar", "weight loss", "lose weight", "scam", "legit",
)


# The machine 6 bank rows are search keywords ("lose belly fat", "best keto
# desserts"), and the question becomes the published title. A bare keyword is
# not a title, and one fixed template for every row reads like a machine. Each
# frame below keeps the row's own subject and adds the honest angle the video
# actually takes: the label and the written terms, never a health promise.
FRAMES = (
    ("how to ", "How to %s: what the label and the terms must show"),
    ("how do ", "How do %s: what the label and the terms must show"),
    ("why ", "Why %s: the label and the written terms first"),
    ("best ", "Best %s? Judge the label and the terms, not the headline"),
    ("is ", "%s: what the label and the terms actually show"),
)


def _title_case(text):
    return " ".join(w if w.isupper() else w[:1].upper() + w[1:] for w in text.split())


def editorial_title(question):
    """A plain buyer question that names what the video answers."""
    text = " ".join(str(question or "").split())
    if not text:
        return text
    low = text.lower()
    if text.endswith("?"):
        return text[:100]
    if low.startswith("what "):
        return ("%s: what the label and the terms actually show" % _title_case(text))[:100]
    for lead, frame in FRAMES:
        if low.startswith(lead):
            rest = text[len(lead):].strip()
            if rest:
                return (frame % rest)[:100]
    if " vs " in low or " versus " in low:
        parts = re.split(r"\s+(?:vs\.?|versus)\s+", text, maxsplit=1, flags=re.I)
        if len(parts) == 2:
            return ("%s vs %s: which one the label and the terms support"
                    % (_title_case(parts[0].strip()), _title_case(parts[1].strip())))[:100]
    if "price" in low or "cost" in low or "cheap" in low:
        return ("What %s includes before you pay" % text)[:100]
    if "recipe" in low or "recipes" in low:
        return ("%s: what the ingredient list and the written terms must show"
                % _title_case(text))[:100]
    if "meal plan" in low or "diet" in low:
        return ("%s: what to check in the plan before you buy" % _title_case(text))[:100]
    return ("%s: what the label and the terms must show before you pay"
            % _title_case(text))[:100]


def _norm(text):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(text).lower()).split())


def fits_limit(entry):
    if entry.get("fits") is not True:
        return False, str(entry.get("fit_reason") or "not marked as fitting the label-and-terms limit")
    question = str(entry.get("question") or "").lower()
    for word in BANNED:
        if word in question:
            return False, "question asks for a health outcome or an amount (%r)" % word
    return True, ""


def published_recent_products(now=None, window_hours=RECENT_WINDOW_HOURS):
    """Product keys published inside the rolling window, from the committed log.

    Two rules, both learned the hard way. Titles are editorial and never contain
    the product name, so matching a product against today's titles can never
    enforce a repeat rule. And a per-UTC-day rule lets the same product publish
    twice in 24 hours across midnight (Keyslim Drops did exactly that on
    2026-12-30). So this reads the publish log and compares real timestamps
    against a rolling window, not calendar days. A row with no product key and a
    parseable timestamp inside the window cannot be attributed, so it sets
    unknown and the caller halts rather than risk a repeat.
    """
    now = now or datetime.datetime.now(datetime.timezone.utc)
    cutoff = now - datetime.timedelta(hours=window_hours)
    out = set()
    unknown = False
    try:
        lines = LOG.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out, False
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        stamp = str(rec.get("at") or "").strip()
        try:
            when = datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        except ValueError:
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=datetime.timezone.utc)
        if when < cutoff:
            continue
        found = False
        for key in ("product", "product_key"):
            value = str(rec.get(key) or "").strip().lower()
            if value:
                out.add(value)
                found = True
        if not found:
            unknown = True
    return out, unknown


def load_deposit():
    """The deposited trial package, if one is present. Never raises."""
    try:
        raw = json.loads(DEPOSIT.read_text(encoding="utf-8"))
    except OSError:
        return None, "no deposited package"
    except ValueError as exc:
        return None, "deposited package unreadable (%s)" % type(exc).__name__
    if not isinstance(raw, dict):
        return None, "deposited package is not an object"
    product = str(raw.get("product") or "").strip()
    question = str(raw.get("question") or "").strip()
    if not product or not question:
        return None, "deposited package lacks product or question"
    return raw, ""


def set_run(value):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("run=%s\n" % value)


def halt(msg):
    line = "MACHINE6 HALT " + msg
    print(line, flush=True)
    try:
        HALT.parent.mkdir(parents=True, exist_ok=True)
        HALT.write_text(line + "\n", encoding="utf-8")
    except OSError:
        pass
    set_run("no")
    sys.exit(0)


def main():
    try:
        bank = json.loads(BANK.read_text(encoding="utf-8"))
    except Exception as exc:
        halt("no weight-loss bank: %s unreadable (%s)" % (BANK, type(exc).__name__))
    pending = [e for e in (bank.get("entries") or []) if str(e.get("status", "pending")) == "pending"]
    if not pending:
        halt("weight-loss bank has no pending question")

    try:
        links = json.loads(LINKS.read_text(encoding="utf-8"))
    except Exception as exc:
        halt("no approved-links file: %s unreadable (%s)" % (LINKS, type(exc).__name__))
    products = links.get("products") or {}

    privacy = os.environ.get("PRIVACY", "").strip().lower()
    if privacy != "public":
        halt("PRIVACY is %r, but the contract says the video publishes public at once" % privacy)

    try:
        today = [t.lower() for t in TODAY.read_text(encoding="utf-8").splitlines() if t.strip()]
    except OSError:
        today = []
    try:
        recent = [t for t in RECENT.read_text(encoding="utf-8").splitlines() if t.strip()]
    except OSError:
        recent = []

    recent_products, unknown_recent = published_recent_products()
    if unknown_recent:
        halt("the publish log has a row inside the last 24h with no product key; fail closed rather than risk a repeat")
    blocked = []
    chosen = None

    # A deposited trial package decides product and question first; the bank
    # is the fallback and only runs when the deposit is absent or invalid.
    deposit, why = load_deposit()
    if deposit:
        product = str(deposit.get("product") or "").strip()
        record = products.get(product) or {}
        link = str(record.get("link") or deposit.get("link") or "").strip()
        probe = {"question": deposit.get("question")}
        allowed, reason = fits_limit(probe)
        if not link:
            blocked.append("deposit: no approved saved link for %s" % product)
        elif not allowed:
            blocked.append("deposit: %s is outside the label-and-terms limit (%s)" % (product, reason))
        elif product.strip().lower() in recent_products:
            blocked.append("deposit: %s already published inside the last 24h" % product)
        else:
            chosen = {"id": deposit.get("entry_id") or "deposit",
                      "product": product,
                      "question": str(deposit.get("question") or "").strip(),
                      "keyword": str(deposit.get("question") or "").strip(),
                      "status": "pending",
                      "deposited": True}
            chosen["_product"] = product
            chosen["_display"] = str(record.get("display_name") or product)
            chosen["_link"] = link
            chosen["_showcase"] = str(record.get("showcase") or links.get("showcase") or "").strip()
            chosen["_related"] = str(record.get("related_article") or "").strip()
            chosen["_disclosure"] = str(links.get("disclosure") or "").strip()
            print("MACHINE6 DEPOSIT the deposited package controls this run: %s / %s"
                  % (product, chosen["question"]))
    if chosen is None:
        pass
    for entry in ([] if chosen is not None else pending):
        product = str(entry.get("product") or "").strip()
        record = products.get(product) or {}
        link = str(record.get("link") or "").strip()
        allowed, why = fits_limit(entry)
        if not allowed:
            blocked.append("%s: outside the label-and-terms limit (%s)" % (entry.get("id"), why))
            continue
        if not link:
            blocked.append("%s: no approved saved link for %s" % (entry.get("id"), product))
            continue
        if product and product.strip().lower() in recent_products:
            blocked.append("%s: %s already published inside the last 24h (publish log)" % (entry.get("id"), product))
            continue
        if product and any(product.lower() in title for title in today):
            blocked.append("%s: %s named in a title published today" % (entry.get("id"), product))
            continue
        question_key = _norm(entry.get("question") or "")[:60]
        if question_key and any(question_key in _norm(title) for title in recent):
            blocked.append("%s: question already on the channel (%s)" % (entry.get("id"), question_key[:40]))
            continue
        chosen = dict(entry)
        chosen["_product"] = product
        chosen["_display"] = str(record.get("display_name") or product)
        chosen["_link"] = link
        chosen["_showcase"] = str(record.get("showcase") or links.get("showcase") or "").strip()
        chosen["_related"] = str(record.get("related_article") or "").strip()
        chosen["_disclosure"] = str(links.get("disclosure") or "").strip()
        break

    if chosen is None:
        reasons = sorted(set(blocked))
        shown = "; ".join(reasons[:8])
        if len(reasons) > 8:
            shown += "; ... and %d more" % (len(reasons) - 8)
        halt("nothing publishable: " + shown)

    TOPICS.parent.mkdir(parents=True, exist_ok=True)
    if TOPICS.exists() and not BACKUP.exists():
        shutil.copyfile(TOPICS, BACKUP)
    topics = {
        "channel": "Evidence Check Editorial",
        "rules": (
            "One product question video. Calm, plain, honest. No medical claims, no "
            "ingredient-amount claims, no invented stats, prices or brand claims. No Shorts. "
            "No links in the description: the approved link goes in the first comment only."
        ),
        "topics": [
            {
                "id": chosen.get("id"),
                "title": editorial_title(chosen["question"]),
                "status": "pending",
                "links": False,
            }
        ],
    }
    TOPICS.write_text(json.dumps(topics, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    RUN.parent.mkdir(parents=True, exist_ok=True)
    run = {
        "entry_id": chosen.get("id"),
        "question": chosen["question"],
        "product": chosen["_display"],
        "product_key": chosen["_product"],
        "link": chosen["_link"],
        "showcase": chosen["_showcase"],
        "related_article": chosen["_related"],
        "disclosure": chosen["_disclosure"],
        "keyword": chosen.get("keyword"),
        "volume": chosen.get("volume"),
        "started_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    }
    RUN.write_text(json.dumps(run, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("MACHINE6 SELECTED %s %s: %s" % (run["entry_id"], run["product"], run["question"]), flush=True)
    set_run("yes")


main()

