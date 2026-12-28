"""Tables from an HTML page as lists of rows of plain text (the standard library's parser; no other packages)."""
import re
from html.parser import HTMLParser


class _Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.stack = [], []
        self.row = self.cell = None
        self.heading, self.last = None, ""
        self.incap = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            self.stack.append({"heading": self.last, "caption": "", "rows": []})
        elif re.fullmatch(r"h[1-6]", tag):
            self.heading = ""
        elif tag == "caption":
            self.incap = True
        elif tag == "tr" and self.stack:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = [""]
            self.span = int(a.get("colspan") or 1) if (a.get("colspan") or "1").isdigit() else 1
        elif tag == "br":
            self.handle_data(" ")

    def handle_endtag(self, tag):
        if tag == "table" and self.stack:
            self.tables.append(self.stack.pop())
        elif re.fullmatch(r"h[1-6]", tag) and self.heading is not None:
            self.last, self.heading = tidy(self.heading), None
        elif tag == "caption":
            self.incap = False
        elif tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row += [tidy(self.cell[0])] + [""] * (self.span - 1)
            self.cell = None
        elif tag == "tr" and self.row is not None and self.stack:
            self.stack[-1]["rows"].append(self.row)
            self.row = None

    def handle_data(self, d):
        if self.cell is not None:
            self.cell[0] += d
        elif self.incap and self.stack:
            self.stack[-1]["caption"] += d
        elif self.heading is not None:
            self.heading += d


def tidy(s):
    return re.sub(r"\s+", " ", s.replace(" ", " ").replace("−", "-").replace("–", "-")).strip()


def tables(html_text):
    p = _Tables()
    p.feed(html_text)
    for t in p.tables:
        t["caption"] = tidy(t["caption"])
    return p.tables


def number(s):
    """'-39,316' or '(1,234)' or '42.1' -> float; None if it isn't a number."""
    s = s.replace(",", "").replace("$", "").replace("%", "").strip()
    s = re.sub(r"\s", "", s)
    if m := re.fullmatch(r"\((\d+(\.\d+)?)\)", s):
        return -float(m.group(1))
    return float(s) if re.fullmatch(r"-?\d+(\.\d+)?", s) else None
