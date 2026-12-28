import SwiftUI

// MARK: - Data (built by tools/fetch_current.py from each legislature's own list of members)

/// Who sits in a provincial or territorial legislature now, and what has changed since its last election.
struct Chamber: Codable, Sendable {
    struct Member: Codable, Sendable, Identifiable, Hashable {
        let name: String
        var riding: String? = nil
        let party: String
        var partyName: String? = nil
        var id: String { name + "|" + (riding ?? "") }
        var partyValue: Party { Party(rawValue: party) ?? .OTH }
        /// The party's name here ("New Democratic", "Progressive Tory Party"…).
        var label: String { partyValue == .OTH ? (partyName ?? Party.OTH.name) : partyValue.name }
    }
    /// A riding whose member or party isn't the one elected at the last general election.
    struct Change: Codable, Sendable, Identifiable {
        let riding: String
        var was: Member? = nil
        var now: Member? = nil
        /// "vacant", "member" (a different person), "party" (the same person, another party) or "added" (a new riding).
        let kind: String
        var note: String? = nil
        var id: String { riding }
    }
    let members: [Member]
    let seats: Int
    /// The general election its members were chosen at ("bc-2026").
    let election: String
    let checked: String
    let source: String
    let sourceURL: String
    let since: [Change]

    var isWikipedia: Bool { sourceURL.contains("wikipedia.org") }
}

// MARK: - Screen

/// Every legislature in Canada as it stands today: seats by party, all members, and what changed since the election.
struct CurrentParliamentScreen: View {
    let embedded: Bool
    @State var jurisdiction: Jurisdiction = {
        #if DEBUG
        if let raw = UserDefaults.standard.string(forKey: "debug.jurisdiction"), let j = Jurisdiction(rawValue: raw) { return j }
        #endif
        return .federal
    }()
    @State private var senate = false
    @State private var search = ""
    @Environment(DataStore.self) private var store

    /// One person in the list, whichever file they came from.
    private struct Row: Identifiable {
        let id: String
        let name: String
        let place: String
        let party: Party
        let label: String
        var mp: MP? = nil
    }
    private struct Group: Identifiable {
        let id: String
        let party: Party
        let people: [Row]
    }

    private var federal: CommonsData? { senate ? store.senate : store.commons }
    private var chamber: Chamber? { store.chambers[jurisdiction.rawValue] }
    private var seats: Int { jurisdiction == .federal ? (federal?.seats ?? 0) : (chamber?.seats ?? 0) }

    private var rows: [Row] {
        if jurisdiction == .federal {
            return (federal?.people ?? []).map {
                Row(id: "\($0.id)", name: $0.name, place: $0.riding, party: $0.partyValue, label: $0.partyLabel, mp: $0)
            }
        }
        return (chamber?.members ?? []).map {
            Row(id: $0.id, name: $0.name, place: $0.riding ?? "", party: $0.partyValue, label: $0.label)
        }
    }

    private func groups(_ rows: [Row]) -> [Group] {
        Dictionary(grouping: rows, by: \.label)
            .map { Group(id: $0, party: $1[0].party, people: $1) }
            .sorted { $0.people.count == $1.people.count ? $0.id < $1.id : $0.people.count > $1.people.count }
    }

    var body: some View {
        StackRoot(embedded: embedded) {
            let all = rows
            List {
                Section {
                    Picker("Legislature", selection: $jurisdiction) {
                        ForEach(Jurisdiction.allCases) { Text($0 == .federal ? "Canada (federal)" : $0.label).tag($0) }
                    }
                    if jurisdiction == .federal {
                        Picker("Chamber", selection: $senate) {
                            Text("House of Commons").tag(false)
                            Text("Senate").tag(true)
                        }
                        .pickerStyle(.segmented)
                    }
                }
                if all.isEmpty {
                    ContentUnavailableView("No membership data", systemImage: "person.3")
                } else {
                    if search.isEmpty {
                        overview(all)
                        changes
                    }
                    memberList(all)
                }
            }
            .listStyle(.insetGrouped)
            .searchable(text: $search, prompt: "Name, party or riding")
            .navigationTitle("Current Parliament")
            .navigationBarTitleDisplayMode(.inline)
            .onChange(of: jurisdiction) { senate = false }
        }
    }

    private var houseName: String {
        if jurisdiction == .federal { return senate ? "Senate of Canada" : "House of Commons" }
        return jurisdiction.fullHouseName
    }

    /// The premier or prime minister now, for the overview.
    private var leader: Leader? { store.leaders(of: jurisdiction).last }

    private func overview(_ all: [Row]) -> some View {
        let sorted = groups(all).sorted { $0.party.benchOrder < $1.party.benchOrder }
        let colors = sorted.flatMap { Array(repeating: $0.party.color, count: $0.people.count) }
        let empty = max(0, seats - all.count)
        return Section {
            VStack(alignment: .leading, spacing: 10) {
                Text(houseName).font(.headline)
                Hemicycle(colors: colors + Array(repeating: Color.secondary.opacity(0.3), count: empty), majority: jurisdiction.hasNoParties || senate ? 0 : seats / 2 + 1)
                    .frame(maxWidth: 440).frame(maxWidth: .infinity)
                    .accessibilityLabel(groups(all).map { "\($0.id) \($0.people.count)" }.joined(separator: ", "))
                Text(caption(all)).font(.subheadline.weight(.medium))
                if empty > 0 {
                    Text("\(empty) \(empty == 1 ? "seat is" : "seats are") vacant").font(.footnote).foregroundStyle(.secondary)
                }
            }
            .padding(.vertical, 6)
            if !senate, let leader {
                HStack(spacing: 12) {
                    MemberAvatar(name: leader.name, party: leader.party)
                    VStack(alignment: .leading, spacing: 1) {
                        Text(leader.name).font(.subheadline.weight(.medium))
                        Text(jurisdiction.leaderTitle).font(.caption).foregroundStyle(.secondary)
                    }
                }
            }
        }
    }

    private func caption(_ all: [Row]) -> String {
        if senate { return "\(all.count) senators, appointed until age 75" }
        if jurisdiction.hasNoParties { return "\(seats) members and no parties: they choose the premier among themselves" }
        guard let top = groups(all).first else { return "" }
        let need = seats / 2 + 1
        return top.people.count >= need ? "\(top.id) majority: \(top.people.count) of \(seats) seats"
                                        : "No majority: \(top.id) has \(top.people.count) of \(seats) seats, \(need) needed"
    }

    // MARK: Since the election

    @ViewBuilder private var changes: some View {
        if jurisdiction == .federal {
            if !senate, let data = store.commons, let info = store.elections(for: .federal).last, let election = store.election(info.id) {
                let moved = federalChanges(data, election)
                if !moved.isEmpty {
                    changeSection(moved, title: "Changed since the \(String(info.year)) election")
                }
            }
        } else if let chamber, !chamber.since.isEmpty {
            changeSection(chamber.since, title: "Changed since the \(chamber.election.suffix(4)) election")
        }
    }

    private func changeSection(_ list: [Chamber.Change], title: String) -> some View {
        Section {
            ForEach(list) { c in
                VStack(alignment: .leading, spacing: 3) {
                    Text(c.riding).font(.subheadline.weight(.semibold))
                    if let was = c.was, let now = c.now, c.kind == "party" {
                        changeLine(now.partyValue.color, "\(now.name) left \(was.label) and now sits as \(now.label)")
                    } else {
                        if let was = c.was { changeLine(was.partyValue.color, "Elected: \(was.name), \(was.label)") }
                        if let now = c.now {
                            changeLine(now.partyValue.color, "Now: \(now.name), \(now.label)")
                        } else if c.kind == "vacant" {
                            changeLine(.secondary.opacity(0.4), "Now: vacant")
                        }
                    }
                    if let note = c.note { Text(note).font(.caption).foregroundStyle(.secondary) }
                }
                .padding(.vertical, 2)
            }
        } header: {
            Text(title)
        } footer: {
            Text("Worked out by comparing today's members with the winners on election night: by-elections, resignations and members who changed party.")
        }
    }

    private func changeLine(_ color: Color, _ text: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 6) {
            Circle().fill(color).frame(width: 8, height: 8)
            Text(text).font(.footnote).foregroundStyle(.secondary)
        }
    }

    /// Ridings whose MP or party differs from the winner at the election, worked out from the two files.
    private func federalChanges(_ data: CommonsData, _ election: Election) -> [Chamber.Change] {
        let now = Dictionary(data.people.map { ($0.electionRiding, $0) }, uniquingKeysWith: { a, _ in a })
        return election.seats.compactMap { seat in
            guard let w = seat.winner else { return nil }
            let was = Chamber.Member(name: w.name, riding: seat.name, party: w.party.rawValue, partyName: w.partyName)
            guard let p = now[seat.name] else { return Chamber.Change(riding: seat.name, was: was, kind: "vacant") }
            let sameSeat = Chamber.Member(name: p.name, riding: p.riding, party: p.party, partyName: p.partyName)
            // The same person: their surname matches (first names differ between the two files: "Robert" / "Rob").
            let same = MemberPhotos.key(w.name).split(separator: " ").last == MemberPhotos.key(p.name).split(separator: " ").last
            if !same { return Chamber.Change(riding: seat.name, was: was, now: sameSeat, kind: "member") }
            return w.party.rawValue == p.party ? nil : Chamber.Change(riding: seat.name, was: was, now: sameSeat, kind: "party")
        }
    }

    // MARK: Members

    private func memberList(_ all: [Row]) -> some View {
        Section {
            if search.isEmpty {
                ForEach(groups(all)) { group in
                    DisclosureGroup {
                        ForEach(group.people) { row($0, showsParty: false) }
                    } label: {
                        HStack {
                            Circle().fill(group.party.color).frame(width: 10, height: 10)
                            Text(group.id).font(.subheadline.weight(.medium))
                            Spacer()
                            Text("\(group.people.count)").font(.subheadline.monospacedDigit()).foregroundStyle(.secondary)
                        }
                    }
                }
            } else {
                let found = all.filter { "\($0.name) \($0.place) \($0.label)".localizedStandardContains(search) }
                if found.isEmpty { Text("Nobody matches.").foregroundStyle(.secondary) }
                ForEach(found) { row($0, showsParty: true) }
            }
            if search.isEmpty, let info = store.elections(for: jurisdiction).last, let election = store.election(info.id), !senate {
                NavigationLink {
                    ElectionSummaryView(election: election)
                } label: {
                    Label("Result of the \(election.title)", systemImage: "chart.bar.xaxis").font(.subheadline)
                }
            }
        } header: {
            Text(jurisdiction.hasNoParties ? "Members" : senate ? "Members by group" : "Members by party")
        } footer: {
            footer
        }
    }

    @ViewBuilder private var footer: some View {
        if jurisdiction == .federal, let data = federal {
            Text("From \(data.source), as published on \(CommonsData.displayDate(data.fetched)). Tap a member for their voting record.")
        } else if let chamber {
            let link = "[\(chamber.source)](\(chamber.sourceURL))"
            Text(.init("From \(link), checked \(CommonsData.displayDate(chamber.checked)).\(chamber.isWikipedia ? " Adapted from Wikipedia contributors' table, [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)." : "")"))
        }
    }

    @ViewBuilder private func row(_ r: Row, showsParty: Bool) -> some View {
        let label = HStack(spacing: 12) {
            MemberAvatar(name: r.name, party: r.party)
            VStack(alignment: .leading, spacing: 1) {
                Text(r.name).font(.subheadline)
                Text(showsParty ? "\(r.place) · \(r.label)" : r.place).font(.caption).foregroundStyle(.secondary).lineLimit(2)
            }
        }
        if let mp = r.mp, let data = federal {
            NavigationLink { MemberProfileView(person: mp, data: data) } label: { label }
        } else {
            label
        }
    }
}

/// A general election's result in short: the seat bar and each party's seats and votes.
struct ElectionSummaryView: View {
    let election: Election
    var body: some View {
        List {
            Section {
                VStack(alignment: .leading, spacing: 8) {
                    Text(election.title).font(.headline)
                    Text(election.majorityCaption).font(.subheadline).foregroundStyle(.secondary)
                    SeatsBar(election: election)
                }
                .padding(.vertical, 4)
            }
            Section("Seats and votes") {
                ForEach(election.summary.filter { $0.seats > 0 || $0.pct >= 1 }) { t in
                    HStack {
                        Circle().fill(t.party.color).frame(width: 10, height: 10)
                        Text(t.party.name).font(.subheadline)
                        Spacer()
                        Text("\(t.seats)").font(.subheadline.weight(.semibold).monospacedDigit())
                        if !election.jurisdiction.hasNoParties {
                            Text("\(t.pct, specifier: "%.1f")%").font(.subheadline.monospacedDigit()).foregroundStyle(.secondary)
                                .frame(width: 62, alignment: .trailing)
                        }
                    }
                }
            }
        }
        .listStyle(.insetGrouped)
        .navigationTitle(String(election.year))
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// Seats drawn as dots in a half circle, like a parliament seen from above, with a dashed line where a
/// majority is reached.
struct Hemicycle: View {
    let colors: [Color]
    let majority: Int
    static let uncalledColor = Color(.systemGray4)

    var body: some View {
        Canvas { ctx, size in
            let (dots, rows, r) = Self.layout(count: colors.count)
            guard !dots.isEmpty else { return }
            let scale = min(size.width / (2 + 2 * r), size.height / (1 + 2 * r))
            let center = CGPoint(x: size.width / 2, y: (size.height - (1 + 2 * r) * scale) / 2 + (1 + r) * scale)
            func point(_ radius: Double, _ angle: Double) -> CGPoint {
                CGPoint(x: center.x + cos(angle) * radius * scale, y: center.y - sin(angle) * radius * scale)
            }
            for (i, d) in dots.enumerated() {
                let p = point(d.radius, d.angle), size = r * scale
                ctx.fill(Path(ellipseIn: CGRect(x: p.x - size, y: p.y - size, width: size * 2, height: size * 2)),
                         with: .color(colors[i]))
            }
            // Majority line: in each row, between the last seat before a majority and the first after it.
            guard majority > 0, majority < dots.count else { return }
            let gap = rows.count > 1 ? (rows[1] - rows[0]) / 2 : r * 1.5
            var line = Path()
            for (j, radius) in rows.enumerated() {
                let inRow = dots.enumerated().filter { abs($0.element.radius - radius) < 1e-9 }
                let left = inRow.filter { $0.offset < majority }.map(\.element.angle)
                let right = inRow.filter { $0.offset >= majority }.map(\.element.angle)
                let angle: Double
                switch (left.min(), right.max()) {
                case let (l?, rr?): angle = (l + rr) / 2
                case (nil, _): angle = .pi
                case (_, nil): angle = 0
                }
                let a = point(radius - gap, angle), b = point(radius + gap, angle)
                if j == 0 { line.move(to: a) } else { line.addLine(to: a) }
                line.addLine(to: b)
            }
            ctx.stroke(line, with: .color(.primary.opacity(0.75)),
                       style: StrokeStyle(lineWidth: max(1, scale * 0.012), lineCap: .round, dash: [3, 2.5]))
        }
        .aspectRatio(2, contentMode: .fit)
        .accessibilityHidden(true)
    }

    /// Dot centres (radius and angle, outer radius 1) sorted left to right, the row radii, and the dot size.
    static func layout(count n: Int) -> (dots: [(radius: Double, angle: Double)], rows: [Double], dot: Double) {
        guard n > 0 else { return ([], [], 0) }
        let inner = 0.38
        // Choose how many rows so that seats are as far apart along a row as the rows are from each other.
        var best: (rows: [Double], spacing: Double, score: Double)?
        for count in 1...16 {
            let radii = (0..<count).map { count == 1 ? 1.0 : inner + (1 - inner) * Double($0) / Double(count - 1) }
            let spacing = radii.reduce(0, +) * .pi / Double(n)
            let rowGap = (1 - inner) / Double(max(count - 1, 1))
            let score = abs(log(spacing / rowGap))
            if best == nil || score < best!.score { best = (radii, spacing, score) }
        }
        let (radii, spacing, _) = best!
        // Share the seats between rows by length, giving the leftovers to the rows that lost most to rounding.
        let exact = radii.map { $0 * .pi / spacing }
        var counts = exact.map { Int($0) }
        let order = exact.indices.sorted { exact[$0] - Double(counts[$0]) > exact[$1] - Double(counts[$1]) }
        var left = n - counts.reduce(0, +), k = 0
        while left > 0 { counts[order[k % order.count]] += 1; left -= 1; k += 1 }
        while counts.reduce(0, +) > n, let i = counts.indices.max(by: { counts[$0] < counts[$1] }) { counts[i] -= 1 }

        var dots: [(radius: Double, angle: Double)] = []
        for (radius, c) in zip(radii, counts) where c > 0 {
            for i in 0..<c {
                dots.append((radius, c == 1 ? .pi / 2 : .pi - Double(i) * .pi / Double(c - 1)))
            }
        }
        dots.sort { abs($0.angle - $1.angle) > 1e-9 ? $0.angle > $1.angle : $0.radius < $1.radius }
        let rowGap = radii.count > 1 ? (1 - inner) / Double(radii.count - 1) : spacing
        return (dots, radii, min(spacing, rowGap) * 0.42)
    }
}
