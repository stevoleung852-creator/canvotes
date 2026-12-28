import Foundation

// MARK: - Data (built by tools/fetch_videos.py from official YouTube channels)

struct VideoData: Codable, Sendable {
    /// The day the listings were read, yyyy-MM-dd.
    let fetched: String
    let feeds: [VideoFeed]
}

/// One official channel: whose it is, the official page that links to it, and its recordings, newest first.
struct VideoFeed: Codable, Sendable {
    let channel: String
    let jurisdiction: Jurisdiction
    let source: String
    let link: String
    /// Local time of the legislature, for turning an upload time into a day.
    let zone: String
    /// [kind, pattern] pairs: the first pattern found in a title says what the recording is.
    let rules: [[String]]
    /// Recordings left out when the list was built, because their date wasn't known.
    let undated: Int?
    let videos: [ParliamentVideo]
}

struct RecordingChannel: Identifiable, Hashable, Sendable {
    let id: String
    let name: String
    let jurisdiction: Jurisdiction

    var url: URL { URL(string: "https://www.youtube.com/channel/")!.appending(path: id) }
}

struct ParliamentVideo: Codable, Identifiable, Hashable, Sendable {
    let id: String
    /// Title without its date ("Question Period", "Standing Committee on Community Services").
    let t: String
    /// qt | sitting | committee | statement | press | program | other
    let k: String
    /// The date in the title, yyyy-MM-dd; when the title has none, the day it was uploaded (`up`).
    let d: String
    /// Seconds; 0 when not known yet (a recording found since the app's data was built).
    let len: Int
    var up: Bool? = nil
    var externalOnly: Bool? = nil
    var channel: RecordingChannel? = nil
    enum CodingKeys: String, CodingKey { case id, t, k, d, len, up, externalOnly }

    var jurisdiction: Jurisdiction { channel?.jurisdiction ?? .federal }
    var publisher: String { channel?.name ?? "" }
    /// Who posted it, short: "CPAC", "BC". (CPAC also films premiers, so "Federal" would mislead.)
    var sourceLabel: String { jurisdiction == .federal ? publisher : jurisdiction.shortLabel }
    var kind: VideoKind { VideoKind(rawValue: k) ?? .other }
    var thumbnail: URL? { URL(string: "https://i.ytimg.com/vi/\(id)/mqdefault.jpg") }

    func matches(_ query: String) -> Bool {
        if query.isEmpty || query.contains(id) { return true }
        return publisher.localizedCaseInsensitiveContains(query) ||
               t.localizedCaseInsensitiveContains(query) || kind.label.localizedCaseInsensitiveContains(query)
    }

    func youtubeURL(at seconds: Int = 0) -> URL? {
        URL(string: "https://www.youtube.com/watch?v=\(id)" + (seconds > 0 ? "&t=\(seconds)s" : ""))
    }

    var dayLabel: String {
        VideoLibrary.day.date(from: d)?.formatted(.dateTime.weekday(.wide).day().month(.wide).year()) ?? d
    }
    var dateLabel: String { (up == true ? "Uploaded " : "") + dayLabel }

    /// Nil when the length isn't known.
    var lengthLabel: String? {
        guard len > 0 else { return nil }
        let h = len / 3600, m = (len % 3600) / 60
        return h > 0 ? "\(h)\u{A0}hr\u{A0}\(m)\u{A0}min" : "\(max(m, 1))\u{A0}min"
    }
}

enum VideoKind: String, CaseIterable, Identifiable, Sendable {
    case qt, sitting, committee, statement, press, program, other
    var id: String { rawValue }
    var label: String {
        switch self {
        case .qt: "Question Period"
        case .sitting: "Sitting"
        case .committee: "Committee"
        case .statement: "Members’ statement"
        case .press: "Press conference"
        case .program: "Program"
        case .other: "Other video"
        }
    }
    var symbol: String {
        switch self {
        case .qt: "questionmark.bubble"
        case .sitting: "building.columns"
        case .committee: "person.3"
        case .statement: "text.bubble"
        case .press: "mic"
        case .program: "tv"
        case .other: "star"
        }
    }
}

/// Lookups into the recordings.
struct VideoLibrary: Sendable {
    let videos: [ParliamentVideo]
    let channels: [RecordingChannel]
    let counts: [Jurisdiction: Int]
    /// Recordings left out of the bundled list because their date wasn't known.
    let undated: [Jurisdiction: Int]
    /// The day the bundled listings were read, yyyy-MM-dd.
    let fetched: String?
    /// Question Period by place and day ("federal 2026-12-09"): the longest recording, and for the House the English one.
    private let questionPeriods: [String: ParliamentVideo]
    /// Whole sittings by place and day ("mb 2026-12-03"), in the order they were posted.
    private let sittingDays: [String: [ParliamentVideo]]

    static let day: DateFormatter = {
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_CA")
        f.timeZone = .autoupdatingCurrent   // Date-only labels should not move a day abroad.
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    /// `newer`: recordings read from the channels' own feeds since the data was built, by channel id.
    init(_ data: VideoData?, newer: [String: [ParliamentVideo]] = [:]) {
        var publishers: [RecordingChannel] = []
        var combined: [ParliamentVideo] = []
        var seen = Set<String>()
        for feed in data?.feeds ?? [] {
            let source = RecordingChannel(id: feed.channel, name: feed.source, jurisdiction: feed.jurisdiction)
            publishers.append(source)
            // The built copy wins: it knows each recording's length.
            let known = Set(feed.videos.map(\.id))
            for var video in (newer[feed.channel] ?? []).filter({ !known.contains($0.id) }) + feed.videos
            where seen.insert(video.id).inserted {
                video.channel = source
                combined.append(video)
            }
        }
        channels = publishers
        fetched = data?.fetched
        undated = (data?.feeds ?? []).reduce(into: [:]) { $0[$1.jurisdiction, default: 0] += $1.undated ?? 0 }
        counts = combined.reduce(into: [:]) { $0[$1.jurisdiction, default: 0] += 1 }
        // Newest day first; within a day, the channel's own order.
        videos = combined.enumerated().sorted {
            $0.element.d != $1.element.d ? $0.element.d > $1.element.d : $0.offset < $1.offset
        }.map(\.element)
        questionPeriods = combined.filter { $0.k == "qt" && $0.up != true && ($0.jurisdiction != .federal || $0.t.hasPrefix("Question Period")) }
            .reduce(into: [:]) { days, v in
                let key = "\(v.jurisdiction.rawValue) \(v.d)"
                if v.len > days[key]?.len ?? -1 { days[key] = v }
            }
        sittingDays = Dictionary(grouping: combined.reversed().filter { $0.k == "sitting" && $0.up != true && $0.jurisdiction != .federal }) {
            "\($0.jurisdiction.rawValue) \($0.d)"
        }
    }

    var isEmpty: Bool { videos.isEmpty }

    /// A legislature's recordings of its sitting on a day (yyyy-MM-dd): often one each for the morning and afternoon.
    func sittings(in place: Jurisdiction, on date: String) -> [ParliamentVideo] { sittingDays["\(place.rawValue) \(date)"] ?? [] }

    /// Question Period on a day (yyyy-MM-dd). For the House it is CPAC's, which doesn't post whole sittings.
    func questionPeriod(in place: Jurisdiction, on date: String) -> ParliamentVideo? { questionPeriods["\(place.rawValue) \(date)"] }
}

// MARK: - New recordings, from YouTube's public feed for each channel (its newest 15; no key, no account)

enum ChannelFeed {
    /// What one feed entry says.
    struct Entry: Sendable, Equatable {
        var id = "", channel = "", title = "", link = "", published = ""
    }

    static func url(_ channel: String) -> URL? {
        URL(string: "https://www.youtube.com/feeds/videos.xml?channel_id=" + channel)
    }

    /// The feed's recordings, sorted into kinds the same way as the bundled ones. Leaves out Shorts, anything from
    /// another channel, and streams announced for a later day.
    static func videos(_ data: Data, for feed: VideoFeed, now: Date = .now) -> [ParliamentVideo] {
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_CA")
        f.timeZone = TimeZone(identifier: feed.zone)
        f.dateFormat = "yyyy-MM-dd"
        let today = f.string(from: now)
        return Reader(data).entries.compactMap { e in
            guard e.channel == feed.channel, !e.link.contains("/shorts/"), !e.title.isEmpty,
                  e.id.range(of: #"^[A-Za-z0-9_-]{11}$"#, options: .regularExpression) != nil else { return nil }
            var (day, title) = titleDate(e.title, place: feed.jurisdiction)
            let posted = ISO8601DateFormatter().date(from: e.published)
            let uploaded = posted.map(f.string(from:))
            // A title date a month to a year from when it was posted is a typing mistake or a late upload: go by the
            // day it was posted and keep the title whole. (Decades apart is a recording from the archives.)
            if let named = day.flatMap(f.date(from:)), let posted,
               (31...400).contains(abs(posted.timeIntervalSince(named)) / 86_400) { (day, title) = (nil, e.title) }
            guard let d = day ?? uploaded, d <= today else { return nil }
            return ParliamentVideo(id: e.id, t: title, k: kind(title, rules: feed.rules), d: d, len: 0,
                                   up: day == nil ? true : nil)
        }
    }

    static func kind(_ title: String, rules: [[String]]) -> String {
        let t = title.lowercased().replacingOccurrences(of: "’", with: "'")
        return rules.first { $0.count == 2 && t.range(of: $0[1], options: .regularExpression) != nil }?[0] ?? "other"
    }

    // MARK: Dates in titles (the same rules as title_date in tools/fetch_videos.py)

    private static let english: [String: Int] = {
        var m = ["sept": 9]
        let en = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
        for (i, name) in en.enumerated() { m[name] = i + 1; m[String(name.prefix(3))] = i + 1 }
        return m
    }()
    private static let french: [String: Int] = {
        var m: [String: Int] = [:]
        let fr = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
        for (i, name) in fr.enumerated() { m[name] = i + 1; m[name.folding(options: .diacriticInsensitive, locale: nil)] = i + 1 }
        return m
    }()
    /// Dates in titles from before these channels had recordings name a day in history, or are typing mistakes.
    private static let earliest: [Jurisdiction: String] = [.qc: "2005-01-01", .mb: "2019-01-01"]

    /// ("2026-12-09", "Question Period") from "Question Period – December 9, 2026". A title with two different dates,
    /// or a date that can be read two ways, counts as having none.
    static func titleDate(_ title: String, place: Jurisdiction) -> (String?, String) {
        func names(_ months: [String: Int]) -> String { months.keys.sorted { $0.count > $1.count }.joined(separator: "|") }
        // Month day year, day month year, and the French order; where the month and the day are in each.
        let named = [
            (english, "(?i)\\b(\(names(english)))\\.?\\s*(\\d{1,2})(?:st|nd|rd|th)?\\s*[,.]?\\s*((?:19|20)\\d\\d)\\b", 0, 1),
            (english, "(?i)\\b(\\d{1,2})(?:er|st|nd|rd|th)?\\s+(\(names(english)))\\.?,?\\s+((?:19|20)\\d\\d)\\b", 1, 0),
            (french, "(?i)\\b(\\d{1,2})(?:er)?\\s+(\(names(french)))\\s+((?:19|20)\\d\\d)\\b", 1, 0),
        ]
        var found: [(day: String, range: Range<String.Index>)] = []
        for (months, pattern, monthAt, dayAt) in named where found.isEmpty {
            for (range, g) in groups(pattern, in: title) {
                if let month = months[g[monthAt].lowercased()], let day = Int(g[dayAt]), let year = Int(g[2]),
                   let iso = iso(year, month, day) { found.append((iso, range)) }
            }
        }
        if found.isEmpty {
            for (range, g) in groups(#"\b(20\d\d)-(\d\d)-(\d\d)\b"#, in: title) {
                if let year = Int(g[0]), let month = Int(g[1]), let day = Int(g[2]), let iso = iso(year, month, day) { found.append((iso, range)) }
            }
        }
        if found.isEmpty, let (range, g) = groups(#"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b"#, in: title).first,
           let a = Int(g[0]), let b = Int(g[1]), let year = Int(g[2]) {
            // Newfoundland and Labrador writes month/day. Elsewhere only take one that can't be misread.
            if place == .nl || (b > 12 && a <= 12) {
                if let day = iso(year, a, b) { found = [(day, range)] }
            } else if a > 12, b <= 12, let day = iso(year, b, a) { found = [(day, range)] }
        }
        guard let first = found.first, Set(found.map(\.day)).count == 1, first.day >= earliest[place] ?? "" else { return (nil, title) }
        let before = title[..<first.range.lowerBound].trimmingSuffix(" -–—|,(:")
        let after = title[first.range.upperBound...].trimmingPrefix(" -–—|,):.")
        let rest = [before, after].filter { !$0.isEmpty }.joined(separator: " · ")
            .replacingOccurrences(of: #"\s{2,}"#, with: " ", options: .regularExpression)
        return (first.day, rest.isEmpty ? title : rest)
    }

    private static func iso(_ year: Int, _ month: Int, _ day: Int) -> String? {
        var c = DateComponents(year: year, month: month, day: day)
        c.calendar = Calendar(identifier: .gregorian)
        return c.isValidDate ? String(format: "%04d-%02d-%02d", year, month, day) : nil
    }

    private static func groups(_ pattern: String, in text: String) -> [(Range<String.Index>, [String])] {
        guard let re = try? NSRegularExpression(pattern: pattern) else { return [] }
        return re.matches(in: text, range: NSRange(text.startIndex..., in: text)).compactMap { m in
            guard let whole = Range(m.range, in: text) else { return nil }
            return (whole, (1..<m.numberOfRanges).map { Range(m.range(at: $0), in: text).map { String(text[$0]) } ?? "" })
        }
    }

    /// Reads the feed's XML. Only the plain fields above are kept.
    private final class Reader: NSObject, XMLParserDelegate {
        private(set) var entries: [Entry] = []
        private var current: Entry?
        private var text = ""
        private var inMedia = false

        init(_ data: Data) {
            super.init()
            let parser = XMLParser(data: data)
            parser.shouldResolveExternalEntities = false
            parser.delegate = self
            parser.parse()
        }
        func parser(_ p: XMLParser, didStartElement name: String, namespaceURI: String?, qualifiedName: String?, attributes a: [String: String] = [:]) {
            text = ""
            switch name {
            case "entry": current = Entry()
            case "media:group": inMedia = true
            case "link" where a["rel"] == "alternate": current?.link = a["href"] ?? ""
            default: break
            }
        }
        func parser(_ p: XMLParser, foundCharacters s: String) { text += s }
        func parser(_ p: XMLParser, didEndElement name: String, namespaceURI: String?, qualifiedName: String?) {
            let value = text.trimmingCharacters(in: .whitespacesAndNewlines)
            switch name {
            case "yt:videoId": current?.id = value
            case "yt:channelId": current?.channel = value
            case "title" where !inMedia: current?.title = value
            case "published": current?.published = value
            case "media:group": inMedia = false
            case "entry":
                if let current { entries.append(current) }
                current = nil
            default: break
            }
            text = ""
        }
    }
}

private extension Substring {
    func trimmingSuffix(_ characters: String) -> String {
        var s = self
        while let last = s.last, characters.contains(last) { s.removeLast() }
        return s.trimmingCharacters(in: .whitespaces)
    }
    func trimmingPrefix(_ characters: String) -> String {
        var s = self
        while let first = s.first, characters.contains(first) { s.removeFirst() }
        return s.trimmingCharacters(in: .whitespaces)
    }
}
