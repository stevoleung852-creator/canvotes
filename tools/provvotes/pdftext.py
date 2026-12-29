"""The text of a PDF with its layout kept: one line per printed line, a form feed between pages, and gaps between
columns shown as runs of spaces (each character column is 3 points wide). The same as pdftext.swift, for machines
without macOS's PDFKit. Needs pypdfium2 (python3 -m pip install pypdfium2).
"""
import ctypes


def words(page):
    """[(text, left, bottom, right)] of every word on the page."""
    import pypdfium2.raw as pdfium
    tp = page.get_textpage()
    out, now, box = [], None, pdfium.FS_RECTF()
    for i in range(tp.count_chars()):
        ch = chr(pdfium.FPDFText_GetUnicode(tp, i))
        if ch.isspace() or ch in "\x00￾￿" or pdfium.FPDFText_IsGenerated(tp, i) == 1:
            now = None
            continue
        if ch == "\x02":     # how pdfium marks a hyphen at the end of a line
            ch = "-"
        if not pdfium.FPDFText_GetLooseCharBox(tp, i, ctypes.byref(box)):
            raise ValueError(f"character {i} ({ch!r}) has no place on the page")
        if now is None or box.left < now[1]:      # it carries on at the start of the next line after a hyphen
            now = [ch, box.left, box.bottom, box.right]
            out.append(now)
        else:
            now[0] += ch
            now[1], now[2], now[3] = min(now[1], box.left), min(now[2], box.bottom), max(now[3], box.right)
    return out


def pdftext(path):
    import pypdfium2
    out = []
    with pypdfium2.PdfDocument(str(path)) as doc:
        for page in doc:
            # Words whose lower edges are within a few points of each other are on one line.
            lines = []
            for w in sorted(words(page), key=lambda w: -w[2]):
                if lines and lines[-1][0] - w[2] < 3:
                    lines[-1][1].append(w)
                else:
                    lines.append((w[2], [w]))
            for _, line in lines:
                s, end = "", -1
                for text, left, _, right in sorted(line, key=lambda w: w[1]):
                    if end < 0 or left - end > 9:
                        s += " " * max(0 if end < 0 else 3, int(left / 3) - len(s))
                    else:
                        s += " "
                    s += text
                    end = right
                out.append(s + "\n")
            out.append("\f")
    return "".join(out)
