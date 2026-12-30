import SwiftUI
import Charts

// The Promise tracker: governments' measurable promises, each checked against an official figure bundled with it
// (tools/data/promises/, built into promises.json by tools/build_promises.py). The same rules judge every promise, so
// the verdict comes from the data, not from anyone's opinion.

struct PromiseFile: Decodable, Sendable {
    let generated: String
    /// Which promises are listed, in one paragraph, for the screen's footer.
    let rule: String
    let governments: [PromiseData]
    /// Access to Information requests by promise id.
    let requests: [String: [PromiseRequest]]
}

/// The tracker's data, read the first time a screen asks for it (newest of the downloaded and bundled copies).
@MainActor @Observable
final class PromiseStore {
    static let shared = PromiseStore()
    private var file: PromiseFile? = DataStore.loadNewest("promises.json", as: PromiseFile.self)
    var governments: [PromiseData] { file?.governments ?? [] }
    var rule: String { file?.rule ?? "" }
    var requests: [String: [PromiseRequest]] { file?.requests ?? [:] }
    var promiseCount: Int { governments.reduce(0) { $0 + $1.promises.count } }
    /// After a data update.
    func reload() { file = DataStore.loadNewest("promises.json", as: PromiseFile.self) ?? file }
}

/// Dates in the file are calendar days ("2026-12-01"), read in the reader's own time zone so they never show as the
/// day before.
enum PromiseDay {
    static func date(_ s: String?) -> Date? {
        guard let p = s?.split(separator: "-").compactMap({ Int($0) }), p.count == 3 else { return nil }
        return Calendar(identifier: .gregorian).date(from: DateComponents(year: p[0], month: p[1], day: p[2]))
    }
}

/// One government's promises, and the official figures they're checked against.
struct PromiseData: Decodable, Identifiable, Sendable {
    /// "on-ford"
    let id: String
    /// A `Jurisdiction` raw value.
    let place: String
    let government: String
    let party: String
    /// When the government took office and left it (nil while it's in office).
    let from: String
    let to: String?
    /// When the official figures were last fetched ("2026-12-01").
    let checked: String
    let promises: [Promise]
    let series: [String: PromiseSeries]
    var isCurrent: Bool { to == nil }
    /// "the Trudeau government (Canada)"
    var spoken: String { "the \(government) government (\(place == "federal" ? "Canada" : Jurisdiction(rawValue: place)?.label ?? place))" }
    var partyValue: Party { Party(rawValue: party) ?? .OTH }
    /// "2006–2015" or "since 2025".
    var years: String { to.map { "\(from.prefix(4))–\($0.prefix(4))" } ?? "since \(from.prefix(4))" }
}

/// One official figure, each point dated (the last day of the period it covers), with its source.
struct PromiseSeries: Decodable, Sendable {
    let title: String
    let unit: String
    /// "M", "Q", "Y", "FY" (budget year), "irregular" (a rate or limit, in force until it's changed) or "once".
    let freq: String
    let source: String
    let url: String
    let notes: String
    let values: [(date: Date, value: Double)]
    var isStepped: Bool { freq == "irregular" }

    private enum Keys: String, CodingKey { case title, unit, freq, source, url, notes, points }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: Keys.self)
        title = try c.decode(String.self, forKey: .title)
        unit = try c.decode(String.self, forKey: .unit)
        freq = try c.decode(String.self, forKey: .freq)
        source = try c.decode(String.self, forKey: .source)
        url = try c.decode(String.self, forKey: .url)
        notes = try c.decode(String.self, forKey: .notes)
        // A point is ["2025-06-30", -28.9]: a date then a number.
        var list = try c.nestedUnkeyedContainer(forKey: .points)
        var out: [(date: Date, value: Double)] = []
        while !list.isAtEnd {
            var p = try list.nestedUnkeyedContainer()
            let day = try p.decode(String.self), v = try p.decode(Double.self)
            if let d = PromiseDay.date(day) { out.append((d, v)) }
        }
        values = out
    }
}

struct Promise: Decodable, Identifiable, Sendable {
    struct Measure: Decodable, Sendable {
        /// The key of the figure in the government's `series`.
        let series: String
        /// "cumulative" (add up since the start), "level" (latest value), "change" / "changePct" (change in a
        /// level since the start), "every" (must hold in every period since the start).
        let kind: String
        let start: String
        let target: Double
        let unit: String
        /// "atLeast" or "atMost".
        let direction: String
        /// The starting value for a running total that began at zero, or a fixed starting year (2005 emissions).
        let base: Double?
        let note: String?
    }
    /// Whose words the wording is.
    enum How: String, Decodable, Sendable {
        case quote, summary, translation
        var heading: String {
            switch self {
            case .quote: "In their words"
            case .summary: "What was promised, as reported"
            case .translation: "In their words (our translation from French)"
            }
        }
    }
    let id: String
    let title: String
    let wording: String
    let how: How
    let made: String
    let election: Int?
    let deadline: String?
    let category: String
    let measure: Measure
    let source: String
    let sourceUrl: String
}

/// An Access to Information request about a promise: someone asked a federal department for its documents, and this is
/// what they asked and how it turned out, from the summaries departments publish on open.canada.ca.
struct PromiseRequest: Decodable, Identifiable, Sendable {
    /// The department's own number ("A-2024-00265").
    let number: String
    let body: String
    /// The department's summary of what was asked for (or the part of it about this promise).
    let asked: String
    /// The end of the month the request was finished in.
    let done: String
    /// "all", "part", "none" or "withheld".
    let outcome: String
    let pages: Int
    /// One plain-English line on how it relates to the promise.
    let why: String
    var id: String { body + number }
    /// "Nov 2024"
    var doneLabel: String { PromiseDay.date(done)?.formatted(.dateTime.month(.abbreviated).year()) ?? "" }
    /// The official list every request here comes from (it has no page of its own for each request).
    static let list = URL(string: "https://open.canada.ca/data/en/dataset/0797e893-751e-4695-8229-a5066e4fe43c")

    /// The outcome in plain words, with a colour and symbol.
    var result: (label: String, color: Color, symbol: String) {
        switch outcome {
        case "all": ("Released", .green, "checkmark.circle.fill")
        case "part": ("Partly released", .teal, "circle.lefthalf.filled")
        case "withheld": ("Not released", .red, "xmark.circle.fill")
        case "none": ("No documents found", .gray, "questionmark.circle.fill")
        default: ("Other outcome", .gray, "circle.fill")
        }
    }
}

/// How a promise is going, worked out from the data.
struct PromiseCheck {
    enum Status: String {
        case onTrack = "On track", offTrack = "Off track", delivered = "Delivered", late = "Delivered late",
             notDelivered = "Not delivered", unfinished = "Unfinished", awaiting = "Awaiting data",
             notYet = "Not met yet"
        var color: Color {
            switch self {
            case .onTrack: .teal
            case .delivered: .green
            case .late: Color(red: 0.62, green: 0.84, blue: 0.36)
            case .offTrack: .orange
            case .notDelivered: .red
            case .unfinished: .purple
            case .awaiting: .gray
            case .notYet: .indigo
            }
        }
        var symbol: String {
            switch self {
            case .onTrack: "arrow.up.forward.circle.fill"
            case .delivered: "checkmark.seal.fill"
            case .late: "clock.badge.checkmark.fill"
            case .offTrack: "exclamationmark.triangle.fill"
            case .notDelivered: "xmark.seal.fill"
            case .unfinished: "door.left.hand.open"
            case .awaiting: "clock.fill"
            case .notYet: "hourglass"
            }
        }
    }
    var status: Status
    /// How far towards the target (1 = reached), where that makes sense.
    var progress: Double?
    /// Where a straight line from the start to the target by the deadline would be by now.
    var expected: Double?
    let latest: String
    let target: String
    /// One sentence on how the verdict was reached.
    var explanation: String
    /// The figure since the start, in the promise's units (a running total for "add up" promises), for the chart.
    let points: [(date: Date, value: Double)]
    let targetValue: Double
    let asOf: Date?
    /// The verdict uses the figure for a deadline that has passed, not the newest one.
    var judgedAtDeadline = false
    /// The government's last day, for one that has left office.
    var cutoff: Date? = nil
}

enum PromiseChecker {
    static func dateLabel(_ d: Date?) -> String { d?.formatted(.dateTime.day().month(.abbreviated).year()) ?? "" }

    static func format(_ v: Double, unit: String) -> String {
        let a = abs(v), sign = v < 0 ? "−" : ""
        switch unit {
        case "%": return sign + String(format: "%.1f%%", a)
        case "$B": return sign + String(format: a >= 100 ? "$%.0fB" : "$%.1fB", a)
        case "$M": return sign + "$" + a.formatted(.number.precision(.fractionLength(a < 10 && a.rounded() != a ? 1 : 0))) + "M"
        case "$": return sign + "$" + a.formatted(.number.precision(.fractionLength(a < 100 && a.rounded() != a ? 2 : 0)))
        case _ where unit.hasPrefix("$ "): return format(v, unit: "$") + unit.dropFirst()   // "$15 an hour"
        default:
            let n = a >= 1_000_000 ? String(format: "%.2f million", a / 1_000_000)
                : a.rounded() == a || a >= 1000 ? a.rounded().formatted(.number.precision(.fractionLength(0)))
                : a < 10 ? a.formatted(.number.precision(.fractionLength(1...2)))   // "3.36 hours"
                : String(format: "%.1f", a)
            return sign + n + " " + unit
        }
    }

    /// A target reads as it was promised: "5%", "7.25%", "$0", "1.4 million people".
    static func formatTarget(_ v: Double, unit: String) -> String {
        let a = abs(v), sign = v < 0 ? "−" : ""
        let short = { (x: Double) in x.formatted(.number.precision(.fractionLength(0...2))) }
        switch unit {
        case "%": return sign + short(a) + "%"
        case "$B", "$M": return a == 0 ? "$0" : unit == "$M" ? format(v, unit: unit) : sign + "$" + short(a) + "B"
        case _ where unit.hasPrefix("$"): return format(v, unit: unit)
        default: return a >= 1_000_000 ? "\(sign)\(short(a / 1_000_000)) million \(unit)" : format(v, unit: unit)
        }
    }

    /// Judges a promise. A government that has left office (`ended`) is judged only on figures up to that day;
    /// where its deadline came later, a promise not met by then is "unfinished", not "not delivered".
    static func check(_ p: Promise, series: [String: PromiseSeries], ended: String? = nil) -> PromiseCheck? {
        guard let s = series[p.measure.series] else { return nil }
        guard let end = PromiseDay.date(ended) else { return evaluate(p, series: s, cutoff: nil) }
        let deadline = PromiseDay.date(p.deadline)
        let cut = deadline.map { $0 > end } ?? true
        // Judged at the end of its term, the latest figure published by then is final: no waiting for a figure dated
        // exactly on its last day (a yearly count, an annual report).
        guard var c = evaluate(p, series: s, cutoff: end, deadlineOverride: cut ? end : nil, final: cut) else { return nil }
        c.cutoff = end
        guard cut else { return c }
        c.judgedAtDeadline = false
        c.expected = nil
        // A count reached in office is done for good ("delivered"), and so is a rate or limit the government set. A
        // level it doesn't set (emissions, a budget balance) can still slip before the deadline, and a promise for
        // every year isn't kept until the last one: like a sitting government's, those aren't final ("unfinished").
        let metInOffice = c.status == .delivered || c.status == .late
        let final = p.measure.kind == "cumulative" || deadline == nil || (s.isStepped && p.measure.kind != "every")
        if c.status != .awaiting { c.status = metInOffice && final ? .delivered : .unfinished }
        let leftOn = "The government left office on \(dateLabel(end))\(deadline.map { ", before the \(dateLabel($0)) deadline" } ?? "")"
        if c.status == .delivered {
            c.explanation = "Met before the government left office on \(dateLabel(end)): \(c.latest)."
        } else if c.status == .unfinished {
            c.explanation = "\(leftOn). The last figure before then\(c.asOf.map { ", for \(dateLabel($0))" } ?? ""): \(c.latest)\(metInOffice ? ", which met the target at that point" : "")."
            // Met at some point, then not: say so, since the verdict only looks at the last figure.
            if !metInOffice, let best = c.points.last(where: { p.measure.meets($0.value) }) {
                c.explanation += " An earlier figure, for \(dateLabel(best.date)), met the target."
            }
        }
        return c
    }

    private static func evaluate(_ p: Promise, series: PromiseSeries, cutoff: Date?, deadlineOverride: Date? = nil,
                                 final: Bool = false) -> PromiseCheck? {
        let m = p.measure
        let all = cutoff.map { end in series.values.filter { $0.date <= end } } ?? series.values
        guard let last = all.last, let start = PromiseDay.date(m.start) else { return nil }
        let deadline = deadlineOverride ?? PromiseDay.date(p.deadline)
        let atMost = m.direction == "atMost"
        let target = m.target
        // A rate that's set, not measured, reads as it's written: "8%", "9.15%".
        let setRate = series.isStepped && m.unit == "%" && (m.kind == "level" || m.kind == "every")
        let fmt = { (v: Double) in setRate ? formatTarget(v, unit: m.unit) : format(v, unit: m.unit) }
        let targetText = formatTarget(target, unit: m.unit)
        let sign = { (v: Double) in v > 0 ? "+" : "" }
        // A rate or limit has no new reading until it's changed, so an old date doesn't mean the data is late.
        let steady = series.isStepped || series.freq == "once"
        // A sitting government with no official figure from after the promise yet (a new government, or a yearly
        // report not out): nothing to judge it on, so wait rather than call it on or off track.
        if !final, !steady, cutoff == nil, m.kind != "every", last.date <= start, !(deadline.map { $0 < .now } ?? false) {
            // An empty bar where things stand (a fixed start like 2005 emissions can put it part-way along).
            var startProgress = 0.0
            if m.kind == "level", let base = m.base, target != base {
                startProgress = min(1, max(0, (last.value - base) / (target - base)))
            }
            return PromiseCheck(status: .awaiting, progress: startProgress, expected: nil,
                                latest: "\(format(last.value, unit: series.unit)), before the promise",
                                target: m.kind == "level" ? (atMost ? "at most " : "at least ") + targetText : sign(target) + targetText,
                                explanation: "The latest official figure (\(dateLabel(last.date))) is from before \(dateLabel(start)), so there's nothing to judge yet.",
                                points: m.kind == "level" ? all.filter { $0.date >= start.addingTimeInterval(-3 * 366 * 86400) } : [],
                                targetValue: target, asOf: last.date)
        }
        let deadlinePassed = deadline.map { $0 < .now } ?? false
        // Data reaches the deadline when its newest reading is within about a quarter of it.
        // (or when a later one exists, which a past government's own figures leave out).
        let dataPastDeadline = final || steady || (deadline.map { d in series.values.last.map { $0.date >= d } ?? false } ?? false) || (deadline.map { last.date >= $0.addingTimeInterval(-80 * 86400) } ?? false)
        func expected(at d: Date) -> Double? {
            guard let deadline, deadline > start else { return nil }
            return min(1, max(0, d.timeIntervalSince(start) / deadline.timeIntervalSince(start)))
        }
        func verdict(meets: Bool, progress: Double?, expectedNow: Double?, final: Bool = false) -> PromiseCheck.Status {
            if deadlinePassed { return dataPastDeadline ? (meets ? .delivered : .notDelivered) : .awaiting }
            // Met with no deadline to wait for, or a count that has already reached its total: delivered.
            if meets && (deadline == nil || final) { return .delivered }
            if meets { return .onTrack }
            // No deadline means no pace to be ahead of or behind: it isn't off track, just not met yet.
            if deadline == nil { return .notYet }
            if let progress, let expectedNow { return progress >= expectedNow * 0.95 ? .onTrack : .offTrack }
            return .offTrack
        }
        let upTo = deadline ?? .distantFuture

        switch m.kind {
        case "cumulative":
            guard target != 0 else { return nil }
            var running = 0.0
            var pts: [(date: Date, value: Double)] = []
            for pt in all where pt.date > start && pt.date <= upTo {
                running += pt.value
                pts.append((pt.date, running))
            }
            let progress = running / target
            let exp = pts.last.flatMap { expected(at: $0.date) }
            let status = verdict(meets: progress >= 1, progress: progress, expectedNow: exp, final: true)
            let pace = deadlinePassed ? "" : exp.map { String(format: "; a straight line to the target would be at %.0f%% by then", $0 * 100) } ?? ""
            return PromiseCheck(status: status, progress: progress, expected: deadlinePassed ? nil : exp,
                                latest: fmt(running) + (deadlinePassed ? "" : " so far"), target: targetText,
                                explanation: "Adds up \(series.title.prefix(1).lowercased() + series.title.dropFirst()) from \(dateLabel(start)) to \(dateLabel(pts.last?.date)): \(String(format: "%.0f%%", progress * 100)) of the target\(pace).",
                                points: pts, targetValue: target, asOf: pts.last?.date, judgedAtDeadline: deadlinePassed && !final)

        case "level":
            let atDeadline = deadlinePassed ? (all.last { $0.date <= upTo } ?? last) : last
            let v = atDeadline.value
            let meets = m.meets(v)
            let nowMeets = m.meets(last.value)
            var progress: Double?
            var exp = expected(at: atDeadline.date)
            let atStart = (all.last { $0.date <= start } ?? all.first)?.value
            if let base = m.base, base != target {
                // Progress from a fixed zero (2005 emissions, or a count that started at nothing). The steady pace
                // runs from where things stood when the promise was made to the target by the deadline.
                progress = (v - base) / (target - base)
                if let atStart, let e = exp {
                    let s0 = (atStart - base) / (target - base)
                    exp = s0 + e * (1 - s0)
                }
            } else if let v0 = atStart, !m.meets(v0) {
                progress = (v - v0) / (target - v0)
            }
            // Where the figure already met the target when the promise was made there's no distance to measure:
            // the bar is full while it's met, and left out when it isn't.
            if meets { progress = 1 }
            var status = verdict(meets: meets, progress: progress, expectedNow: progress == nil ? nil : exp)
            // Missed at the deadline but met since: say so, rather than leaving it as not delivered.
            var latestText = fmt(v)
            if status == .notDelivered && nowMeets {
                status = .late
                progress = 1
                latestText = "\(fmt(last.value)) now (\(fmt(v)) at the deadline)"
            }
            let pts = all.filter { $0.date >= start.addingTimeInterval(-(steady ? 6000 : 370) * 86400) }
            let explanation = status == .late ? "Missed at the deadline (\(fmt(v))), but the latest figure, \(fmt(last.value)), meets the target."
                : status == .awaiting ? "The deadline has passed, but the official figure for it isn't out yet. The latest is \(fmt(v)), for \(dateLabel(atDeadline.date))."
                : deadlinePassed ? "The last official figure by the deadline, \(fmt(v)) for \(dateLabel(atDeadline.date)), \(meets ? "meets" : "doesn't meet") the target of \(atMost ? "at most" : "at least") \(targetText)."
                : meets ? "The latest figure, \(fmt(v)), meets the target."
                : "The latest figure, \(fmt(v)), doesn't meet the target of \(atMost ? "at most" : "at least") \(targetText) yet."
            return PromiseCheck(status: status, progress: progress, expected: progress == nil || deadlinePassed ? nil : exp,
                                latest: latestText, target: (atMost ? "at most " : "at least ") + targetText, explanation: explanation,
                                points: pts, targetValue: target, asOf: atDeadline.date, judgedAtDeadline: deadlinePassed && status != .awaiting && !final)

        case "change", "changePct":
            guard target != 0, let base = all.last(where: { $0.date <= start }) ?? all.first else { return nil }
            let atDeadline = deadlinePassed ? (all.last { $0.date <= upTo } ?? last) : last
            let pct = m.kind == "changePct"
            let measured = { (v: Double) in pct ? (v / base.value - 1) * 100 : v - base.value }
            let change = measured(atDeadline.value)
            let meets = m.meets(change)
            let progress = change / target
            let exp = expected(at: atDeadline.date)
            let status = verdict(meets: meets, progress: progress, expectedNow: exp)
            return PromiseCheck(status: status, progress: progress, expected: deadlinePassed ? nil : exp,
                                latest: "\(sign(change))\(fmt(change)) since \(dateLabel(base.date))", target: sign(target) + targetText,
                                explanation: "Compares the figure for \(dateLabel(atDeadline.date)) with \(dateLabel(base.date)): a change of \(sign(change))\(fmt(change)) against a target of \(sign(target))\(targetText).",
                                points: all.filter { $0.date >= base.date }.map { ($0.date, measured($0.value)) },
                                targetValue: target, asOf: atDeadline.date, judgedAtDeadline: deadlinePassed && status != .awaiting && !final)

        case "every":
            let periods = all.filter { $0.date > start && $0.date <= upTo }
            let targetLine = (atMost ? "at most " : "at least ") + targetText + " each year"
            guard !periods.isEmpty else {
                return PromiseCheck(status: .awaiting, progress: 0, expected: nil, latest: "No figures yet", target: targetLine,
                                    explanation: "No figures have been published since the promise yet.",
                                    points: [], targetValue: target, asOf: nil)
            }
            let met = periods.filter { m.meets($0.value) }.count
            let allMet = met == periods.count
            let status: PromiseCheck.Status = deadlinePassed ? (dataPastDeadline ? (allMet ? .delivered : .notDelivered) : .awaiting)
                : (allMet ? .onTrack : .offTrack)
            return PromiseCheck(status: status, progress: Double(met) / Double(periods.count), expected: nil,
                                latest: "\(met) of \(periods.count) \(periods.count == 1 ? "year" : "years") met it", target: targetLine,
                                explanation: "Checks the figure for each year of the promise: \(periods.map { "\(fmt($0.value)) for the year to \(dateLabel($0.date))" }.joined(separator: ", ")). \(met) of \(periods.count) met the target.",
                                points: periods, targetValue: target, asOf: periods.last?.date, judgedAtDeadline: deadlinePassed && !final)

        default:
            return nil
        }
    }
}

extension Promise.Measure {
    func meets(_ v: Double) -> Bool { direction == "atMost" ? v <= target : v >= target }
}

// MARK: - Screens

/// The Promise tracker (Home tile): pick a parliament and government, then every promise grouped by topic.
struct PromisesScreen: View {
    var embedded = false
    @State private var place = "federal"
    @State private var governmentID: String?

    var body: some View {
        let all = PromiseStore.shared.governments
        let places = Jurisdiction.allCases.map(\.rawValue).filter { p in all.contains { $0.place == p } }
        let here = all.filter { $0.place == place }.sorted { $0.from > $1.from }
        let chosen = here.first { $0.id == governmentID } ?? here.first { $0.isCurrent } ?? here.first
        StackRoot(embedded: embedded) {
            Group {
                if let chosen {
                    PromiseList(data: chosen, header: AnyView(picker(places: places, here: here, chosen: chosen)))
                        .id(chosen.id)
                } else {
                    ContentUnavailableView("No promises yet", systemImage: "checkmark.seal",
                                           description: Text("They'll appear after the next data update."))
                }
            }
            .navigationTitle("Promise tracker")
            .navigationBarTitleDisplayMode(.inline)
            #if DEBUG
            // Debug builds: `-debug.promisePlace on`, `-debug.promiseGovernment federal-harper` pick a list and
            // `-debug.promise trudeau-homes-2031` opens a promise (for screenshots).
            .onAppear {
                let d = UserDefaults.standard
                if let p = d.string(forKey: "debug.promisePlace") { place = p }
                if let g = d.string(forKey: "debug.promiseGovernment") { governmentID = g; place = all.first { $0.id == g }?.place ?? place }
                debugPromise = d.string(forKey: "debug.promise")
            }
            .navigationDestination(item: $debugPromise) { id in
                if let g = all.first(where: { $0.promises.contains { $0.id == id } }), let p = g.promises.first(where: { $0.id == id }),
                   let c = PromiseChecker.check(p, series: g.series, ended: g.to) {
                    PromiseDetailView(promise: p, check: c, series: g.series[p.measure.series], government: g.spoken)
                }
            }
            #endif
        }
    }
    #if DEBUG
    @State private var debugPromise: String?
    #endif

    /// Chips for Parliament and each province with promises, then (where there's more than one) the government: current first, then past ones.
    @ViewBuilder private func picker(places: [String], here: [PromiseData], chosen: PromiseData) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            if places.count > 1 {
                // The list (and this row with it) is rebuilt for each government, which would scroll the row back to
                // the start; keep the chosen parliament in view instead.
                ScrollViewReader { proxy in
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 8) {
                            ForEach(places, id: \.self) { p in
                                let on = p == place
                                Button { place = p; governmentID = nil } label: {
                                    Text(Jurisdiction(rawValue: p)?.shortLabel ?? p.uppercased())
                                        .font(.subheadline.weight(.medium))
                                        .padding(.horizontal, 14).padding(.vertical, 7)
                                        .background(on ? Color.accentColor : Color(.tertiarySystemFill), in: .capsule)
                                        .foregroundStyle(on ? .white : .primary)
                                }
                                .buttonStyle(.plain)
                                .accessibilityLabel(Jurisdiction(rawValue: p)?.label ?? p)
                                .accessibilityAddTraits(on ? .isSelected : [])
                                .id(p)
                            }
                        }
                    }
                    .scrollClipDisabled()
                    .onAppear { proxy.scrollTo(place, anchor: .center) }
                }
            }
            if here.count > 1 {
                Menu {
                    ForEach(here) { g in
                        Button { governmentID = g.id } label: {
                            Text("\(g.government) (\(g.partyValue.shortName), \(g.years))")
                        }
                    }
                } label: {
                    HStack(spacing: 6) {
                        Circle().fill(chosen.partyValue.color).frame(width: 8, height: 8)
                        Text("\(chosen.government) government · \(chosen.years)").font(.subheadline.weight(.semibold))
                        Image(systemName: "chevron.up.chevron.down").font(.caption)
                    }
                }
            }
        }
    }
}

private struct PromiseList: View {
    let data: PromiseData
    var header: AnyView? = nil
    @State private var filter: PromiseCheck.Status?

    var body: some View {
        let checked = data.promises.compactMap { p in PromiseChecker.check(p, series: data.series, ended: data.to).map { (p, $0) } }
        let counts = Dictionary(grouping: checked, by: \.1.status).mapValues(\.count)
        let shown = checked.filter { filter == nil || $0.1.status == filter }
        let groups = Dictionary(grouping: shown, by: \.0.category).sorted { $0.key < $1.key }
        Group {
            if wide {
                grid(checked: checked, counts: counts, groups: groups)
            } else {
                list(checked: checked, counts: counts, groups: groups)
            }
        }
        // Wide screens (iPad, an unfolded iPhone Duo) show the promises in two columns; narrow ones keep the list.
        .onGeometryChange(for: Bool.self) { $0.size.width >= 700 } action: { wide = $0 }
    }

    @State private var wide = false
    private typealias Groups = [(key: String, value: [(Promise, PromiseCheck)])]
    /// The verdict rule, then the rule for which promises are here at all (the same words the data was built with).
    private var footer: String {
        "“On track” means progress so far is at least in line with a straight line from when the promise was made to the target by its deadline (or the target is already met). Each promise says which official figure it's checked against and how that differs from the government's own measure.\n\n\(PromiseStore.shared.rule)"
    }
    private static let noneText = "None of this government's promises can be checked against official figures yet."

    private func summary(checked: [(Promise, PromiseCheck)], counts: [PromiseCheck.Status: Int]) -> some View {
        PromiseSummary(data: data, total: checked.count, counts: counts, filter: $filter,
                       updateText: data.isCurrent ? updateText(data) : nil)
    }

    /// Two columns of cards, grouped by category like the list.
    private func grid(checked: [(Promise, PromiseCheck)], counts: [PromiseCheck.Status: Int], groups: Groups) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                if let header { header.padding(16).modifier(PromiseCard()) }
                summary(checked: checked, counts: counts).padding(16).modifier(PromiseCard())
                if checked.isEmpty {
                    Text(Self.noneText).font(.subheadline).foregroundStyle(.secondary).padding(.horizontal, 16)
                }
                ForEach(groups, id: \.key) { category, rows in
                    VStack(alignment: .leading, spacing: 8) {
                        Text(category).font(.headline).foregroundStyle(.secondary).padding(.horizontal, 16)
                        Grid(horizontalSpacing: 12, verticalSpacing: 12) {
                            ForEach(Array(stride(from: 0, to: rows.count, by: 2)), id: \.self) { i in
                                GridRow {
                                    ForEach(rows[i..<min(i + 2, rows.count)], id: \.0.id) { p, c in
                                        NavigationLink { PromiseDetailView(promise: p, check: c, series: data.series[p.measure.series], government: data.spoken) } label: {
                                            HStack(spacing: 10) {
                                                PromiseRow(promise: p, check: c)
                                                Image(systemName: "chevron.right")
                                                    .font(.footnote.weight(.semibold)).foregroundStyle(.tertiary)
                                            }
                                            .padding(14)
                                            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                                            .modifier(PromiseCard())
                                            .contentShape(.rect)
                                        }
                                        .buttonStyle(.plain)
                                    }
                                    if i + 1 == rows.count { Color.clear.gridCellUnsizedAxes([.horizontal, .vertical]) }
                                }
                            }
                        }
                    }
                }
                Text(footer).font(.footnote).foregroundStyle(.secondary).padding(.horizontal, 16)
            }
            .padding(20)
        }
        .background(Color(.systemGroupedBackground))
    }

    private func list(checked: [(Promise, PromiseCheck)], counts: [PromiseCheck.Status: Int], groups: Groups) -> some View {
        List {
            if let header { Section { header } }
            Section {
                summary(checked: checked, counts: counts).padding(.vertical, 4)
            }
            if checked.isEmpty {
                Text(Self.noneText).font(.subheadline).foregroundStyle(.secondary)
            }
            ForEach(groups, id: \.key) { category, rows in
                Section(category) {
                    ForEach(rows, id: \.0.id) { p, c in
                        NavigationLink { PromiseDetailView(promise: p, check: c, series: data.series[p.measure.series], government: data.spoken) } label: { PromiseRow(promise: p, check: c) }
                    }
                }
            }
            Section {
            } footer: {
                Text(footer)
            }
        }
        .listStyle(.insetGrouped)
    }

    /// "Figures checked 1 Dec 2026": when the official figures were last fetched.
    private func updateText(_ data: PromiseData) -> String { "Figures checked \(PromiseChecker.dateLabel(PromiseDay.date(data.checked)))" }
}

/// The grouped-list card look, for the wide two-column layout.
private struct PromiseCard: ViewModifier {
    func body(content: Content) -> some View {
        content.background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 22))
    }
}

private struct StatusPill: View {
    let status: PromiseCheck.Status
    var body: some View {
        Label(status.rawValue, systemImage: status.symbol)
            .labelStyle(PillLabelStyle())
            .font(.caption2.weight(.bold))
            .padding(.horizontal, 7).padding(.vertical, 3)
            .background(status.color.opacity(0.18), in: .capsule)
            .foregroundStyle(status.color)
            .lineLimit(1)
            .fixedSize()   // never truncated: the title beside it wraps instead
    }
}

private struct PillLabelStyle: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: 3) { configuration.icon; configuration.title }
    }
}

/// A bar towards the target, with a tick where a straight-line pace would be by now.
private struct PromiseProgressBar: View {
    let check: PromiseCheck
    var height: CGFloat = 6
    var body: some View {
        // Every bar is the same height; the pace tick sits on top of it (it used to stretch the bar to its own height).
        GeometryReader { geo in
            let w = geo.size.width
            ZStack(alignment: .leading) {
                Capsule().fill(Color.secondary.opacity(0.18)).frame(height: height)
                if let p = check.progress {
                    Capsule().fill(check.status.color).frame(width: w * min(1, max(0, p)), height: height)
                }
            }
            .frame(height: height)
            .overlay(alignment: .leading) {
                if let e = check.expected {
                    Rectangle().fill(Color.primary.opacity(0.7)).frame(width: 2, height: height + 6)
                        .offset(x: w * e - 1)
                }
            }
        }
        .frame(height: height)
        .padding(.vertical, 3)
        .accessibilityElement()
        .accessibilityLabel(check.expected.map { String(format: "%.0f%% done; steady progress would be %.0f%% by now", min(1, max(0, check.progress ?? 0)) * 100, $0 * 100) }
                            ?? String(format: "%.0f%% done", min(1, max(0, check.progress ?? 0)) * 100))
    }
}

/// A 270° gauge towards the target, the percentage in the middle, and a tick where a steady pace would be by now.
private struct PromiseGauge: View {
    let check: PromiseCheck
    private let size: CGFloat = 190
    private let line: CGFloat = 14

    var body: some View {
        let p = min(1, max(0, check.progress ?? 0))
        let style = StrokeStyle(lineWidth: line, lineCap: .round)
        ZStack {
            Circle().trim(from: 0, to: 0.75)
                .stroke(Color.secondary.opacity(0.16), style: style)
                .rotationEffect(.degrees(135))
            Circle().trim(from: 0, to: 0.75 * p)
                .stroke(check.status.color.gradient, style: style)
                .rotationEffect(.degrees(135))
            if let e = check.expected {
                Capsule().fill(Color.primary.opacity(0.75))
                    .frame(width: 3, height: line + 8)
                    .offset(y: -(size - line) / 2)
                    .rotationEffect(.degrees((min(1, max(0, e)) - 0.5) * 270))
            }
            VStack(spacing: 2) {
                Text("\(Int((p * 100).rounded()))%")
                    .font(.system(size: 40, weight: .bold, design: .rounded))
                    .contentTransition(.numericText())
                Text(check.latest).font(.caption.weight(.semibold))
                Text("target \(check.target)").font(.caption2).foregroundStyle(.secondary)
            }
            .multilineTextAlignment(.center)
            .lineLimit(2)
            .minimumScaleFactor(0.7)
            .frame(width: size - line * 2 - 24)
        }
        .padding(line / 2)
        .frame(width: size, height: size)
        .padding(.bottom, -size * 0.12)   // the gauge is open at the bottom; don't leave a gap under it
        .accessibilityElement()
        .accessibilityLabel(check.expected.map { String(format: "%.0f%% done; steady progress would be %.0f%% by now", p * 100, $0 * 100) }
                            ?? String(format: "%.0f%% done", p * 100))
    }
}

private struct PromiseRow: View {
    let promise: Promise
    let check: PromiseCheck
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline) {
                Text(promise.title).font(.subheadline.weight(.semibold))
                    .fixedSize(horizontal: false, vertical: true)   // wraps onto more lines, never "…"
                    .frame(maxWidth: .infinity, alignment: .leading)
                StatusPill(status: check.status)
            }
            if check.progress != nil { PromiseProgressBar(check: check) }
            Text("\(check.latest) · target \(check.target)\(promise.deadline.map { " by " + PromiseChecker.dateLabel(PromiseDay.date($0)) } ?? "")")
                .font(.caption).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.vertical, 3)
        .accessibilityElement(children: .combine)
    }
}

struct PromiseDetailView: View {
    let promise: Promise
    let check: PromiseCheck
    /// The official figure it's checked against.
    let series: PromiseSeries?
    /// "the Trudeau government (Canada)", for the question to AI.
    let government: String

    private var askPrompt: AskAIPrompt {
        var facts = ["Promise: \(promise.title)", "\(promise.how.heading): \(promise.wording)",
                     "Made: \(promise.made)\(promise.election.map { ", at the \($0) election" } ?? "")"]
        if let d = promise.deadline { facts.append("Deadline: \(d)") }
        facts += ["Target: \(check.target)", "Latest figure: \(check.latest)", "Verdict in the app: \(check.status.rawValue)", check.explanation]
        if let note = promise.measure.note { facts.append("How it's measured: \(note)") }
        return AskAIPrompt(question: "How did \(government) do on this election promise, what drove the result, and what do supporters and critics say?",
                           context: facts, source: "official figures in the CanVotes app", title: promise.title)
    }

    var body: some View {
        let m = promise.measure
        List {
            // Hero: the verdict, the promise, and how far along it is, as a gauge you can read at a glance.
            Section {
                VStack(spacing: 12) {
                    StatusPill(status: check.status)
                    Text(promise.title).font(.title3.bold())
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                    if check.progress != nil {
                        PromiseGauge(check: check).padding(.top, 4)
                        if let e = check.expected {
                            HStack(spacing: 6) {
                                Capsule().fill(Color.primary.opacity(0.75)).frame(width: 3, height: 12)
                                Text(String(format: "Steady progress would be %.0f%% by now", e * 100))
                            }
                            .font(.caption).foregroundStyle(.secondary)
                        }
                    } else {
                        Image(systemName: check.status.symbol)
                            .font(.system(size: 44))
                            .foregroundStyle(check.status.color)
                            .frame(width: 96, height: 96)
                            .background(check.status.color.opacity(0.14), in: .circle)
                            .padding(.vertical, 6)
                    }
                    Text(check.explanation).font(.footnote).foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 8)
            }
            // The key numbers, two by two.
            Section {
                LazyVGrid(columns: [GridItem(.flexible(), spacing: 12, alignment: .topLeading),
                                    GridItem(.flexible(), spacing: 12, alignment: .topLeading)],
                          alignment: .leading, spacing: 16) {
                    stat("chart.line.uptrend.xyaxis", check.latest, check.asOf.map { "\(latestLabel) · \(PromiseChecker.dateLabel($0))" } ?? "Latest")
                    stat("scope", check.target, "Target")
                    stat("flag.checkered", PromiseDay.date(promise.deadline).map(PromiseChecker.dateLabel) ?? "None",
                         deadlineText)
                    stat("calendar", PromiseChecker.dateLabel(PromiseDay.date(promise.made)),
                         promise.election.map { "Promised\n\($0) election" } ?? "Promised")
                }
                .padding(.vertical, 6)
            }
            if !timeline.isEmpty {
                Section("Timeline") {
                    VStack(alignment: .leading, spacing: 0) {
                        ForEach(Array(timeline.enumerated()), id: \.offset) { i, ev in
                            timelineRow(ev, last: i == timeline.count - 1)
                        }
                    }
                    .padding(.vertical, 6)
                }
            }
            // The promise itself: quoted where we have the government's or party's own text, and labelled where it's
            // our translation or a news report's account of it.
            Section(promise.how.heading) {
                Group {
                    if promise.how == .summary { Text(promise.wording) } else { Text("“\(promise.wording)”").italic() }
                }
                .font(.subheadline)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.vertical, 2)
            }
            if !check.points.isEmpty, series?.freq != "once" {   // a single count has no path to draw
                Section("Progress") {
                    Text(chartCaption).font(.caption).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                        .listRowSeparator(.hidden)
                    Chart {
                        ForEach(Array(chartPoints.enumerated()), id: \.offset) { _, pt in
                            if m.kind == "every" {
                                BarMark(x: .value("Year", budgetYear(pt.date)), y: .value("Value", pt.value), width: 44)
                                    .foregroundStyle(check.status.color.gradient)
                            } else {
                                LineMark(x: .value("Date", pt.date), y: .value("Value", pt.value))
                                    .foregroundStyle(check.status.color)
                                    // A rate or limit stays put until it's changed, so it moves in steps.
                                    .interpolationMethod(series?.isStepped == true ? .stepEnd : .linear)
                            }
                        }
                        RuleMark(y: .value("Target", check.targetValue))
                            .foregroundStyle(.secondary)
                            .lineStyle(StrokeStyle(lineWidth: 1, dash: [4, 3]))
                            .annotation(position: .top, alignment: .leading) {
                                Text("Target").font(.caption2).foregroundStyle(.secondary)
                            }
                        if m.kind != "every", let d = PromiseDay.date(promise.deadline), d < .now.addingTimeInterval(400 * 86400) {
                            RuleMark(x: .value("Deadline", d))
                                .foregroundStyle(.secondary.opacity(0.6))
                                .lineStyle(StrokeStyle(lineWidth: 1, dash: [2, 3]))
                        }
                    }
                    .chartTextSize()
                    .frame(height: 200)
                    .padding(.vertical, 6)
                }
            }
            // Every link someone needs to check the verdict for themselves: the promise, the data, the rule.
            Section {
                step(1, "What was promised") {
                    Text("Promised \(PromiseChecker.dateLabel(PromiseDay.date(promise.made)))" + (promise.election.map { ", \($0) election" } ?? ""))
                        .foregroundStyle(.secondary)
                    if let url = URL(string: promise.sourceUrl) {
                        Link(destination: url) { Label(promise.source, systemImage: "quote.bubble") }
                    }
                }
                step(2, "The official figure") {
                    Text(series?.title ?? "")
                    if let line = releaseText { Label(line, systemImage: "calendar").foregroundStyle(.secondary) }
                    if let series {
                        Text(series.source).foregroundStyle(.secondary)
                        if let url = URL(string: series.url) {
                            Link(destination: url) { Label("Open the official data", systemImage: "building.columns") }
                        }
                    }
                    if let note = m.note, !note.isEmpty { Text(note).foregroundStyle(.secondary) }
                    if let n = series?.notes, !n.isEmpty { Text(n).foregroundStyle(.secondary) }
                }
                step(3, "How the verdict is reached") {
                    Text(check.explanation)
                    Text(ruleText).foregroundStyle(.secondary)
                }
            } header: {
                Text("How we know")
            } footer: {
                ShareLink(item: shareText) {
                    Label("Share the sources", systemImage: "square.and.arrow.up")
                }
                .font(.subheadline)
                .padding(.top, 6)
            }
            // Access to Information requests about this promise: the documents behind it that people asked for.
            if let requests = PromiseStore.shared.requests[promise.id], !requests.isEmpty {
                Section {
                    ForEach(requests) { r in requestRow(r) }
                    if let url = PromiseRequest.list {
                        Link(destination: url) { Label("Open the official list of requests", systemImage: "building.columns") }
                            .font(.subheadline)
                    }
                } header: {
                    Text("Documents people asked for")
                } footer: {
                    VStack(alignment: .leading, spacing: 6) {
                        Text("Anyone in Canada can ask a federal department for its documents under the Access to Information Act. Departments publish a short summary of each finished request on open.canada.ca, where these come from. The documents themselves aren't posted there.")
                        if let url = URL(string: "https://www.canada.ca/en/treasury-board-secretariat/services/access-information-privacy/access-information/how-access-information-personal-information-requests-work.html") {
                            Link("How to ask for documents yourself", destination: url).font(.footnote.weight(.semibold))
                        }
                    }
                    .padding(.top, 4)
                }
            }
            Section {
                AskAIRow(prompt: askPrompt, subtitle: "What's behind the result, and what each side says")
            }
        }
        .listStyle(.insetGrouped)
        .navigationTitle("Promise")
        .navigationBarTitleDisplayMode(.inline)
    }

    /// One request: what was asked, of which department, how it turned out, and why it matters to this promise.
    private func requestRow(_ r: PromiseRequest) -> some View {
        let o = r.result
        return VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 5) {
                Image(systemName: o.symbol)
                Text(o.label)
            }
            .font(.caption.weight(.semibold))
            .foregroundStyle(o.color)
            Text(r.asked).font(.subheadline.weight(.semibold)).foregroundStyle(.primary)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
            Text(r.why).font(.subheadline).foregroundStyle(.secondary)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
            Text("Asked of \(r.body) · request \(r.number), finished \(r.doneLabel)\(r.pages > 0 ? " · \(r.pages) page\(r.pages == 1 ? "" : "s")" : "")")
                .font(.caption).foregroundStyle(.secondary)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.vertical, 2)
        .accessibilityElement(children: .combine)
    }

    /// The points to draw. A rate or limit is carried on at its last value to today (or the government's last day).
    private var chartPoints: [(date: Date, value: Double)] {
        guard series?.isStepped == true, let last = check.points.last else { return check.points }
        let end = min(check.cutoff ?? .now, .now)
        return end > last.date ? check.points + [(end, last.value)] : check.points
    }

    private func stat(_ icon: String, _ value: String, _ label: String) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: icon)
                .font(.body.weight(.semibold))
                .foregroundStyle(check.status.color)
                .frame(width: 32, height: 32)
                .background(check.status.color.opacity(0.14), in: .rect(cornerRadius: 9))
            VStack(alignment: .leading, spacing: 2) {
                Text(value).font(.subheadline.weight(.semibold))
                    .fixedSize(horizontal: false, vertical: true)
                Text(label).font(.caption).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
    }

    private var latestLabel: String { check.judgedAtDeadline ? "By the deadline" : check.cutoff == nil ? "Latest" : "Last in office" }

    /// What the chart shows and in what unit.
    private var chartCaption: String {
        guard let series else { return "" }
        let name = String(series.title.prefix(1).lowercased() + series.title.dropFirst())
        let unit = switch series.unit { case "%": "per cent"; case "$B": "billions of dollars"; case "$": "dollars"; default: series.unit }
        let since = check.points.first.map { " since \(PromiseChecker.dateLabel($0.date))" } ?? ""
        return switch promise.measure.kind {
        case "cumulative": "\(series.title), added up"
        case "change": "Change in \(name)\(since)"
        case "changePct": "Per cent change in \(name)\(since)"
        default: unit == "people" || unit == "homes" || unit == "advisories" ? series.title : "\(series.title), \(unit)"
        }
    }

    /// "2007–08": the budget year a bar covers.
    private func budgetYear(_ d: Date) -> String {
        let y = Calendar(identifier: .gregorian).component(.year, from: d)
        return series?.freq == "FY" ? "\(y - 1)–\(String(format: "%02d", y % 100))" : String(y)
    }

    /// "Deadline" with how long is left on a second line ("7 months left", "passed"), or "No deadline".
    private var deadlineText: String {
        guard let d = PromiseDay.date(promise.deadline) else { return "No deadline" }
        if d < .now { return "Deadline\npassed" }
        let c = Calendar.current.dateComponents([.year, .month], from: .now, to: d)
        let months = (c.year ?? 0) * 12 + (c.month ?? 0)
        if months >= 24 { return "Deadline\n\(months / 12) years left" }
        if months >= 2 { return "Deadline\n\(months) months left" }
        let days = Calendar.current.dateComponents([.day], from: .now, to: d).day ?? 0
        return "Deadline\n\(days) day\(days == 1 ? "" : "s") left"
    }

    private struct TimelineEvent {
        let date: Date
        let title: String
        let detail: String?
        let done: Bool
        let tint: Color
    }

    /// The promise's life so far, oldest first: made, latest official figure, deadline.
    private var timeline: [TimelineEvent] {
        var evs: [TimelineEvent] = []
        if let d = PromiseDay.date(promise.made) {
            evs.append(.init(date: d, title: "Promise made", detail: promise.election.map { "\($0) election" }, done: true, tint: .secondary))
        }
        if let d = check.asOf {
            evs.append(.init(date: d, title: check.judgedAtDeadline ? "Last official figure by the deadline" : check.cutoff == nil ? "Latest official figure" : "Last official figure in office", detail: check.latest, done: true, tint: check.status.color))
        }
        if let d = PromiseDay.date(promise.deadline) {
            let past = d < .now
            evs.append(.init(date: d, title: past ? "Deadline" : "Deadline ahead", detail: "Target: \(check.target)", done: past,
                             tint: past ? check.status.color : .secondary))
        }
        return evs.count > 1 ? evs.sorted { $0.date < $1.date } : []
    }

    private func timelineRow(_ ev: TimelineEvent, last: Bool) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(ev.title).font(.subheadline.weight(.semibold))
                .foregroundStyle(ev.done ? .primary : .secondary)
            Text(PromiseChecker.dateLabel(ev.date) + (ev.detail.map { " · \($0)" } ?? ""))
                .font(.caption).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.leading, 26)
        .padding(.bottom, last ? 0 : 18)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(alignment: .topLeading) {
            VStack(spacing: 0) {
                Group {
                    if ev.done { Circle().fill(ev.tint) } else { Circle().strokeBorder(ev.tint, lineWidth: 2) }
                }
                .frame(width: 12, height: 12)
                .padding(.top, 4)
                if !last {
                    Rectangle().fill(Color.secondary.opacity(0.3)).frame(width: 2)
                }
            }
            .frame(width: 12)
        }
        .accessibilityElement(children: .combine)
    }

    /// "Latest figure: 30 Jun 2026 · published yearly".
    private var releaseText: String? {
        let cadence: String? = switch series?.freq {
        case "M": "published monthly"
        case "Q": "published quarterly"
        case "FY", "Y": "published yearly"
        case "irregular": "updated when it changes"
        default: nil
        }
        // A rate's date is when it took effect.
        let latest = check.asOf.map { "\(series?.isStepped == true ? "In force since" : check.judgedAtDeadline ? "Last figure by the deadline:" : check.cutoff == nil ? "Latest figure:" : "Last figure in office:") \(PromiseChecker.dateLabel($0))" }
        let parts = [latest, cadence].compactMap { $0 }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }

    private var ruleText: String {
        switch check.status {
        case .unfinished:
            return "The government left office before \(promise.deadline == nil ? "the target was met, and the promise had no deadline. It" : "the deadline, so the promise") is judged on the official figures up to its last day, and can't be marked delivered or not."
        case .delivered, .notDelivered, .late:
            if promise.measure.kind == "every" { return "Every figure up to the deadline has to meet the target for the promise to count as delivered." }
            return promise.deadline == nil ? "With no deadline, a promise counts as delivered when the latest figure meets the target."
                : "After the deadline, the verdict uses the latest official figure for that date. \"Delivered late\" means it was missed at the deadline but has been met since."
        case .onTrack, .offTrack:
            if promise.measure.kind == "every" { return "This promise is about every year, so it's on track only while every figure so far meets the target." }
            return "Before the deadline, \"on track\" means progress is at least in line with a steady pace from when the promise was made to the target by the deadline (the tick on the gauge)."
        case .notYet:
            return "This promise has no deadline, so there's no pace to be on or off track against. It counts as delivered when the latest official figure meets the target."
        case .awaiting:
            if let date = PromiseDay.date(promise.deadline), date < .now {
                return "The deadline has passed, but official figures for that date aren't out yet."
            }
            return "No official figure has been published since the promise was made, so it can't be judged yet. It will be once the next figure is out."
        }
    }

    /// Plain text with the verdict and every source, for sharing.
    private var shareText: String {
        var lines = ["\(promise.title): \(check.status.rawValue) (CanVotes Promise tracker)", ""]
        lines.append("\(promise.how.heading): \(promise.how == .summary ? promise.wording : "“\(promise.wording)”") \(promise.source) \(promise.sourceUrl)")
        if let series { lines.append("Official figure: \(series.title), \(series.source) \(series.url)") }
        lines.append("Latest: \(check.latest). Target: \(check.target)\(promise.deadline.map { " by \($0)" } ?? "").")
        lines.append(check.explanation)
        if let note = promise.measure.note, !note.isEmpty { lines.append("Note: \(note)") }
        return lines.joined(separator: "\n")
    }

    private func step<C: View>(_ n: Int, _ title: String, @ViewBuilder _ content: () -> C) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Text("\(n)").font(.caption.weight(.bold)).foregroundStyle(.white)
                .frame(width: 20, height: 20).background(Color.accentColor, in: .circle)
            VStack(alignment: .leading, spacing: 5) {
                Text(title).font(.subheadline.weight(.semibold))
                content().font(.caption).fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.vertical, 3)
    }
}

/// The top of a government's promise list: how many are delivered, a bar split by verdict, a legend that filters
/// the list, the bar key, and when the figures were last and will next be checked.
private struct PromiseSummary: View {
    let data: PromiseData
    let total: Int
    let counts: [PromiseCheck.Status: Int]
    @Binding var filter: PromiseCheck.Status?
    let updateText: String?
    @Environment(\.dynamicTypeSize) private var textSize

    private static let order: [PromiseCheck.Status] = [.delivered, .late, .onTrack, .notYet, .offTrack, .notDelivered, .unfinished, .awaiting]
    private var present: [(PromiseCheck.Status, Int)] { Self.order.compactMap { s in counts[s].flatMap { $0 > 0 ? (s, $0) : nil } } }
    private var delivered: Int { (counts[.delivered] ?? 0) + (counts[.late] ?? 0) }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 6) {
                Circle().fill(data.partyValue.color).frame(width: 9, height: 9)
                Text("\(data.government) government's promises").font(.headline)
                    .fixedSize(horizontal: false, vertical: true)
            }
            // The headline number.
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text("\(delivered)").font(.system(size: 40, weight: .bold, design: .rounded)).monospacedDigit()
                Text("of \(total) delivered").font(.title3.weight(.medium)).foregroundStyle(.secondary)
            }
            .accessibilityElement(children: .combine)
            if total > 0 { breakdownBar }
            legend
            Divider()
            Text(data.isCurrent
                 ? "Promises with a number, checked against official figures. The same rules judge every promise, whichever party made it."
                 : "This government has left office (\(data.years)). Its promises are judged only on the official figures up to its last day, by the same rules as every other government. \"Unfinished\" means it left before the deadline, or before a promise with no deadline was met.")
                .font(.footnote).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            // What each row's bar and tick mean.
            HStack(spacing: 6) {
                Capsule().fill(Color.accentColor).frame(width: 18, height: 6)
                Text("progress so far").font(.caption).foregroundStyle(.secondary)
                Rectangle().fill(Color.primary.opacity(0.7)).frame(width: 2, height: 12).padding(.leading, 8)
                Text("where it should be by now").font(.caption).foregroundStyle(.secondary)
            }
            .accessibilityElement(children: .combine)
            if let updateText {
                Label(updateText, systemImage: "clock")
                    .font(.caption).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.vertical, 6)
    }

    /// One bar split by verdict, in each verdict's colour.
    private var breakdownBar: some View {
        GeometryReader { geo in
            let gap = 2.0
            let usable = geo.size.width - gap * Double(max(0, present.count - 1))
            HStack(spacing: gap) {
                ForEach(present, id: \.0) { s, n in
                    Rectangle().fill(s.color)
                        .opacity(filter == nil || filter == s ? 1 : 0.3)
                        .frame(width: max(4, usable * Double(n) / Double(total)))
                }
            }
        }
        .frame(height: 12)
        .clipShape(.capsule)
        .accessibilityElement()
        .accessibilityLabel(present.map { "\($0.1) \($0.0.rawValue.lowercased())" }.joined(separator: ", "))
    }

    /// Each verdict with its count, two to a row (one with very large text); tap one to show only those promises, tap again for all.
    private var legend: some View {
        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 8), count: textSize.isAccessibilitySize ? 1 : 2), alignment: .leading, spacing: 8) {
            ForEach(present, id: \.0) { s, n in
                let on = filter == s
                Button { filter = on ? nil : s } label: {
                    HStack(spacing: 6) {
                        Circle().fill(s.color).frame(width: 8, height: 8)
                        Text(s.rawValue).font(.subheadline).lineLimit(1).minimumScaleFactor(0.85)
                        Spacer(minLength: 4)
                        Text("\(n)").font(.subheadline.weight(.semibold)).monospacedDigit()
                    }
                    .padding(.horizontal, 10).padding(.vertical, 8)
                    .background(on ? s.color.opacity(0.22) : Color(.tertiarySystemFill), in: .rect(cornerRadius: 10))
                    .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(on ? s.color : .clear, lineWidth: 1.5))
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(on ? .isSelected : [])
            }
        }
    }
}
