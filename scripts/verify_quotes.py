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
handled; local PDFs, HTML, text, data and code files directly; owner/repo@<sha>:path from
GitHub) and looks for the quote, ignoring case, accents and line breaks. A finding may run
over several lines, and a quote may have other quotes inside.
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
  --write  append the results table to the file (a "Quote check" section), with a fingerprint
           of the sources and quotes, so check_notes.py can tell if they changed later
  --base   folder for relative file paths (default: the file's folder)
Exit code: 0 all good (found / absent), 1 something to fix.
"""
import argparse
import datetime
import difflib
import hashlib
import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("fetch", os.path.join(HERE, "fetch.py"))
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)

URL = re.compile(r"https?://[^\s|)\]>\"'`]+")
REPO = re.compile(r"\b([\w.-]+/[\w.-]+)@([0-9a-f]{7,40}):([^\s|#)\]>\"'`]+)")   # owner/repo@<sha>:path
FILE = re.compile(r"[\w:./\\-]+\.(?:pdf|html?|txt|md|csv|json|xlsx?|py|js|ts)\b", re.I)
ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")
START = r"^\s*(?:[-*+]|\d+[.)])\s*[*_]*\s*"
ON_LIST = re.compile(START + r"(on (?:the )?list|en (?:la )?lista)\s*[*_]*\s*:\s*([^|]+)\|", re.I)
OFF_LIST = re.compile(START + r"(not on (?:the )?list|no est[aá] en (?:la )?lista|fuera de (?:la )?lista)\s*[*_]*\s*:\s*([^|]+)\|", re.I)
GOOD = ("found", "absent")


def scan(s, base=0):
    """Quotes in s as (start, end, text), and whether the last one was left open. A quote
    inside a quote belongs to the outer one: cutting there would skip the inner words."""
    out, depth, start = [], 0, 0
    marks = [i for i, c in enumerate(s) if c in '"\u201c\u201d']
    for i in marks:
        prev, nxt = s[i - 1:i], s[i + 1:i + 2]
        if depth == 0:
            if s[i] != "\u201d":
                depth, start = 1, i
            continue
        opens = s[i] == "\u201c" or (s[i] == '"' and (prev.isspace() or prev in tuple("([{\u00bf\u00a1"))
                                     and nxt and not nxt.isspace() and nxt not in tuple('.,;:!?)]}|"'))
        floating = s[i] == '"' and prev.isspace() and nxt.isspace() and s[i + 1:].strip()[:1] not in ("", "|")
        if opens:
            depth += 1
        elif not floating:
            depth -= 1
            if depth == 0:
                out.append((base + start, base + i + 1, s[start + 1:i]))
    if depth and marks[-1] > start:              # never closed well: take it all, so it must match whole
        out.append((base + start, base + marks[-1] + 1, s[start + 1:marks[-1]]))
    return out, bool(depth)


def quotes_in(line):
    """(quotes, left_open): each quote as (start, end, text, is_absent)."""
    found, n_open, pos = [], 0, 0
    for col in line.split("|"):                  # a stray mark in one column must not reach the next
        qs, is_open = scan(col, pos)
        found += qs
        n_open += is_open
        pos += len(col) + 1
    if n_open > 1:                               # a quote with a | inside
        found, still = scan(line)
        n_open = int(still)
    return [(a, b, q, bool(re.search(r"\bnot:\s*$", line[:a], re.I))) for a, b, q in found], bool(n_open)


def without_quotes(line):
    for a, b, _, _ in reversed(quotes_in(line)[0]):
        line = line[:a] + " " + line[b:]
    return line


def find_source(line):
    """The source of a finding: the source column first, not a file the claim happens to name."""
    bare = without_quotes(line).strip().strip("|").split("|")
    for part in bare[1:] + bare[:1] + [line]:
        m = URL.search(part) or REPO.search(part) or FILE.search(part)
        if m:
            return m.group(0).rstrip(".,;")
    return None


def join(lines, whole_items=False):
    """(number, text) with split lines put back together: a quote left open goes on in the next
    line, and with whole_items so does everything under a list item."""
    out, i = [], 0
    while i < len(lines):
        text, j = lines[i].rstrip(), i + 1
        table = text.lstrip().startswith("|")

        def goes_on(k):
            nxt = lines[k] if k < len(lines) else ""
            return bool(nxt.strip()) and not re.match(r"^#{1,6}\s|^\s*(```|~~~)", nxt) and not ITEM.match(nxt) \
                and not (table and nxt.lstrip().startswith("|"))
        if whole_items and ITEM.match(text):
            while goes_on(j):
                text, j = text + " " + lines[j].strip(), j + 1
        elif text.strip() and not text.startswith("#") and quotes_in(text)[1]:
            longer, k = text, j
            while goes_on(k) and quotes_in(longer)[1]:
                longer, k = longer + " " + lines[k].strip(), k + 1
            if not quotes_in(longer)[1]:         # still open: it was a stray mark, not a quote
                text, j = longer, k
        out.append((i + 1, text))
        i = j
    return out


def items(path):
    """Findings as (line number, source, quotes, list name, on list, text). Quotes are checked
    anywhere; a missing quote is reported only in Findings / Verification sections, where every
    line must carry one."""
    lines = open(path, encoding="utf-8").read().splitlines()
    blocks, cur = [], [0, "", []]                # sections: first line, name, lines
    for n, line in enumerate(lines):
        h = re.match(r"^#{2,4}\s+(.*)", line)
        if h:
            blocks.append(cur)
            cur = [n + 1, h.group(1).strip().lower(), []]
        else:
            cur[2].append(line)
    for first, name, body in blocks + [cur]:
        if name.startswith("quote check"):
            continue
        in_findings = bool(re.match(r"(findings|hallazgos|verification|verificaci)", name))
        for n, line in join(body, whole_items=in_findings):
            src = find_source(line)
            if not src:
                continue
            quotes = [(q, absent) for _, _, q, absent in quotes_in(line)[0]
                      if len(q) >= (4 if absent else 8)]       # short quotes only count as not:"..."
            on, off = ON_LIST.match(line), OFF_LIST.match(line)
            listname = (on or off).group(2).strip(" *_") if (on or off) else None
            if quotes or in_findings:
                yield first + n, src, quotes, listname, bool(on), line


def shown(quote, absent):
    """A quote as the results table shows it."""
    q = ("not:" if absent else "") + quote
    return ((q[:90] + "...") if len(q) > 90 else q).replace("|", "/")


def fingerprint(path):
    """Changes when a source or a quote changes, not when the wording of a claim does."""
    data = [(src, quotes, listname, on) for _, src, quotes, listname, on, _ in items(path)]
    return hashlib.sha256(repr(data).encode("utf-8")).hexdigest()[:16]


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
    for n, src, quotes, listname, on_list, _ in items(a.file):
        if not quotes:
            rows.append((n, src, "", "no quote"))
            continue
        if src not in cache:
            repo = REPO.fullmatch(src)
            target = (f"https://raw.githubusercontent.com/{repo[1]}/{repo[2]}/{repo[3]}" if repo
                      else src if src.startswith("http") or os.path.isabs(src) else os.path.join(base, src))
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
            if cache[src] is None:
                res = "can't open"
            elif absent:
                res = "absent" if match(q, cache[src]) == "NOT FOUND" else "PRESENT"
            else:
                res = match(q, cache[src])
                if res == "found" and on_list and listname and fetch.norm(listname) not in fetch.norm(q):
                    res = "MISMATCH"
            rows.append((n, src, shown(q, absent), res))

    if not rows:
        print("No checkable findings: no line has a source plus a quoted passage.\n"
              "Write findings as: - claim | URL or file | \"exact quote\" | date | type | status")
        sys.exit(1)

    today = datetime.date.today().isoformat()
    out = [f"## Quote check {today}", "", "| Line | Result | Source | Quote |", "|---|---|---|---|"]
    for n, src, q, res in rows:
        out.append(f"| {n} | {res} | {src} | {q} |")
    counts = {}
    for r in rows:
        counts[r[3]] = counts.get(r[3], 0) + 1
    summary = ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
    out += ["", f"Summary: {summary}"]
    print("\n".join(out))
    if a.write:
        mark = fingerprint(a.file)
        with open(a.file, "a", encoding="utf-8") as f:
            f.write("\n\n" + "\n".join(out) + f"\nFingerprint: {mark}\n")
        print(f"\nappended to {a.file}")
    sys.exit(0 if set(counts) <= set(GOOD) else 1)


if __name__ == "__main__":
    main()
