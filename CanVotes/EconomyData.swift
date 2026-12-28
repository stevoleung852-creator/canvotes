import SwiftUI

// MARK: - Data (built by tools/build_economy.py from Statistics Canada, the Bank of Canada and other federal sources)

struct EconomyData: Codable {
    struct Term: Codable, Identifiable, Equatable {
        let pm: String, party: Party, start: String, end: String?
        var id: String { pm + start }
    }
    struct RatePoint: Codable { let date: String, rate: Double }
    struct RateMove: Codable { let date: String, change: Double, pm: String, party: Party }
    struct CashRate: Codable {
        let points: [RatePoint], moves: [RateMove]
        let latest: RatePoint
    }

    /// The last federal update against the latest budget (public accounts, deficit, debt, spending, revenue).
    let fiscalUpdate: [FiscalMetric]?
    let terms: [Term]
    /// The Bank of Canada's policy interest rate (AusVotes' id for its cash rate, kept so saved charts and links match).
    let cashRate: CashRate
    /// When the figures were last downloaded: "2026-12-29T03:04:00-05:00".
    let built: String
    let sources: [String: String]
    /// Every other figure: prices, wages, jobs, growth, housing, budget, trade, population and crime.
    let indicators: [Indicator]
    /// Each figure by province, industry or category ({figure id: [split]}).
    let breakdowns: [String: [Split]]
    /// Federal spending by category under the Liberals and the Conservatives.
    let spendingCompare: SpendingCompare?
    /// The dashboard's sections, figures and links, so they can change without an app update.
    /// Optional: the app falls back to its built-in layout.
    let layout: Layout?

    /// "Tue 29 Dec 2026, 3:04 a.m." (or just the day when the file has only a date).
    static func builtText(_ built: String) -> String? {
        let full = ISO8601DateFormatter(); full.formatOptions = [.withInternetDateTime]
        if let d = full.date(from: built) {
            return d.formatted(.dateTime.weekday(.abbreviated).day().month(.abbreviated).year().hour().minute())
        }
        let day = ISO8601DateFormatter(); day.formatOptions = [.withFullDate]
        return day.date(from: built).map { $0.formatted(.dateTime.weekday(.abbreviated).day().month(.abbreviated).year()) }
    }

    struct Layout: Codable {
        struct Card: Codable {
            let id: String
            let title: String
            let symbol: String
            let series: [String]
            let defaultOn: [String]
        }
        let cards: [Card]?
        /// Figure id -> hex colour ("#FF9F0A").
        let colors: [String: String]?
        /// Figure id -> [publisher, url].
        let links: [String: [String]]?
        let linesWithBars: [String]?
        let ownScale: [String]?
    }

    /// One way of breaking a figure down (by province, industry...), with each row's history.
    struct Split: Codable, Identifiable {
        struct Row: Codable, Identifiable {
            let name: String
            let points: [Indicator.Point]
            /// The province or territory ("on", "yt"...), for rows that stand for one.
            var code: String? = nil
            /// Overrides the split's suffix for this row (currencies: " yen", "¢ US"...).
            var suffix: String? = nil
            /// How this row differs from the others ("3-month average" for the territories' jobs figures).
            var flag: String? = nil
            var id: String { name }
            var place: Jurisdiction? { code.flatMap(Jurisdiction.init(rawValue:)) }
            /// "ON" for a province, otherwise the row's own name, with any note on how it's measured.
            var shortName: String { (place?.shortLabel ?? name) + (flag.map { " (\($0))" } ?? "") }
            var latest: Indicator.Point? { points.last }
            /// The figure about a year before the latest one.
            var yearEarlier: Indicator.Point? {
                guard let last = points.last else { return nil }
                let target = econCalendar.date(byAdding: .day, value: -350, to: econDate(last.date)) ?? .distantPast
                return points.last { econDate($0.date) <= target }
            }
        }
        let label: String
        /// "M", "Q", "FY" or "Y" (calendar year).
        let freq: String
        let decimals: Int
        let prefix: String
        let suffix: String
        /// "pts": change on a year earlier in points (rates); "pct": percentage change (levels); "abs": in the figure's own units.
        let change: String
        /// Which way is better ("up" or "down") for colouring the change; nil when neither is.
        let good: String?
        let note: String
        let source: String
        /// Same unit as the national figure, so its trend can be drawn alongside.
        let national: Bool
        /// Canada's own figure from the same table, where the national chart is published more often than the provinces'.
        let canada: [Indicator.Point]?
        let rows: [Row]
        var id: String { label }
        var isProvinces: Bool { label == "Province" }

        func format(_ v: Double, row: Row) -> String {
            // A minus sign goes before the "$" ("−$13.4B", not "$-13.4B").
            (v < 0 && !prefix.isEmpty ? "−" : "") + prefix
                + (prefix.isEmpty ? v : abs(v)).formatted(.number.precision(.fractionLength(decimals))) + (row.suffix ?? suffix)
        }
    }

    func indicator(_ id: String?) -> Indicator? { id.flatMap { id in indicators.first { $0.id == id } } }

    /// A time series with what it means and where it's from.
    struct Indicator: Codable, Identifiable {
        struct Point: Codable {
            let date: String
            let value: Double
            /// Second figure for the readout, e.g. the budget balance in $ billions alongside % of GDP.
            let extra: Double?
            init(from decoder: Decoder) throws {
                var c = try decoder.unkeyedContainer()
                date = try c.decode(String.self)
                value = try c.decode(Double.self)
                extra = c.isAtEnd ? nil : try c.decodeIfPresent(Double.self)
            }
            func encode(to encoder: Encoder) throws {
                var c = encoder.unkeyedContainer()
                try c.encode(date); try c.encode(value)
                if let extra { try c.encode(extra) }
            }
        }
        let id: String
        let group: String
        let title: String
        let chip: String
        let prefix: String?
        let suffix: String?
        let decimals: Int
        /// "average" over each PM's time, or "change" from the start to the end of it.
        let mode: String
        /// M, Q, FY or Y.
        let freq: String
        /// "bars" for fiscal-year figures, otherwise a line.
        let style: String?
        /// Another indicator drawn as a dashed line for comparison (wages against inflation).
        let compare: String?
        let compareLabel: String?
        let unitLabel: String?
        let extraLabel: String?
        let subtitle: String
        let context: String
        let source: String
        let points: [Point]

        func format(_ v: Double) -> String {
            // "1.21M", not "1,210k".
            if suffix == "k", abs(v) >= 1000 { return (v < 0 ? "−" : "") + (abs(v) / 1000).formatted(.number.precision(.fractionLength(2))) + "M" }
            return (v < 0 ? "−" : "") + (prefix ?? "") + abs(v).formatted(.number.precision(.fractionLength(decimals))) + (suffix ?? "")
        }
        /// The second figure: "−$39.3B" or "6.0% of GDP".
        func formatExtra(_ p: Point) -> String? {
            guard let x = p.extra, let unit = extraLabel else { return nil }
            let number = abs(x).formatted(.number.precision(.fractionLength(1)))
            return (x < 0 ? "−" : "") + (unit.hasPrefix("$") ? "$" + number + unit.dropFirst() : number + unit)
        }
        /// Short form for the chart's axis.
        func axis(_ v: Double, step: Double) -> String {
            if suffix == "k", abs(v) >= 1000 { return (v / 1000).formatted(.number.precision(.fractionLength(0...1))) + "M" }
            let short = (suffix ?? "").replacingOccurrences(of: "% of GDP", with: "%").replacingOccurrences(of: "¢ US", with: "¢")
                .replacingOccurrences(of: " per 100k", with: "")
            let d = step >= 1 ? 0 : step >= 0.1 ? 1 : 2   // as many as the gap between gridlines needs
            if abs(v) < step / 100, prefix == "$" { return "$0" }
            return (v < 0 ? "−" : "") + (prefix ?? "") + abs(v).formatted(.number.precision(.fractionLength(d))) + short
        }
        /// "2024–25", "Sep 2026", "Oct 2026".
        func label(_ p: Point) -> String {
            if freq == "FY", let y = Int(p.date.prefix(4)) { return "\(y - 1)–\(String(y).suffix(2))" }
            if freq == "Y" { return String(p.date.prefix(4)) }
            return econMonthYear(p.date)
        }
        /// When a point counts for: a fiscal or calendar year counts under whoever held office mid-year.
        func when(_ p: Point) -> Date { econChartDate(p.date, freq: freq) }
    }
}

// MARK: - Dates

/// The charts' first day. (Paul Martin's Liberals had governed since December 2003.)
let econStart = "2005-01-01"

let econCalendar: Calendar = {
    var c = Calendar(identifier: .gregorian)
    c.timeZone = TimeZone(identifier: "America/Toronto") ?? .current
    return c
}()

// Formatters are slow to create, so make each once.
private let monthYearFormatter: DateFormatter = {
    let f = DateFormatter(); f.dateFormat = "MMM yyyy"; f.locale = Locale(identifier: "en_US_POSIX")   // "Sep 2026", no full stop
    f.timeZone = econCalendar.timeZone
    return f
}()

/// "2026-11-30" as that day's start in Eastern Standard Time. Worked out by hand because there are tens of thousands of
/// dates to read, and a DateFormatter takes seconds over them.
func econDate(_ s: String) -> Date {
    let u = s.utf8
    guard u.count >= 10 else { return .now }
    func digits(_ from: Int, _ count: Int) -> Int {
        u.dropFirst(from).prefix(count).reduce(0) { $0 * 10 + Int($1) - 48 }
    }
    let y = digits(0, 4), m = digits(5, 2), d = digits(8, 2)
    // Days since 1 January 1970, counting years from March so a leap day comes last.
    let yy = m <= 2 ? y - 1 : y, mm = m <= 2 ? m + 9 : m - 3
    let days = 365 * yy + yy / 4 - yy / 100 + yy / 400 + (153 * mm + 2) / 5 + d - 1 - 719_468
    return Date(timeIntervalSince1970: Double(days) * 86_400 + 5 * 3600)
}

func econMonthYear(_ s: String) -> String { monthYearFormatter.string(from: econDate(s)) }
func econMonthYear(_ d: Date) -> String { monthYearFormatter.string(from: d) }

/// Where a figure sits on a chart. A month or quarter sits at its end; a year sits at its middle, so it lines up with
/// the government that ran most of it (the fiscal year ends on 31 March, long after an autumn election).
func econChartDate(_ iso: String, freq: String) -> Date {
    freq == "FY" || freq == "Y" ? econDate(iso).addingTimeInterval(-182 * 86_400) : econDate(iso)
}

/// "4.7k", "285k": short numbers for bars and axes.
func econCompact(_ n: Int) -> String {
    let a = abs(n), sign = n < 0 ? "−" : ""
    return a >= 100_000 ? "\(sign)\(Int((Double(a) / 1000).rounded()))k"
        : a >= 1000 ? sign + String(format: "%.1fk", Double(a) / 1000).replacingOccurrences(of: ".0k", with: "k") : "\(sign)\(a)"
}

// MARK: - Store

/// The economy figures, read once off the main thread and shared by the Economy page and Home's card.
@MainActor
@Observable
final class EconomyStore {
    static let shared = EconomyStore()

    private(set) var data: EconomyData?
    /// Every national figure as a chart series, by id.
    private(set) var econSeries: [String: EconSeries] = [:]
    /// True once reading has finished, whether or not there was a file.
    private(set) var loaded = false
    @ObservationIgnored private var loading: Task<Void, Never>?
    @ObservationIgnored private var provinceCache: [Jurisdiction: [String: EconSeries]] = [:]

    /// The six figures on Home, in order.
    static let headlineIDs = ["cashRate", "inflation", "unemployment", "wages", "homicide", "carTheft"]

    /// Reads the bundled (or newer downloaded) file, once.
    func load() async {
        if loading == nil { loading = Task { await read() } }
        await loading?.value
    }

    private func read() async {
        let result = await Task.detached(priority: .userInitiated) { () -> (EconomyData, [String: EconSeries])? in
            guard let d = DataStore.loadNewest("economy.json", as: EconomyData.self) else { return nil }
            RemoteLayout.current = d.layout
            return (d, EconSeries.all(d))
        }.value
        if let result {
            provinceCache = [:]
            econSeries = result.1
            data = result.0
        }
        loaded = true
    }

    /// Checks the data site for a newer file (see RemoteData).
    func refresh() async {
        await load()
        guard RemoteData.isConfigured,
              let updated = try? await RemoteData.sync(["economy.json"], skippingFailures: true), !updated.isEmpty else { return }
        await read()
    }

    /// The figures for Canada, or the ones published for a province or territory.
    func series(for region: Jurisdiction?) -> [String: EconSeries] {
        guard let region, region != .federal, let data else { return econSeries }
        if let s = provinceCache[region] { return s }
        let s = ProvinceEconomy.series(data, region, national: econSeries)
        provinceCache[region] = s
        return s
    }

    /// Home's figures for Canada or a province. The policy rate is set for the whole country, so it stays Canada's;
    /// a figure the province has no series for drops out.
    func headline(for region: Jurisdiction?) -> [EconSeries] {
        let own = series(for: region)
        return Self.headlineIDs.compactMap { id in own[id] ?? (id == "cashRate" ? econSeries[id] : nil) }
    }
}

// MARK: - Page items

/// One thing the Economy page can show.
struct EconomyItem: Identifiable, Hashable {
    let id: String
    let chip: String
    let title: String
    let group: String
}

/// Every figure and the section it sits in (same idea as Customise Home).
enum EconomyLayout {
    /// Every figure in the order of the dashboard's sections.
    static var defaultOrder: [String] { EconomyCard.all.flatMap(\.series).reduce(into: []) { if !$0.contains($1) { $0.append($1) } } }
    static var groupOrder: [String] { ["Topics"] + EconomyCard.all.map(\.title) }

    static func all(_ data: EconomyData) -> [EconomyItem] {
        var items = [EconomyItem(id: "cashRate", chip: "Policy rate", title: "Bank of Canada policy rate", group: "Interest rates")]
        items += data.indicators.map { EconomyItem(id: $0.id, chip: $0.chip, title: $0.title, group: $0.group) }
        items = items.map { EconomyItem(id: $0.id, chip: $0.chip, title: $0.title, group: EconomyCard.section(of: $0.id) ?? $0.group) }
        let rank = Dictionary(uniqueKeysWithValues: defaultOrder.enumerated().map { ($1, $0) })
        return items.sorted { (rank[$0.id] ?? 999) < (rank[$1.id] ?? 999) }
    }

    static func item(_ id: String, _ data: EconomyData) -> EconomyItem {
        all(data).first { $0.id == id } ?? EconomyItem(id: id, chip: id, title: id, group: "")
    }
}

/// The layout from the newest economy.json, set when it loads (EconomyStore). Read while drawing the Economy page.
enum RemoteLayout {
    nonisolated(unsafe) static var current: EconomyData.Layout?
}

extension Color {
    /// "#RRGGBB" or "RRGGBB".
    init?(hexString hex: String) {
        let h = hex.trimmingCharacters(in: CharacterSet(charactersIn: "#"))
        guard h.count == 6, let v = UInt32(h, radix: 16) else { return nil }
        self.init(hex: v)
    }
}

// MARK: - Official sources

/// Where each figure is published, for the "Official data" links (all of them come from economy.json's layout).
enum EconomySources {
    static func url(for id: String) -> URL? { link(id).flatMap { URL(string: $0.1) } }
    static func publisher(for id: String) -> String { link(id)?.0 ?? "Source" }
    private static func link(_ id: String) -> (String, String)? {
        guard let r = RemoteLayout.current?.links?[id], r.count == 2 else { return nil }
        return (r[0], r[1])
    }
}

// MARK: - Series (any figure as dates and values, for the overlapping charts)

struct EconSeries: Identifiable, Sendable {
    let id: String
    let title: String
    let chip: String
    /// Series with the same unit can share an axis.
    let unit: String
    let points: [(date: Date, value: Double)]
    let step: Bool
    let format: @Sendable (Double) -> String
    /// The period the newest figure covers, e.g. "Sep quarter 2026", "Oct 2026", "2024–25".
    var latest: String = ""
    /// "M", "Q", "FY" or "Y": how often the figure is published (sets the bar width).
    var freq: String = "M"
    /// Values to draw as bars: one per period (step series like the policy rate are sampled monthly).
    var bars: [(date: Date, value: Double)] = []
    var isYearly: Bool { freq == "FY" || freq == "Y" }
    var barUnit: Calendar.Component { freq == "Q" ? .quarter : isYearly ? .year : .month }
    var color: Color { EconSeries.palette[id] ?? .orange }
    /// Shown as lines even when the card shows bars: spending and tax sit beside the budget and debt bars
    /// without crowding them.
    static var linesWithBars: Set<String> { RemoteLayout.current?.linesWithBars.map(Set.init) ?? ["spending", "tax"] }
    /// Levels far from the rates beside them, drawn on a chart of their own.
    static var ownScale: Set<String> {
        RemoteLayout.current?.ownScale.map(Set.init) ?? ["participation", "householdDebt", "profitShare", "police", "policeOfficers"]
    }
    static let scaledUnit = "scaled 0–100"

    fileprivate static func monthly(_ s: EconSeries) -> [(date: Date, value: Double)] {
        guard s.step, let first = s.points.first?.date else { return s.points }
        var d = econCalendar.date(from: econCalendar.dateComponents([.year, .month], from: first)) ?? first
        var out: [(date: Date, value: Double)] = []
        while d <= .now {
            // The rate at the end of each month (or now).
            let next = econCalendar.date(byAdding: .month, value: 1, to: d) ?? .distantFuture
            if let v = s.value(at: min(next.addingTimeInterval(-1), .now)) { out.append((d, v)) }
            d = next
        }
        return out
    }

    /// "Sep 2026", "Sep quarter 2026", "2025–26" or "2025".
    static func period(_ iso: String, freq: String) -> String { period(econDate(iso), freq: freq, ending: true) }

    /// `ending`: the date is the period's last day; otherwise a year's date is its middle (see `econChartDate`).
    static func period(_ d: Date, freq: String, ending: Bool = false) -> String {
        let y = econCalendar.component(.year, from: d)
        switch freq {
        case "FY":
            let end = ending ? y : y + 1
            return "\(end - 1)–\(String(format: "%02d", end % 100))"
        case "Y": return "\(y)"
        case "Q": return "\(econMonthYear(d).prefix(3)) quarter \(y)"
        default: return econMonthYear(d)
        }
    }

    /// Fixed colours, kept clear of the Liberal red and Conservative blue used for the shading.
    /// Built-in colours, with any from the downloaded layout on top.
    static var palette: [String: Color] {
        guard let remote = RemoteLayout.current?.colors, !remote.isEmpty else { return builtInPalette }
        return builtInPalette.merging(remote.compactMapValues(Color.init(hexString:))) { _, new in new }
    }
    private static let lavender = Color(red: 0.6, green: 0.55, blue: 1.0)
    private static let sand = Color(red: 0.85, green: 0.6, blue: 0.35)
    private static let builtInPalette: [String: Color] = [
        // Prices
        "inflation": .pink, "underlyingInflation": .orange, "rents": .purple, "groceries": .green, "gasoline": .brown,
        "electricity": lavender, "gas": sand, "migration": .cyan,
        // Incomes
        "wages": .green, "realWages": .mint, "weeklyEarnings": .orange, "minimumWage": .yellow, "householdIncome": .cyan,
        // Interest rates
        "cashRate": .yellow, "mortgage": .orange, "mortgagePaid": Color(red: 1.0, green: 0.82, blue: 0.5), "bizLoanRate": .pink,
        "bizLoanPaid": Color(red: 1.0, green: 0.62, blue: 0.82), "bondYield": .mint,
        // Jobs
        "unemployment": .yellow, "underemployment": .orange, "participation": .mint, "employment": .green,
        "vacancies": .cyan, "unemployedPerVacancy": .purple,
        // Growth
        "gdp": .yellow, "gdpPerPerson": .mint, "householdSpending": .cyan, "retail": .orange, "productivity": .purple,
        // Housing
        "newHomePrices": .brown, "affordability": .pink, "approvals": .mint, "starts": .orange, "householdDebt": .purple,
        "debtService": lavender,
        // Business
        "insolvencies": .orange, "consumerInsolvencies": .purple, "businessInvestment": .cyan, "profitShare": .mint,
        "bizElectricity": lavender,
        // Government
        "budget": .yellow, "debt": .orange, "spending": .purple, "tax": .mint,
        "spendWelfare": .yellow, "spendHealth": .pink, "spendStates": .gray, "spendEducation": .cyan,
        "spendDefence": .green, "spendInterest": .orange, "spendEconomy": .purple, "spendTransport": .mint,
        "spendSafety": lavender, "spendEnvironment": Color(red: 0.45, green: 0.8, blue: 0.3), "spendHousing": .brown,
        "spendCulture": .teal,
        // Trade
        "cad": .yellow, "trade": .mint, "commodityPrices": .orange, "termsOfTrade": .cyan,
        // Population
        "immigration": .orange, "nonPermanent": .purple, "populationGrowth": .mint,
        // Crime
        "homicide": .orange, "assault": .yellow, "sexualAssault": .purple, "carTheft": .mint, "breakIns": .cyan,
        "crimeSeverity": .pink, "police": .brown, "policeOfficers": lavender,
    ]

    func value(at d: Date) -> Double? { points.last { $0.date <= d }?.value }

    /// The figure shown for a touch at `d`: the bar under it, the nearest year for yearly figures, else the last one published.
    func reading(at d: Date, bars drawnAsBars: Bool) -> (date: Date, value: Double)? {
        if drawnAsBars, let b = bars.last(where: { econCalendar.isDate($0.date, equalTo: d, toGranularity: barUnit) }) { return b }
        if isYearly { return points.min { abs($0.date.timeIntervalSince(d)) < abs($1.date.timeIntervalSince(d)) } }
        return points.last { $0.date <= d }
    }

    static func all(_ data: EconomyData) -> [String: EconSeries] {
        var out: [String: EconSeries] = [:]
        let cr = data.cashRate
        out["cashRate"] = EconSeries(id: "cashRate", title: "Bank of Canada policy rate", chip: "Policy rate", unit: "%",
                                     points: cr.points.map { (econDate($0.date), $0.rate) } + [(Date.now, cr.latest.rate)],
                                     step: true, format: { String(format: "%.2f%%", $0) },
                                     latest: "since \(dayMonthYear(cr.points.last?.date ?? cr.latest.date))")
        for ind in data.indicators {
            // Levels far from the rates beside them get their own chart, so they don't flatten the others
            // (participation at 65% next to unemployment at 6%).
            let own = EconSeries.ownScale.contains(ind.id)
            out[ind.id] = EconSeries(id: ind.id, title: ind.title, chip: ind.chip,
                                     unit: (ind.prefix ?? "") + (ind.suffix ?? "") + (own ? " " + ind.id : ""),
                                     points: ind.points.map { (econChartDate($0.date, freq: ind.freq), $0.value) },
                                     step: false, format: { ind.format($0) },
                                     latest: ind.points.last.map { period($0.date, freq: ind.freq) } ?? "",
                                     freq: ["FY", "Q", "Y"].contains(ind.freq) ? ind.freq : "M")
        }
        for (k, v) in out { out[k]?.bars = monthly(v) }
        return out
    }

    /// "10 Dec 2026".
    static func dayMonthYear(_ iso: String) -> String {
        "\(econCalendar.component(.day, from: econDate(iso))) \(econMonthYear(iso))"
    }

    /// The value a year before the newest one, and the newest: ("$265.4B", "$286.6B", "up from $265.4B a year earlier").
    /// Neutral wording only: whether a rise is good depends on the figure and on who you ask.
    var yearChange: (then: String, now: String, spoken: String)? {
        guard let last = points.last, let before = yearEarlier?.value else { return nil }
        let now = format(last.value), then = format(before)
        if now == then { return (then, now, "unchanged from a year earlier") }
        return (then, now, "\(last.value > before ? "up" : "down") from \(then) a year earlier")
    }

    /// The size of a change in the figure's own units: points for a rate ("0.2 pts"), else as the figure is written ("$1.4B").
    func difference(_ d: Double) -> String { format(abs(d)).replacingOccurrences(of: "%", with: " pts") }

    /// The figure about a year before the newest one.
    var yearEarlier: (date: Date, value: Double)? {
        guard let last = points.last, let t = econCalendar.date(byAdding: .day, value: -350, to: last.date) else { return nil }
        return step ? points.last { $0.date <= econCalendar.date(byAdding: .year, value: -1, to: last.date) ?? t }
                    : points.last { $0.date <= t }
    }
}

/// A topic on the dashboard and the figures it can overlay.
struct EconomyCard: Identifiable, Hashable {
    let id: String
    let title: String
    let symbol: String
    let series: [String]
    let defaultOn: [String]

    /// Grouped the way Statistics Canada and the Bank of Canada group them (prices, incomes, interest rates, jobs, growth,
    /// housing, business, government, trade, population), starting with what households feel most.
    /// The downloaded layout's cards when there are any, else the built-in ones.
    static var all: [EconomyCard] {
        if let cards = RemoteLayout.current?.cards, !cards.isEmpty {
            return cards.map { EconomyCard(id: $0.id, title: $0.title, symbol: $0.symbol, series: $0.series, defaultOn: $0.defaultOn) }
        }
        return builtIn
    }
    /// The main cards, for a data file without a layout.
    static let builtIn: [EconomyCard] = [
        .init(id: "prices", title: "Prices", symbol: "cart",
              series: ["inflation", "underlyingInflation", "rents", "groceries", "gasoline", "electricity", "gas", "migration"],
              defaultOn: ["inflation", "underlyingInflation", "rents", "migration"]),
        .init(id: "incomes", title: "Incomes", symbol: "banknote",
              series: ["wages", "realWages", "weeklyEarnings", "minimumWage", "householdIncome"], defaultOn: ["wages", "realWages"]),
        .init(id: "rates", title: "Interest rates", symbol: "percent",
              series: ["cashRate", "mortgage", "mortgagePaid", "bizLoanRate", "bizLoanPaid", "bondYield"], defaultOn: ["cashRate", "mortgagePaid"]),
        .init(id: "jobs", title: "Jobs", symbol: "briefcase",
              series: ["unemployment", "underemployment", "participation", "employment", "vacancies", "unemployedPerVacancy"],
              defaultOn: ["unemployment", "underemployment"]),
        .init(id: "growth", title: "Economic growth", symbol: "chart.line.uptrend.xyaxis",
              series: ["gdpPerPerson", "gdp", "householdSpending", "retail", "productivity"], defaultOn: ["gdpPerPerson", "gdp"]),
        .init(id: "budget", title: "Government finances", symbol: "building.columns",
              series: ["budget", "debt", "spending", "tax"], defaultOn: ["budget", "debt", "spending", "tax"]),
        .init(id: "people", title: "Population", symbol: "person.3",
              series: ["migration", "immigration", "nonPermanent", "populationGrowth"], defaultOn: ["migration", "immigration"]),
        .init(id: "crime", title: "Crime and safety", symbol: "shield.lefthalf.filled",
              series: ["homicide", "assault", "sexualAssault", "carTheft", "breakIns", "crimeSeverity", "police", "policeOfficers"],
              defaultOn: ["homicide"]),
    ]
    var item: EconomyItem { EconomyItem(id: id, chip: title, title: title, group: "Topics") }
    /// The section a figure belongs to. Migration also sits in Prices beside rents, but its home is Population
    /// (the last card that shows it).
    static func section(of id: String) -> String? { all.last { $0.series.contains(id) }?.title }
}

// MARK: - One province's figures

/// The breakdown row that stands for a province or territory in each figure.
enum ProvinceEconomy {
    /// Where a territory's consumer prices are collected (a province's cover the whole province).
    static let priceCity: [Jurisdiction: String] = [.yt: "Whitehorse", .nt: "Yellowknife", .nu: "Iqaluit"]

    /// "Policy, mortgage and business loan rates, ...": what the page leaves out for a province, and why.
    static func note(_ j: Jurisdiction) -> String {
        "Interest rates, spending by category, the dollar and trade are set or published for Canada as a whole, so they aren't shown for a province or territory."
            + (priceCity[j].map { " Prices are collected in \($0) only, and jobs figures are three-month averages because the survey is small." } ?? "")
    }

    /// Each figure's provincial history as a breakdown row, keyed by figure id.
    static func rows(_ data: EconomyData, _ j: Jurisdiction) -> [String: (split: EconomyData.Split, row: EconomyData.Split.Row)] {
        guard j != .federal else { return [:] }
        var out: [String: (EconomyData.Split, EconomyData.Split.Row)] = [:]
        for (id, splits) in data.breakdowns {
            if let split = splits.first(where: \.isProvinces), let row = split.rows.first(where: { $0.code == j.rawValue }) {
                out[id] = (split, row)
            }
        }
        return out
    }

    /// The figures on a card that this province has no series for, by chip name: those Statistics Canada publishes for other
    /// provinces but not here, and those that exist only for Canada.
    static func missing(_ card: EconomyCard, _ data: EconomyData, _ j: Jurisdiction, national: [String: EconSeries]) -> (here: [String], anywhere: [String]) {
        var here: [String] = [], anywhere: [String] = []
        for id in card.series {
            guard let s = national[id] else { continue }
            guard let split = data.breakdowns[id]?.first(where: \.isProvinces) else { anywhere.append(s.title); continue }
            if !split.rows.contains(where: { $0.code == j.rawValue }) { here.append(s.title) }
        }
        return (here, anywhere)
    }

    /// The province's figures as chart series (same ids, so colours and cards match the national view).
    static func series(_ data: EconomyData, _ j: Jurisdiction, national: [String: EconSeries]) -> [String: EconSeries] {
        var out: [String: EconSeries] = [:]
        for (id, pair) in rows(data, j) {
            let (split, row) = pair
            let base = national[id]
            var title = base?.title ?? id
            var chip = base?.chip ?? id
            if let city = priceCity[j], ["inflation", "groceries", "gasoline", "electricity"].contains(id) { title += " (\(city))" }
            if id == "minimumWage" { title = "Minimum wage" }
            if id == "debt" { title = "Net debt"; chip = "Net debt" }
            if let flag = row.flag { title += " (\(flag))" }
            var s = EconSeries(id: id, title: title, chip: chip,
                               unit: split.prefix + (row.suffix ?? split.suffix) + (EconSeries.ownScale.contains(id) ? " " + id : ""),
                               points: row.points.map { (econChartDate($0.date, freq: split.freq), $0.value) }, step: false,
                               format: { split.format($0, row: row) },
                               latest: row.points.last.map { EconSeries.period($0.date, freq: split.freq) } ?? "",
                               freq: split.freq)
            s.bars = s.points
            out[id] = s
        }
        return out
    }

    /// "Eby" from "David Eby"; two-word surnames are listed here.
    private static func surname(_ name: String) -> String {
        ["St-Pierre Plamondon"].first { name.hasSuffix($0) } ?? String(name.split(separator: " ").last ?? "")
    }

    /// Premiers since 2005, for the shading.
    static func terms(_ leaders: [Leader]) -> [EconomyData.Term] {
        leaders.map { EconomyData.Term(pm: surname($0.name), party: $0.party, start: $0.start,
                                       end: $0.end.isEmpty ? nil : $0.end) }
    }
}
