import SwiftUI

/// Elections Canada's election-night results, read straight from its own results download while a federal
/// election or by-election is being counted. The same tab-separated file has been used for every count since at
/// least 2020: one row per candidate, with each riding's rows marked "preliminary" on the night, "validated" about
/// a week later and "judicially certified" after a recount. It doesn't say how many polls have reported.
///
/// Provinces run their own counts, each in its own format, so they aren't live here: their results come with the
/// app's data.
struct LiveCount: Sendable {
    enum Stage: Int, Comparable, Sendable {
        case preliminary, validated, certified
        static func < (a: Stage, b: Stage) -> Bool { a.rawValue < b.rawValue }
        var label: String {
            switch self {
            case .preliminary: "Being counted"
            case .validated: "Official result"
            case .certified: "Official after a recount"
            }
        }
    }
    struct Entry: Sendable, Identifiable {
        let name: String
        let party: Party
        let partyName: String
        let votes: Int
        let pct: Double
        var id: String { name + partyName }
    }
    struct Riding: Sendable, Identifiable {
        let number: Int
        let name: String
        let stage: Stage
        /// Most votes first.
        let entries: [Entry]
        var id: Int { number }
        var votes: Int { entries.reduce(0) { $0 + $1.votes } }
        /// Ahead, or nil before any votes are in or in a tie.
        var leader: Entry? {
            guard let a = entries.first, a.votes > 0, entries.count < 2 || entries[1].votes < a.votes else { return nil }
            return a
        }
    }

    static let url = URL(string: "https://enr.elections.ca/DownloadResults.aspx")!
    static let page = URL(string: "https://enr.elections.ca/National.aspx?lang=e")!

    let ridings: [Riding]
    /// Elections Canada's own time stamp ("November 11, 2020 at 12:05 p.m. ET").
    let updated: String
    /// More than a handful of by-elections: the whole House is being elected.
    var isGeneral: Bool { ridings.count > 100 }
    /// At least one riding has only its election-night figures so far.
    var isCounting: Bool { ridings.contains { $0.stage == .preliminary } }

    /// Reads the file, or returns nil if this isn't it (the site shows a web page when it's down for maintenance).
    init?(_ text: String) {
        let lines = text.split(whereSeparator: \.isNewline).map(String.init)
        guard let first = lines.first, first.contains("These results were downloaded and refreshed on ") else { return nil }
        let stamp = first.components(separatedBy: "refreshed on ").last?.components(separatedBy: " / ").first ?? ""
        updated = stamp.split(separator: " ").joined(separator: " ").trimmingCharacters(in: CharacterSet(charactersIn: ". \t"))

        var rows: [Int: [Stage: [Entry]]] = [:], names: [Int: String] = [:], order: [Int] = []
        for line in lines.dropFirst() {
            let c = line.components(separatedBy: "\t").map { $0.trimmingCharacters(in: .whitespaces) }
            guard c.count >= 12, let number = Int(c[0]), let votes = Int(c[10]) else { continue }
            let stage: Stage = c[3].hasPrefix("prelim") ? .preliminary : c[3].hasPrefix("valid") ? .validated : .certified
            let name = [c[7], c[6], c[5]].filter { !$0.isEmpty }.joined(separator: " ")
            if names[number] == nil { order.append(number); names[number] = c[1].replacingOccurrences(of: "--", with: "—") }
            rows[number, default: [:]][stage, default: []]
                .append(Entry(name: name, party: Self.party(c[8]), partyName: Self.partyName(c[8]), votes: votes, pct: Double(c[11]) ?? 0))
        }
        ridings = order.compactMap { n in
            guard let stages = rows[n], let best = stages.keys.max(), let entries = stages[best] else { return nil }
            return Riding(number: n, name: names[n] ?? "", stage: best, entries: entries.sorted { $0.votes > $1.votes })
        }
        guard !ridings.isEmpty else { return nil }
    }

    /// Party from the name Elections Canada prints (the same names as tools/build_data.py's table).
    static func party(_ s: String) -> Party {
        switch s {
        case "Liberal": .LIB
        case "Conservative": .CON
        case "NDP-New Democratic Party": .NDP
        case "Bloc Québécois": .BQ
        case "Green Party", "Green Party of Canada": .GRN
        case "People's Party - PPC", "People's Party": .PPC
        case "Independent", "No Affiliation": .IND
        default: .OTH
        }
    }

    private static func partyName(_ s: String) -> String {
        switch s {
        case "Liberal": "Liberal Party of Canada"
        case "Conservative": "Conservative Party of Canada"
        case "NDP-New Democratic Party": "New Democratic Party"
        case "Green Party": "Green Party of Canada"
        case "People's Party - PPC", "People's Party": "People's Party of Canada"
        case "No Affiliation": "No affiliation"
        default: s
        }
    }

    private static func key(_ name: String) -> String {
        name.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: nil).filter(\.isLetter)
    }

    /// A general election's count as an election the map, results and history can show, or nil if it's by-elections
    /// or an election the app already has. `last` is the newest federal election in the app: the ridings (and so the
    /// map and each riding's history) are the same until Parliament redraws them.
    func election(after last: Election) -> Election? {
        guard isGeneral, let year = updated.split(whereSeparator: { !$0.isNumber }).compactMap({ Int($0) }).first(where: { $0 > 2000 }) else { return nil }
        let before = Dictionary(last.seats.map { (Self.key($0.name), $0) }, uniquingKeysWith: { a, _ in a })
        // Elections Canada leaves the last general election's figures up for months: don't show it twice.
        let same = ridings.count { r in before[Self.key(r.name)]?.winner?.name == r.leader?.name }
        guard Double(same) < Double(ridings.count) * 0.9 else { return nil }

        let seats: [Seat] = ridings.map { r in
            let old = before[Self.key(r.name)]
            let total = max(r.votes, 1)
            let candidates = r.entries.map { e in
                let pct = Double(e.votes) * 100 / Double(total)
                return Candidate(name: e.name, party: e.party, partyName: e.partyName, votes: e.votes, pct: pct,
                                 swing: old.flatMap { o in o.share(of: e.party) > 0 && e.party != .IND && e.party != .OTH && r.votes > 0 ? pct - o.share(of: e.party) : nil },
                                 elected: r.stage == .preliminary ? nil : e.id == r.leader?.id)
            }
            return Seat(name: old?.name ?? r.name, region: old?.region ?? "", mapName: old?.mapName ?? r.name, key: old?.key ?? r.name,
                        candidates: candidates,
                        winner: r.leader.map { Winner(name: $0.name, party: $0.party, partyName: $0.partyName) },
                        formal: r.votes,
                        margin: candidates.count > 1 && r.leader != nil ? candidates[0].pct - candidates[1].pct : nil,
                        declared: r.stage == .preliminary ? false : true)
        }
        let all = max(seats.reduce(0) { $0 + $1.formal }, 1)
        let summary = Dictionary(grouping: seats.flatMap(\.candidates), by: \.party).map { party, cs in
            let votes = cs.reduce(0) { $0 + $1.votes }
            return PartyTotal(party: party, votes: votes, pct: Double(votes) * 100 / Double(all),
                              seats: seats.count { $0.winner?.party == party })
        }.sorted { ($0.seats, $0.votes) > ($1.seats, $1.votes) }
        return Election(id: "fed-live", jurisdiction: .federal, title: "\(year) Federal Election", year: year, date: "\(year)",
                        boundarySet: last.boundarySet, seatCount: seats.count, summary: summary, seats: seats,
                        provisional: isCounting, updated: updated, counted: nil,
                        source: "Elections Canada", sourceURL: Self.page.absoluteString)
    }

    static func fetch() async -> LiveCount? {
        #if DEBUG
        // `-debug.liveFile /path/results.txt` shows a saved count (for screenshots).
        if let path = UserDefaults.standard.string(forKey: "debug.liveFile") {
            return (try? String(contentsOfFile: path, encoding: .utf8)).flatMap { LiveCount($0) }
        }
        #endif
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 20)
        request.setValue("CanVotes", forHTTPHeaderField: "User-Agent")
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              (response as? HTTPURLResponse)?.statusCode == 200,
              let text = String(data: data, encoding: .utf8) else { return nil }
        return LiveCount(text)
    }
}

// MARK: - By-elections

/// Home's card while by-elections are being counted: who leads in each riding.
struct ByElectionCard: View {
    let count: LiveCount
    var body: some View {
        NavigationLink { ByElectionView(count: count) } label: {
            VStack(alignment: .leading, spacing: 10) {
                HStack(spacing: 8) {
                    Text("LIVE").font(.caption.weight(.heavy))
                        .padding(.horizontal, 7).padding(.vertical, 3)
                        .background(.orange, in: .capsule).foregroundStyle(.white)
                    Text("Counting in progress").font(.caption.weight(.medium)).foregroundStyle(.secondary)
                    Spacer()
                    Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
                }
                Text(count.ridings.count == 1 ? "Federal by-election" : "Federal by-elections").font(.title3.bold())
                ForEach(count.ridings.prefix(5)) { r in
                    HStack(spacing: 8) {
                        Circle().fill(r.leader?.party.color ?? Color(.systemGray4)).frame(width: 9, height: 9)
                        Text(r.name).font(.subheadline)
                        Spacer()
                        Text(r.leader.map { "\($0.party == .OTH ? $0.partyName : $0.party.shortName) \(r.stage == .preliminary ? "ahead" : "won")" } ?? "No votes yet")
                            .font(.subheadline).foregroundStyle(.secondary)
                    }
                }
            }
            .padding()
            .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 22, style: .continuous))
        }
        .buttonStyle(.plain)
    }
}

/// Every candidate's votes in the by-elections being counted.
struct ByElectionView: View {
    let count: LiveCount
    var body: some View {
        List {
            ForEach(count.ridings) { r in
                Section {
                    ForEach(r.entries) { e in
                        HStack(spacing: 10) {
                            Circle().fill(e.party.color).frame(width: 10, height: 10)
                            VStack(alignment: .leading, spacing: 1) {
                                Text(e.name).font(.subheadline.weight(e.id == r.leader?.id ? .semibold : .regular))
                                Text(e.partyName).font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                            VStack(alignment: .trailing, spacing: 1) {
                                Text(e.votes.formatted()).font(.subheadline.monospacedDigit())
                                Text("\(e.pct, specifier: "%.1f")%").font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                            }
                        }
                        .accessibilityElement(children: .combine)
                    }
                } header: {
                    Text(r.name)
                } footer: {
                    Text(r.stage.label)
                }
            }
            Section {
                Link("Elections Canada's results page", destination: LiveCount.page)
            } footer: {
                Text("From Elections Canada, \(count.updated). Election-night figures aren't official: each returning officer checks them over the following week.")
            }
        }
        .listStyle(.insetGrouped)
        .navigationTitle(count.ridings.count == 1 ? "By-election" : "By-elections")
        .navigationBarTitleDisplayMode(.inline)
    }
}
