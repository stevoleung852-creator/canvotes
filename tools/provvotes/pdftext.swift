// The text of a PDF with its layout kept: one line per printed line, a form feed between pages, and gaps between
// columns shown as runs of spaces (each character column is 3 points wide). Used by common.pdf_text().
//     pdftext file.pdf > file.txt
// Each word is placed with PDFKit's selection for it, and has to read the same there as in the page's text.
import Foundation
import PDFKit

guard CommandLine.arguments.count == 2, let doc = PDFDocument(url: URL(fileURLWithPath: CommandLine.arguments[1])) else {
    FileHandle.standardError.write(Data("can't open the PDF\n".utf8)); exit(1)
}
struct Word { let s: String; let box: CGRect }
let gaps = CharacterSet.whitespacesAndNewlines
var out = "", wrong = 0, total = 0
for n in 0..<doc.pageCount {
    guard let page = doc.page(at: n) else { continue }
    let text = (page.string ?? "") as NSString
    var words: [Word] = []
    var i = 0
    while i < text.length {
        let start = text.rangeOfCharacter(from: gaps.inverted, range: NSRange(location: i, length: text.length - i))
        if start.location == NSNotFound { break }
        let end = text.rangeOfCharacter(from: gaps, range: NSRange(location: start.location, length: text.length - start.location))
        let stop = end.location == NSNotFound ? text.length : end.location
        let r = NSRange(location: start.location, length: stop - start.location), s = text.substring(with: r)
        total += 1
        if let found = page.selection(for: r) {
            if (found.string ?? "").trimmingCharacters(in: gaps) != s { wrong += 1 }
            words.append(Word(s: s, box: found.bounds(for: page)))
        } else { wrong += 1 }
        i = stop
    }
    // Words whose lower edges are within a few points of each other are on one line.
    var lines: [(y: CGFloat, words: [Word])] = []
    for w in words.sorted(by: { $0.box.minY > $1.box.minY }) {
        if let last = lines.last, last.y - w.box.minY < 3 { lines[lines.count - 1].words.append(w) } else { lines.append((w.box.minY, [w])) }
    }
    for line in lines {
        var s = "", end: CGFloat = -1
        for w in line.words.sorted(by: { $0.box.minX < $1.box.minX }) {
            if end < 0 || w.box.minX - end > 9 {
                s += String(repeating: " ", count: max(end < 0 ? 0 : 3, Int(w.box.minX / 3) - s.count))
            } else {
                s += " "
            }
            s += w.s
            end = w.box.maxX
        }
        out += s + "\n"
    }
    out += "\u{0C}"
}
if wrong > 0 {
    FileHandle.standardError.write(Data("\(wrong) of \(total) words couldn't be placed\n".utf8)); exit(2)
}
FileHandle.standardOutput.write(Data(out.utf8))
