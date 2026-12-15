"""Turn a Wikipedia article's rendered HTML (index.php?oldid=REV&action=render)
into a standalone sample page: drops citations, edit links, reference and
link sections, and wraps the article with a title and an attribution footer.

Usage: wiki_to_html.py RENDERED.html OUT.html TITLE REVID
"""
import sys

from bs4 import BeautifulSoup

DROP_SECTIONS = {"References", "External links", "Notes", "See also", "Further reading"}


def main(src, out, title, revid):
    soup = BeautifulSoup(open(src, "rb").read(), "html.parser")
    for el in soup.select("sup.reference, .mw-editsection, style, link, .reflist, .navbox, "
                          ".shortdescription, .mw-empty-elt, figure, .hatnote, .noprint, .metadata"):
        el.decompose()
    for h in soup.find_all("h2"):
        if h.get_text(strip=True) in DROP_SECTIONS:
            section = h.find_parent("section")
            (section or h).decompose()
    for el in soup.find_all(True):
        for attr in [a for a in el.attrs if a not in ("href", "colspan", "rowspan")]:
            del el[attr]
    url = f"https://en.wikipedia.org/w/index.php?oldid={revid}"
    page = (
        "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
        f"<title>{title} - Wikipedia</title></head>\n<body><main><h1>{title}</h1>\n"
        f"{soup.decode()}\n</main>\n<footer><p>From Wikipedia, revision {revid} ({url}). "
        "Text is available under the Creative Commons Attribution-ShareAlike 4.0 License.</p></footer>\n"
        "</body></html>\n"
    )
    open(out, "w", encoding="utf-8").write(page)


if __name__ == "__main__":
    main(*sys.argv[1:5])
