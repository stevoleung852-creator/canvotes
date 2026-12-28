"""A small .xlsx reader using only the standard library: sheet names, and each sheet's cells as a grid."""
import re
import xml.etree.ElementTree as ET
import zipfile

MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _col(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group():
        n = n * 26 + ord(ch) - 64
    return n - 1


class Workbook:
    def __init__(self, path):
        self.zip = zipfile.ZipFile(path)
        names = set(self.zip.namelist())
        self.strings = []
        if "xl/sharedStrings.xml" in names:
            for si in ET.fromstring(self.zip.read("xl/sharedStrings.xml")).iter(MAIN + "si"):
                # Phonetic runs (rPh) aren't part of the text.
                self.strings.append("".join(t.text or "" for el in si if el.tag != MAIN + "rPh" for t in el.iter(MAIN + "t")))
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(self.zip.read("xl/_rels/workbook.xml.rels"))}
        self.sheets = {}
        for s in ET.fromstring(self.zip.read("xl/workbook.xml")).iter(MAIN + "sheet"):
            target = rels[s.get(REL + "id")].lstrip("/")
            self.sheets[s.get("name")] = target if target.startswith("xl/") else "xl/" + target

    def rows(self, sheet):
        """The sheet as a list of rows; each cell a float, a string or None."""
        out = []
        for row in ET.fromstring(self.zip.read(self.sheets[sheet])).iter(MAIN + "row"):
            cells = {}
            for c in row.iter(MAIN + "c"):
                v, kind = c.find(MAIN + "v"), c.get("t")
                if kind == "inlineStr":
                    val = "".join(t.text or "" for t in c.iter(MAIN + "t"))
                elif v is None or v.text is None:
                    continue
                elif kind == "s":
                    val = self.strings[int(v.text)]
                elif kind in ("str", "e", "b"):
                    val = v.text
                else:
                    val = float(v.text)
                cells[_col(c.get("r"))] = val
            out.append([cells.get(i) for i in range(max(cells) + 1)] if cells else [])
        return out
