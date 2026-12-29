import SwiftUI
import Charts

// The Economy page. Its data, dates, series and colours are in EconomyData.swift.

/// One indicator in depth: its chart, how it went under each prime minister, context and the official source.
struct EconomyDetailView: View {
    let data: EconomyData
    let item: EconomyItem
    @State private var fullScreen: EconomyItem?
    @Environment(\.horizontalSizeClass) private var sizeClass
    @Environment(\.openURL) private var openURL
    private let economy = EconomyStore.shared

    var body: some View {
        Group {
            if sizeClass == .regular {
                // Wide screens (iPad, unfolded iPhone Duo): chart on the left, the prime-minister
                // breakdown on the right, half each (on the Duo the split sits on the fold).
                GeometryReader { geo in
                    let total = geo.size.width + geo.safeAreaInsets.leading + geo.safeAreaInsets.trailing
                    HStack(spacing: 0) {
                        List {
                            headlineSection
                            chartSection
                            keepInMindSection
                        }
                        .contentMargins(.trailing, 24, for: .scrollContent)
                        List {
                            breakdownSection
                            byPMSection
                        }
                        .contentMargins(.leading, 24, for: .scrollContent)
                        .frame(width: max(300, total / 2 - geo.safeAreaInsets.trailing))
                        .overlay(alignment: .leading) { Divider().ignoresSafeArea() }
                    }
                }
            } else {
                List {
                    headlineSection
                    chartSection
                    breakdownSection
                    byPMSection
                    keepInMindSection
                }
            }
        }
        // No title in the bar: the chart's own heading already names the figure.
        .navigationBarTitleDisplayMode(.inline)
        .fullScreenCover(item: $fullScreen) { item in EconomyFullScreen(data: data, item: item) }
    }

    // MARK: Sections

    private var chartSection: some View {
        Section {
            economyChart(data, item)
            HStack {
                PartyKey(terms: data.terms)
                Spacer(minLength: 8)
                Button { fullScreen = item } label: {
                    Label("Full screen", systemImage: "arrow.up.left.and.arrow.down.right")
                        .labelStyle(.iconOnly).font(.body.weight(.semibold))
                }
                .buttonStyle(.borderless)
                .accessibilityLabel("Show \(item.title) full screen")
            }
            PressHint()
        } header: {
            Text("Since \(firstPeriod)")
        } footer: {
            Text(subtitle)
        }
    }

    /// "2005", "2008–09" or "Apr 2015": where the figures start.
    private var firstPeriod: String {
        guard let ind = data.indicator(item.id), let first = ind.points.first else { return String(econStart.prefix(4)) }
        if ind.freq == "FY" { return ind.label(first) }
        return first.date.prefix(4) == econStart.prefix(4) ? String(econStart.prefix(4)) : ind.label(first)
    }

    /// The headline: the latest figure, how it changed on a year earlier, and the high and low.
    @ViewBuilder private var headlineSection: some View {
        if let s = economy.econSeries[item.id] { Section { EconomyHeadline(series: s, title: item.title) } }
    }

    private var byPMSection: some View {
        Section("By prime minister") {
            if item.id == "cashRate" {
                RateMovesByPM(data: data)
            } else if let ind = data.indicator(item.id) {
                IndicatorByPM(ind: ind, terms: data.terms)
            }
        }
    }

    /// By province, industry or category, in one card with a switch.
    @ViewBuilder private var breakdownSection: some View {
        if let splits = data.breakdowns[item.id], !splits.isEmpty {
            SplitSection(splits: splits, national: economy.econSeries[item.id], title: item.title)
        }
    }

    private var keepInMindSection: some View {
        Section {
            Text(context).font(.footnote)
            Text("Source: \(source)").font(.caption).foregroundStyle(.secondary)
            if let url = EconomySources.url(for: item.id) {
                Button { openURL(url) } label: {
                    Label("Official data: \(EconomySources.publisher(for: item.id))", systemImage: "building.columns")
                }
            }
        } header: {
            Text("Keep in mind")
        }
    }

    private var subtitle: String {
        if item.id == "cashRate" {
            let now = data.cashRate.points.last?.date ?? data.cashRate.latest.date
            return "The Bank of Canada's target for the overnight rate since 2005, shaded by the party in government. Now \(String(format: "%.2f", data.cashRate.latest.rate))% (since \(EconSeries.dayMonthYear(now)))."
        }
        guard let ind = data.indicator(item.id), let last = ind.points.last else { return "" }
        return "\(ind.subtitle) Latest: \(ind.format(last.value))\(ind.unitLabel.map { " \($0)" } ?? "") (\(ind.label(last)))\(ind.formatExtra(last).map { ", \($0)" } ?? "")."
    }

    private var context: String {
        if item.id == "cashRate" {
            return "The Bank of Canada sets this rate independently of the government, aiming to keep inflation at 2%. It moves with inflation, jobs and world conditions, and government spending is one input among many, so a rise or cut under a prime minister doesn't mean they caused it. Mortgage and loan rates follow it."
        }
        return data.indicator(item.id)?.context ?? ""
    }

    private var source: String { data.indicator(item.id)?.source ?? data.sources[item.id] ?? "" }
}

/// The parties in government over the charts' range, in the order they first governed.
private struct PartyKey: View {
    let terms: [EconomyData.Term]

    private var parties: [Party] {
        var seen: [Party] = []
        for t in terms where (t.end ?? "9999") >= econStart && !seen.contains(t.party) { seen.append(t.party) }
        return seen
    }

    var body: some View {
        // Full names where they fit on one line, else short ones ("PC", "NDP").
        ViewThatFits(in: .horizontal) {
            row { label($0) }
            row { $0.shortName }
        }
    }

    private func row(_ name: @escaping (Party) -> String) -> some View {
        let list = parties
        return HStack(spacing: 14) {
            ForEach(list) { p in
                HStack(spacing: 5) {
                    RoundedRectangle(cornerRadius: 2).fill(p.color).frame(width: 12, height: 8)
                    Text(name(p) + (list.count == 1 && p != .NON ? " in government throughout" : "")).font(.caption).foregroundStyle(.secondary)
                }
            }
        }
        .fixedSize()
    }

    private func label(_ p: Party) -> String { p == .NON ? "No parties (consensus government)" : p.name }
}

/// Who heads the government, for chart readouts ("PM" or "Premier").
private struct LeaderTitleKey: EnvironmentKey { static let defaultValue = "PM" }
extension EnvironmentValues {
    var econLeaderTitle: String { get { self[LeaderTitleKey.self] } set { self[LeaderTitleKey.self] = newValue } }
}

/// On wide screens (iPad, unfolded iPhone Duo) the detail column sits right next to the tab buttons on the
/// right edge: keep its cards clear of them.
private struct EconomyMargins: ViewModifier {
    @Environment(\.horizontalSizeClass) private var sizeClass
    func body(content: Content) -> some View { content.safeAreaPadding(.trailing, sizeClass == .regular ? 24 : 0) }
}
private extension View {
    func economyMargins() -> some View { modifier(EconomyMargins()) }
}

// MARK: - Charts

private struct CashRateChart: View {
    @Environment(\.econChartHeight) private var chartHeight
    @Environment(\.econPMLabels) private var pmLabels
    @Environment(\.econChartWidth) private var chartWidth
    let data: EconomyData
    @State private var selected: Date?

    /// Rate in force on a date, when it started, and who was PM.
    private func info(at d: Date) -> (rate: Double, since: String, term: EconomyData.Term?) {
        let p = data.cashRate.points.last { econDate($0.date) <= d } ?? data.cashRate.points[0]
        let t = data.terms.last { econDate($0.start) <= d }
        return (p.rate, p.date, t)
    }

    var body: some View {
        let end = Date.now
        let points = data.cashRate.points.map { (econDate($0.date), $0.rate) } + [(end, data.cashRate.latest.rate)]
        Chart {
            ForEach(data.terms) { t in
                RectangleMark(xStart: .value("From", max(econDate(t.start), econDate(econStart))),
                              xEnd: .value("To", t.end.map(econDate) ?? end))
                    .foregroundStyle(t.party.color.opacity(0.18))
                    .annotation(position: .overlay, alignment: .top) {
                        if pmLabels {
                            PMLabel(name: t.pm, width: termWidth(t, from: econDate(econStart), to: end, chartWidth: chartWidth))
                        }
                    }
            }
            CovidBand(from: econDate(econStart), to: end)
            ForEach(Array(points.enumerated()), id: \.offset) { _, p in
                LineMark(x: .value("Date", p.0), y: .value("Policy rate", p.1))
                    .interpolationMethod(.stepEnd)
                    .foregroundStyle(Color.primary)
                    .lineStyle(StrokeStyle(lineWidth: 2))
            }
            if let d = selected {
                let i = info(at: d)
                RuleMark(x: .value("Selected", d))
                    .foregroundStyle(Color.secondary)
                    .lineStyle(StrokeStyle(lineWidth: 1, dash: [3, 3]))
                    .annotation(position: .topTrailing, spacing: 6,
                                overflowResolution: .init(x: .fit(to: .chart), y: .fit(to: .chart))) {
                        ChartReadout {
                            Text(econMonthYear(d)).fontWeight(.semibold)
                            Text("\(String(format: "%.2f", i.rate))% policy rate").monospacedDigit()
                            // The first figure was already in force when the chart starts.
                            if i.since > econStart { Text("since \(econMonthYear(i.since))").foregroundStyle(.secondary) }
                            if let t = i.term {
                                ReadoutRow(color: t.party.color, label: "PM", value: t.pm)
                            }
                        }
                    }
                PointMark(x: .value("Selected", d), y: .value("Rate", i.rate))
                    .symbolSize(40).foregroundStyle(Color.primary)
            }
        }
        .chartTextSize()
        .pressAndHoldSelection($selected)
        .chartYScale(domain: 0...((data.cashRate.points.map(\.rate).max() ?? 5) + 0.6))
        .chartYAxis { AxisMarks(values: .stride(by: 1)) { v in
            AxisGridLine(); AxisValueLabel { if let d = v.as(Double.self) { Text("\(Int(d))%") } }
        } }
        .chartXAxis { AxisMarks(values: .stride(by: .year, count: 4)) { _ in
            AxisGridLine(); AxisValueLabel(format: .dateTime.year(), anchor: .top)
        } }
        .frame(height: chartHeight)
        .padding(.top, 4)
        .accessibilityLabel("Policy rate from \(data.cashRate.points.first?.rate ?? 0)% in 2005 to \(data.cashRate.latest.rate)% now")
    }
}

// MARK: - By PM

private struct PMRow<Trailing: View>: View {
    let pm: String
    let party: Party
    let period: String
    @ViewBuilder let trailing: Trailing
    var body: some View {
        HStack {
            RoundedRectangle(cornerRadius: 2).fill(party.color).frame(width: 4, height: 30)
            VStack(alignment: .leading, spacing: 1) {
                Text(pm).font(.subheadline.weight(.semibold))
                Text(period).font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            trailing
        }
        .accessibilityElement(children: .combine)
    }
}

private func period(_ t: EconomyData.Term) -> String {
    let y1 = max(String(t.start.prefix(4)), String(econStart.prefix(4)))
    guard let end = t.end else { return "\(y1)–now" }
    let y2 = String(end.prefix(4))
    return y1 == y2 ? y1 : "\(y1)–\(y2)"
}

private struct RateMovesByPM: View {
    let data: EconomyData
    var body: some View {
        ForEach(data.terms.reversed()) { t in
            let moves = data.cashRate.moves.filter {
                $0.date >= t.start && (t.end == nil || $0.date < t.end!)
            }
            let up = moves.filter { $0.change > 0 }.count, down = moves.filter { $0.change < 0 }.count
            PMRow(pm: t.pm, party: t.party, period: period(t)) {
                HStack(spacing: 10) {
                    Label("\(up)", systemImage: "arrow.up").foregroundStyle(up > 0 ? .primary : .secondary)
                    Label("\(down)", systemImage: "arrow.down").foregroundStyle(down > 0 ? .primary : .secondary)
                }
                .font(.subheadline.monospacedDigit().weight(.semibold))
                .accessibilityLabel("\(up) rate rises, \(down) rate cuts")
            }
        }
        Text("Rises and cuts in the Bank of Canada's policy rate while each was prime minister. Martin's count starts in January 2005.")
            .font(.caption).foregroundStyle(.secondary)
    }
}

// MARK: - Any indicator

private struct IndicatorChart: View {
    @Environment(\.econChartHeight) private var chartHeight
    @Environment(\.econPMLabels) private var pmLabels
    @Environment(\.econChartWidth) private var chartWidth
    let ind: EconomyData.Indicator
    let terms: [EconomyData.Term]
    let compare: EconomyData.Indicator?
    @State private var selected: Date?
    @State private var selectedYear: String?

    private func term(at d: Date) -> EconomyData.Term? { terms.last { econDate($0.start) <= d } }

    /// The figure for a touch at `d`: the last one published, or the nearest year for yearly figures.
    private func reading(at d: Date) -> EconomyData.Indicator.Point? {
        if ind.freq == "FY" || ind.freq == "Y" {
            return ind.points.min { abs(ind.when($0).timeIntervalSince(d)) < abs(ind.when($1).timeIntervalSince(d)) }
        }
        return ind.points.last { ind.when($0) <= d } ?? ind.points.first
    }

    var body: some View {
        if ind.style == "bars" { bars } else { line }
    }

    // A line over time, shaded by the party in government, with an optional dashed comparison line.
    private var line: some View {
        let pts = ind.points.map { (ind.when($0), $0.value) }
        let start = pts.first?.0 ?? econDate(econStart), end = pts.last?.0 ?? .now
        let cmp = (compare.map { c in c.points.map { (c.when($0), $0.value) } } ?? []).filter { $0.0 >= start }
        let values = pts.map(\.1) + cmp.map(\.1)
        let lo = values.min() ?? 0, hi = values.max() ?? 1
        let pad = max((hi - lo) * 0.08, 0.05)
        let bottom = lo >= 0 && lo < (hi - lo) * 0.5 ? 0 : lo - pad
        let step = niceStep((hi + pad - bottom) / 4)
        let years = econCalendar.dateComponents([.year], from: start, to: end).year ?? 10
        return Chart {
            ForEach(terms) { t in
                let s = max(econDate(t.start), start), e = t.end.map(econDate) ?? end
                if e > s {
                    RectangleMark(xStart: .value("From", s), xEnd: .value("To", e))
                        .foregroundStyle(t.party.color.opacity(0.18))
                        .annotation(position: .overlay, alignment: .top) {
                            if pmLabels { PMLabel(name: t.pm, width: termWidth(t, from: start, to: end, chartWidth: chartWidth)) }
                        }
                }
            }
            if lo < 0 { RuleMark(y: .value("Zero", 0)).foregroundStyle(Color.secondary.opacity(0.6)) }
            CovidBand(from: start, to: end)
            ForEach(Array(cmp.enumerated()), id: \.offset) { _, p in
                LineMark(x: .value("Date", p.0), y: .value("Value", p.1), series: .value("Series", "compare"))
                    .foregroundStyle(Color.secondary)
                    .lineStyle(StrokeStyle(lineWidth: 1.5, dash: [4, 3]))
            }
            ForEach(Array(pts.enumerated()), id: \.offset) { _, p in
                LineMark(x: .value("Date", p.0), y: .value("Value", p.1), series: .value("Series", "main"))
                    .foregroundStyle(Color.primary)
                    .lineStyle(StrokeStyle(lineWidth: 2))
            }
            if let d = selected, let p = reading(at: d) {
                let when = ind.when(p)
                RuleMark(x: .value("Selected", when))
                    .foregroundStyle(Color.secondary)
                    .lineStyle(StrokeStyle(lineWidth: 1, dash: [3, 3]))
                    .annotation(position: .topTrailing, spacing: 6,
                                overflowResolution: .init(x: .fit(to: .chart), y: .fit(to: .chart))) {
                        ChartReadout {
                            Text(ind.label(p)).fontWeight(.semibold)
                            Text("\(ind.format(p.value))\(ind.unitLabel.map { " \($0)" } ?? "")").monospacedDigit()
                            if let x = ind.formatExtra(p) { Text(x).foregroundStyle(.secondary) }
                            if let c = compare, let cp = c.points.last(where: { c.when($0) <= when }) {
                                Text("\(ind.compareLabel ?? c.title) \(c.format(cp.value))").foregroundStyle(.secondary)
                            }
                            if let t = term(at: when) { ReadoutRow(color: t.party.color, label: "PM", value: t.pm) }
                        }
                    }
                PointMark(x: .value("Selected", when), y: .value("Value", p.value))
                    .symbolSize(40).foregroundStyle(Color.primary)
            }
        }
        .chartTextSize()
        .pressAndHoldSelection($selected)
        .chartYScale(domain: bottom...(hi + pad))
        .chartYAxis { AxisMarks(values: .stride(by: step)) { v in
            AxisGridLine(); AxisValueLabel { if let d = v.as(Double.self) { Text(ind.axis(d, step: step)) } }
        } }
        .chartXAxis { AxisMarks(values: .stride(by: .year, count: years > 10 ? 4 : years > 5 ? 2 : 1)) { _ in
            AxisGridLine(); AxisValueLabel(format: .dateTime.year(), anchor: .top)
        } }
        .frame(height: chartHeight)
        .padding(.top, 4)
        .overlay(alignment: .topLeading) {
            if let c = compare {
                HStack(spacing: 10) {
                    Label(ind.chip, systemImage: "line.diagonal").foregroundStyle(.primary)
                    Label(ind.compareLabel ?? c.title, systemImage: "line.diagonal").foregroundStyle(.secondary)
                }
                .font(.caption2).labelStyle(.titleAndIcon).padding(4)
                .background(.thinMaterial, in: .rect(cornerRadius: 6))
                .allowsHitTesting(false)
            }
        }
        .accessibilityLabel("\(ind.title) from \(ind.format(ind.points.first?.value ?? 0)) to \(ind.format(ind.points.last?.value ?? 0))")
    }

    // A bar per fiscal year, coloured by the party in office for most of it.
    private var bars: some View {
        let lo = min(0, ind.points.map(\.value).min() ?? 0), hi = max(0, ind.points.map(\.value).max() ?? 1)
        let pad = max((hi - lo) * (pmLabels ? 0.25 : 0.1), 0.5)
        let step = niceStep((hi - lo + 2 * pad) / 4)
        return Chart {
            ForEach(Array(ind.points.enumerated()), id: \.offset) { i, p in
                let label = ind.label(p)
                BarMark(x: .value("Year", label), y: .value("Value", p.value))
                    .foregroundStyle((term(at: ind.when(p))?.party.color ?? .gray))
                    .opacity(selectedYear == nil || selectedYear == label ? 1 : 0.4)
            }
            if pmLabels {
                ForEach(pmRuns(ind.points.map { (label: ind.label($0), pm: term(at: ind.when($0))?.pm ?? "") }), id: \.label) { run in
                    PointMark(x: .value("Year", run.label), y: .value("Value", hi + pad * 0.5))
                        .opacity(0)
                        .annotation(position: .overlay) {
                            PMLabel(name: run.pm, width: chartWidth * CGFloat(run.count) / CGFloat(max(ind.points.count, 1)))
                        }
                }
            }
            if let fy = selectedYear, let p = ind.points.first(where: { ind.label($0) == fy }) {
                RuleMark(x: .value("Year", fy))
                    .foregroundStyle(.clear)
                    .annotation(position: .topTrailing, spacing: 6,
                                overflowResolution: .init(x: .fit(to: .chart), y: .fit(to: .chart))) {
                        ChartReadout {
                            Text(fy).fontWeight(.semibold)
                            Text(ind.format(p.value)).monospacedDigit()
                            if let x = ind.formatExtra(p) { Text(x).foregroundStyle(.secondary) }
                            if let t = term(at: ind.when(p)) { ReadoutRow(color: t.party.color, label: "PM", value: t.pm) }
                        }
                    }
            }
        }
        .chartTextSize()
        .pressAndHoldSelection($selectedYear)
        .chartYScale(domain: (lo - pad)...(hi + pad))
        .chartXAxis { AxisMarks { v in
            if let s = v.as(String.self), let i = ind.points.firstIndex(where: { ind.label($0) == s }), i % 4 == 2 {   // not the first bar: its label would run off the edge
                AxisValueLabel { Text(s) }
            }
        } }
        .chartYAxis { AxisMarks(values: .stride(by: step)) { v in
            AxisGridLine(); AxisValueLabel { if let d = v.as(Double.self) { Text(ind.axis(d, step: step)) } }
        } }
        .frame(height: chartHeight)
        .padding(.top, 4)
    }
}

/// 1, 2, 2.5 or 5 times a power of ten: tidy gridlines for any range.
private func niceStep(_ raw: Double) -> Double {
    guard raw > 0 else { return 1 }
    let p = pow(10, floor(log10(raw)))
    for m in [1.0, 2, 5, 10] where raw <= m * p { return m * p }
    return 10 * p
}

/// Each prime minister's average, or the change from the start to the end of their time, newest first.
private struct IndicatorByPM: View {
    let ind: EconomyData.Indicator
    let terms: [EconomyData.Term]

    private func held(_ t: EconomyData.Term, _ d: Date) -> Bool {
        d >= econDate(t.start) && (t.end == nil || d < econDate(t.end!))
    }

    var body: some View {
        let first = ind.points.first.map(ind.when) ?? .now
        ForEach(terms.reversed()) { t in
            let inTerm = ind.points.filter { held(t, ind.when($0)) }
            if ind.mode == "average" {
                if !inTerm.isEmpty {
                    let avg = inTerm.map(\.value).reduce(0, +) / Double(inTerm.count)
                    PMRow(pm: t.pm, party: t.party, period: span(t, inTerm)) {
                        VStack(alignment: .trailing, spacing: 1) {
                            Text(ind.format(avg)).font(.subheadline.monospacedDigit().weight(.semibold))
                            Text("average\(ind.unitLabel.map { " \($0)" } ?? "")").font(.caption2).foregroundStyle(.secondary)
                        }
                    }
                }
            } else if t.end.map(econDate).map({ $0 > first }) ?? true,
                      let a = ind.points.last(where: { ind.when($0) <= max(econDate(t.start), first) }) ?? ind.points.first,
                      let b = (t.end.map { end in ind.points.last { ind.when($0) < econDate(end) } } ?? ind.points.last) {
                let change = b.value - a.value
                PMRow(pm: t.pm, party: t.party, period: span(t, inTerm)) {
                    VStack(alignment: .trailing, spacing: 1) {
                        Text(a.date == b.date ? ind.format(b.value) : "\(ind.format(a.value)) → \(ind.format(b.value))")
                            .font(.subheadline.monospacedDigit().weight(.semibold))
                        Text(a.date == b.date ? "only figure" : abs(change) < pow(10, -Double(ind.decimals)) / 2 ? "no change"
                             : "\(change > 0 ? "up" : "down") \(ind.format(abs(change)).replacingOccurrences(of: "%", with: " pts"))")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                }
            }
        }
        Text(ind.mode == "average"
             ? "Average of the \(ind.freq == "FY" ? "fiscal years" : ind.freq == "Y" ? "calendar years" : ind.freq == "Q" ? "quarters" : "months") while each was prime minister\(ind.freq == "FY" || ind.freq == "Y" ? " (each year counted under whoever was in office for most of it)" : "")."
             : "At the start and end of each term, or the latest figure. Terms before \(ind.points.first.map { ind.label($0) } ?? "the data starts") use the first figure available.")
            .font(.caption).foregroundStyle(.secondary)
    }

    private func span(_ t: EconomyData.Term, _ pts: [EconomyData.Indicator.Point]) -> String {
        guard ind.freq == "FY" || ind.freq == "Y" else { return period(t) }
        return "\(pts.count)\(ind.freq == "FY" ? " fiscal" : "") \(pts.count == 1 ? "year" : "years")"
    }
}

// MARK: - Customise

/// Choose which indicators the Economy page shows and in what order.
private struct CustomiseEconomyView: View {
    let all: [EconomyItem]
    @Binding var order: String
    @Binding var hidden: String
    @Environment(\.dismiss) private var dismiss
    @State private var shown: [EconomyItem] = []
    @State private var others: [EconomyItem] = []

    var body: some View {
        NavigationStack {
            List {
                Section {
                    ForEach(shown) { item in
                        HStack(spacing: 12) {
                            // Hides straight away (a list's own delete control would ask to "Delete").
                            Button {
                                withAnimation {
                                    shown.removeAll { $0 == item }
                                    others.append(item)
                                    save()
                                }
                            } label: {
                                Image(systemName: "minus.circle.fill").font(.title3).foregroundStyle(.white, .red)
                            }
                            .buttonStyle(.borderless)
                            .accessibilityLabel("Hide \(item.title)")
                            VStack(alignment: .leading, spacing: 1) {
                                Text(item.title)
                                Text(item.group).font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                            let i = shown.firstIndex(of: item) ?? 0
                            HStack(spacing: 14) {
                                Button { move(item, by: -1) } label: { Image(systemName: "chevron.up") }
                                    .disabled(i == 0)
                                    .accessibilityLabel("Move \(item.title) up")
                                Button { move(item, by: 1) } label: { Image(systemName: "chevron.down") }
                                    .disabled(i == shown.count - 1)
                                    .accessibilityLabel("Move \(item.title) down")
                            }
                            .buttonStyle(.borderless)
                            .font(.body.weight(.semibold))
                        }
                    }
                } header: {
                    Text("Shown")
                } footer: {
                    Text("Use the arrows to change the order of the topics and your own charts. Tap the minus to hide one; hidden ones are listed below to add back.")
                }
                ForEach([CustomChart.group] + EconomyLayout.groupOrder, id: \.self) { group in
                    let items = others.filter { $0.group == group }
                    if !items.isEmpty {
                        Section(group) {
                            ForEach(items) { item in
                                Button {
                                    withAnimation {
                                        others.removeAll { $0 == item }
                                        shown.append(item)
                                        save()
                                    }
                                } label: {
                                    Label(item.title, systemImage: "plus.circle.fill")
                                        .symbolRenderingMode(.multicolor)
                                }
                            }
                        }
                    }
                }
                Section {
                    Button("Reset to default") {
                        order = ""; hidden = ""
                        load()
                    }
                }
            }
            .navigationTitle("Customise Economy")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
            .onAppear(perform: load)
        }
    }

    private func load() {
        let h = Set(HomeLayout.ids(hidden))
        let saved = HomeLayout.ids(order).compactMap { id in all.first { $0.id == id } }
        // Charts made since the order was saved go at the top, where new charts appear on the page.
        let newCharts = all.filter { $0.group == CustomChart.group && !saved.contains($0) }
        var ordered = newCharts + saved
        ordered += all.filter { !ordered.contains($0) }
        shown = ordered.filter { !h.contains($0.id) }
        others = ordered.filter { h.contains($0.id) }
    }

    private func move(_ item: EconomyItem, by step: Int) {
        guard let i = shown.firstIndex(of: item), shown.indices.contains(i + step) else { return }
        withAnimation { shown.swapAt(i, i + step) }
        save()
    }

    private func save() {
        order = (shown + others).map(\.id).joined(separator: ",")
        hidden = others.map(\.id).joined(separator: ",")
    }
}

// MARK: - Full screen

private struct ChartHeightKey: EnvironmentKey { static let defaultValue: CGFloat = 240 }
private struct ChartWidthKey: EnvironmentKey { static let defaultValue: CGFloat = 320 }
private struct PMLabelsKey: EnvironmentKey { static let defaultValue = false }
private struct BarsKey: EnvironmentKey { static let defaultValue = false }
extension EnvironmentValues {
    var econChartHeight: CGFloat { get { self[ChartHeightKey.self] } set { self[ChartHeightKey.self] = newValue } }
    var econChartWidth: CGFloat { get { self[ChartWidthKey.self] } set { self[ChartWidthKey.self] = newValue } }
    var econPMLabels: Bool { get { self[PMLabelsKey.self] } set { self[PMLabelsKey.self] = newValue } }
    /// Draw the dashboard charts as bars instead of lines.
    var econBars: Bool { get { self[BarsKey.self] } set { self[BarsKey.self] = newValue } }
}

/// The chart for any item on the Economy page.
@MainActor @ViewBuilder
private func economyChart(_ data: EconomyData, _ item: EconomyItem) -> some View {
    switch item.id {
    case "cashRate": CashRateChart(data: data)
    default:
        if let ind = data.indicator(item.id) {
            IndicatorChart(ind: ind, terms: data.terms, compare: data.indicator(ind.compare))
        }
    }
}

/// How wide (in points) a PM's stretch of a time chart is, roughly, to choose how to print their name.
private func termWidth(_ t: EconomyData.Term, from: Date, to: Date, chartWidth: CGFloat) -> CGFloat {
    let s = max(econDate(t.start), from), e = min(t.end.map(econDate) ?? to, to)
    let total = to.timeIntervalSince(from)
    guard total > 0, e > s else { return 0 }
    return chartWidth * 0.9 * CGFloat(e.timeIntervalSince(s) / total)
}

/// Consecutive bars under the same PM: the middle bar's label, the PM and how many bars.
private func pmRuns(_ bars: [(label: String, pm: String)]) -> [(label: String, pm: String, count: Int)] {
    var runs: [(start: Int, pm: String, count: Int)] = []
    for (i, b) in bars.enumerated() {
        if let last = runs.last, last.pm == b.pm { runs[runs.count - 1].count += 1 } else { runs.append((i, b.pm, 1)) }
    }
    return runs.filter { !$0.pm.isEmpty }.map { (bars[$0.start + $0.count / 2].label, $0.pm, $0.count) }
}

/// A prime minister's name on their part of the chart: across if there's room, otherwise up the side.
private struct PMLabel: View {
    let name: String
    let width: CGFloat
    var body: some View {
        if width >= 3 {
            let text = Text(name).font(.caption2.weight(.bold)).foregroundStyle(.primary.opacity(0.85))
                .lineLimit(1).fixedSize()
            if width >= CGFloat(name.count) * 7 + 10 {
                text.padding(.top, 4)
            } else {
                text.rotationEffect(.degrees(-90)).fixedSize()
                    .frame(width: 14, height: CGFloat(name.count) * 7 + 10, alignment: .top)
                    .padding(.top, 4)
            }
        }
    }
}

/// One Economy chart filling the screen, with each prime minister's name printed on their time in office.
private struct EconomyFullScreen: View {
    let data: EconomyData
    let item: EconomyItem
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            GeometryReader { geo in
                VStack(alignment: .leading, spacing: 12) {
                    economyChart(data, item)
                        .environment(\.econChartHeight, max(240, geo.size.height - 44))
                        .environment(\.econChartWidth, geo.size.width - 60)
                        .environment(\.econPMLabels, true)
                    HStack {
                        PartyKey(terms: data.terms)
                        Spacer()
                        Text("Tap or slide across the chart for exact numbers").font(.caption).foregroundStyle(.secondary)
                    }
                }
                .padding(.horizontal)
            }
            .navigationTitle(item.title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
        }
    }
}

// MARK: - Overlapping chart

/// Several figures on one time chart, shaded by the party in government. Figures with different units
/// get a chart each, stacked, so nothing is drawn against the wrong scale.
struct MultiSeriesChart: View {
    let series: [EconSeries]
    let terms: [EconomyData.Term]
    @Environment(\.econChartHeight) private var chartHeight
    @Environment(\.econPMLabels) private var pmLabels
    @Environment(\.econChartWidth) private var chartWidth
    @Environment(\.econBars) private var bars
    @Environment(\.econLeaderTitle) private var leaderTitle
    @State private var selected: Date?

    var body: some View {
        let groups = Dictionary(grouping: series, by: \.unit).sorted { a, b in
            (series.firstIndex { $0.unit == a.key } ?? 0) < (series.firstIndex { $0.unit == b.key } ?? 0)
        }
        VStack(spacing: 14) {
            ForEach(groups, id: \.key) { _, group in
                chart(group, height: groups.count > 1 ? max(160, chartHeight / CGFloat(groups.count)) : chartHeight)
            }
        }
    }

    private func chart(_ group: [EconSeries], height: CGFloat) -> some View {
        // Bars cover their whole month, quarter or year, so leave room for the first and last ones.
        let spans = bars ? group.flatMap { s in [s.bars.first, s.bars.last].compactMap { $0.flatMap { econCalendar.dateInterval(of: s.barUnit, for: $0.date) } } } : []
        let start = min(group.compactMap { $0.points.first?.date }.min() ?? econDate(econStart), spans.map(\.start).min() ?? .distantFuture)
        let end = max(Date.now, spans.map(\.end).max() ?? .distantPast)
        let years = econCalendar.dateComponents([.year], from: start, to: end).year ?? 20
        let values = group.flatMap { $0.points.filter { $0.date >= start }.map(\.value) }
        let lo = values.min() ?? 0, hi = values.max() ?? 1
        let pad = max((hi - lo) * (pmLabels ? 0.14 : 0.08), 0.05)
        // Bars always start from zero.
        let bottom = bars ? min(0, lo - (lo < 0 ? pad : 0)) : (lo >= 0 && lo < (hi - lo) * 0.5 ? 0 : lo - pad)
        let step = niceStep((hi + pad - bottom) / 5)
        let sample = group[0]
        return Chart {
            ForEach(terms) { t in
                let s = max(econDate(t.start), start), e = t.end.map(econDate) ?? end
                if e > s {
                    RectangleMark(xStart: .value("From", s), xEnd: .value("To", e))
                        .foregroundStyle(t.party.color.opacity(0.16))
                        .annotation(position: .overlay, alignment: .top) {
                            if pmLabels { PMLabel(name: t.pm, width: termWidth(t, from: start, to: end, chartWidth: chartWidth)) }
                        }
                }
            }
            CovidBand(from: start, to: end, detailed: pmLabels)
            if lo < 0 { RuleMark(y: .value("Zero", 0)).foregroundStyle(Color.secondary.opacity(0.6)) }
            if bars {
                ForEach(group.filter { EconSeries.linesWithBars.contains($0.id) }) { s in
                    ForEach(Array(s.points.enumerated()), id: \.offset) { _, p in
                        LineMark(x: .value("Date", p.date), y: .value("Value", p.value), series: .value("Series", s.id))
                            .foregroundStyle(s.color)
                            .lineStyle(StrokeStyle(lineWidth: 2))
                            .symbol { Circle().fill(s.color).frame(width: 5, height: 5) }
                    }
                }
                ForEach(group.filter { !EconSeries.linesWithBars.contains($0.id) }) { s in
                    let labelled = Self.labelledBars(s, all: pmLabels)
                    ForEach(Array(s.bars.enumerated()), id: \.offset) { i, p in
                        if labelled.contains(i) {
                            BarMark(x: .value("Date", p.date, unit: s.barUnit, calendar: econCalendar), y: .value("Value", p.value))
                                .foregroundStyle(s.color)
                                .position(by: .value("Series", s.id))
                                .annotation(position: p.value >= 0 ? .top : .bottom, spacing: 2) {
                                    Text(barLabel(s, p.value)).font(.system(size: 9, weight: .semibold))
                                        .foregroundStyle(.primary).fixedSize()
                                }
                        } else {
                            BarMark(x: .value("Date", p.date, unit: s.barUnit, calendar: econCalendar), y: .value("Value", p.value))
                                .foregroundStyle(s.color)
                                .position(by: .value("Series", s.id))
                        }
                    }
                }
            } else {
                ForEach(group) { s in
                    ForEach(Array(s.points.enumerated()), id: \.offset) { _, p in
                        LineMark(x: .value("Date", p.date), y: .value("Value", p.value), series: .value("Series", s.id))
                            .interpolationMethod(s.step ? .stepEnd : .linear)
                            .foregroundStyle(s.color)
                            .lineStyle(StrokeStyle(lineWidth: 2))
                    }
                }
            }
            if let d = selected {
                RuleMark(x: .value("Selected", d))
                    .foregroundStyle(Color.secondary)
                    .lineStyle(StrokeStyle(lineWidth: 1, dash: [3, 3]))
                    .annotation(position: .topTrailing, spacing: 6,
                                overflowResolution: .init(x: .fit(to: .chart), y: .fit(to: .chart))) {
                        ChartReadout {
                            // Yearly figures name their year ("2024–25"); the rest name the month touched.
                            Text(heading(group, at: d)).fontWeight(.semibold)
                            ForEach(group) { s in
                                if let p = s.reading(at: d, bars: drawnAsBars(s)) { ReadoutRow(color: s.color, label: s.chip, value: s.format(p.value)) }
                            }
                            if let t = terms.last(where: { econDate($0.start) <= governed(group, at: d) }) {
                                ReadoutRow(color: t.party.color, label: leaderTitle, value: t.pm)
                            }
                        }
                    }
            }
        }
        .chartTextSize()
        .pressAndHoldSelection($selected, slideImmediately: pmLabels)   // pmLabels: full screen
        .chartYScale(domain: bottom...(hi + pad))
        .chartXScale(domain: start...end)
        .chartYAxis { AxisMarks(values: .stride(by: step)) { v in
            AxisGridLine(); AxisValueLabel { if let d = v.as(Double.self) { Text(axisLabel(sample, d, step: step)) } }
        } }
        .chartXAxis { AxisMarks(values: .stride(by: .year, count: years > 10 ? 4 : years > 5 ? 2 : 1)) { _ in
            AxisGridLine(); AxisValueLabel(format: .dateTime.year(), anchor: .top)
        } }
        .frame(height: height)
        .accessibilityLabel(group.map { s in "\(s.title) now \(s.points.last.map { s.format($0.value) } ?? "")" }.joined(separator: ", "))
    }

    private func drawnAsBars(_ s: EconSeries) -> Bool { bars && !EconSeries.linesWithBars.contains(s.id) }

    private func heading(_ group: [EconSeries], at d: Date) -> String {
        guard let s = group.first(where: drawnAsBars) ?? group.first, group.allSatisfy(\.isYearly),
              let p = s.reading(at: d, bars: drawnAsBars(s)) else { return econMonthYear(d) }
        return EconSeries.period(p.date, freq: s.freq)
    }

    /// The date whose government the readout names: the middle of the year shown for yearly figures, else the touch itself.
    private func governed(_ group: [EconSeries], at d: Date) -> Date {
        guard let s = group.first(where: drawnAsBars) ?? group.first, group.allSatisfy(\.isYearly) else { return d }
        return s.reading(at: d, bars: drawnAsBars(s))?.date ?? d
    }

    /// Which bars carry their number: in full screen, all of them for yearly figures (about 20 bars);
    /// otherwise just the highest, lowest and latest so the labels don't collide.
    static func labelledBars(_ s: EconSeries, all: Bool) -> Set<Int> {
        let b = s.bars
        guard !b.isEmpty else { return [] }
        if all && b.count <= 30 { return Set(b.indices) }
        var out: Set<Int> = [b.count - 1]
        // On a shared 0–100 scale every figure's highest and lowest land in the same spots, so their labels would overlap.
        if s.unit == EconSeries.scaledUnit { return out }
        // The highest, unless it's right next to the latest (their labels would overlap).
        if let hi = b.indices.max(by: { b[$0].value < b[$1].value }), abs(hi - (b.count - 1)) != 1 { out.insert(hi) }
        if let lo = b.indices.min(by: { b[$0].value < b[$1].value }) { out.insert(lo) }
        return out
    }

    /// Counts (people, homes, insolvencies), which run to tens of thousands in the bigger provinces.
    private func isCount(_ s: EconSeries) -> Bool { ["", " homes"].contains(s.unit) }

    /// Short number for a bar: "302k", "−85k", "3.6%".
    private func barLabel(_ s: EconSeries, _ v: Double) -> String {
        isCount(s) && abs(v) >= 1000 ? econCompact(Int(v)) : s.format(v)
            .replacingOccurrences(of: " per 100k", with: "").replacingOccurrences(of: " homes", with: "").replacingOccurrences(of: " of GDP", with: "")
    }

    private func axisLabel(_ s: EconSeries, _ v: Double, step: Double) -> String {
        switch s.unit {
        case EconSeries.scaledUnit: return String(Int(v.rounded()))
        case _ where isCount(s) && abs(v) >= 1000: return econCompact(Int(v))
        case "k" where abs(v) >= 1000: return (v / 1000).formatted(.number.precision(.fractionLength(0...1))) + "M"
        default:
            // A unit marked for its own chart ("% participation") labels its axis with just the unit.
            let base = EconSeries.ownScale.contains(s.id) ? String(s.unit.dropLast(s.id.count + 1)) : s.unit
            let short = base.replacingOccurrences(of: "% of GDP", with: "%").replacingOccurrences(of: "¢ US", with: "¢")
                .replacingOccurrences(of: " per 100k", with: "").replacingOccurrences(of: " homes", with: "")
            let prefix = short.hasPrefix("$") ? "$" : ""
            let suffix = prefix.isEmpty ? short : String(short.dropFirst())
            // As many decimals as the gap between gridlines needs, the same on each.
            let d = step >= 1 ? 0 : step >= 0.1 ? 1 : 2
            if abs(v) < step / 100 { return prefix + "0" + (["%", "¢"].contains(suffix) ? suffix : "") }
            return (v < 0 ? "−" : "") + prefix + abs(v).formatted(.number.precision(.fractionLength(d))) + suffix
        }
    }
}

// MARK: - Dashboard

/// The Economy page: a card per topic, each with one chart where figures can be switched on to compare.
struct EconomyScreen: View {
    var embedded = false
    /// Only for the premiers' terms in office; the figures come from EconomyStore.
    @Environment(DataStore.self) private var store
    private let economy = EconomyStore.shared
    @AppStorage("economy.cards.order.v2") private var order = ""   // v2: sections regrouped in build 46
    @AppStorage("economy.cards.hidden.v2") private var hidden = ""
    @State private var toggles = EconomyToggles()
    @State private var customising = false
    @State private var fullScreen: EconomyCard?
    /// Charts people made themselves, saved on the device.
    @AppStorage(CustomChartStore.key) private var customRaw = ""
    @State private var editing: CustomChart?
    @State private var expandedChart: CustomChart?
    @State private var query = ""
    @State private var searching = false
    /// The topic card at the top of the screen, highlighted in the jump bar.
    @State private var activeTopic: String?
    #if DEBUG
    @State private var jumpTo: String?
    #endif

    /// A saved chart's bars-or-lines setting, written back to the saved list.
    private func barsBinding(_ id: UUID) -> Binding<Bool> {
        Binding {
            customCharts.first { $0.id == id }?.bars ?? false
        } set: { v in
            var list = customCharts
            if let i = list.firstIndex(where: { $0.id == id }) { list[i].bars = v; customRaw = CustomChartStore.encode(list) }
        }
    }
    private var customCharts: [CustomChart] { CustomChartStore.decode(customRaw) }
    @Environment(\.horizontalSizeClass) private var sizeClass
    /// "" for Canada, or a province's Jurisdiction raw value. Shared with Home's economy card.
    @AppStorage("economy.region") private var regionRaw = ""
    private var region: Jurisdiction? { Jurisdiction(rawValue: regionRaw).flatMap { $0 == .federal ? nil : $0 } }

    /// Topic cards and the person's own charts, in the order chosen in Customise (charts made since then first).
    private var blocks: [EconomyBlock] {
        let h = Set(HomeLayout.ids(hidden))
        let charts = customCharts
        var list: [EconomyBlock] = []
        let saved = HomeLayout.ids(order)
        list += charts.filter { !saved.contains($0.orderID) }.map { .chart($0) }
        for id in saved {
            if let c = charts.first(where: { $0.orderID == id }) { list.append(.chart(c)) }
            else if let card = EconomyCard.all.first(where: { $0.id == id }) { list.append(.card(card)) }
        }
        list += EconomyCard.all.filter { c in !list.contains { $0.id == c.id } }.map { .card($0) }
        return list.filter { !h.contains($0.id) }
    }

    var body: some View {
        StackRoot(embedded: embedded) {
            Group {
                if let data = economy.data {
                    let national = economy.econSeries
                    let all = economy.series(for: region)
                    let terms = region.map { ProvinceEconomy.terms(store.leaders(of: $0)) } ?? data.terms
                    let rows = region.map { ProvinceEconomy.rows(data, $0) } ?? [:]
                    ScrollViewReader { proxy in
                    ScrollView {
                      if !query.trimmingCharacters(in: .whitespaces).isEmpty {
                        searchResults(all: all) { card, id in
                            let box = toggles.box(for: card)
                            if !box.on.contains(id) { box.on.append(id) }
                            searching = false
                            query = ""
                            Task {
                                try? await Task.sleep(for: .milliseconds(350))
                                withAnimation { proxy.scrollTo(card.id, anchor: .top) }
                            }
                        }
                        .padding(.horizontal, 16)
                      } else {
                       VStack(spacing: 0) {
                        regionPicker.padding(.horizontal, 16).padding(.top, 8)
                        if region == nil, let update = data.fiscalUpdate, !update.isEmpty {
                            NavigationLink { FiscalComparison(metrics: update) } label: {
                                HStack(spacing: 12) {
                                    Image(systemName: "chart.bar.doc.horizontal").font(.title2).foregroundStyle(.blue)
                                    VStack(alignment: .leading, spacing: 4) {
                                        Text("Federal budget update").font(.headline)
                                        Text("2025–26 outcome and Budget 2026 forecasts").font(.caption).foregroundStyle(.secondary)
                                    }
                                    Spacer()
                                    Image(systemName: "chevron.right").foregroundStyle(.secondary)
                                }
                                .padding().background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 16))
                            }
                            .buttonStyle(.plain).padding(.horizontal, 16).padding(.top, 8)
                        }
                        if region != nil {
                            PartyKey(terms: terms).frame(maxWidth: .infinity, alignment: .leading)
                                .padding(.horizontal, 20).padding(.bottom, 4)
                        }
                        LazyVGrid(columns: [GridItem(.adaptive(minimum: sizeClass == .regular ? 400 : 300), spacing: 16, alignment: .top)],
                                  spacing: 16 - EconomyScreen.jumpGap) {
                            ForEach(blocks) { block in
                                switch block {
                                case .chart(let chart):
                                    CustomChartCard(chart: chart, all: all, terms: terms, built: data.built, bars: barsBinding(chart.id),
                                                    onExpand: { expandedChart = chart },
                                                    onEdit: { editing = chart },
                                                    onDelete: { customRaw = CustomChartStore.encode(customCharts.filter { $0.id != chart.id }) })
                                    .padding(.top, EconomyScreen.jumpGap)
                                    .id(chart.orderID)
                                case .card(let card):
                                    if card.series.contains(where: { all[$0] != nil }) {
                                        EconomyCardView(card: card, data: data, all: all, terms: terms, region: region, provinceRows: rows, national: national,
                                                        toggles: toggles.box(for: card)) {
                                            fullScreen = card
                                        }
                                        .padding(.top, EconomyScreen.jumpGap)
                                        .id(card.id)
                                    }
                                }
                            }
                            CreateChartTile { editing = CustomChart(name: "", series: [], fromYear: nil, scaled: false) }
                                .padding(.top, EconomyScreen.jumpGap)
                        }
                        .scrollTargetLayout()
                        .padding(.horizontal, 16)
                        Text(region.map { r in "\(r.label): shading shows \(r.hasNoParties ? "time only: \(r.label) has no political parties, so every premier has the same colour" : "the party in government there"). \(ProvinceEconomy.note(r)) Tap a figure for its trend, beside Canada's where the two can be compared." }
                             ?? "Shading shows the party in government: red for the Liberals, blue for the Conservatives. It shows who governed at the time, not what they caused. Tap a figure for how it went under each prime minister, what affects it, and the official data.")
                            .font(.caption).foregroundStyle(.secondary)
                            .padding(.horizontal, 20).padding(.vertical, 12)
                       }
                      }
                    }
                    .background(Color(.systemGroupedBackground))
                    .onScrollTargetVisibilityChange(idType: String.self, threshold: 0.15) { ids in
                        if let first = ids.first, first != activeTopic { activeTopic = first }
                    }
                    .safeAreaInset(edge: .top, spacing: 0) {
                        if query.trimmingCharacters(in: .whitespaces).isEmpty {
                            topicBar(topics: topics(all: all)) { id in
                                activeTopic = id
                                withAnimation(.snappy) { proxy.scrollTo(id, anchor: .top) }
                            }
                        }
                    }
                    .searchable(text: $query, isPresented: $searching, placement: .navigationBarDrawer(displayMode: .always), prompt: "Search figures, e.g. wage growth")
                    #if DEBUG
                    .onChange(of: jumpTo) { _, id in proxy.scrollTo(id, anchor: .top) }
                    #endif
                    }
                    // On the page's own scroll view, not the whole screen: otherwise the full-screen chart and the
                    // chart builder (shown over it) inherit pull-to-refresh.
                    .refreshable { await economy.refresh() }
                    .sheet(item: $editing) { chart in
                        CustomChartEditor(chart: chart, all: all, terms: terms) { saved in
                            var list = customCharts
                            if let i = list.firstIndex(where: { $0.id == saved.id }) { list[i] = saved } else { list.insert(saved, at: 0) }
                            customRaw = CustomChartStore.encode(list)
                        }
                        .presentationSizing(.page)
                    }
                    .fullScreenCover(item: $expandedChart) { chart in
                        CustomChartFullScreen(chart: chart, data: data, all: all, terms: terms, bars: barsBinding(chart.id))
                    }
                    .fullScreenCover(item: $fullScreen) { card in
                        CardFullScreen(card: card, data: data, all: all, terms: terms, place: region?.label ?? "Canada", on: Bindable(toggles.box(for: card)).on,
                                       bars: Bindable(toggles.box(for: card)).bars)
                    }
                } else if economy.loaded {
                    ContentUnavailableView("No economic data", systemImage: "chart.line.uptrend.xyaxis",
                                           description: Text("Run tools/build_economy.py, then rebuild the app."))
                } else {
                    ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
                }
            }
            .task { await economy.refresh() }
            .environment(\.econLeaderTitle, region == nil ? "PM" : "Premier")
            .navigationTitle(region.map { "Economy · \($0.shortLabel)" } ?? "Economy")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .primaryAction) {
                    Button { editing = CustomChart(name: "", series: [], fromYear: nil, scaled: false) } label: {
                        Label("Create a chart", systemImage: "plus")
                    }
                }
                ToolbarItem(placement: .primaryAction) {
                    Button { customising = true } label: { Label("Customise", systemImage: "slider.horizontal.3") }
                }
            }
            .sheet(isPresented: $customising) {
                CustomiseEconomyView(all: customCharts.map(\.item) + EconomyCard.all.map(\.item), order: $order, hidden: $hidden)
            }
            #if DEBUG
            .modifier(EconomyDebugDestination(region: region))
            .task { await openForScreenshot() }
            .task { await EconomyDebug.run() }
            #endif
        }
    }

    #if DEBUG
    /// Debug builds: `-debug.economy sheet:customise`, `sheet:chart`, `full:rates` or `topic:jobs` (for screenshots).
    private func openForScreenshot() async {
        let parts = (UserDefaults.standard.string(forKey: "debug.economy") ?? "").split(separator: ":").map(String.init)
        guard parts.count == 2 else { return }
        await economy.load()
        try? await Task.sleep(for: .seconds(1))
        switch parts[0] {
        case "sheet" where parts[1] == "customise": customising = true
        case "sheet": editing = CustomChart(name: "", series: ["rents", "immigration"], fromYear: nil, scaled: true)
        case "full": fullScreen = EconomyCard.all.first { $0.id == parts[1] }
        case "topic": jumpTo = parts[1]
        default: break
        }
    }
    #endif

    /// Figures matching the search, each with the chart it's in. Tapping one switches it on in that chart and
    /// scrolls there.
    @ViewBuilder
    private func searchResults(all: [String: EconSeries], open: @escaping (EconomyCard, String) -> Void) -> some View {
        let words = query.lowercased().split(whereSeparator: { !$0.isLetter && !$0.isNumber }).map { w in
            w.count > 3 && w.hasSuffix("s") ? String(w.dropLast()) : String(w)
        }
        let cards = blocks.compactMap { if case .card(let c) = $0 { c } else { nil } }
        let matches: [(card: EconomyCard, series: EconSeries)] = cards.flatMap { card in
            card.series.compactMap { all[$0] }.filter { s in
                let hay = "\(s.title) \(s.chip) \(card.title)".lowercased()
                    .split(whereSeparator: { !$0.isLetter && !$0.isNumber })
                return words.allSatisfy { w in hay.contains { $0.hasPrefix(w) } }
            }.map { (card, $0) }
        }
        if matches.isEmpty {
            ContentUnavailableView.search(text: query).padding(.top, 40)
        } else {
            VStack(alignment: .leading, spacing: 0) {
                ForEach(Array(matches.enumerated()), id: \.offset) { i, m in
                    Button { open(m.card, m.series.id) } label: {
                        HStack(spacing: 12) {
                            Circle().fill(m.series.color).frame(width: 8, height: 8)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(m.series.title).font(.subheadline).foregroundStyle(.primary)
                                Label("In \(m.card.title)", systemImage: m.card.symbol)
                                    .font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                            if let last = m.series.points.last {
                                Text(m.series.format(last.value)).font(.subheadline.monospacedDigit()).foregroundStyle(.secondary)
                            }
                            Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
                        }
                        .padding(.vertical, 10)
                        .contentShape(.rect)
                    }
                    .buttonStyle(.plain)
                    .accessibilityHint("Shows it in the \(m.card.title) chart")
                    if i < matches.count - 1 { Divider() }
                }
            }
            .padding(.horizontal, 16).padding(.vertical, 4)
            .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 20))
        }
    }

    /// Space above each card, part of the card's own frame so a jump to it lands with this gap under the
    /// jump bar. The grid's own row spacing is reduced by the same amount, so cards stay 16 points apart.
    static let jumpGap: CGFloat = 12

    /// The cards on screen, in order, for the jump bar: (id, short name, symbol).
    private func topics(all: [String: EconSeries]) -> [(id: String, title: String, symbol: String)] {
        blocks.compactMap { block in
            switch block {
            case .card(let c): c.series.contains { all[$0] != nil } ? (c.id, c.title, c.symbol) : nil
            case .chart(let c): (c.orderID, c.name.isEmpty ? "My chart" : c.name, "chart.xyaxis.line")
            }
        }
    }

    /// A row of topic chips pinned under the search bar; tapping one jumps to that card. The card at the top
    /// of the screen is highlighted, and the row scrolls to keep it in view.
    private func topicBar(topics: [(id: String, title: String, symbol: String)], jump: @escaping (String) -> Void) -> some View {
        ScrollViewReader { chips in
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    ForEach(topics, id: \.id) { t in
                        let selected = activeTopic == t.id
                        Button { jump(t.id) } label: {
                            Label(t.title, systemImage: t.symbol)
                                .font(.footnote.weight(.semibold))
                                .lineLimit(1)
                                .padding(.horizontal, 12).padding(.vertical, 7)
                                .background(selected ? Color.accentColor.opacity(0.16) : Color(.tertiarySystemFill), in: .capsule)
                                .foregroundStyle(selected ? Color.accentColor : .primary)
                        }
                        .buttonStyle(.plain)
                        .id(t.id)
                        .accessibilityHint("Jumps to the \(t.title) chart")
                        .accessibilityAddTraits(selected ? .isSelected : [])
                    }
                }
                .padding(.horizontal, 16).padding(.bottom, 12)
            }
            // Keeps the chip row off the top edge of the page's safe area. Touching it, the row took the navigation
            // bar's height as its own inset and drew its chips below the bar, out of sight and out of reach.
            .padding(.top, 1)
            .onChange(of: activeTopic) { _, id in
                guard let id else { return }
                withAnimation(.snappy) { chips.scrollTo(id, anchor: .center) }
            }
        }
        .background(.bar)
        .overlay(alignment: .bottom) { Divider() }
    }

    /// Canada or one province or territory, as a row of chips.
    private var regionPicker: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach([Jurisdiction.federal] + Jurisdiction.allCases.filter { $0 != .federal }) { j in
                    let selected = (region ?? .federal) == j
                    Button { withAnimation(.snappy) { regionRaw = j == .federal ? "" : j.rawValue } } label: {
                        Text(j == .federal ? "Canada" : j.shortLabel)
                            .font(.subheadline.weight(.medium))
                            .padding(.horizontal, 14).padding(.vertical, 7)
                            .background(selected ? Color.accentColor : Color(.secondarySystemGroupedBackground), in: .capsule)
                            .foregroundStyle(selected ? .white : .primary)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(j == .federal ? "Canada" : j.label)
                    .accessibilityAddTraits(selected ? .isSelected : [])
                }
            }
            .padding(.vertical, 4)
        }
        .scrollClipDisabled()
    }
}

/// Which figures are switched on in each dashboard card, saved between launches. Each card has its own
/// observable box, so tapping a chip redraws only that card rather than the whole dashboard.
@MainActor @Observable
final class EconomyToggles {
    @MainActor @Observable
    final class Box {
        let cardID: String
        var on: [String] { didSet { EconomyToggles.save(cardID, on) } }
        /// Bars instead of lines.
        var bars: Bool { didSet { EconomyToggles.saveBars(cardID, bars) } }
        init(cardID: String, on: [String], bars: Bool) { self.cardID = cardID; self.on = on; self.bars = bars }
    }
    private static let barsKey = "economy.cards.bars"   // card ids drawn as bars, comma-separated

    private static let key = "economy.cards.on"   // "card:id,id;card:id"
    @ObservationIgnored private var boxes: [String: Box] = [:]
    @ObservationIgnored private lazy var saved = EconomyToggles.load()

    func box(for card: EconomyCard) -> Box {
        if let b = boxes[card.id] { return b }
        let barCards = Set((UserDefaults.standard.string(forKey: Self.barsKey) ?? "").split(separator: ",").map(String.init))
        let b = Box(cardID: card.id, on: saved[card.id] ?? card.defaultOn, bars: barCards.contains(card.id))
        boxes[card.id] = b
        return b
    }

    private static func load() -> [String: [String]] {
        let raw = UserDefaults.standard.string(forKey: key) ?? ""
        return Dictionary(raw.split(separator: ";").compactMap { part -> (String, [String])? in
            let kv = part.split(separator: ":", maxSplits: 1)
            guard kv.count == 2 else { return nil }
            return (String(kv[0]), kv[1].split(separator: ",").map(String.init))
        }, uniquingKeysWith: { a, _ in a })
    }

    private static func saveBars(_ cardID: String, _ bars: Bool) {
        var ids = Set((UserDefaults.standard.string(forKey: barsKey) ?? "").split(separator: ",").map(String.init))
        if bars { ids.insert(cardID) } else { ids.remove(cardID) }
        UserDefaults.standard.set(ids.sorted().joined(separator: ","), forKey: barsKey)
    }

    private static func save(_ cardID: String, _ on: [String]) {
        var m = load(); m[cardID] = on
        UserDefaults.standard.set(m.map { "\($0.key):\($0.value.joined(separator: ","))" }.joined(separator: ";"), forKey: key)
    }
}

/// One topic on the dashboard: figure chips, the chart, the latest values and official sources.
private struct EconomyCardView: View {
    let card: EconomyCard
    let data: EconomyData
    let all: [String: EconSeries]
    let terms: [EconomyData.Term]
    /// The province chosen, or nil for Canada.
    let region: Jurisdiction?
    /// Its rows (empty for Canada): a figure opens its trend against Canada's instead.
    let provinceRows: [String: (split: EconomyData.Split, row: EconomyData.Split.Row)]
    let national: [String: EconSeries]
    @Bindable var toggles: EconomyToggles.Box
    let onExpand: () -> Void
    @State private var showAll = false

    var body: some View {
        let available = card.series.filter { all[$0] != nil }
        let shown = available.filter { toggles.on.contains($0) }.compactMap { all[$0] }
        // Collapsed, the list shows the figures switched on in the chart (or the first three), unless that
        // would hide only one row.
        let short = shown.isEmpty ? Array(available.prefix(3)) : shown.map(\.id)
        let collapsible = available.count - short.count > 1
        let rows = collapsible && !showAll ? available.filter { short.contains($0) } : available
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Label(card.title, systemImage: card.symbol).font(.headline)
                Spacer()
                ChartStyleButton(bars: $toggles.bars)
                Button { onExpand() } label: {
                    Image(systemName: "arrow.up.left.and.arrow.down.right").font(.body.weight(.semibold))
                }
                .buttonStyle(.borderless)
                .accessibilityLabel("Show \(card.title) full screen")
            }
            SeriesToggles(ids: available, all: all, on: $toggles.on)
            if shown.isEmpty {
                Text("Switch on a figure above to see it.").font(.subheadline).foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity, minHeight: 120)
            } else {
                MultiSeriesChart(series: shown, terms: terms)
                    .environment(\.econChartHeight, 200)
                    .environment(\.econBars, toggles.bars)
                AskAIWhyRow(prompt: AskAIPrompt(question: "I'm looking at \(card.title.lowercased()) figures for \(region?.label ?? "Canada"). What's behind these trends, how do they relate to each other, and how have governments of each party affected them?",
                                                context: shown.map(\.askAISummary)))
            }
            VStack(spacing: 0) {
                ForEach(rows, id: \.self) { id in
                    if let s = all[id] {
                        NavigationLink {
                            if let pair = provinceRows[id] {
                                SplitTrend(split: pair.split, row: pair.row, national: pair.split.national ? national[id] : nil, title: national[id]?.title ?? s.title)
                            } else {
                                EconomyDetailView(data: data, item: EconomyLayout.item(id, data))
                            }
                        } label: {
                            HStack {
                                Circle().fill(s.color).frame(width: 8, height: 8)
                                VStack(alignment: .leading, spacing: 1) {
                                    Text(s.title).font(.subheadline).foregroundStyle(.primary)
                                    if !s.latest.isEmpty {
                                        Text(s.latest).font(.caption2).foregroundStyle(.secondary)
                                    }
                                }
                                Spacer()
                                VStack(alignment: .trailing, spacing: 1) {
                                    Text(s.points.last.map { s.format($0.value) } ?? "").font(.subheadline.monospacedDigit())
                                        .foregroundStyle(.secondary)
                                    if let change = s.yearChange {
                                        Text("\(change.then) a year ago").font(.caption2.monospacedDigit()).foregroundStyle(.tertiary)
                                    }
                                }
                                .accessibilityElement(children: .ignore)
                                .accessibilityLabel(s.yearChange.map { "\($0.now), \($0.spoken)" } ?? (s.points.last.map { s.format($0.value) } ?? ""))
                                Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
                            }
                            .padding(.vertical, 8)
                            .contentShape(.rect)
                        }
                        .buttonStyle(.plain)
                        if id != rows.last || collapsible { Divider() }
                    }
                }
                if collapsible {
                    Button { withAnimation(.snappy) { showAll.toggle() } } label: {
                        HStack {
                            Text(showAll ? "Show fewer" : "Show all \(available.count) figures")
                            Spacer()
                            Image(systemName: showAll ? "chevron.up" : "chevron.down").font(.caption.weight(.semibold))
                        }
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(Color.accentColor)
                        .padding(.vertical, 10)
                        .contentShape(.rect)
                    }
                    .buttonStyle(.plain)
                }
            }
            if let region, let note = missingNote(region) {
                Text(note).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            if card.id == "spendingCats", let compare = data.spendingCompare {
                NavigationLink { SpendingCompareView(compare: compare) } label: {
                    HStack {
                        Label("Liberals vs Conservatives: what grew, what shrank", systemImage: "arrow.left.arrow.right")
                            .font(.subheadline.weight(.medium))
                        Spacer()
                        Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
                    }
                    .padding(12)
                    .background(Color.accentColor.opacity(0.12), in: .rect(cornerRadius: 12))
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
            }
            Menu {
                ForEach(available, id: \.self) { id in
                    if let url = EconomySources.url(for: id), let s = all[id] {
                        Link(destination: url) { Label("\(s.title): \(EconomySources.publisher(for: id))", systemImage: "arrow.up.right.square") }
                    }
                }
            } label: {
                Label("Official data", systemImage: "building.columns").font(.subheadline)
            }
            if let checked = EconomyData.builtText(data.built) {
                Label("Figures downloaded \(checked)", systemImage: "clock")
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
        .padding(16)
        .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 20))
    }

    /// Which of the card's figures a province or territory has no series for; nil when it has them all.
    private func missingNote(_ region: Jurisdiction) -> String? {
        let gone = ProvinceEconomy.missing(card, data, region, national: national)
        var parts: [String] = []
        if !gone.here.isEmpty { parts.append("Not published for \(region.label): \(list(gone.here)).") }
        if !gone.anywhere.isEmpty { parts.append("For Canada only: \(list(gone.anywhere)).") }
        return parts.isEmpty ? nil : parts.joined(separator: " ")
    }

    /// "Rent increases, natural gas prices and core inflation", keeping capitals only where a name needs them.
    private func list(_ titles: [String]) -> String {
        titles.enumerated().map { i, t in i == 0 ? t : t.prefix(1).lowercased() + t.dropFirst() }.formatted(.list(type: .and))
    }
}

/// Chips that switch figures on and off, each with its line colour.
private struct SeriesToggles: View {
    let ids: [String]
    let all: [String: EconSeries]
    @Binding var on: [String]

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(ids, id: \.self) { id in
                    if let s = all[id] {
                        let isOn = on.contains(id)
                        Button {
                            // No animation: morphing charts with hundreds of points makes the tap feel slow.
                            if isOn { on.removeAll { $0 == id } } else { on.append(id) }
                        } label: {
                            HStack(spacing: 6) {
                                Circle().fill(isOn ? s.color : .clear).overlay(Circle().strokeBorder(s.color, lineWidth: 1.5))
                                    .frame(width: 10, height: 10)
                                Text(s.chip).font(.subheadline.weight(.medium))
                            }
                            .padding(.horizontal, 12).padding(.vertical, 7)
                            .background(isOn ? s.color.opacity(0.22) : Color.secondary.opacity(0.12), in: .capsule)
                            .foregroundStyle(isOn ? .primary : .secondary)
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(s.title)
                        .accessibilityValue(isOn ? "Shown" : "Hidden")
                        .accessibilityAddTraits(.isToggle)
                    }
                }
            }
        }
    }
}

/// A topic's chart filling the screen, with each prime minister's name on their time in office.
struct CardFullScreen: View {
    let card: EconomyCard
    let data: EconomyData
    let all: [String: EconSeries]
    let terms: [EconomyData.Term]
    /// Whose figures these are, for the question to AI.
    var place = "Canada"
    @Binding var on: [String]
    @Binding var bars: Bool
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        let available = card.series.filter { all[$0] != nil }
        let shown = available.filter { on.contains($0) }.compactMap { all[$0] }
        NavigationStack {
            GeometryReader { geo in
                VStack(alignment: .leading, spacing: 12) {
                    SeriesToggles(ids: available, all: all, on: $on)
                        .frame(height: 40)
                        .padding(.top, 8)
                    if shown.isEmpty {
                        Text("Switch on a figure above to see it.").foregroundStyle(.secondary)
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                    } else {
                        MultiSeriesChart(series: shown, terms: terms)
                            .environment(\.econChartHeight, max(200, geo.size.height - 120))
                            .environment(\.econChartWidth, geo.size.width - 60)
                            .environment(\.econPMLabels, true)
                            .environment(\.econBars, bars)
                    }
                    HStack {
                        PartyKey(terms: terms)
                        Spacer()
                        Text("Tap or slide across the chart for exact numbers").font(.caption).foregroundStyle(.secondary)
                    }
                }
                .padding(.horizontal)
            }
            .navigationTitle(card.title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .primaryAction) { ChartStyleButton(bars: $bars) }
                if !shown.isEmpty {
                    ToolbarItem(placement: .primaryAction) {
                        AskAIButton(prompt: AskAIPrompt(question: "I'm looking at \(card.title.lowercased()) figures for \(place). What's behind these trends, how do they relate to each other, and how have governments of each party affected them?",
                                                        context: shown.map(\.askAISummary)))
                    }
                }
                ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
            }
        }
    }
}

/// Switches a chart between lines and bars.
struct ChartStyleButton: View {
    @Binding var bars: Bool
    var body: some View {
        Button { bars.toggle() } label: {
            Image(systemName: bars ? "chart.xyaxis.line" : "chart.bar.xaxis").font(.body.weight(.semibold))
        }
        .buttonStyle(.borderless)
        .accessibilityLabel(bars ? "Show as lines" : "Show as bars")
    }
}

/// Canada's COVID border rules on the economy charts: from the order that stopped most foreign nationals flying in
/// (noon on 18 March 2020, P.C. 2020-0157) to the end of all entry, testing and quarantine rules (1 October 2022).
private struct CovidBand: ChartContent {
    static let start = econDate("2020-03-18"), end = econDate("2022-10-01")
    /// The chart's own first and last day, so the band never stretches a chart that starts later.
    let from: Date
    let to: Date
    /// Full-screen charts have room to say why the figures jump.
    var detailed = false
    var body: some ChartContent {
        let a = max(Self.start, from), b = min(Self.end, to)
        if b > a {
            RectangleMark(xStart: .value("COVID from", a), xEnd: .value("COVID to", b))
                .foregroundStyle(Color.primary.opacity(0.09))
                .annotation(position: .overlay, alignment: .top) {
                    Text(detailed ? "COVID · border rules" : "COVID").font(.system(size: 9, weight: .bold)).foregroundStyle(.secondary)
                        .fixedSize()
                        .padding(.horizontal, 4).padding(.vertical, 1)
                        .background(.background.opacity(0.75), in: .capsule)
                        .padding(.top, detailed ? 26 : 4)   // below the prime ministers' names in full screen
                }
        }
    }
}

/// Big latest number, its change on a year earlier, and the high and low points.
private struct EconomyHeadline: View {
    let series: EconSeries
    let title: String

    var body: some View {
        let pts = series.points
        if let last = pts.last {
            let yearAgo = pts.last { $0.date <= econCalendar.date(byAdding: .month, value: -11, to: last.date)! }
            let hi = pts.max { $0.value < $1.value }, lo = pts.min { $0.value < $1.value }
            VStack(alignment: .leading, spacing: 12) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(title).font(.subheadline.weight(.medium)).foregroundStyle(.secondary)
                    // The change sits beside the number, or under it when the number is long ("40.2% of GDP").
                    if series.format(last.value).count > 8 {
                        VStack(alignment: .leading, spacing: 4) { number(last.value); yearChange(last, yearAgo) }
                    } else {
                        HStack(alignment: .firstTextBaseline, spacing: 10) { number(last.value); yearChange(last, yearAgo) }
                    }
                    Text(series.latest.isEmpty ? "" : "Latest: \(series.latest)")
                        .font(.caption).foregroundStyle(.secondary)
                }
                Divider()
                HStack(spacing: 0) {
                    if let hi { metric("Highest", series.format(hi.value), hi.date) }
                    if let lo { metric("Lowest", series.format(lo.value), lo.date) }
                }
            }
            .padding(.vertical, 6)
        }
    }

    private func number(_ v: Double) -> some View {
        Text(series.format(v)).font(.system(.largeTitle, design: .rounded).weight(.bold)).lineLimit(1).minimumScaleFactor(0.6)
    }

    @ViewBuilder
    private func yearChange(_ last: (date: Date, value: Double), _ before: (date: Date, value: Double)?) -> some View {
        if let before, before.date != last.date { change(last.value, before.value).lineLimit(1).minimumScaleFactor(0.7) }
    }

    @ViewBuilder
    private func change(_ now: Double, _ before: Double) -> some View {
        let up = now > before
        // Rates change in points, and a balance that crosses zero in dollars; levels change in per cent.
        let level = before > 0 && now > 0 && !series.unit.hasPrefix("%") && !series.points.contains { $0.value < 0 }
        let text = level ? String(format: "%.0f%%", abs((now - before) / before * 100)) : series.difference(now - before)
        Label(now == before ? "Same as a year ago" : "\(text) on a year ago", systemImage: now == before ? "arrow.right" : up ? "arrow.up.right" : "arrow.down.right")
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(now == before ? Color.secondary : Color.primary.opacity(0.75))
    }

    private func metric(_ label: String, _ value: String, _ date: Date) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label).font(.caption).foregroundStyle(.secondary)
            Text(value).font(.subheadline.weight(.semibold).monospacedDigit())
            Text(EconSeries.period(date, freq: series.freq)).font(.caption2).foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// A figure by province, industry or category: one card, with a switch when there's more than one way to split it.
private struct SplitSection: View {
    let splits: [EconomyData.Split]
    let national: EconSeries?
    let title: String
    @State private var choice = 0
    @State private var showAll = false

    var body: some View {
        let split = splits[min(choice, splits.count - 1)]
        let rows = split.rows.sorted { ($0.latest?.value ?? 0) > ($1.latest?.value ?? 0) }
        let top = rows.map { abs($0.latest?.value ?? 0) }.max() ?? 1
        let limit = 8
        let newest = rows.compactMap { $0.latest?.date }.max() ?? ""
        Section {
            if splits.count > 1 {
                Picker("Break down by", selection: $choice) {
                    ForEach(Array(splits.enumerated()), id: \.offset) { i, s in Text(s.label).tag(i) }
                }
                .pickerStyle(.segmented)
                .listRowSeparator(.hidden)
            }
            ForEach(showAll ? rows : Array(rows.prefix(limit))) { row in
                NavigationLink { SplitTrend(split: split, row: row, national: split.national ? national : nil, title: title) } label: {
                    SplitRow(split: split, row: row, top: top)
                }
            }
            if rows.count > limit {
                Button(showAll ? "Show fewer" : "Show all \(rows.count)") { withAnimation { showAll.toggle() } }
                    .font(.subheadline)
            }
        } header: {
            Text("By \(split.label.lowercased()), \(EconSeries.period(newest, freq: split.freq))")
        } footer: {
            Text("\(split.note) Change is on a year earlier. Tap one for its trend. Source: \(split.source).")
        }
        .onChange(of: choice) { showAll = false }
    }
}

private struct SplitRow: View {
    let split: EconomyData.Split
    let row: EconomyData.Split.Row
    let top: Double

    var body: some View {
        let value = row.latest?.value ?? 0
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(row.shortName).font(.subheadline).lineLimit(1).truncationMode(.tail)
                    .accessibilityLabel(row.place == nil ? row.shortName : row.name)
                Spacer(minLength: 6)
                Text(split.format(value, row: row)).font(.subheadline.monospacedDigit().weight(.semibold))
                    .lineLimit(1).fixedSize()
                SplitChange(split: split, row: row).frame(width: 66, alignment: .trailing)
            }
            GeometryReader { geo in
                ZStack(alignment: .leading) {
                    Capsule().fill(Color.secondary.opacity(0.15))
                    Capsule().fill(value < 0 ? AnyShapeStyle(Color.red.gradient) : AnyShapeStyle(Color.teal.gradient))
                        .frame(width: max(4, geo.size.width * abs(value) / max(top, 0.0001)))
                }
            }
            .frame(height: 5)
        }
        .padding(.vertical, 2)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }
}

/// "▲0.4 pts" or "▼3%" on a year earlier, green or red by which way is better.
private struct SplitChange: View {
    let split: EconomyData.Split
    let row: EconomyData.Split.Row

    var body: some View {
        if let now = row.latest?.value, let then = row.yearEarlier?.value {
            let diff = split.change == "pct" ? (then == 0 ? 0 : (now / then - 1) * 100) : now - then
            let digits = split.change == "pct" ? 0 : split.change == "abs" ? split.decimals : max(1, split.decimals)
            let shown = (diff * pow(10, Double(digits))).rounded() / pow(10, Double(digits))
            let size = abs(shown).formatted(.number.precision(.fractionLength(digits)))
            let up = shown > 0
            let color: Color = shown == 0 || split.good == nil ? .secondary
                : (up == (split.good == "up")) ? .green : .red
            // "abs": the change in the figure's own units ($ billions for budget balances), not "points".
            let number = split.change == "pct" ? size + "%"
                : split.change == "abs" ? split.prefix + size + (split.suffix == " per 100k" ? "" : split.suffix)
                : size + " pts"
            Text(shown == 0 ? (split.change == "pct" ? "0%" : split.change == "abs" ? "no change" : "0 pts") : (up ? "▲" : "▼") + number)
                .font(.caption.monospacedDigit()).foregroundStyle(color).lineLimit(1).minimumScaleFactor(0.8)
        }
    }
}

/// One row's history, with the national figure dashed alongside where they share a unit.
private struct SplitTrend: View {
    let split: EconomyData.Split
    let row: EconomyData.Split.Row
    let national: EconSeries?
    let title: String
    @State private var selected: Date?

    private var points: [(date: Date, value: Double)] { row.points.map { (econChartDate($0.date, freq: split.freq), $0.value) } }
    /// Canada's figure from the same table where there is one, else the national chart's.
    private var nationalPoints: [(date: Date, value: Double)] {
        guard let national, let first = points.first?.date else { return [] }
        return (split.canada?.map { (econChartDate($0.date, freq: split.freq), $0.value) } ?? national.points).filter { $0.date >= first }
    }
    private var isYearly: Bool { split.freq == "FY" || split.freq == "Y" }
    /// "5%", "$1.5B", "26,000": the figure's unit where it's short.
    private func axisLabel(_ v: Double) -> String {
        let suffix = row.suffix ?? split.suffix
        return (v < 0 ? "−" : "") + split.prefix + abs(v).formatted(.number.precision(.fractionLength(0...2))) + (["%", "B", "k", "M"].contains(suffix) ? suffix : "")
    }
    /// The figure for a touch at `d`: the last one published, or the nearest year for yearly figures.
    private func reading(_ pts: [(date: Date, value: Double)], at d: Date) -> (date: Date, value: Double)? {
        isYearly ? pts.min { abs($0.date.timeIntervalSince(d)) < abs($1.date.timeIntervalSince(d)) } : pts.last { $0.date <= d }
    }

    var body: some View {
        List {
            Section {
                Chart {
                    ForEach(points, id: \.date) { p in
                        LineMark(x: .value("Date", p.date), y: .value(title, p.value), series: .value("Series", row.name))
                            .foregroundStyle(Color.teal)
                            .interpolationMethod(isYearly ? .linear : .monotone)
                    }
                    ForEach(nationalPoints, id: \.date) { p in
                        LineMark(x: .value("Date", p.date), y: .value(title, p.value), series: .value("Series", "Canada"))
                            .foregroundStyle(Color.secondary)
                            .lineStyle(StrokeStyle(lineWidth: 1.5, dash: [4, 3]))
                    }
                    if let d = selected, let p = reading(points, at: d) {
                        RuleMark(x: .value("Selected", p.date))
                            .foregroundStyle(Color.secondary)
                            .annotation(position: .top, overflowResolution: .init(x: .fit(to: .chart), y: .fit(to: .chart))) {
                                ChartReadout {
                                    Text(EconSeries.period(p.date, freq: split.freq)).fontWeight(.semibold)
                                    ReadoutRow(color: .teal, label: row.name, value: split.format(p.value, row: row))
                                    if let n = reading(nationalPoints, at: p.date), let national {
                                        ReadoutRow(color: .secondary, label: "Canada", value: national.format(n.value))
                                    }
                                }
                            }
                    }
                }
                .chartTextSize()
                .chartYScale(domain: .automatic(includesZero: false))
                .chartYAxis { AxisMarks { v in
                    AxisGridLine(); AxisValueLabel { if let d = v.as(Double.self) { Text(axisLabel(d)) } }
                } }
                .pressAndHoldSelection($selected)
                .frame(height: 240)
                .padding(.vertical, 6)
                if national != nil && !nationalPoints.isEmpty {
                    HStack(spacing: 14) {
                        Label { Text(row.name) } icon: { Capsule().fill(Color.teal).frame(width: 14, height: 3) }
                        Label { Text("Canada") } icon: { Capsule().fill(Color.secondary).frame(width: 14, height: 3) }
                    }
                    .font(.caption).foregroundStyle(.secondary)
                }
            } header: {
                Text(title).textCase(nil)
            } footer: {
                Text((row.flag.map { "This row is a \($0). " } ?? "") + split.note)
            }
            Section {
                if let p = row.latest {
                    LabeledContent(EconSeries.period(p.date, freq: split.freq), value: split.format(p.value, row: row))
                }
                if let p = row.yearEarlier {
                    LabeledContent(EconSeries.period(p.date, freq: split.freq), value: split.format(p.value, row: row))
                }
                LabeledContent("Change") { SplitChange(split: split, row: row) }
            } header: {
                Text("Latest and a year earlier")
            } footer: {
                Text("Source: \(split.source).")
            }
        }
        .economyMargins()
        .navigationTitle(row.name)
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// One block on the Economy page: a topic card or a chart the person made.
enum EconomyBlock: Identifiable {
    case card(EconomyCard), chart(CustomChart)
    var id: String {
        switch self {
        case .card(let c): c.id
        case .chart(let c): c.orderID
        }
    }
}

extension CustomChart {
    /// The section name for charts people make, in Customise Economy.
    static let group = "Your charts"
    /// Its place in the saved page order (beside the topic cards' ids).
    var orderID: String { "chart:\(id.uuidString)" }
    var item: EconomyItem {
        EconomyItem(id: orderID, chip: name, title: name.isEmpty ? "Untitled chart" : name, group: Self.group)
    }
}

#if DEBUG
/// Debug builds: opens a sub-screen from a launch argument, for screenshots. `-debug.economy detail:inflation`,
/// `trend:inflation` (with `-economy.region bc`), `compare`, `fiscal`.
private struct EconomyDebugDestination: ViewModifier {
    let region: Jurisdiction?
    @State private var shown = false
    private var parts: [String] { (UserDefaults.standard.string(forKey: "debug.economy") ?? "").split(separator: ":").map(String.init) }

    func body(content: Content) -> some View {
        content
            .navigationDestination(isPresented: $shown) { if let data = EconomyStore.shared.data { screen(data) } }
            .task {
                guard ["detail", "trend", "compare", "fiscal"].contains(parts.first) else { return }
                await EconomyStore.shared.load()
                shown = true
            }
    }

    @ViewBuilder private func screen(_ data: EconomyData) -> some View {
        switch parts.first {
        case "compare": if let c = data.spendingCompare { SpendingCompareView(compare: c) }
        case "fiscal": FiscalComparison(metrics: data.fiscalUpdate ?? [])
        case "trend":
            if let id = parts.last, let pair = ProvinceEconomy.rows(data, region ?? .on)[id] {
                SplitTrend(split: pair.split, row: pair.row, national: pair.split.national ? EconomyStore.shared.econSeries[id] : nil,
                           title: EconomyStore.shared.econSeries[id]?.title ?? id)
            }
        default: EconomyDetailView(data: data, item: EconomyLayout.item(parts.last ?? "", data))
        }
    }
}

/// Debug builds: `-debug.scroll 0.5` scrolls the page on top part-way down (1 is the end), and `-debug.landscape YES` turns
/// the phone on its side, for screenshots.
@MainActor
enum EconomyDebug {
    static func run() async {
        let d = UserDefaults.standard
        guard let scene = UIApplication.shared.connectedScenes.first as? UIWindowScene else { return }
        if d.bool(forKey: "debug.landscape") { scene.requestGeometryUpdate(.iOS(interfaceOrientations: .landscapeRight)) }
        guard let raw = d.string(forKey: "debug.scroll"), let part = Double(raw) else { return }
        for _ in 0..<6 {   // lists work out their length as they go
            try? await Task.sleep(for: .seconds(1.5))
            var views: [UIView] = scene.windows.compactMap { $0 }, pages: [UIScrollView] = []
            while let v = views.popLast() {
                if let s = v as? UIScrollView, s.window != nil, s.contentSize.height > s.bounds.height + 1, s.bounds.height > 300 { pages.append(s) }
                views += v.subviews.filter { !$0.isHidden }
            }
            // The page on top is the last one laid out over the others.
            guard let page = pages.first(where: { $0.convert($0.bounds, to: nil).minX == 0 }) ?? pages.first else { continue }
            let end = page.contentSize.height - page.bounds.height + page.adjustedContentInset.bottom
            page.setContentOffset(CGPoint(x: 0, y: end * part), animated: false)
        }
    }
}
#endif

extension View {
    /// Chart labels grow with the person's text size up to a point: past that they'd cover each other.
    func chartTextSize() -> some View { dynamicTypeSize(...DynamicTypeSize.xLarge) }
}
