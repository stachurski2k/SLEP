"""Sprawdza strukturę dokumentacji w docs/site (bez zależności, sama biblioteka standardowa).

    python3 scripts/check-docs.py

- każda strona z docs/site/assets/pages.js istnieje, a każdy plik .html jest na tej liście;
- strona ma jedno <h1>, <body data-page> zgodne z nazwą pliku i unikalne id;
- każdy względny link prowadzi do istniejącego pliku, a kotwica do istniejącego id.

Diagramy architektury rysuje JavaScript, więc dla nich nie są sprawdzane nagłówki ani kotwice.
"""

import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

SITE = Path(__file__).resolve().parents[1] / "docs" / "site"
# Diagramy rysuje JavaScript z obiektu DATA; dla nich sprawdzane są tylko pliki i linki.
GENERATED = {"architecture/data-collection.html", "architecture/language-learning.html"}


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.links: list[str] = []
        self.h1 = 0
        self.data_page: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if values.get("id"):
            self.ids.append(values["id"])
        if tag == "h1":
            self.h1 += 1
        if tag == "body":
            self.data_page = values.get("data-page")
        for name in ("href", "src"):
            if tag in ("a", "link", "script") and values.get(name):
                self.links.append(values[name])


def parse(path: Path) -> Page:
    page = Page()
    page.feed(path.read_text(encoding="utf-8"))
    return page


def main() -> int:
    errors: list[str] = []
    listed = re.findall(r'href:\s*"([^"]+)"', (SITE / "assets" / "pages.js").read_text(encoding="utf-8"))
    on_disk = {p.relative_to(SITE).as_posix() for p in SITE.rglob("*.html")}

    for href in listed:
        if href not in on_disk:
            errors.append(f"pages.js: brak pliku {href}")
    for href in sorted(on_disk - set(listed)):
        errors.append(f"{href}: strony nie ma w assets/pages.js")

    pages = {href: parse(SITE / href) for href in on_disk}
    for href, page in sorted(pages.items()):
        if href not in GENERATED:
            if page.h1 != 1:
                errors.append(f"{href}: {page.h1} nagłówków h1 zamiast jednego")
            if page.data_page != href.removesuffix(".html"):
                errors.append(f"{href}: <body data-page> to {page.data_page!r}")
        duplicates = {i for i in page.ids if page.ids.count(i) > 1}
        if duplicates:
            errors.append(f"{href}: powtórzone id {sorted(duplicates)}")
        for link in page.links:
            parts = urlsplit(link)
            if parts.scheme or link.startswith("//") or link.startswith("mailto:"):
                continue
            target = (SITE / href).parent / parts.path if parts.path else SITE / href
            target_rel = target.resolve().relative_to(SITE).as_posix() if target.resolve().is_relative_to(SITE) else None
            if target_rel is None or not target.resolve().exists():
                errors.append(f"{href}: link do nieistniejącego pliku {link}")
                continue
            if parts.fragment and target_rel in pages and target_rel not in GENERATED:
                if parts.fragment not in pages[target_rel].ids:
                    errors.append(f"{href}: kotwica {link} nie istnieje")

    for error in errors:
        print(error)
    print(f"{len(on_disk)} stron, {'błędy: ' + str(len(errors)) if errors else 'OK'}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
