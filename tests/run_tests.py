"""Tests for this skill's scripts. Run after any change to the scripts or to the rules they check:

  python -I <skill>/tests/run_tests.py

They only cover the scripts, not whether a model follows SKILL.md. Add a case when you add a check.

Each case runs a script on a fixture whose right answer is known, including cases that
must FAIL (a gate that passes everything is broken). Prints PASS / FAIL per case.
Exit code: 0 all pass, 1 something broke. Needs only Python, curl_cffi optional, pypdf
for the list cases. Works offline: no case touches the network.

Fixtures (tests/fixtures/):
  notes.md, sources/       complete Standard notes whose 10 quotes are in sources/
  report.md                a report that passes; report-made-up-number.md adds "12,500"
  lists/eligible.pdf       an invented list of eligible institutions, made by make_list_pdf.py
  lists/wrong.md           typical model mistakes; right.md the correct lines
  html-named.pdf           an HTML page saved with a .pdf name
Variants of notes.md (no plan line, a guide tagged first-hand, ...) are made on the fly.
"""
import importlib.util
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
SCRIPTS = HERE.parent / "scripts"
NOTES = (FIX / "notes.md").read_text(encoding="utf-8")


def run(script, *args):
    r = subprocess.run([sys.executable, "-I", str(SCRIPTS / script), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout + r.stderr


def variant(tmp, name, *changes):
    """notes.md with (old, new) changes; each must apply, so a fixture edit can't silently void a case."""
    text = NOTES
    for old, new in changes:
        assert old in text, f"fixture changed: {old!r} not in notes.md"
        text = text.replace(old, new, 1)
    p = Path(tmp) / f"{name}.md"
    p.write_text(text, encoding="utf-8")
    return p


def results(out):
    """Result column of verify_quotes' table, in line order."""
    return [m.group(1).strip() for m in re.finditer(r"^\|\s*\d+\s*\|\s*([^|]+?)\s*\|", out, re.M)]


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cases = []   # (name, ok, detail)

    def case(name, code, out, want_code, *must, results_are=None):
        ok = code == want_code and all(re.search(m, out, re.I | re.M) for m in must)
        if results_are is not None:
            ok = ok and results(out) == results_are
        cases.append((name, ok, f"exit {code}, wanted {want_code}" + ("" if ok else "\n" + out.strip()[-600:])))

    plan = ("Plan approved: 2026-12-21 (Test User)\n", "")
    guide = ("- Regla 5 |", "- Guía paso a paso para aplicar |")
    floor = ("## Next step", "Floor not met: first-hand - nadie ha publicado experiencias de este trámite en 2026.\n\n## Next step")
    bulk = ("## Findings\n", "## Findings\n- La lista incluye UNO, DOS, TRES, CUATRO y GeoNorte | sources/s1.txt | "
            "\"la regla número 1 dice que el plazo cierra el día 1 de junio\" | 2026-12-21 | primary | Read\n")
    with tempfile.TemporaryDirectory() as tmp:
        def notes(name, *changes):
            return run("check_notes.py", variant(tmp, name, *changes))

        # check_notes.py: the depth gate
        case("complete notes and report pass", *run("check_notes.py", FIX / "notes.md", "--report", FIX / "report.md"),
             0, r"^READY: the report passes too")
        case("made-up number in the report fails", *run("check_notes.py", FIX / "notes.md", "--report", FIX / "report-made-up-number.md"),
             1, r"^FAIL\s+numbers.*12,500")
        case("notes without the plan line fail", *notes("noplan", plan),
             1, r"^FAIL\s+plan-review")
        case("plan line can't be explained away",
             *notes("noplan2", plan, ("## Next step", "Floor not met: plan-review - el usuario no estaba disponible hoy.\n\n## Next step")),
             1, r"^FAIL\s+plan-review")
        case("'Plan not reviewed: <why>' passes",
             *notes("notrev", ("Plan approved: 2026-12-21 (Test User)", "Plan not reviewed: tarea programada, nadie para responder")),
             0, r"^PASS\s+plan-review")
        case("a guide tagged first-hand doesn't count", *notes("guide", guide),
             1, r"^FAIL\s+first-hand.*guide")
        case("first-hand without '(who)' doesn't count", *notes("nowho", ("first-hand (cliente, 2025)", "first-hand")),
             1, r"^FAIL\s+first-hand")
        case("a floor explained in the notes shows EXPLAINED", *notes("floor", guide, floor),
             0, r"^EXPLAINED\s+first-hand")
        case("several names on a list in one line fail", *notes("bulk", bulk),
             1, r"^FAIL\s+list-claims")
        case("effort left as 'quick | standard | deep' fails", *notes("effort", ("Effort: standard", "Effort: quick | standard | deep")),
             1, r"^FAIL\s+effort")
        decisive = "## Decisive facts\n"
        case("decision notes without decisive facts fail", *notes("nodec", (decisive, "## Otros\n")),
             1, r"^FAIL\s+decisive")
        case("a decisive fact without a quote fails",
             *notes("decnoq", ("- Opción B: plazo más tardío |", "- Opción B: es pública, cuotas bajas\n- Opción B2: plazo |")),
             1, r"^FAIL\s+decisive.*pública")
        p = Path(tmp) / "nobudget.md"
        p.write_text((FIX / "report.md").read_text(encoding="utf-8").replace(
            "- Cost vs budget: 1,200 USD al mes vs 900 USD al mes = faltan 300 USD\n", ""), encoding="utf-8")
        case("a plan without 'Cost vs budget' fails", *run("check_notes.py", FIX / "notes.md", "--report", p),
             1, r"^FAIL\s+budget")
        p = Path(tmp) / "halfbudget.md"
        p.write_text((FIX / "report.md").read_text(encoding="utf-8").replace(
            "- Cost vs budget: 1,200 USD al mes vs 900 USD al mes = faltan 300 USD", "- Cost vs budget: cabe con ajuste"), encoding="utf-8")
        case("'Cost vs budget' without the sum fails", *run("check_notes.py", FIX / "notes.md", "--report", p),
             1, r"^FAIL\s+budget")
        tmpl = [(f"| 2026-12-21 | primary | Read", "| 2026-12-21 | primary / secondary / first-hand | Verified live / Read / Unverified")] * 4
        case("template words left in Findings count for nothing", *notes("tmpl", *tmpl),
             1, r"^FAIL\s+primary")

        # the quote check must be about the notes as they are now, and only the status can excuse a bad quote
        def checked(name, *changes):
            """The variant with a fresh quote check, written next to a link to the real sources."""
            p = variant(tmp, name, *changes)
            p.write_text(p.read_text(encoding="utf-8").replace("sources/", f"{FIX.as_posix()}/sources/"), encoding="utf-8")
            run("verify_quotes.py", p, "--write")
            return run("check_notes.py", p)
        fake = "\"esta frase no la dice ninguna fuente de la carpeta\""
        real1 = "\"la regla número 1 dice que el plazo cierra el día 1 de junio\""
        extra = "- Regla 1 | sources/s1.txt | "
        case("the untouched notes pass with a fresh check", *checked("fresh"), 0, r"^PASS\s+quotes")
        case("a finding edited after the quote check fails", *notes("stale", (real1, fake)),
             1, r"^FAIL\s+quotes.*changed after")
        case("'rechazada' inside the claim doesn't excuse a false quote",
             *checked("rejected", (extra + real1, "- La apelación fue rechazada | sources/s1.txt | " + fake)),
             1, r"^FAIL\s+quotes.*NOT FOUND")
        row = next(l for l in NOTES.splitlines() if l.startswith(extra))
        case("a finding marked wrong is excused but counts for nothing",
             *checked("wrong", (row, row.replace(real1, fake).rsplit("|", 1)[0] + "| wrong")),
             1, r"^PASS\s+quotes", r"^FAIL\s+sources\s+9 of 10")
        case("a finding split over two lines still counts",
             *checked("split", (row, row.replace("dice que", "dice que\n "))), 0, r"^PASS\s+sources\s+10 of 10")

        # figures in the report that the notes don't have
        def report(name, words):
            p = Path(tmp) / f"{name}.md"
            text = (FIX / "report.md").read_text(encoding="utf-8")
            p.write_text(words + "\n" + text if name.startswith("title") else
                         text.replace("## Comparison", words + "\n\n## Comparison", 1), encoding="utf-8")
            return run("check_notes.py", FIX / "notes.md", "--report", p)
        for i, bad in enumerate(["cuesta 200 USD", "cuesta $1950", "cuesta 12K", "cuesta $85M", "cuesta 50 millones", "sube 37 %"]):
            case(f"a made-up figure fails: {bad}", *report(f"n{i}", bad), 1, r"^FAIL\s+numbers\s+1 ")
        case("a made-up figure in the title fails", *report("title", "# Pagar 876,543 hoy"), 1, r"^FAIL\s+numbers.*876,543")
        case("the same figure written another way passes", *report("same", "cuesta 1.200 USD, o 1.2k, en 2027"), 0, r"^PASS\s+numbers")

        # verify_quotes.py on lines that used to slip through
        src = Path(tmp) / "q"
        src.mkdir()
        (src / "ley.txt").write_text('El artículo define "ingreso bruto" como la base gravable anual.', encoding="utf-8")
        (src / "data.json").write_text('{"price": 999}', encoding="utf-8")
        latin = "<!DOCTYPE html><meta charset=\"iso-8859-1\"><p>La resolución oficial aprobó la financiación pública.</p>"
        (src / "latin1.html").write_bytes(latin.encode("cp1252"))
        (src / "latin1.txt").write_bytes("La resolución oficial aprobó la financiación pública.".encode("cp1252"))

        def quotes(name, want, *lines, code=None, head="## Findings"):
            p = src / "n.md"
            p.write_text(head + "\n" + "\n".join(lines) + "\n", encoding="utf-8")
            c, out = run("verify_quotes.py", p)
            case(name, c, out, (0 if set(want) <= {"found", "absent"} else 1) if code is None else code, results_are=want)
        quotes("a quote inside a quote is read whole", ["found", "NOT FOUND"],
               '- Bien | ley.txt | "El artículo define "ingreso bruto" como la base gravable anual." | 2026 | primary | Read',
               '- Mal | ley.txt | "El artículo define "ingreso neto" como la base gravable anual." | 2026 | primary | Read')
        quotes("two quotes in one column are two quotes", ["found", "NOT FOUND"],
               '- X | ley.txt | "El artículo define" and "la base mensual" | 2026 | primary | Read')
        quotes("a stray inch mark in the claim doesn't break the quote", ["found"],
               '- Un tubo de 5" | ley.txt | "la base gravable anual" | 2026 | primary | Read')
        quotes("data files are opened too", ["NOT FOUND"],
               '- Gratis | data.json | "el servicio es gratuito para siempre" | 2026 | primary | Read')
        quotes("the source column wins over a file named in the claim", ["can't open"],
               '- Según ley.txt falla | no_existe.txt | "la base gravable anual" | 2026 | primary | Read')
        quotes("a quote split over two lines is read whole", ["found", "NOT FOUND"],
               '- A | ley.txt | "como la base', '  gravable anual" | 2026 | primary | Read',
               '- B | ley.txt | "como la base', 'gravable mensual" | 2026 | primary | Read')
        quotes("a split false quote is caught in a report too", ["NOT FOUND"],
               'La ley (ley.txt) dice "como la base', 'gravable mensual" y punto.', head="## Summary")
        quotes("pages that are not UTF-8 keep their accents", ["found", "found"],
               '- A | latin1.html | "La resolución oficial aprobó la financiación pública" | 2026 | primary | Read',
               '- B | latin1.txt | "La resolución oficial aprobó la financiación pública" | 2026 | primary | Read')
        quotes("'On list' in bold or without 'la' is still checked", ["MISMATCH", "MISMATCH"],
               '- **On list:** Otra Falsa | ley.txt | "la base gravable anual"',
               '- En lista: Otra Falsa | ley.txt | "la base gravable anual"')

        # report_html.py: a quote copied from a bad page must not run
        bad = Path(tmp) / "bad.md"
        bad.write_text("# Informe\n- Cita: \"<img src=x onerror=alert(1)>\" y <script>alert(2)</script>\n"
                       "- [uno](javascript:alert(3)) [dos](JaVa&#x09;Script:alert(4)) [tres](data:text/html,x)\n"
                       "- [bien](https://example.com/a) https://example.org/b `<b>x</b>`\n\n"
                       "<div onclick=\"alert(5)\">bloque</div>\n", encoding="utf-8")
        code, out = run("report_html.py", bad)
        got = bad.with_suffix(".html").read_text(encoding="utf-8").split("<main>")[1]
        live = re.findall(r"<(?:script|img|div on|iframe)[^>]*>", got) + re.findall(r'(?i)(?:href|src)="\s*(?:java|data)[^"]*"', got)
        cases.append(("HTML and script links from a source are shown as text", code == 0 and not live
                      and "&lt;script&gt;alert(2)" in got, f"exit {code}, live: {live}"))
        cases.append(("normal links still work", not importlib.util.find_spec("markdown")
                      or ('href="https://example.com/a"' in got and 'href="https://example.org/b"' in got), got[:600]))

    # verify_quotes.py: the accuracy gate (never --write here: it would change the fixtures)
    case("quotes that are in their sources pass", *run("verify_quotes.py", FIX / "notes.md"),
         0, r"Summary: 13 found")
    case("first run's list mistakes are caught", *run("verify_quotes.py", FIX / "lists" / "wrong.md"),
         1, results_are=["found", "MISMATCH", "NOT FOUND", "absent", "PRESENT"])
    case("correct list lines pass", *run("verify_quotes.py", FIX / "lists" / "right.md"),
         0, results_are=["found", "found", "absent", "absent"])

    # fetch.py: reads local files by content, not by name
    case("an HTML page named .pdf is read as HTML", *run("fetch.py", FIX / "html-named.pdf", "--find", "hola mundo"),
         0, r"find 'hola mundo': 1 match")

    with tempfile.TemporaryDirectory() as tmp:
        new = Path(tmp) / "sources" / "page.html"
        code, out = run("fetch.py", FIX / "html-named.pdf", "--out", new)
        case("--out makes the folder when it is missing", code, out, 0, r"^saved: ")

    # report_html.py: needs the markdown package for the highlight, so without it only the page is checked
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "r.html"
        code, out = run("report_html.py", FIX / "report.md", "--out", page, "--lang", "es")
        got = page.read_text(encoding="utf-8") if page.exists() else ""
        marked = 'class="confidence"' in got or not importlib.util.find_spec("markdown")
        cases.append(("the HTML report has its language and the confidence line highlighted",
                      code == 0 and '<html lang="es">' in got and marked, f"exit {code}"))

    # fetch.py on a long document: the sentence that changes a claim is often the last match, far from the first ones
    with tempfile.TemporaryDirectory() as tmp:
        filler = "Leases and taxes are described in the notes. " * 90
        far = Path(tmp) / "annual.txt"
        far.write_text("\n".join(["The company supplies Norvida. " + filler] * 29
                                 + ["START-OF-NOTE " + "x" * 400 + " The agreement with Norvida ended in September. " + filler]), encoding="utf-8")
        case("every match in a long document is shown, with where it is", *run("fetch.py", far, "--find", "Norvida"),
             0, r"30 match", r"^\s+\[9\d%\].*norvida ended in september")
        case("a long source says how much it is before anyone reads it whole", *run("fetch.py", far, "--find", "Norvida"),
             0, r"^text: 1\d\d,\d{3} characters \(~\d\d,\d{3} tokens\).*don't read it whole")
        case("--around widens the passage", *run("fetch.py", far, "--find", "Norvida ended", "--around", "600"),
             0, r"start-of-note")
        many = Path(tmp) / "many.txt"
        many.write_text("the term is here and some more words follow it. " * 3000, encoding="utf-8")
        code, out = run("fetch.py", many, "--find", "term", "--around", "5")
        case("a very common word stops at the limit and says how many are left", code, out, 0, r"\(\d+ more not shown")
        cases.append(("what one search prints stays short", len(out) < 14_000, f"{len(out)} characters"))

    for name, ok, detail in cases:
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n      {detail}"))
    bad = sum(1 for c in cases if not c[1])
    print(f"\n{len(cases) - bad} of {len(cases)} passed." + (" Fix the scripts before using the skill." if bad else ""))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
