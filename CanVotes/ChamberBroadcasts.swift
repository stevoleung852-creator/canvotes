import Foundation

/// Each chamber's own video page. Terms, captions and controls stay with the legislature.
struct ChamberBroadcast: Identifiable, Sendable {
    enum Chamber: String, Decodable, Sendable { case house, senate, assembly }
    enum Status: Sendable, Equatable {
        case checking
        /// The House's own site says a sitting is in progress.
        case live
        /// The legislature's site lists a live broadcast, which can be the chamber or a committee.
        case broadcasting
        /// On the published calendar for today / marked there as a possible sitting day.
        case today, possible
        /// Nunavut publishes only when a sitting starts and ends.
        case period
        /// The words on the legislature's own home page.
        case site(String)
        case unscheduled, unknown

        var label: String {
            switch self {
            case .checking: "Checking…"
            case .live: "Sitting now"
            case .broadcasting: "Live broadcast now (chamber or committee)"
            case .today: "Sitting today"
            case .possible: "May sit today"
            case .period: "Sitting period under way"
            case .site(let words): words
            case .unscheduled: "No sitting scheduled today"
            case .unknown: "Status unavailable"
            }
        }
        var isLive: Bool { self == .live || self == .broadcasting }
        var isToday: Bool { self == .today || self == .possible || self == .period }
    }
    let place: Jurisdiction
    let chamber: Chamber
    let url: URL
    var status: Status = .checking
    /// "Next: Monday, January 25", today's hours, or the site's own sentence.
    var detail: String?
    /// A limit of the calendar, when there is one.
    var note: String?
    var id: String { place.rawValue + "." + chamber.rawValue }
    var name: String { chamber == .senate ? "Senate" : place.houseName }

    static let directory: [Self] = {
        func page(_ place: Jurisdiction, _ chamber: Chamber, _ path: String) -> Self {
            Self(place: place, chamber: chamber, url: URL(string: "https://" + path)!)
        }
        return [
            page(.federal, .house, "parlvu.parl.gc.ca/Harmony/en"),
            page(.federal, .senate, "senparlvu.parl.gc.ca/Harmony/en"),
            page(.bc, .assembly, "www.leg.bc.ca/parliamentary-business/broadcasts-and-webcasts"),
            page(.ab, .assembly, "www.assembly.ab.ca/assembly-business/watch-the-assembly"),
            page(.sk, .assembly, "www.legassembly.sk.ca/legislative-business/watch-legislative-proceedings/"),
            page(.mb, .assembly, "www.gov.mb.ca/legislature/business/house_broadcasts.html"),
            page(.on, .assembly, "www.ola.org/en/legislative-business/video"),
            page(.qc, .assembly, "www.assnat.qc.ca/en/video-audio/en-direct-webdiffusion.html"),
            page(.nb, .assembly, "www.legnb.ca/en/webcasts"),
            page(.ns, .assembly, "nslegislature.ca/legislative-business/legislative-tv"),
            page(.pe, .assembly, "www.assembly.pe.ca/watch-live"),
            page(.nl, .assembly, "www.assembly.nl.ca/HouseBusiness/Webcast/live_video_audio.aspx"),
            page(.yt, .assembly, "yukonassembly.ca/house-business/coverage-proceedings"),
            page(.nt, .assembly, "www.ntlegislativeassembly.ca/legislative-business/watch-session"),
            page(.nu, .assembly, "assembly.nu.ca/webcasts"),
        ]
    }()

    /// ParlVU's or Senate ParlVU's list of recordings. The address takes a day but the page opens on the newest anyway.
    static func recordings(senate: Bool) -> URL? {
        let day = VideoLibrary.day.string(from: .now).replacingOccurrences(of: "-", with: "")
        return URL(string: "https://\(senate ? "senparlvu" : "parlvu").parl.gc.ca/Harmony/en/View/EventListView/\(day)/-1")
    }
}

// MARK: - Sitting calendars (built by tools/build_sittings.py from each legislature's own calendar)

struct SittingData: Decodable, Sendable {
    /// The day the calendars were read, yyyy-MM-dd.
    let read: String
    let chambers: [ChamberSittings]
}

struct ChamberSittings: Decodable, Sendable {
    let place: Jurisdiction
    let chamber: ChamberBroadcast.Chamber
    /// The calendar's name, and the page it is on.
    let calendar: String
    let page: String
    /// The days the calendar covers (yyyy-MM-dd).
    let from: String
    let to: String
    let days: [String]
    var possible: [String]? = nil
    /// First and last day of each sitting, where the days within it aren't published.
    var periods: [[String]]? = nil
    var hours: String? = nil
    var note: String? = nil

    /// What the calendar says about a day, and the next sitting day on it.
    func status(on day: String) -> (ChamberBroadcast.Status, detail: String?) {
        guard day >= from, day <= to else { return (.unknown, nil) }
        if let periods {
            if let now = periods.first(where: { $0.count == 2 && $0[0] <= day && day <= $0[1] }) {
                return (.period, "Until \(Self.label(now[1])); sitting days aren’t published")
            }
            return (.unscheduled, periods.first { $0[0] > day }.map { "Next sitting starts \(Self.label($0[0]))" })
        }
        if days.contains(day) { return (.today, hours) }
        if possible?.contains(day) == true { return (.possible, "Marked on the calendar as a possible sitting day") }
        return (.unscheduled, next(after: day).map { "Next: \(Self.label($0))" })
    }

    func next(after day: String) -> String? { days.first { $0 > day } }

    static func label(_ day: String) -> String {
        VideoLibrary.day.date(from: day)?.formatted(.dateTime.weekday(.wide).month(.wide).day().year()) ?? day
    }
}

/// Dates always belong to the chamber, even when the phone is overseas.
enum ChamberGuide {
    typealias Status = ChamberBroadcast.Status

    static func calendar(_ place: Jurisdiction) -> Calendar {
        let zone: String = switch place {
        case .federal, .on, .qc: "America/Toronto"
        case .bc: "America/Vancouver"
        case .ab: "America/Edmonton"
        case .sk: "America/Regina"
        case .mb: "America/Winnipeg"
        case .nb: "America/Moncton"
        case .ns, .pe: "America/Halifax"
        case .nl: "America/St_Johns"
        case .yt: "America/Whitehorse"
        case .nt: "America/Yellowknife"
        case .nu: "America/Iqaluit"
        }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: zone)!
        return calendar
    }

    static func date(_ place: Jurisdiction, at now: Date) -> String {
        let c = calendar(place).dateComponents([.year, .month, .day], from: now)
        return String(format: "%04d-%02d-%02d", c.year ?? 0, c.month ?? 0, c.day ?? 0)
    }

    /// The House's home page has a hidden field saying whether a sitting is in progress, and a sentence about the next one.
    static func house(_ html: String) -> (inProgress: Bool?, sentence: String?) {
        let flag = first(#"id="isMeetingInProgress"[^>]*value="(True|False)""#, in: html)
        return (flag.map { $0 == "True" }, first(#"now-in-the-house-subtitle"[^>]*>(.*?)</span>"#, in: html).flatMap(words))
    }

    /// Quebec's list of what its site is broadcasting: {"d":[]} when nothing is.
    static func quebec(_ data: Data) -> Bool? {
        ((try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["d"] as? [Any]).map { !$0.isEmpty }
    }

    /// Nova Scotia's home page says "The House is adjourned", or something else when it isn't. Shown in its own words.
    static func novaScotia(_ html: String) -> String? {
        first(#"<a [^>]*class="[^"]*link-status[^"]*"[^>]*>(.*?)</a>"#, in: html).flatMap(words)
    }

    private static func first(_ pattern: String, in html: String) -> String? {
        guard let re = try? NSRegularExpression(pattern: pattern, options: [.dotMatchesLineSeparators, .caseInsensitive]),
              let m = re.firstMatch(in: html, range: NSRange(html.startIndex..., in: html)),
              let range = Range(m.range(at: 1), in: html) else { return nil }
        return String(html[range])
    }

    /// Plain text of a short piece of a page; nil when it's empty or too long to be a status.
    private static func words(_ html: String) -> String? {
        let text = html.replacingOccurrences(of: "<[^>]+>", with: " ", options: .regularExpression)
            .replacingOccurrences(of: "&nbsp;", with: " ").replacingOccurrences(of: "&#39;", with: "'").replacingOccurrences(of: "&amp;", with: "&")
            .replacingOccurrences(of: #"\s+"#, with: " ", options: .regularExpression).trimmingCharacters(in: .whitespaces)
        return text.isEmpty || text.count > 120 ? nil : text
    }
}

enum BroadcastService {
    private static let session: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.timeoutIntervalForRequest = 8
        c.timeoutIntervalForResource = 12
        c.httpShouldSetCookies = false
        c.requestCachePolicy = .reloadIgnoringLocalCacheData
        return URLSession(configuration: c)
    }()

    static func read(_ url: URL, body: Data? = nil) async throws -> Data {
        var request = URLRequest(url: url)
        request.setValue("CanVotes/1.0 (iOS)", forHTTPHeaderField: "User-Agent")
        request.setValue("text/html,application/json;q=0.9,*/*;q=0.5", forHTTPHeaderField: "Accept")
        if let body {
            request.httpMethod = "POST"
            request.httpBody = body
            request.setValue("application/json; charset=utf-8", forHTTPHeaderField: "Content-Type")
            request.setValue("application/json", forHTTPHeaderField: "Accept")
            request.setValue("XMLHttpRequest", forHTTPHeaderField: "X-Requested-With")
        }
        let (data, response) = try await session.data(for: request)
        guard (response as? HTTPURLResponse)?.statusCode == 200, response.url?.scheme == "https",
              !data.isEmpty, data.count <= 2_000_000 else { throw URLError(.badServerResponse) }
        return data
    }

    /// `status` is nil when the site answered but has nothing to add to the calendar (Quebec lists no live broadcast).
    struct Answer: Sendable, Equatable { let status: ChamberGuide.Status? }

    /// What the three legislatures that publish their state say right now. Nil for one that didn't answer.
    static func check(_ place: Jurisdiction) async -> Answer? {
        switch place {
        case .federal:
            guard let page = try? await read(URL(string: "https://www.ourcommons.ca/en")!) else { return nil }
            let (inProgress, sentence) = ChamberGuide.house(String(decoding: page, as: UTF8.self))
            guard let inProgress else { return nil }
            return Answer(status: inProgress ? .live : sentence.map { .site($0) })
        case .qc:
            let url = URL(string: "https://www.assnat.qc.ca/Gabarits/RefonteVA_Accueil.aspx/ObtenirListeEnDirect")!
            guard let list = try? await read(url, body: Data("{codeLangue : 'en'}".utf8)), let live = ChamberGuide.quebec(list) else { return nil }
            return Answer(status: live ? .broadcasting : nil)
        case .ns:
            guard let page = try? await read(URL(string: "https://nslegislature.ca/")!) else { return nil }
            return ChamberGuide.novaScotia(String(decoding: page, as: UTF8.self)).map { Answer(status: .site($0)) }
        default: return nil
        }
    }

    /// The legislatures `check` can ask; the rest have only a calendar, or nothing.
    static let reporting: [Jurisdiction] = [.federal, .qc, .ns]
}
