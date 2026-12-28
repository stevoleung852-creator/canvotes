// Runs the app's own title, feed and calendar code for tools/test_watch.py. One JSON request per line in, one answer per line out.
import Foundation

struct Request: Decodable {
    let what: String
    var title: String?, place: Jurisdiction?, rules: [[String]]?
    var text: String?, feed: VideoFeed?, now: String?
    var sittings: ChamberSittings?, day: String?
}
func answer(_ r: Request) -> [String: Any] {
    switch r.what {
    case "title":
        let (day, short) = ChannelFeed.titleDate(r.title!, place: r.place!)
        return ["day": day ?? "", "title": short, "kind": ChannelFeed.kind(short, rules: r.rules!)]
    case "feed":
        let now = ISO8601DateFormatter().date(from: r.now!)!
        return ["videos": ChannelFeed.videos(Data(r.text!.utf8), for: r.feed!, now: now).map { ["id": $0.id, "t": $0.t, "k": $0.k, "d": $0.d, "up": $0.up == true] as [String: Any] }]
    case "sitting":
        let (status, detail) = r.sittings!.status(on: r.day!)
        return ["status": status.label, "detail": detail ?? ""]
    case "house":
        let (live, words) = ChamberGuide.house(r.text!)
        return ["live": live.map { $0 ? "yes" : "no" } ?? "unknown", "words": words ?? ""]
    case "quebec": return ["live": ChamberGuide.quebec(Data(r.text!.utf8)).map { $0 ? "yes" : "no" } ?? "unknown"]
    case "novascotia": return ["words": ChamberGuide.novaScotia(r.text!) ?? ""]
    case "localday": return ["day": ChamberGuide.date(r.place!, at: ISO8601DateFormatter().date(from: r.now!)!)]
    default: fatalError(r.what)
    }
}
while let line = readLine() {
    let r = try! JSONDecoder().decode(Request.self, from: Data(line.utf8))
    print(String(decoding: try! JSONSerialization.data(withJSONObject: answer(r), options: .sortedKeys), as: UTF8.self))
}
