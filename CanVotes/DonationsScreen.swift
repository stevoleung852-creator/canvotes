import SwiftUI
import Charts

/// Totals only. The source files name the people who gave; tools/build_donations.py adds them up and leaves the names out.
struct DonationData: Decodable, Sendable {
    /// Gifts to one party in one year. `to` is party, association, candidate or leadership.
    struct Gift: Decodable, Sendable {
        let to, party, name: String
        let year, amount: Int
        /// Contributors, and the amount from people who gave $200 or less in the year. Only for the larger parties.
        let people, small: Int?
    }
    struct Place: Decodable, Sendable { let party, place: String; let year, amount: Int }
    struct Quarter: Decodable, Sendable { let party, name: String; let year, quarter, amount, people: Int }
    struct Spending: Decodable, Sendable { let party, name, date: String; let election, spent, limit: Int }
    struct Limit: Decodable, Sendable { let year, amount: Int; let url: String }
    struct Federal: Decodable, Sendable {
        let gifts: [Gift]
        let places: [Place]
        let quarters: [Quarter]
        let spending: [Spending]
    }
    struct Province: Decodable, Sendable, Identifiable {
        struct Row: Decodable, Sendable { let party, name: String; let year, amount: Int }
        let id, name, agency, url, covers: String
        let rows: [Row]
    }
    let updated, checked: String
    let limits: [Limit]
    let federal: Federal
    let provinces: [Province]
}

private func money(_ dollars: Int) -> String {
    dollars.formatted(.currency(code: "CAD").precision(.fractionLength(0)).locale(Locale(identifier: "en_CA")))
}

private func day(_ iso: String) -> String {
    let parse = Date.ISO8601FormatStyle(timeZone: .gmt).year().month().day()
    guard let date = try? Date(iso, strategy: parse) else { return iso }
    var style = Date.FormatStyle.dateTime.day().month(.abbreviated).year()
    style.timeZone = .gmt
    return date.formatted(style)
}

private func placeName(_ id: String) -> String { Jurisdiction(rawValue: id)?.label ?? id.uppercased() }

private struct FundingRow: Identifiable {
    let id: String
    /// Sets the bar's length and the order.
    let value: Double
    let text: String
    var detail: String? = nil
}

private struct FundingBar: View {
    let row: FundingRow
    let largest: Double
    var body: some View {
        VStack(alignment: .leading, spacing: 7) {
            LabeledContent(row.id, value: row.text)
                .font(.subheadline.weight(.medium)).monospacedDigit()
            ProgressView(value: min(max(row.value, 0), largest), total: max(largest, 1))
                .tint(.teal).accessibilityHidden(true)
            if let detail = row.detail {
                Text(detail).font(.caption).foregroundStyle(.secondary).monospacedDigit()
            }
        }
        .padding(.vertical, 4)
    }
}

/// One year of the chart.
private struct YearTotal: Identifiable {
    let id: String
    let value: Double
    let text: String
}

struct DonationsScreen: View {
    let embedded: Bool
    @State private var data: DonationData?
    @State private var mode = Mode.party
    @State private var level = "federal"
    @State private var kind = Kind.party
    @State private var measure = Measure.contributors
    @State private var selectedParty: String?
    @State private var year: String?
    @State private var query = ""
    @State private var missing = false
    @State private var opened: String?

    private enum Mode: String, CaseIterable {
        case party = "Parties", donor = "Donors", spending = "Spending", latest = "Latest"
    }

    enum Kind: String, CaseIterable {
        case party, association, candidate, leadership
        var label: String {
            switch self {
            case .party: "Parties"
            case .association: "Riding associations"
            case .candidate: "Candidates"
            case .leadership: "Leadership contestants"
            }
        }
        var note: String {
            switch self {
            case .party:
                "Gifts to federal parties, from each party’s annual return. Money passed on to leadership contestants is counted under Leadership contestants."
            case .association:
                "Gifts to parties’ riding associations, from their annual returns."
            case .candidate:
                "Gifts to candidates in general elections and by-elections, grouped by party and by the year of the election."
            case .leadership:
                "Gifts to people running to lead a federal party, including gifts sent through the party. A contest’s gifts are listed under one year."
            }
        }
    }

    enum Measure: String, CaseIterable {
        case contributors = "Number of contributors", average = "Average per contributor"
        case small = "Share from small givers", place = "By province"
    }

    init(embedded: Bool) {
        self.embedded = embedded
        #if DEBUG
        let d = UserDefaults.standard
        if let m = d.string(forKey: "debug.donationsMode").flatMap(Mode.init(rawValue:)) { _mode = State(initialValue: m) }
        if let l = d.string(forKey: "debug.donationsLevel") { _level = State(initialValue: l) }
        if let k = d.string(forKey: "debug.donationsKind").flatMap(Kind.init(rawValue:)) { _kind = State(initialValue: k) }
        if let i = d.string(forKey: "debug.donationsMeasure").flatMap({ Int($0) }), Measure.allCases.indices.contains(i) {
            _measure = State(initialValue: Measure.allCases[i])
        }
        _opened = State(initialValue: d.string(forKey: "debug.donationsPage"))
        #endif
    }

    var body: some View {
        StackRoot(embedded: embedded) {
            List {
                if let data {
                    Picker("View", selection: $mode) {
                        ForEach(Mode.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                    }
                    .pickerStyle(.segmented)
                    .listRowBackground(Color.clear)
                    .listRowInsets(EdgeInsets())
                    .onChange(of: mode) { year = nil; selectedParty = nil; query = "" }
                    switch mode {
                    case .party: parties(data)
                    case .donor: donors(data)
                    case .spending: spending(data)
                    case .latest: latest(data)
                    }
                    rules(data)
                    sources(data)
                } else if missing {
                    ContentUnavailableView("Donations unavailable", systemImage: "exclamationmark.triangle",
                                           description: Text("Pull down to try again."))
                } else {
                    ProgressView("Loading donations")
                }
            }
            .navigationTitle("Political Donations")
            .navigationBarTitleDisplayMode(.inline)
            .searchable(text: $query, prompt: "Search parties or provinces")
            // `-debug.donationsPage rules` or a party's name opens that page (for screenshots).
            .navigationDestination(item: $opened) { page in
                if let data, page == "rules" {
                    DonationRules(limits: data.limits, provinces: data.provinces).debugScroll()
                } else if let data, let last = data.federal.gifts.last(where: { $0.to == "party" && $0.name == page }) {
                    PartyGiving(name: page, level: "Federal · \(Kind.party.label)", year: last.year,
                                years: data.federal.gifts.filter { $0.to == "party" && $0.name == page }.map { ($0.year, $0.amount) }.sorted { $0.0 > $1.0 },
                                gift: last, places: places(data, party: page, year: String(last.year)))
                }
            }
            .debugScroll()
            .task {
                data = await load()
                missing = data == nil
                await refresh()
            }
            .refreshable { await refresh() }
        }
    }

    private func load() async -> DonationData? {
        await Task.detached(priority: .userInitiated) {
            DataStore.loadNewest("donations.json", as: DonationData.self)
        }.value
    }

    private func refresh() async {
        guard RemoteData.isConfigured else { return }
        _ = try? await RemoteData.sync(["donations.json"])
        if let updated = await load() { data = updated }
        missing = data == nil
    }

    // MARK: Parties

    @ViewBuilder private func parties(_ data: DonationData) -> some View {
        let province = data.provinces.first { $0.id == level }
        let rows: [(name: String, year: Int, amount: Int)] = province.map { $0.rows.map { ($0.name, $0.year, $0.amount) } }
            ?? data.federal.gifts.filter { $0.to == kind.rawValue }.map { ($0.name, $0.year, $0.amount) }
        let names = partyNames(rows.map { ($0.name, $0.amount) })
        let pool = rows.filter { selectedParty == nil || $0.name == selectedParty }
        let totals = sums(pool.map { (String($0.year), $0.amount) }).sorted { $0.key < $1.key }
            .map { YearTotal(id: $0.key, value: Double($0.value), text: money($0.value)) }
        let chosen = totals.first { $0.id == year } ?? totals.last
        let ranking = pool.filter { String($0.year) == chosen?.id }.sorted { $0.amount > $1.amount }
            .map { FundingRow(id: $0.name, value: Double($0.amount), text: money($0.amount)) }

        Section {
            Picker("Level", selection: $level) {
                Text("Federal").tag("federal")
                ForEach(data.provinces) { Text($0.name).tag($0.id) }
            }
            .onChange(of: level) { year = nil; selectedParty = nil }
            if province == nil {
                Picker("Gifts to", selection: $kind) {
                    ForEach(Kind.allCases, id: \.self) { Text($0.label).tag($0) }
                }
                .onChange(of: kind) { year = nil; selectedParty = nil }
            }
            partyPicker(names)
            chart("Gifts reported", totals: totals, chosen: chosen)
        } footer: {
            Text(province.map { "\($0.covers) Source: \($0.agency). Rules differ between provinces, so their totals are not directly comparable." }
                 ?? kind.note)
        }
        list("By party · \(chosen?.id ?? "")", ranking) { row in
            PartyGiving(name: row.id, level: province?.name ?? "Federal · \(kind.label)", year: Int(chosen?.id ?? "") ?? 0,
                        years: rows.filter { $0.name == row.id }.map { ($0.year, $0.amount) }.sorted { $0.0 > $1.0 },
                        gift: province == nil ? data.federal.gifts.first { $0.to == kind.rawValue && $0.name == row.id && String($0.year) == chosen?.id } : nil,
                        places: province == nil && kind == .party ? places(data, party: row.id, year: chosen?.id) : [])
        }
    }

    private func places(_ data: DonationData, party name: String, year: String?) -> [FundingRow] {
        guard let code = data.federal.gifts.first(where: { $0.name == name })?.party, code != "OTH" else { return [] }
        return data.federal.places.filter { $0.party == code && String($0.year) == year }.sorted { $0.amount > $1.amount }
            .map { FundingRow(id: placeName($0.place), value: Double($0.amount), text: money($0.amount)) }
    }

    // MARK: Donors

    @ViewBuilder private func donors(_ data: DonationData) -> some View {
        let gifts = data.federal.gifts.filter { $0.to == "party" && ($0.people ?? 0) > 0 }
        let names = partyNames(gifts.map { ($0.name, $0.amount) })
        let pool = gifts.filter { selectedParty == nil || $0.name == selectedParty }
        let code = pool.first?.party
        let spots = data.federal.places.filter { selectedParty == nil || $0.party == code }
        let totals: [YearTotal] = measure == .place
            ? sums(spots.map { (String($0.year), $0.amount) }).sorted { $0.key < $1.key }
                .map { YearTotal(id: $0.key, value: Double($0.value), text: money($0.value)) }
            : Dictionary(grouping: pool) { String($0.year) }.sorted { $0.key < $1.key }.map { year, rows in
                let value = amount(rows)
                return YearTotal(id: year, value: value, text: text(value))
            }
        let chosen = totals.first { $0.id == year } ?? totals.last
        let ranking: [FundingRow] = measure == .place
            ? sums(spots.filter { String($0.year) == chosen?.id }.map { (placeName($0.place), $0.amount) }).sorted { $0.value > $1.value }
                .map { FundingRow(id: $0.key, value: Double($0.value), text: money($0.value)) }
            : pool.filter { String($0.year) == chosen?.id }.map {
                let value = amount([$0])
                return FundingRow(id: $0.name, value: value, text: text(value))
            }.sorted { $0.value > $1.value }

        Section {
            Picker("Show", selection: $measure) {
                ForEach(Measure.allCases, id: \.self) { Text($0.rawValue).tag($0) }
            }
            .onChange(of: measure) { year = nil }
            partyPicker(names)
            chart(measure == .place ? "Gifts with a province listed" : measure.rawValue, totals: totals, chosen: chosen)
        } footer: {
            Text(donorNote)
        }
        list("\(measure == .place ? "By province" : "By party") · \(chosen?.id ?? "")", ranking)
    }

    private func amount(_ rows: [DonationData.Gift]) -> Double {
        let people = rows.reduce(0) { $0 + ($1.people ?? 0) }
        let total = rows.reduce(0) { $0 + $1.amount }
        return switch measure {
        case .average: people > 0 ? Double(total) / Double(people) : 0
        case .small: total > 0 ? Double(rows.reduce(0) { $0 + ($1.small ?? 0) }) / Double(total) * 100 : 0
        case .contributors, .place: Double(people)
        }
    }

    private func text(_ value: Double) -> String {
        switch measure {
        case .average: money(Int(value.rounded()))
        case .small: (value / 100).formatted(.percent.precision(.fractionLength(0)))
        case .contributors, .place: Int(value).formatted()
        }
    }

    private var donorNote: String {
        let who = "Gifts to the six larger federal parties. "
        return switch measure {
        case .contributors:
            who + "Someone who gave to two parties is counted twice. Elections Canada says that, because of a technical issue, some counts may be the number of gifts and not the number of people."
        case .average:
            who + "All gifts to a party in the year, divided by its number of contributors. Elections Canada says some contributor counts may be the number of gifts, which would make the average too low."
        case .small:
            who + "The share of the money that came from people who gave a party $200 or less in the year. Parties report these gifts as one sum, with no names."
        case .place:
            who + "Only gifts from people who gave a party more than $200 in the year, because parties do not report where smaller givers live. Totals from fewer than 10 people are left out."
        }
    }

    // MARK: Spending

    @ViewBuilder private func spending(_ data: DonationData) -> some View {
        let rows = data.federal.spending
        let totals = sums(rows.map { (String($0.date.prefix(4)), $0.spent) }).sorted { $0.key < $1.key }
            .map { YearTotal(id: $0.key, value: Double($0.value), text: money($0.value)) }
        let chosen = totals.first { $0.id == year } ?? totals.last
        let picked = rows.filter { $0.date.prefix(4) == chosen?.id ?? "" }
        let ranking = picked.sorted { $0.spent > $1.spent }.map { row in
            FundingRow(id: row.name, value: Double(row.spent) / Double(max(row.limit, 1)), text: money(row.spent),
                       detail: "\((Double(row.spent) / Double(max(row.limit, 1))).formatted(.percent.precision(.fractionLength(0)))) of its \(money(row.limit)) limit")
        }
        Section {
            chart("Election spending", totals: totals, chosen: chosen)
            if let date = picked.first?.date {
                LabeledContent("Election day", value: day(date)).font(.subheadline)
            }
        } footer: {
            Text("National campaign spending that counts toward the legal limit, for the six larger parties, with Elections Canada’s corrections. What candidates spent in their own ridings is separate and not included. A party’s limit depends on the ridings where it ran candidates.")
        }
        Section("Spent, against the limit") {
            let matched = ranking.filter { query.isEmpty || $0.id.localizedStandardContains(query) }
            ForEach(matched) { FundingBar(row: $0, largest: 1) }
            if matched.isEmpty { Text("No matching records").foregroundStyle(.secondary) }
        }
    }

    // MARK: Latest

    @ViewBuilder private func latest(_ data: DonationData) -> some View {
        let quarters = data.federal.quarters.filter { query.isEmpty || $0.name.localizedStandardContains(query) }
        let groups = Dictionary(grouping: quarters) { $0.year * 10 + $0.quarter }.sorted { $0.key > $1.key }
        if groups.isEmpty { Section { Text("No matching records").foregroundStyle(.secondary) } }
        ForEach(groups, id: \.key) { key, rows in
            Section {
                ForEach(rows, id: \.name) { row in
                    VStack(alignment: .leading, spacing: 4) {
                        LabeledContent(row.name, value: money(row.amount)).font(.subheadline.weight(.medium)).monospacedDigit()
                        Text("\(row.people.formatted()) contributors").font(.caption).foregroundStyle(.secondary).monospacedDigit()
                    }
                    .padding(.vertical, 2)
                }
            } header: {
                Text("\(["January to March", "April to June", "July to September", "October to December"][min(max(key % 10 - 1, 0), 3)]) \(String(key / 10))")
            } footer: {
                if key == groups.last?.key {
                    Text("Quarterly returns as filed, for the larger parties that must file them. Someone who gives in more than one quarter is counted in each. Annual returns replace these figures the next year.")
                }
            }
        }
    }

    // MARK: Shared pieces

    private func sums(_ pairs: [(String, Int)]) -> [String: Int] {
        pairs.reduce(into: [:]) { $0[$1.0, default: 0] += $1.1 }
    }

    /// Largest over all years first, with the combined "other" line last.
    private func partyNames(_ pairs: [(String, Int)]) -> [String] {
        sums(pairs).sorted { a, b in
            let (x, y) = (a.key.hasPrefix("Other parties"), b.key.hasPrefix("Other parties"))
            return x == y ? a.value > b.value : y
        }.map(\.key)
    }

    private func partyPicker(_ names: [String]) -> some View {
        Picker("Party", selection: $selectedParty) {
            Text("All parties").tag(String?.none)
            ForEach(names, id: \.self) { Text($0).tag(Optional($0)) }
        }
    }

    @ViewBuilder private func chart(_ title: String, totals: [YearTotal], chosen: YearTotal?) -> some View {
        if let chosen {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text(title).font(.subheadline.weight(.semibold))
                    Spacer()
                    Menu {
                        ForEach(totals.reversed()) { entry in
                            Button(entry.id) { year = entry.id }
                        }
                    } label: {
                        Label(chosen.id, systemImage: "calendar").font(.subheadline.weight(.semibold))
                    }
                }
                Text(chosen.text).font(.largeTitle.bold()).monospacedDigit().minimumScaleFactor(0.7)
                Chart(totals) { entry in
                    BarMark(x: .value("Year", entry.id), y: .value(title, entry.value), width: .ratio(0.7))
                        .foregroundStyle(entry.id == chosen.id ? Color.teal : Color.teal.opacity(0.36))
                        .cornerRadius(4)
                        .accessibilityValue(entry.text)
                }
                .chartTextSize()
                .chartXAxis {
                    AxisMarks { value in
                        // Every third year, ending on the newest, when there are too many to fit.
                        if totals.count < 9 || (totals.count - 1 - value.index).isMultiple(of: 3) {
                            AxisValueLabel(collisionResolution: .disabled) {
                                Text(value.as(String.self) ?? "").font(.caption2).fixedSize()
                            }
                        }
                    }
                }
                .chartYAxis { AxisMarks(position: .leading, values: .automatic(desiredCount: 4)) { value in
                    AxisGridLine()
                    AxisValueLabel { if let n = value.as(Double.self) { Text(n.formatted(.number.notation(.compactName))) } }
                } }
                .frame(height: 168)
                .dynamicTypeSize(...DynamicTypeSize.xLarge)
                .pressAndHoldSelection($year)
                Text("Tap a bar or choose a year above.").font(.caption).foregroundStyle(.secondary)
            }
            .padding(.vertical, 6)
            .alignmentGuide(.listRowSeparatorLeading) { _ in 0 }
        } else {
            Text("No matching records for these filters.").foregroundStyle(.secondary)
        }
    }

    private func list(_ title: String, _ ranking: [FundingRow]) -> some View {
        Section(title) {
            let matched = ranking.filter { query.isEmpty || $0.id.localizedStandardContains(query) }
            ForEach(matched) { FundingBar(row: $0, largest: ranking.map(\.value).max() ?? 0) }
            if matched.isEmpty { Text("No matching records").foregroundStyle(.secondary) }
        }
    }

    private func list(_ title: String, _ ranking: [FundingRow], detail: @escaping (FundingRow) -> PartyGiving) -> some View {
        Section(title) {
            let matched = ranking.filter { query.isEmpty || $0.id.localizedStandardContains(query) }
            ForEach(matched) { row in
                NavigationLink {
                    detail(row)
                } label: {
                    FundingBar(row: row, largest: ranking.first?.value ?? 0)
                }
                .buttonStyle(.plain)
            }
            if matched.isEmpty { Text("No matching records").foregroundStyle(.secondary) }
        }
    }

    private func rules(_ data: DonationData) -> some View {
        Section {
            NavigationLink {
                DonationRules(limits: data.limits, provinces: data.provinces)
            } label: {
                Label("Who can give, and how much", systemImage: "text.book.closed")
            }
        }
    }

    private func sources(_ data: DonationData) -> some View {
        Section {
            Link("Search federal returns at Elections Canada", destination: URL(string: "https://www.elections.ca/WPAPPS/WPF/EN/Home/Index")!)
            ForEach(data.provinces) { province in
                if let url = URL(string: province.url) { Link(province.agency, destination: url) }
            }
        } footer: {
            Text("Elections Canada data dated \(day(data.updated)). All sources checked \(day(data.checked)). Federal gifts are as the parties, associations and candidates reported them. CanVotes shows totals only. It does not include the names of people who gave.")
        }
    }
}

/// One party's gifts for a year, then its other years.
struct PartyGiving: View {
    let name, level: String
    let year: Int
    let years: [(Int, Int)]
    fileprivate let gift: DonationData.Gift?
    fileprivate let places: [FundingRow]

    var body: some View {
        List {
            Section("\(level) · \(String(year))") {
                Text(name).font(.headline)
                Text(money(years.first { $0.0 == year }?.1 ?? 0)).font(.title.bold()).monospacedDigit()
                if let gift, let people = gift.people, people > 0 {
                    LabeledContent("Contributors", value: people.formatted())
                    LabeledContent("Average per contributor", value: money(Int((Double(gift.amount) / Double(people)).rounded())))
                    if let small = gift.small, gift.amount > 0 {
                        LabeledContent("From people giving $200 or less",
                                       value: (Double(small) / Double(gift.amount)).formatted(.percent.precision(.fractionLength(0))))
                    }
                }
            }
            if !places.isEmpty {
                Section {
                    ForEach(places) { FundingBar(row: $0, largest: places.first?.value ?? 0) }
                } header: {
                    Text("By province or territory")
                } footer: {
                    Text("Only gifts from people who gave this party more than $200 in the year. Totals from fewer than 10 people are left out.")
                }
            }
            Section("Every year") {
                ForEach(years, id: \.0) { LabeledContent(String($0.0), value: money($0.1)).monospacedDigit() }
            }
        }
        .navigationTitle("Gifts reported")
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// The federal rules, in plain words, each with the Elections Canada page that states it.
struct DonationRules: View {
    fileprivate let limits: [DonationData.Limit]
    fileprivate let provinces: [DonationData.Province]

    private static let base = "https://www.elections.ca/content.aspx?section="

    var body: some View {
        let thisYear = Calendar.current.component(.year, from: .now)
        List {
            if let limit = limits.last(where: { $0.year <= thisYear }) ?? limits.last {
                Section {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(money(limit.amount)).font(.largeTitle.bold()).monospacedDigit()
                        Text("The most one person can give a federal party in \(String(limit.year))").font(.subheadline)
                    }
                    .padding(.vertical, 4)
                    rule("The same limit applies to each of these", "All of a party’s riding associations, nomination contestants and candidates together, each year. All the contestants in one leadership contest together. Each independent candidate, per election.")
                    if let url = URL(string: limit.url) { Link("\(String(limit.year)) limits", destination: url) }
                } header: {
                    Text("How much")
                } footer: {
                    Text("Limits rise by $25 each January 1. Loans and loan guarantees count toward them. Candidates and contestants can give more to their own campaigns.")
                }
                Section("Limit for gifts to a party, by year") {
                    ForEach(limits.reversed(), id: \.year) { LabeledContent(String($0.year), value: money($0.amount)).monospacedDigit() }
                }
            }
            Section("Who can give") {
                rule("Citizens and permanent residents only", "Companies, unions and other organizations cannot give to federal parties, riding associations, candidates or contestants. There is no minimum age.")
                rule("Some kinds of payment are not allowed", "Cash over $20, cryptoassets, money orders, and gift cards or prepaid credit cards.")
            }
            Section("What is published") {
                rule("Gifts of more than $200 in total", "Elections Canada publishes the person’s name, city, province, postal code and amounts. CanVotes shows totals only.")
                rule("Smaller gifts", "Parties report these as one sum. Names are not sent to Elections Canada, except for gifts passed on to a leadership contestant.")
                Link("Contribution rules", destination: URL(string: Self.base + "fin&dir=cont&document=index&lang=e")!)
                Link("Rule changes from June 18, 2026", destination: URL(string: Self.base + "pol&dir=c25&document=index&lang=e")!)
            }
            Section {
                ForEach(provinces) { LabeledContent($0.name, value: years($0)).monospacedDigit() }
            } header: {
                Text("Provincial totals in CanVotes")
            } footer: {
                Text("Each province sets its own limits and rules. Not included: Saskatchewan, Manitoba, New Brunswick, Nova Scotia, Prince Edward Island, Newfoundland and Labrador, Yukon, the Northwest Territories and Nunavut.")
            }
        }
        .navigationTitle("Donation rules")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func years(_ province: DonationData.Province) -> String {
        let all = province.rows.map(\.year)
        return "\(String(all.min() ?? 0)) to \(String(all.max() ?? 0))"
    }

    private func rule(_ title: String, _ detail: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.subheadline.weight(.semibold))
            Text(detail).font(.subheadline).foregroundStyle(.secondary)
        }
        .padding(.vertical, 2)
    }
}

extension View {
    /// `-debug.scrollY 900` scrolls the front list by that many points (for screenshots). Does nothing in release builds.
    func debugScroll() -> some View {
        #if DEBUG
        task {
            let y = UserDefaults.standard.double(forKey: "debug.scrollY")
            guard y > 0 else { return }
            try? await Task.sleep(for: .seconds(4))
            @MainActor func lists(in view: UIView) -> [UIScrollView] {
                if let list = view as? UICollectionView { return [list] }
                var found: [UIScrollView] = []
                for child in view.subviews { found += lists(in: child) }
                return found
            }
            let windows = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.flatMap(\.windows)
            for list in windows.flatMap({ lists(in: $0) }) where list.window != nil {
                // Rows get their real height only when shown, so step down to the target.
                for step in stride(from: 0, through: y, by: 300) {
                    list.setContentOffset(CGPoint(x: 0, y: min(step, max(0, list.contentSize.height - list.bounds.height + 90))), animated: false)
                    try? await Task.sleep(for: .milliseconds(60))
                }
            }
        }
        #else
        self
        #endif
    }
}
