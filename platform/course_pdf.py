"""Render a frozen student paper with local KaTeX assets."""
import os
from pathlib import Path
from urllib.parse import urlsplit


VENDOR = Path(__file__).resolve().parent / "static" / "vendor" / "katex"
ORIGIN = "https://print-assets.invalid"


def render_pdf(document):
    from playwright.sync_api import sync_playwright

    def asset(route):
        url = urlsplit(route.request.url)
        requested = (VENDOR / url.path.lstrip("/")).resolve()
        if (url.hostname == "print-assets.invalid" and requested.is_relative_to(VENDOR)
                and requested.is_file()):
            route.fulfill(path=str(requested), headers={"Access-Control-Allow-Origin": "*"})
        else:
            route.abort()

    chromium_path = os.environ.get("MATH_PDF_CHROMIUM")
    launch = {"executable_path": chromium_path} if chromium_path else {"channel": "msedge"} if os.name == "nt" else {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**launch)
        try:
            page = browser.new_page()
            page.route("**/*", asset)
            page.emulate_media(media="print")
            page.set_content(document, wait_until="load", timeout=20_000)
            if not page.evaluate("typeof renderMathInElement === 'function'"):
                raise RuntimeError("PDF math renderer did not load")
            errors = page.evaluate(r"""async () => {
              let errors = 0;
              renderMathInElement(document.body, {
                delimiters: [{left:'$$',right:'$$',display:true},{left:'\\[',right:'\\]',display:true},
                  {left:'\\(',right:'\\)',display:false},{left:'$',right:'$',display:false}],
                errorCallback: () => { errors++; }, throwOnError: true
              });
              await document.fonts.ready;
              for (const formula of document.querySelectorAll('.katex-display')) {
                const math = formula.querySelector('.katex-html');
                if (!math) continue;
                const width = math.getBoundingClientRect().width;
                if (width > formula.clientWidth) math.style.zoom = String(formula.clientWidth / width);
              }
              return errors;
            }""")
            if errors:
                raise ValueError("试卷含无法排版的公式，请检查当前试卷中的 LaTeX")
            return page.pdf(format="A4", prefer_css_page_size=True, print_background=True)
        finally:
            browser.close()
