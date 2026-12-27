"""Check every cited quote in a notes or report file against its source. Any model can run it.

A finding is checkable when its line has a source (URL or local file path) and an exact
quote in double quotes, as the notes template asks:
  - <claim> | <URL or file> | "<exact words from the source>" | <date> | <type> | <status>

List claims have their own two shapes, one line per name, so they can't be faked:
  - On list: <name as the list writes it> | <list URL or file> | "<that name's own entry>"
  - Not on list: <name> | <list URL or file> | not:"<name as the list would write it>"
"On list" passes only if the entry is in the list AND the name is inside the quote.
"Not on list" passes only if the quoted words do NOT appear anywhere in the list.

For each one this opens the source (web pages through fetch.py, so blocked sites are
handled; local PDFs, HTML and text files directly) and looks for the quote, ignoring
case, accents and line breaks.
  found      the quote is in the source
  absent     a not:"..." quote is really not in the source (good)
  PRESENT    a not:"..." quote IS in the source: the "not on list" claim is wrong
  MISMATCH   an "On list" line whose quote doesn't contain the name: it proves nothing
  partial    most of a long quote is there: reopen and copy it exactly
  NOT FOUND  the source doesn't say it: fix the claim or drop it
  can't open blocked, error page or no text: don't cite it as read
  no quote   a finding with a source and no quote: add the exact words

Usage:
  python -I verify_quotes.py NOTES_OR_REPORT.md [--write] [--base DIR]
  --write  append the results table to the file (a "Quote check" section)
  --base   folder for relative file paths (default: the file's folder)
Exit code: 0 all good (found / absent), 1 something to fix.
"""
import argparse
import datetime
import difflib
import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("fetch", os.path.join(HERE, "fetch.py"))
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)

URL = re.compile(r"https?://[^\s|)\]>\"'`]+")
FILE = re.compile(r"[\w:./\\-]+\.(?:pdf|html?|txt|md)\b", re.I)
QUOTE = re.compile(r'(not:\s*)?(?:"([^"]{4,})"|\u201c([^\u201d]{4,})\u201d)', re.I)
ON_LIST = re.compile(r"^\s*[-*]\s*(on list|en la lista)\s*:\s*([^|]+)\|", re.I)
OFF_LIST = re.compile(r"^\s*[-*]\s*(not on list|no est[aá] en la lista|fuera de la lista)\s*:\s*([^|]+)\|", re.I)
GOOD = ("found", "absent")


def items(path):
    """Lines with a source. Quotes are checked anywhere; a missing quote is reported only
    in Findings / Verification sections, where every line must carry one."""
    in_check, in_findings = False, False
    for n, line in enumerate(open(path, encoding="utf-8"), 1):
        h = re.match(r"^#{2,4}\s+(.*)", line)
        if h:
            name = h.group(1).strip().lower()
            in_check = name.startswith("quote check")
            in_findings = bool(re.match(r"(findings|hallazgos|verification|verificaci)", name))
            continue
        if in_check:
            continue
        src = URL.search(line) or FILE.search(line)
        if not src:
            continue
        quotes = []
        for m in QUOTE.finditer(line):
            q = m.group(2) or m.group(3)
            absent = bool(m.group(1))
            if absent or len(q) >= 8:          # short quotes only count as not:"..."
                quotes.append((q, absent))
        on, off = ON_LIST.match(line), OFF_LIST.match(line)
        listname = (on or off).group(2).strip() if (on or off) else None
        if quotes or in_findings:
            yield n, src.group(0).rstrip(".,;"), quotes, listname, bool(on)


def match(quote, text):
    q, t = fetch.norm(quote), fetch.norm(text)
    if q in t:
        return "found"
    sm = difflib.SequenceMatcher(None, t, q, autojunk=False)
    m = sm.find_longest_match(0, len(t), 0, len(q))
    # short quotes must match exactly: common words would fake a partial match
    return "partial" if len(q) >= 40 and m.size >= 0.75 * len(q) else "NOT FOUND"


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("file")
    p.add_argument("--write", action="store_true")
    p.add_argument("--base")
    a = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    base = a.base or os.path.dirname(os.path.abspath(a.file))

    cache, rows = {}, []
    for n, src, quotes, listname, on_list in items(a.file):
        if not quotes:
            rows.append((n, src, "", "no quote"))
            continue
        if src not in cache:
            target = src if src.startswith("http") else (
                src if os.path.isabs(src) else os.path.join(base, src))
            try:
                via, status, final, ctype, body, _ = fetch.get(target)
                text = fetch.to_text(body, ctype)
                low = text[:5000].lower()
                bad = status >= 400 or not text or (
                    len(text) < 3000 and any(m in low for m in fetch.BLOCK_MARKERS))
                cache[src] = None if bad else text
            except Exception:
                cache[src] = None
        for q, absent in quotes:
            shown = ("not:" if absent else "") + q
            if cache[src] is None:
                res = "can't open"
            elif absent:
                res = "absent" if match(q, cache[src]) == "NOT FOUND" else "PRESENT"
            else:
                res = match(q, cache[src])
                if res == "found" and on_list and listname and fetch.norm(listname) not in fetch.norm(q):
                    res = "MISMATCH"
            rows.append((n, src, shown, res))

    if not rows:
        print("No checkable findings: no line has a source plus a quoted passage.\n"
              "Write findings as: - claim | URL or file | \"exact quote\" | date | type | status")
        sys.exit(1)

    today = datetime.date.today().isoformat()
    out = [f"## Quote check {today}", "", "| Line | Result | Source | Quote |", "|---|---|---|---|"]
    for n, src, q, res in rows:
        qs = (q[:90] + "...") if len(q) > 90 else q
        out.append(f"| {n} | {res} | {src} | {qs.replace('|', '/')} |")
    counts = {}
    for r in rows:
        counts[r[3]] = counts.get(r[3], 0) + 1
    summary = ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
    out += ["", f"Summary: {summary}"]
    print("\n".join(out))
    if a.write:
        with open(a.file, "a", encoding="utf-8") as f:
            f.write("\n\n" + "\n".join(out) + "\n")
        print(f"\nappended to {a.file}")
    sys.exit(0 if set(counts) <= set(GOOD) else 1)


if __name__ == "__main__":
    main()
