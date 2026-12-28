"""Read .xlsx and old binary .xls (BIFF8) workbooks with the standard library.

    for name, rows in sheets.book(path):   rows = list of lists of str/float/""
Numbers come back as float (int when whole), text as str. Only cell values are
read (formulas give their stored result); formats, dates and styles are not.
"""
import re
import struct
import xml.etree.ElementTree as ET
import zipfile

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def book(path):
    with open(path, "rb") as f:
        magic = f.read(8)
    return _xls(path) if magic == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" else _xlsx(path)


def _num(v):
    v = float(v)
    return int(v) if v == int(v) else v


def _dense(cells):
    """{(row, col): value} -> list of rows, blank cells = ''."""
    rows = {}
    for (r, c), v in cells.items():
        rows.setdefault(r, {})[c] = v
    return [[d.get(i, "") for i in range(max(d) + 1)] for _, d in sorted(rows.items())]


def _xlsx(path):
    z = zipfile.ZipFile(path)
    strings = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(NS + "si"):
            strings.append("".join(t.text or "" for t in si.iter(NS + "t")))
    target = {r.get("Id"): r.get("Target")
              for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    for s in ET.fromstring(z.read("xl/workbook.xml")).iter(NS + "sheet"):
        t = target[s.get(REL)]
        t = t.lstrip("/") if t.startswith("/") else "xl/" + t
        cells = {}
        for r, row in enumerate(ET.fromstring(z.read(t)).iter(NS + "row")):
            for c in row.iter(NS + "c"):
                v, inline, kind = c.find(NS + "v"), c.find(NS + "is"), c.get("t")
                if inline is not None:
                    x = "".join(t.text or "" for t in inline.iter(NS + "t"))
                elif v is None or v.text is None:
                    continue
                elif kind == "s":
                    x = strings[int(v.text)]
                elif kind in ("str", "e", "b"):
                    x = v.text
                else:
                    x = _num(v.text)
                k = 0
                for ch in re.match(r"[A-Z]+", c.get("r")).group(0):
                    k = k * 26 + ord(ch) - 64
                cells[(r, k - 1)] = x
        yield s.get("name"), _dense(cells)


def _ole_stream(data):
    """The Workbook stream of an OLE2 compound file."""
    size = 1 << struct.unpack_from("<H", data, 30)[0]
    mini = 1 << struct.unpack_from("<H", data, 32)[0]
    dir_start, cutoff, minifat = (struct.unpack_from("<I", data, 48)[0],
                                  struct.unpack_from("<I", data, 56)[0],
                                  struct.unpack_from("<I", data, 60)[0])
    difat = list(struct.unpack_from("<109I", data, 76))
    nxt = struct.unpack_from("<I", data, 68)[0]
    while nxt < 0xFFFFFFFC:
        s = struct.unpack_from("<%dI" % (size // 4), data, (nxt + 1) * size)
        difat += s[:-1]
        nxt = s[-1]
    fat = []
    for sec in difat:
        if sec < 0xFFFFFFFC:
            fat += struct.unpack_from("<%dI" % (size // 4), data, (sec + 1) * size)

    def chain(start):
        out, seen = [], set()
        while start < 0xFFFFFFFC and start not in seen:
            seen.add(start)
            out.append(data[(start + 1) * size:(start + 2) * size])
            start = fat[start]
        return b"".join(out)

    directory = chain(dir_start)
    entries = []
    for i in range(0, len(directory) - 127, 128):
        n = struct.unpack_from("<H", directory, i + 64)[0]
        name = directory[i:i + max(0, n - 2)].decode("utf-16-le", "replace")
        start, length = struct.unpack_from("<II", directory, i + 116)
        entries.append((name, directory[i + 66], start, length))
    root = [e for e in entries if e[1] == 5][0]
    _, _, start, length = [e for e in entries if e[0] in ("Workbook", "Book")][0]
    if length >= cutoff:
        return chain(start)[:length]
    small, table = chain(root[2]), chain(minifat)
    table = struct.unpack("<%dI" % (len(table) // 4), table)
    out = []
    while start < 0xFFFFFFFC:
        out.append(small[start * mini:(start + 1) * mini])
        start = table[start]
    return b"".join(out)[:length]


def _sst(chunks):
    """Shared strings; a string may run over into the next CONTINUE record."""
    out, n, pos, data = [], 0, 8, chunks[0]
    count = struct.unpack_from("<I", data, 4)[0]

    def more():
        nonlocal n, pos, data
        n += 1
        pos, data = 0, chunks[n]

    while len(out) < count:
        if pos >= len(data):
            more()
        chars, flags = struct.unpack_from("<HB", data, pos)
        pos += 3
        runs = ext = 0
        if flags & 8:
            runs = struct.unpack_from("<H", data, pos)[0]
            pos += 2
        if flags & 4:
            ext = struct.unpack_from("<I", data, pos)[0]
            pos += 4
        text = ""
        while chars:
            if pos >= len(data):
                more()
                flags = data[0]
                pos = 1
            wide = 2 if flags & 1 else 1
            take = min(chars, (len(data) - pos) // wide)
            text += data[pos:pos + take * wide].decode("utf-16-le" if wide == 2 else "latin-1")
            pos += take * wide
            chars -= take
        skip = runs * 4 + ext
        while skip:
            if pos >= len(data):
                more()
            step = min(skip, len(data) - pos)
            pos += step
            skip -= step
        out.append(text)
    return out


def _rk(v):
    x = float(v >> 2 if not v & 0x80000000 else (v >> 2) - (1 << 30)) if v & 2 else \
        struct.unpack("<d", struct.pack("<II", 0, v & 0xFFFFFFFC))[0]
    return _num(x / 100 if v & 1 else x)


def _xls(path):
    data = _ole_stream(open(path, "rb").read())
    records, pos = [], 0
    while pos + 4 <= len(data):
        kind, n = struct.unpack_from("<HH", data, pos)
        records.append((pos, kind, data[pos + 4:pos + 4 + n]))
        pos += 4 + n
    names, strings = {}, []
    for i, (_, kind, d) in enumerate(records):
        if kind == 0x85:
            start, _, n, wide = struct.unpack_from("<IHBB", d, 0)
            raw = d[8:8 + n * (2 if wide & 1 else 1)]
            names[start] = raw.decode("utf-16-le" if wide & 1 else "latin-1")
        elif kind == 0xFC:
            chunks, j = [d], i + 1
            while records[j][1] == 0x3C:
                chunks.append(records[j][2])
                j += 1
            strings = _sst(chunks)
    cells, name = None, None
    for start, kind, d in records:
        if kind == 0x809 and start in names:
            cells, name = {}, names[start]
        elif cells is None:
            continue
        elif kind == 0x0A:
            yield name, _dense(cells)
            cells = None
        elif kind == 0xFD:
            r, c, _, k = struct.unpack_from("<HHHI", d, 0)
            cells[(r, c)] = strings[k]
        elif kind == 0x203:
            r, c, _, v = struct.unpack_from("<HHHd", d, 0)
            cells[(r, c)] = _num(v)
        elif kind == 0x27E:
            r, c, _, v = struct.unpack_from("<HHHI", d, 0)
            cells[(r, c)] = _rk(v)
        elif kind == 0xBD:
            r, c = struct.unpack_from("<HH", d, 0)
            for k in range((len(d) - 6) // 6):
                cells[(r, c + k)] = _rk(struct.unpack_from("<I", d, 6 + 6 * k)[0])
        elif kind == 0x06 and d[12:14] != b"\xff\xff":
            r, c, _, v = struct.unpack_from("<HHHd", d, 0)
            cells[(r, c)] = _num(v)
