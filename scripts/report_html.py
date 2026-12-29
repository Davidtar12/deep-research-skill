"""Turn a Markdown research report into one good-looking local HTML file. Works offline.

Usage:
  python -I report_html.py REPORT.md [--out REPORT.html] [--lang en] [--open]
Writes REPORT.html next to the .md (one self-contained file: double-click to read).
Uses the `markdown` package if installed (tables, lists, links); otherwise a simple
built-in converter. HTML found in the report is shown as text and only web, mail and
relative links stay clickable, so a quote copied from a bad page can't run code. Status words get colors: Verified live / confirmed / found (green),
Read / partial (blue), Unverified / can't open (grey), NOT FOUND / wrong / descartado (red).
"""
import argparse
import datetime
import html
import os
import re
import sys
import webbrowser

CSS = """
:root{--ink:#1d2433;--muted:#5b6475;--line:#e3e7ee;--bg:#f6f7f9;--card:#fff;--accent:#2457c5}
@media (prefers-color-scheme:dark){:root{--ink:#e6e9ef;--muted:#9aa3b2;--line:#2c3340;--bg:#14171c;--card:#1b1f26;--accent:#7aa2ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.6 -apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
main{max-width:980px;margin:32px auto;padding:40px 48px;background:var(--card);
border:1px solid var(--line);border-radius:14px}
h1{font-size:1.8rem;line-height:1.25;margin:0 0 6px}h2{font-size:1.25rem;margin:2.2em 0 .6em;
padding-top:.6em;border-top:1px solid var(--line)}h3{font-size:1.05rem;margin:1.6em 0 .4em}
.meta{color:var(--muted);font-size:.9rem;margin-bottom:24px}
a{color:var(--accent);word-break:break-word}p,li{max-width:75ch}
table{border-collapse:collapse;width:100%;margin:14px 0;font-size:.9rem;display:block;overflow-x:auto}
th,td{border:1px solid var(--line);padding:7px 10px;text-align:left;vertical-align:top}
th{background:var(--bg);font-weight:600}tr:nth-child(even) td{background:color-mix(in srgb,var(--bg) 50%,transparent)}
code{background:var(--bg);padding:1px 5px;border-radius:4px;font-size:.88em}
pre{background:var(--bg);padding:12px;border-radius:8px;overflow-x:auto}
blockquote{margin:12px 0;padding:6px 14px;border-left:3px solid var(--accent);color:var(--muted)}
.confidence{background:color-mix(in srgb,var(--accent) 10%,transparent);border-left:4px solid var(--accent);
padding:10px 14px;border-radius:6px}
.tag{display:inline-block;padding:0 7px;border-radius:999px;font-size:.8em;font-weight:600;white-space:nowrap}
.ok{background:#dff3e4;color:#17663a}.read{background:#e3ecfb;color:#1f4fa3}
.unk{background:#eceef1;color:#4b5563}.bad{background:#fde2e1;color:#a52a24}
@media print{body{background:#fff}main{border:0;margin:0;padding:0}}
"""

TAGS = [
    (r"Verified live|confirmed|confirmado|found|Verificado", "ok"),
    (r"NOT FOUND|wrong|errado|Descartado|descartado", "bad"),
    (r"Unverified|can't open|no quote|No verificado|Por verificar", "unk"),
    (r"\bRead\b|partial|Leído", "read"),
]


def safe_links(body):
    """Drop every link or image address that isn't http(s), mailto or relative."""
    def fix(m):
        url = re.sub(r"[\x00-\x20\x7f-\x9f]", "", html.unescape(m.group(2)))   # browsers ignore these too
        scheme = re.match(r"([^/?#]*?):", url)
        ok = not scheme or scheme.group(1).lower() in ("http", "https", "mailto")
        return m.group(0) if ok else f'{m.group(1)}="#"'
    return re.sub(r'\b(href|src)="([^"]*)"', fix, body)


def convert(md_text):
    try:
        import markdown
        md = markdown.Markdown(extensions=["tables", "fenced_code", "sane_lists"])
        # quotes come from web pages: show their HTML as text, never run it
        md.preprocessors.deregister("html_block")
        md.inlinePatterns.deregister("html")
        return safe_links(md.convert(md_text))
    except ImportError:
        out = []
        for block in re.split(r"\n\s*\n", md_text):
            b = html.escape(block.strip())
            if not b:
                continue
            h = re.match(r"(#{1,3}) (.*)", b)
            out.append(f"<h{len(h.group(1))}>{h.group(2)}</h{len(h.group(1))}>" if h
                       else f"<pre>{b}</pre>" if "|" in b else f"<p>{b}</p>")
        return "\n".join(out)


def decorate(body):
    body = re.sub(r'<a href="(http[^"]+)"', r'<a target="_blank" rel="noopener" href="\1"', body)
    body = re.sub(r"<p>(<strong>(?:Confidence|Confianza)[^<]*</strong>.*?)</p>",
                  r'<p class="confidence">\1</p>', body, flags=re.S)

    def tag_text(seg):
        for pat, cls in TAGS:
            seg = re.sub(rf"(?<![\w-])({pat})(?![\w-])", rf'<span class="tag {cls}">\1</span>', seg)
        return seg
    # only touch text between tags, never inside attributes
    return re.sub(r">([^<]+)<", lambda m: ">" + tag_text(m.group(1)) + "<", body)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("report")
    p.add_argument("--out")
    p.add_argument("--lang", default="en", help="language code of the report, for screen readers")
    p.add_argument("--open", action="store_true")
    a = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    md_text = open(a.report, encoding="utf-8").read()
    # bare URLs become Markdown autolinks so they are clickable, also inside tables
    md_text = re.sub(r"(?<![(<\"\[])(https?://[^\s|)>\]]+)", r"<\1>", md_text)
    # the confidence line gets its own paragraph, so it can be highlighted
    md_text = re.sub(r"\n(\*\*(?:Confidence|Confianza))", r"\n\n\1", md_text)
    m = re.search(r"^# (.+)$", md_text, re.M)
    title = m.group(1).strip() if m else os.path.splitext(os.path.basename(a.report))[0]
    if m:
        md_text = md_text.replace(m.group(0), "", 1)
    body = decorate(convert(md_text))
    stamp = datetime.datetime.fromtimestamp(os.path.getmtime(a.report)).strftime("%Y-%m-%d %H:%M")
    page = (f'<!DOCTYPE html><html lang="{html.escape(a.lang)}"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            # second lock: the page needs no script, so the browser is told to run none
            f'<meta http-equiv="Content-Security-Policy" content="script-src \'none\'; object-src \'none\'; '
            f'frame-src \'none\'; base-uri \'none\'; form-action \'none\'">'
            f"<title>{html.escape(title)}</title><style>{CSS}</style></head><body><main>"
            f"<h1>{html.escape(title)}</h1><div class=\"meta\">{html.escape(os.path.basename(a.report))}"
            f" · {stamp}</div>{body}</main></body></html>")
    out = a.out or os.path.splitext(a.report)[0] + ".html"
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"html: {os.path.abspath(out)}")
    if a.open:
        webbrowser.open("file:///" + os.path.abspath(out).replace("\\", "/"))


if __name__ == "__main__":
    main()
