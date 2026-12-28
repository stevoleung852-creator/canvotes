// Text of a PDF, page by page, using macOS's PDFKit:  pdftext <file.pdf> <out.txt>
import Foundation
import PDFKit

let a = CommandLine.arguments
guard a.count == 3, let doc = PDFDocument(url: URL(fileURLWithPath: a[1])) else { exit(1) }
var out = ""
for i in 0..<doc.pageCount { out += "\n[[page \(i + 1)]]\n" + (doc.page(at: i)?.string ?? "") }
try! out.write(toFile: a[2], atomically: true, encoding: .utf8)
