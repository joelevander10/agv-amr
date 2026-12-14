#!/usr/bin/env python3
"""
Build docs/AGV_KIM2A_User_Manual.pdf from manual.html + style.css (+ fig/, fonts/).

    pip install playwright && python3 -m playwright install chromium     (once)
    python3 docs/src/user_manual/build.py

Edit manual.html (plain HTML: h1 = chapter, h2/h3 = sections, table, ol.steps,
div.callout warn|note|tip|info, pre.code, figure). EDITION below goes into the
running header and the cover.
Wiring diagrams: python3 docs/src/user_manual/wiring.py regenerates fig/wiring_*.svg.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "..", "AGV_KIM2A_User_Manual.pdf")
TITLE = "AGV KIM2A — User Manual"
EDITION = "Edition 1.3 · 14 Dec 2026"

HEAD = f"""<div style="width:100%;font-family:'Fira Sans',sans-serif;font-size:7.5pt;color:#5b6476;
padding:0 45.4pt 0 45.75pt;display:flex;justify-content:space-between;margin-top:6pt">
<span>{TITLE}</span><span>{EDITION}</span></div>"""
FOOT = """<div style="width:100%;font-family:'Fira Sans',sans-serif;font-size:7.5pt;color:#5b6476;
padding:0 45.4pt 0 45.75pt;text-align:right;margin-bottom:8pt">
Page <span class="pageNumber"></span> of <span class="totalPages"></span></div>"""


def main():
    from playwright.sync_api import sync_playwright
    src = os.path.join(HERE, "manual.html")
    html = open(src, encoding="utf-8").read()
    # table of contents from the headings
    toc = []
    for lvl, text in re.findall(r"<h([12])[^>]*>(.*?)</h\1>", html, re.S):
        text = re.sub(r"<[^>]+>", "", text).strip()
        if text == "Contents":
            continue
        toc.append(f'<div class="{"c" if lvl == "1" else "s"}">{text}</div>')
    html = html.replace("<!--TOC-->", "\n".join(toc))
    # inline SVG figures (they then use the manual's fonts): <!--INCLUDE fig/x.svg-->
    html = re.sub(r"<!--INCLUDE ([^>]+?)-->",
                  lambda m: open(os.path.join(HERE, m.group(1).strip()), encoding="utf-8").read(), html)
    tmp = os.path.join(HERE, "_build.html")
    open(tmp, "w", encoding="utf-8").write(html)
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.goto("file://" + tmp)
        pg.wait_for_load_state("networkidle")
        pg.pdf(path=OUT, format="A4", print_background=True, prefer_css_page_size=True,
               display_header_footer=True, header_template=HEAD, footer_template=FOOT)
        b.close()
    os.remove(tmp)
    print("written", os.path.normpath(OUT))


if __name__ == "__main__":
    sys.exit(main())
