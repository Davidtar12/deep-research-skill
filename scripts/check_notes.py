"""Is the research deep enough to write the report? A gate any model can run.

Reads the notes file (and the report, if given) and checks the minimums for the effort
level written in the notes ("Effort: quick | standard | deep"). Prints PASS / FAIL per
check with what to do next, and a Depth line to paste at the end of the report.

Usage:
  python -I check_notes.py NOTES.md                    before writing the report
  python -I check_notes.py NOTES.md --report REPORT.md after writing it
Exit code: 0 ready, 1 not ready.

Minimums (sources = different URLs or files quoted in Findings):
  quick     1 round,  3 sources, 1 primary
  standard  3 rounds, 10 sources, 4 primary, 1 first-hand, criteria, how it works,
            options, comparison table and plan (for decisions)
  deep      5 rounds, 20 sources, 8 primary, 3 first-hand, same sections
A round counts only when it ends with its reflection section ("## Round N ...") holding
at least 2 questions. First-hand counts only lines tagged "first-hand (<who>)" that
aren't guides. Every level also needs:
  plan-review  a header line "Plan approved: <date> (<who>)" or "Plan not reviewed: <why>"
  list-claims  no finding naming several names on a list at once (one line per name)
  numbers      (--report) every number in the report appears in the notes
  decisive     (decisions) '## Decisive facts': 3+ facts the choice rests on, each quoted or 'gap'
  budget       (decisions, --report) a 'Cost vs budget:' line in the plan with the sum done
When a minimum truly can't be met (sources don't exist, all blocked), write in the
notes: "Floor not met: <check> - <why, in a sentence>". That check then shows EXPLAINED;
say so in the report's confidence line. Plan-review, list-claims, decisive, budget, quotes, numbers,
provenance and the Depth line can't be explained away.
"""
import argparse
import re
import sys

FLOORS = {
    "quick": {"rounds": 1, "sources": 3, "primary": 1, "first-hand": 0},
    "standard": {"rounds": 3, "sources": 10, "primary": 4, "first-hand": 1},
    "deep": {"rounds": 5, "sources": 20, "primary": 8, "first-hand": 3},
}
EFFORT_WORDS = {"quick": "quick", "rapido": "quick", "rápido": "quick", "standard": "standard",
                "estandar": "standard", "estándar": "standard", "deep": "deep", "profundo": "deep"}
URL = re.compile(r"https?://[^\s|)\]>\"'`]+")
FILE = re.compile(r"[\w:./\\-]+\.(?:pdf|html?|txt|md|csv|json|xlsx?|py|js|ts)\b", re.I)
QUOTE = re.compile(r'"([^"]{8,})"|\u201c([^\u201d]{8,})\u201d')
PRIMARY = re.compile(r"\b(primary|primaria|primario|official|oficial)\b", re.I)
FIRST = re.compile(r"(first-hand|firsthand|primera mano)\s*\(([^)]{4,})\)", re.I)   # first-hand (<who>)
GUIDE = re.compile(r"gu[ií]a|guide|how to|c[oó]mo (aplicar|postular)|paso a paso|tutorial", re.I)
BUDGET = re.compile(r"^\s*[-*]\s*\**(cost vs\.? budget|costo (total )?(vs\.?|contra) presupuesto)\**\s*:", re.I)
NOBUDGET = re.compile(r"no budget|sin presupuesto", re.I)
LISTWORD = re.compile(r"\b(lista|list|listado|anexo|annex|padr[oó]n|registry|registro)\b", re.I)
LISTLINE = re.compile(r"^\s*[-*]\s*(on list|en la lista|not on list|no est[aá] en la lista|fuera de la lista)\s*:", re.I)
GOOD = ("found", "absent")


def numbers(s):
    """Numbers worth sourcing: 3+ digits, decimals, thousands, k or %; not bare years."""
    out = set()
    for m in re.finditer(r"\d[\d.,]*\d(?:\s?k\b|%)?|\d(?:\s?k\b|%)", s):
        t = m.group(0).replace(" ", "").rstrip(".,")
        if re.fullmatch(r"(19|20)\d\d", t):
            continue
        if len(re.sub(r"\D", "", t)) < 3 and not re.search(r"[k%.,]", t):
            continue
        out.add(t)
    return out
MARKED = re.compile(r"\b(wrong|errad[oa]|dropped|descartad[oa]|unverified|no verificad[oa]|rejected|rechazad[oa])\b", re.I)
TEMPLATE = re.compile(r"primary / secondary|Verified live / Read", re.I)
GAP = re.compile(r"\b(gap|hueco|por verificar|unknown|sin dato|desconocido)\b", re.I)
ITEM = re.compile(r"^\s*(?:[-*]|\d+[.)])\s+\S")


def sections(text):
    head, secs, cur = [], [], None
    for line in text.splitlines():
        m = re.match(r"^#{2,4}\s+(.*)", line)
        if m:
            cur = [m.group(1).strip(), []]
            secs.append(cur)
        elif cur:
            cur[1].append(line)
        else:
            head.append(line)
    return head, secs


def pick(secs, pattern):
    return [s for s in secs if re.search(pattern, s[0], re.I)]


def table_rows(lines):
    rows = [l for l in lines if l.strip().startswith("|")]
    rows = [r for r in rows if not re.fullmatch(r"\s*\|?[\s:|-]+\|?\s*", r)]
    return rows[1:] if rows else []      # drop the header row


def cells(row):
    parts = [c.strip() for c in row.strip().strip("|").split("|")]
    return parts


def source_of(line):
    m = URL.search(line) or FILE.search(line)
    if not m:
        return None
    s = m.group(0).rstrip(".,;")
    return s.split("#")[0].rstrip("/").lower() if s.startswith("http") else s.replace("\\", "/").split("/")[-1].lower()


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("notes")
    p.add_argument("--report")
    a = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    text = open(a.notes, encoding="utf-8").read()
    head, secs = sections(text)
    header = "\n".join(head)

    results = []   # (status, name, detail, fix)
    explained = {m.group(1).lower(): m.group(2) for m in re.finditer(
        r"floor not met:\s*([a-z-]+)\s*[-\u2014:]\s*(.{15,})", text, re.I)}

    def check(name, ok, detail, fix, explainable=True):
        if ok:
            results.append(("PASS", name, detail, ""))
        elif explainable and name in explained:
            results.append(("EXPLAINED", name, detail, "reason: " + explained[name].strip()))
        else:
            results.append(("FAIL", name, detail, fix))

    m = re.search(r"effort:\s*([^\n·]*)", header, re.I)
    words = re.findall(r"[a-záé]+", m.group(1).lower()) if m else []
    chosen = {EFFORT_WORDS[w] for w in words if w in EFFORT_WORDS}
    effort = chosen.pop() if len(chosen) == 1 else None   # "quick | standard | deep" left as is = not chosen
    if not effort:
        print("FAIL  effort: the notes need one 'Effort:' line with exactly one level: quick, standard or deep.\n"
              "      fix: write it (Step 1 says how to choose), then run this again.")
        sys.exit(1)
    floor = FLOORS[effort]
    repo = bool(re.search(r"mode:\s*repo", header, re.I))
    extra_mode = re.search(r"\bEXTRA\b", header)

    # findings: every line with a source and a quote, in Findings / Verification sections
    found_lines = [l for s in pick(secs, r"^(findings|hallazgos|verification|verificaci)") for l in s[1]]
    quoted = [l for l in found_lines if source_of(l) and QUOTE.search(l)]
    sources, primary, first, guides = set(), set(), set(), []
    for l in quoted:
        src = source_of(l)
        sources.add(src)
        if not TEMPLATE.search(l):
            if PRIMARY.search(l):
                primary.add(src)
            if FIRST.search(l):
                if GUIDE.search(l.split("|")[0]):
                    guides.append(l.strip()[:60])     # a guide is secondary, not first-hand
                else:
                    first.add(src)

    # the plan was shown to the user (or why not)
    check("plan-review", bool(re.search(r"plan (approved|aprobado|not reviewed|no revisado)\s*:\s*\S", header, re.I)),
          "notes say 'Plan approved: <date>' or 'Plan not reviewed: <why>'",
          "show the plan to the user and wait (Step 1), then write the line", explainable=False)

    # bulk list claims can't be checked: one On list / Not on list line per name
    bulk = [l for l in found_lines if ITEM.match(l) and not LISTLINE.match(l)
            and LISTWORD.search(l.split("|")[0]) and l.split("|")[0].count(",") >= 3]
    check("list-claims", not bulk,
          f"{len(bulk)} finding lines claim several names at once on a list" + (f": {bulk[0].strip()[:70]}" if bulk else ""),
          "split into one line per name: '- On list: <name> | <list> | \"<its entry>\"' or '- Not on list: <name> | <list> | not:\"<name>\"'",
          explainable=False)

    # rounds = reflection sections with at least 2 questions
    refl = [s for s in pick(secs, r"^(round|ronda)\s*\d+") if sum(1 for l in s[1] if ITEM.match(l)) >= 2]
    rounds = len(refl)
    check("rounds", rounds >= floor["rounds"],
          f"{rounds} of {floor['rounds']} (a round counts when it ends with '## Round N - what a skeptical expert would still ask' and 2+ questions)",
          "do another round: search the open questions, add findings, end it with its reflection section")

    check("sources", len(sources) >= floor["sources"],
          f"{len(sources)} of {floor['sources']} different sources quoted in Findings",
          "read more sources in full and add each as a finding line with its exact quote")
    check("primary", len(primary) >= floor["primary"],
          f"{len(primary)} of {floor['primary']} primary sources (official pages, rules, original documents, data, code)",
          "find the official or original source behind your key claims and tag those lines 'primary'")
    if not repo:
        check("first-hand", len(first) >= floor["first-hand"],
              f"{len(first)} of {floor['first-hand']} first-hand accounts (a person telling what happened to them, tagged 'first-hand (<who>)')"
              + (f"; {len(guides)} guide(s) tagged first-hand not counted" if guides else ""),
              "find people who did it (forums, interviews, videos, threads) and tag those lines 'first-hand (<who, when>)'; guides are secondary")

    # angles
    ang = [l for s in pick(secs, r"^(angles|ángulos|angulos|enfoques)") for l in s[1] if ITEM.match(l)]
    open_ang = [l for l in ang if "[ ]" in l and not re.search(r"dropped|descartad|skip", l, re.I)]
    closed = len(ang) - len(open_ang)
    check("angles", not open_ang,
          f"{closed} of {len(ang)} angles closed" + (f"; open: {open_ang[0].strip()[:70]}" if open_ang else ""),
          "search each open angle, or mark it '- [ ] <angle> (dropped: <why>)'")

    if effort != "quick":
        crit = pick(secs, r"decision criteria|criterios|key questions|preguntas clave")
        decision = bool(crit) and not re.search(r"key questions|preguntas", crit[0][0], re.I)
        n_crit = (len(table_rows(crit[0][1])) or sum(1 for l in crit[0][1] if ITEM.match(l))) if crit else 0
        check("criteria", n_crit >= 4,
              f"{n_crit} decision criteria or key questions (need 4-8)",
              "add the '## Decision criteria' table (or '## Key questions' if this is not a choice)")
        if not repo:
            how = [l for s in pick(secs, r"how it works|c[oó]mo funciona") for l in s[1] if ITEM.match(l) and source_of(l)]
            check("how", len(how) >= 3,
                  f"{len(how)} sourced lines under 'How it works' (need 3+)",
                  "do the map round: how the whole thing works end to end, each line with its source")
        if decision:
            opts = [l for s in pick(secs, r"^(options|opciones)") for l in s[1] if ITEM.match(l)]
            bad_rej = [l for l in opts if re.search(r"rejected|rechazad|descartad", l, re.I) and not source_of(l)]
            check("options", len(opts) >= 2 and not bad_rej,
                  f"{len(opts)} options" + (f"; rejected without a source: {bad_rej[0].strip()[:60]}" if bad_rej else ""),
                  "list 2+ options; every rejected one needs the source that rules it out")
            # the facts the choice rests on, each with its own quote (or admitted as a gap)
            dec = [l for s in pick(secs, r"^(decisive facts|hechos decisivos)") for l in s[1] if ITEM.match(l)]
            unsourced = [l for l in dec if not (source_of(l) and QUOTE.search(l)) and not GAP.search(l)]
            check("decisive", len(dec) >= 3 and not unsourced,
                  f"{len(dec)} decisive facts" + (f"; without a quote: {unsourced[0].strip()[:60]}" if unsourced else ""),
                  "add '## Decisive facts': for the top option and each rejected one, the facts the choice rests on "
                  "(public or private, eligibility, cost, registration), one line each: '- <option>: <fact> | <source> | \"<exact words>\"', or 'gap'",
                  explainable=False)
    else:
        decision = False

    # quote check
    qc = pick(secs, r"^quote check")
    qsum = "not run"
    if not qc:
        check("quotes", False, "verify_quotes.py has not been run on these notes",
              "run: python -I <skill>/scripts/verify_quotes.py <notes> --write", explainable=False)
    else:
        last = qc[-1][1]
        sm = [l for l in last if l.startswith("Summary:")]
        qsum = sm[-1][8:].strip() if sm else "?"
        bad = []
        for row in table_rows(last):
            c = cells(row)
            if len(c) >= 4 and c[1] not in GOOD:
                q = c[3].rstrip(".").strip()[:50]
                line = next((l for l in text.splitlines() if q and q in l and not l.startswith("|")), "")
                if not (line and MARKED.search(line) and not TEMPLATE.search(line)):
                    bad.append(f"{c[1]}: {c[3][:50]}")
        check("quotes", not bad, f"last quote check: {qsum}" + (f"; to fix: {bad[0]}" if bad else ""),
              "fix each one (exact words, another source, or mark the line 'wrong' / 'unverified'), then run verify_quotes.py --write again",
              explainable=False)

    # report
    if a.report:
        rep = open(a.report, encoding="utf-8").read()
        _, rsecs = sections(rep)
        if decision:
            comp = pick(rsecs, r"compar|ranking")
            rows = table_rows(comp[0][1]) if comp else []
            empty = sum(1 for r in rows for c in cells(r)[1:] if c in ("", "?"))
            gaps = sum(1 for r in rows for c in cells(r) if GAP.search(c))
            check("comparison", bool(rows) and len(rows) >= 2 and empty == 0,
                  f"{len(rows)} options in the comparison table, {empty} empty cells, {gaps} marked gaps",
                  "add '## Comparison': one row per option, one column per criterion, every cell filled from Findings or written 'gap'")
            plan = pick(rsecs, r"\bplan\b")
            items = [l for l in plan[0][1] if ITEM.match(l) or l.strip().startswith("|")] if plan else []
            breaks = bool(plan) and bool(re.search(r"break|rompe|falla|fail|riesgo|risk", "\n".join(plan[0][1]), re.I))
            check("plan", len(items) >= 3 and breaks,
                  f"{len(items)} plan steps; breaking point {'named' if breaks else 'missing'}",
                  "add '## Plan and where it can break': dated steps with costs and sources, and the step most likely to fail")
            plan_text = plan[0][1] if plan else []
            budget = [l for l in plan_text if BUDGET.match(l)]
            done = bool(budget) and (len(re.findall(r"\d[\d.,]*", budget[0])) >= 2 or NOBUDGET.search(budget[0]))
            check("budget", done,
                  "plan has a 'Cost vs budget:' line with the sum done" if done else "no 'Cost vs budget:' line with two numbers in the plan",
                  "add to the plan: '- Cost vs budget: <total cost of the top option> vs <user's budget> = <gap or margin>' "
                  "(each number from the notes), or '- Cost vs budget: no budget given'", explainable=False)
        if extra_mode:
            check("provenance", bool(re.search(r"hecho por|made by", rep, re.I)),
                  "first line says who made it and how it was checked (EXTRA)",
                  "start the report with: 'Made by <model> (EXTRA mode). Quotes checked: ...'", explainable=False)
        body = "\n".join(l for i, l in enumerate(rep.splitlines())
                          if i > 0 and not re.match(r"(depth|profundidad):", l, re.I))
        missing = sorted(n for n in numbers(body) if n not in text)
        check("numbers", not missing,
              f"{len(missing)} numbers in the report that appear nowhere in the notes" + (f": {', '.join(missing[:6])}" if missing else ""),
              "every number needs a finding with its source: add the finding (written as the source writes it) or remove the number",
              explainable=False)
        check("depth-line", bool(re.search(r"^(depth|profundidad):", rep, re.I | re.M)),
              "Depth line at the end of the report", "paste the Depth line printed below at the end of the report", explainable=False)

    depth = (f"Depth: {effort} · {rounds} rounds · {len(sources)} sources read ({len(primary)} primary, "
             f"{len(first)} first-hand) · angles {closed}/{len(ang)} closed · quotes {qsum}")
    if any(r[0] == "EXPLAINED" for r in results):
        depth += " · floors explained: " + ", ".join(r[1] for r in results if r[0] == "EXPLAINED")

    width = max(len(r[1]) for r in results)
    for status, name, detail, fix in results:
        print(f"{status:<9} {name:<{width}}  {detail}")
        if fix:
            print(f"{'':<9} {'':<{width}}  -> {fix}")
    fails = [r for r in results if r[0] == "FAIL"]
    print("\n" + depth)
    if fails:
        print(f"\nNOT READY: {len(fails)} check(s) failed. Go back to Step 4 for another round on exactly "
              "what failed. Don't lower the effort level to pass.")
        sys.exit(1)
    print("\nREADY" + (": the report passes too." if a.report else ": write the report (Step 6), then run this again with --report."))


if __name__ == "__main__":
    main()
