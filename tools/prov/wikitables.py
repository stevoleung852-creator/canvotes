"""Read the per-riding result tables of Wikipedia election articles (wikitext) with the standard library.

    text = article(slug, revision, cache_path)      one fixed revision, cached
    party_seats(text)      -> [(riding, [cand, ...])]   provinces and Yukon ("candlist" tables, one column per party)
    territory_seats(text)  -> [(riding, [cand, ...])]   Northwest Territories and Nunavut (no parties)

cand = {"col": column heading, "mark": party mark in brackets or "", "name", "votes" (None if the cell has none),
        "elected", "acclaimed"}
Only text is read; nothing in an article is followed or run.
"""
import html
import json
import os
import re
import time
import urllib.parse
import urllib.request

UA = "CanVotes-data/1.0"
# A bracketed word in a candidate's cell that names a party. Any other bracket is a nickname and stays in the name.
MARKS = ("Independent", "Ind.", "Ind", "KISS", "PANB", "NL Alliance", "FNP", "Green")


def article(slug, revision, cache):
    """Wikitext of one revision of an article, from the cache when it's there."""
    if not os.path.exists(cache):
        url = ("https://en.wikipedia.org/w/api.php?action=parse&oldid=%d&prop=wikitext%%7Crevid"
               "&format=json&formatversion=2" % revision)
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
            d = json.load(r)["parse"]
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache + ".part", "w", encoding="utf-8") as f:
            json.dump({"title": d["title"], "revid": d["revid"], "wikitext": d["wikitext"]}, f, ensure_ascii=False)
        os.replace(cache + ".part", cache)
        time.sleep(4)
    with open(cache, encoding="utf-8") as f:
        d = json.load(f)
    if d["revid"] != revision or d["title"].replace(" ", "_") != urllib.parse.unquote(slug):
        raise SystemExit("%s holds %s revision %s, expected %s revision %s"
                         % (cache, d["title"], d["revid"], slug, revision))
    return d["wikitext"]


# ---------------------------------------------------------------- wikitext -> grid of cells
def _strip_refs(s):
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    s = re.sub(r"<ref[^>/]*/>", "", s)
    return re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)


def _drop_templates(s):
    """Party-colour templates become a mark (that is how these tables show the winner); others are removed."""
    s = re.sub(r"\{\{\s*Canadian party colou?r\s*\|([^{}|]*)\|([^{}|]*)(?:\|[^{}]*)?\}\}",
               lambda m: "\x01%s\x02" % m.group(2).strip(), s, flags=re.I)
    s = re.sub(r"\{\{\s*nowrap\s*\|([^{}]*)\}\}", r"\1", s, flags=re.I)
    prev = None
    while prev != s:
        prev, s = s, re.sub(r"\{\{[^{}]*\}\}", "", s)
    return s


def _plain(s):
    s = re.sub(r"\x01[^\x02]*\x02", "", s)
    s = re.sub(r"\[\[(?:File|Image):[^\]]*\]\]", "", s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"\[https?://\S+\s*([^\]]*)\]", r"\1", s)
    s = re.sub(r"<br\s*/?\s*>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s).replace("'''", "").replace("''", "")
    return html.unescape(s).replace("\xa0", " ").strip()


def _split(s, sep):
    """Split on a separator that isn't inside a [[link]]."""
    out, depth, cur, i = [], 0, "", 0
    while i < len(s):
        if s.startswith("[[", i):
            depth, cur, i = depth + 1, cur + "[[", i + 2
        elif s.startswith("]]", i):
            depth, cur, i = depth - 1, cur + "]]", i + 2
        elif depth == 0 and s.startswith(sep, i) and not (sep == "|" and s.startswith("||", i)):
            out.append(cur)
            cur, i = "", i + len(sep)
        else:
            cur, i = cur + s[i], i + 1
    return out + [cur]


def _cells(row):
    cells = []
    for line in row.split("\n"):
        if re.match(r"\s*[|!](?![}\-+])", line):
            for part in _split(re.sub(r"^\s*[|!]", "", line), "||"):
                a = _split(part, "|")
                if len(a) > 1 and (re.search(r"=|\x01", a[0]) or not a[0].strip()) and "[[" not in a[0]:
                    cells.append([a[0], "|".join(a[1:])])
                else:
                    cells.append(["", part])
        elif cells:
            cells[-1][1] += "\n" + line
    return cells


def _grid(body):
    """Rows of cells with row and column spans laid out; `start` is False on the repeats of a spanning cell."""
    pending, out = {}, []
    for r in re.split(r"\n\s*\|-[^\n]*", body):
        queue = _cells(r)
        if not queue:
            continue
        line, c = {}, 0
        while queue or any(k >= c for k in pending):
            if c in pending:
                cell, left = pending[c]
                line[c] = dict(cell, start=False)
                if left > 1:
                    pending[c] = (cell, left - 1)
                else:
                    del pending[c]
                c += 1
                continue
            if not queue:
                c = min(k for k in pending if k > c)
                continue
            attrs, raw = queue.pop(0)
            rows = int((re.search(r'rowspan\s*=\s*"?(\d+)', attrs) or [0, 1])[1])
            cols = int((re.search(r'colspan\s*=\s*"?(\d+)', attrs) or [0, 1])[1])
            colour = re.search(r"\x01([^\x02]*)\x02", attrs) or re.search(r"\x01([^\x02]*)\x02", raw)
            cell = {"attrs": attrs, "text": _plain(raw), "colour": colour.group(1) if colour else None}
            for k in range(cols):
                line[c] = dict(cell, start=k == 0)
                if rows > 1:
                    pending[c] = (cell, rows - 1)
                c += 1
        out.append([line[k] for k in sorted(line)])
    return out


def _tidy(name):
    return re.sub(r"\s+", " ", name).strip(" -–*‡†,\n")


# ---------------------------------------------------------------- provinces and Yukon
def party_seats(text):
    s = re.sub(r"\{\{\s*Canadian politics/candlist header\s*\|([^{}]*)\}\}",
               lambda m: "\x03%s\x04" % m.group(1), _strip_refs(text), flags=re.I)
    s, out = _drop_templates(s), []
    for m in re.finditer(r"\x03([^\x04]*)\x04", s):
        columns = [p.strip() for p in m.group(1).split("|") if "=" not in p and p.strip()]
        rest = s[m.end():]
        end = re.search(r"\n\s*\|\}|\x03|\n==", rest)
        for line in _grid(rest[:end.start()] if end else rest):
            if "whitesmoke" not in line[0]["attrs"] or not line[0]["start"]:
                continue
            cands = []
            for i, col in enumerate(columns):          # each party has a colour cell, then a candidate cell
                if 2 + 2 * i >= len(line):
                    break
                won, cell = bool(line[1 + 2 * i]["colour"]), line[2 + 2 * i]["text"]
                if not cell.strip("-—– \n"):
                    continue
                acclaimed = bool(re.search("acclam", cell, re.I))
                body = re.sub(r"\(?\s*[\d.,]+\s*%\s*\)?", "", cell)
                votes = re.findall(r"\d[\d,]*", body)
                marks = [x for x in re.findall(r"\(([^()]*)\)", body) if x in MARKS]
                name = re.sub(r"\s*[-–]?\s*\d[\d,]*\s*[-–]?\s*$", "", body.split("won by")[0].strip())
                name = re.sub(r"\((?:%s)\)" % "|".join(map(re.escape, MARKS)), "", name)
                cands.append({"col": col, "mark": marks[0] if marks else "", "name": _tidy(name),
                              "votes": 0 if acclaimed else int(votes[-1].replace(",", "")) if votes else None,
                              "elected": won, "acclaimed": acclaimed})
            out.append((re.sub(r"^\d+\.\s*", "", line[0]["text"].split("\n")[0]).strip(), cands))
    return out


# ---------------------------------------------------------------- Northwest Territories and Nunavut
def _person(name, votes, acclaimed=False):
    name = re.sub(r"\((?:X|inc\.?)\)", "", name)
    return {"col": "", "mark": "", "name": _tidy(name), "votes": votes, "elected": False, "acclaimed": acclaimed}


def _people(cell):
    """One table cell, which may hold several "name / votes, share" pairs."""
    cell = cell.strip()
    if not cell:
        return []
    if re.search("acclaim", cell, re.I):
        return [_person(re.sub(r"\(?acclaim\w*\)?.*", "", cell, flags=re.I | re.S), 0, True)]
    pairs = re.finditer(r"([^\d\n:]+?)\s*[:\n]\s*(\d[\d,]*)(?:\s*,?\s*\(?\d+(?:\.\d+)?%\)?)?", cell)
    return [_person(m.group(1), int(m.group(2).replace(",", ""))) for m in pairs]


def territory_seats(text):
    """The candidate with the most votes comes first and is the member elected (ties are settled by the caller)."""
    s, out = _strip_refs(text), []
    tables = [m.group(0) for m in re.finditer(r"\n\{\|.*?\n\|\}", s, re.S)]
    row = r"colour\|N[TU]\|Independent\|row\}\}\n\|\s*(.+?)\n"
    if sum("Total Valid Ballots" in t for t in tables) > 5:                    # one table per riding, colour rows
        for t in tables:
            if "Total Valid Ballots" not in t and "cclaim" not in t:
                continue
            riding = re.search(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", t).group(1).strip("'")
            people = [_person(_plain(a), int(b.replace(",", "")))
                      for a, b in re.findall(row + r"\|\s*'*([\d,]+)'*\s*\n", t)]
            out.append((riding, people or [_person(_plain(a), 0, True) for a in re.findall(row, t)]))
    elif len(re.findall(r"\n===\s*\[\[[^\]]*\]\]\s*===", s)) > 5:              # a heading, then a table, per riding
        for m in re.finditer(r"\n===\s*\[\[(?:[^\]|]*\|)?([^\]]*)\]\]\s*===(.*?)\n\|\}", s, re.S):
            people = []
            for r in _grid(_drop_templates(m.group(2)[m.group(2).find("{|") + 2:])):
                if len(r) < 2 or re.match(r"Candidate|Blank|Total|Registered", _tidy(r[0]["text"])):
                    continue
                v = re.sub(r"[^\d]", "", r[1]["text"])
                people.append(_person(r[0]["text"], int(v or 0), not v))
            out.append((m.group(1), people))
    else:                                                                       # one row per riding
        for t in tables:
            g = _grid(_drop_templates(t))
            head = next((r for r in g if re.match("District", r[0]["text"]) and len(r) > 4), None)
            if not head:
                continue
            cols = [i for i, c in enumerate(head)
                    if re.match(r"Winner|2nd|3rd|4th|5th|6th|Second|Third|Fourth|Fifth|Sixth|Others|Candidates",
                                c["text"])]
            for r in g[g.index(head) + 1:]:
                people = [p for i in cols if i < len(r) and r[i]["start"] for p in _people(r[i]["text"])]
                out.append((r[0]["text"].split("\n")[0].strip(), people))
    return out
