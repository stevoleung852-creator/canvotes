import SwiftUI

/// Votes in Parliament and the provincial legislatures: recorded votes, newest first, grouped by sitting day, with
/// the chamber's current standings and a search across votes and members.
struct VotesScreen: View {
    @Environment(DataStore.self) private var store
    var embedded = false
    @State private var search = ""
    @AppStorage("votes.lawsOnly") private var lawsOnly = false
    @State private var showSenate = UserDefaults.standard.string(forKey: "debug.votesPage")?.hasPrefix("senate") ?? false
    @State var place: Jurisdiction = UserDefaults.standard.string(forKey: "debug.votesPlace").flatMap(Jurisdiction.init(rawValue:)) ?? .federal
    /// Opened from one legislature's tile, so there's no menu of the others.
    var isFixed = false
    /// The legislature before the province's latest election.
    @State private var before = UserDefaults.standard.bool(forKey: "debug.votesBefore")

    private var data: CommonsData? {
        place == .federal ? (showSenate ? store.senate : store.commons) : store.votes(in: place, previous: before)
    }

    var body: some View {
        StackRoot(embedded: embedded) {
            Group {
                if let data {
                    #if DEBUG
                    // `-debug.votesPage house|vote|mp` (or `senate`, `senatehouse|senatevote|senatemp`) opens that page directly (for screenshots).
                    switch UserDefaults.standard.string(forKey: "debug.votesPage") {
                    case "house", "senatehouse": HouseTodayView(data: data)
                    case "vote", "senatevote":
                        if let v = data.votes.first(where: { data.lists(for: $0)?.r != nil && $0.bill != nil }) ?? data.votes.last,
                           let l = data.lists(for: v) { VoteDetailView(vote: v, lists: l, data: data) }
                    case "mp", "senatemp":
                        if let i = data.lists.values.compactMap({ $0.r?.first }).first ?? data.people.indices.first { MemberProfileView(person: data.people[i], data: data) }
                    default: list(data)
                    }
                    #else
                    list(data)
                    #endif
                } else {
                    ContentUnavailableView("Votes aren't available", systemImage: "building.columns",
                                           description: Text("The voting data couldn't be loaded."))
                }
            }
            .navigationTitle(isFixed && place != .federal ? place.label : "Votes")
            .onAppear(perform: pickPeriod)
            .navigationBarTitleDisplayMode(.inline)
            .onChange(of: place) { search = ""; before = false; pickPeriod() }
        }
    }

    /// Straight after an election there may be nothing to show but the last legislature's votes.
    private func pickPeriod() {
        if place != .federal, store.votes(in: place)?.votes.isEmpty == true, store.votes(in: place, previous: true) != nil { before = true }
    }

    /// Which votes the list holds.
    private func span(_ data: CommonsData) -> String {
        let years = store.elections(for: data.jurisdiction).map { String($0.year) }
        let election = (data.isPrevious ? years.dropLast() : years[...]).last ?? ""
        let what = data.province == nil ? "Every recorded vote" : data.votes.count >= 150 ? "The newest \(data.votes.count) recorded votes" : "Recorded votes"
        // A province's votes can run over several sessions, so name only its legislature.
        let when = data.province == nil || data.isPrevious ? data.sessionLabel : "\(CommonsData.ordinal(data.parliament)) Legislature"
        return "\(what) in the \(data.chamberName) \(data.isPrevious ? "in the last session before the \(years.last ?? "") election" : "since the \(election) election") (\(when))."
    }

    private func votes(_ data: CommonsData) -> [HouseVote] {
        data.votes.filter { v in
            (!lawsOnly || v.voteKind.isAboutLaw)
                && (search.isEmpty || v.title.localizedCaseInsensitiveContains(search)
                    || v.subject.localizedCaseInsensitiveContains(search)
                    || (v.bill ?? "").localizedCaseInsensitiveContains(search))
        }
    }

    private func members(_ data: CommonsData) -> [MP] {
        guard search.count >= 2 else { return [] }
        return data.people.filter {
            $0.name.localizedStandardContains(search) || $0.riding.localizedStandardContains(search)
        }
    }

    private func list(_ data: CommonsData) -> some View {
        let shown = votes(data)
        let days = Dictionary(grouping: shown, by: \.date).sorted { $0.key > $1.key }
        let people = members(data)
        return List {
            if search.isEmpty, isFixed, place != .federal, let seats = ParliamentSeats(place, store: store) {
                Section {
                    NavigationLink { CurrentParliamentScreen(embedded: true, jurisdiction: place) } label: { ParliamentSummaryRow(seats: seats) }
                }
            }
            Section {
                if !isFixed, !store.votingProvinces.isEmpty {
                    Picker("Legislature", selection: $place) {
                        Text("Parliament of Canada").tag(Jurisdiction.federal)
                        ForEach(store.votingProvinces) { Text($0.label).tag($0) }
                    }
                }
                if place == .federal {
                    Picker("Chamber", selection: $showSenate) {
                        Text("House of Commons").tag(false)
                        Text("Senate").tag(true)
                    }
                    .pickerStyle(.segmented)
                } else if store.votes(in: place, previous: true) != nil {
                    Picker("Period", selection: $before) {
                        Text("Since the election").tag(false)
                        Text("Before it").tag(true)
                    }
                    .pickerStyle(.segmented)
                }
            }
            if search.isEmpty {
                Section {
                    NavigationLink { HouseTodayView(data: data) } label: { HouseTodayRow(data: data) }
                    Toggle("Votes on laws only", isOn: $lawsOnly)
                    LawGuideButton(title: "How voting works")
                } footer: {
                    Text("\(span(data)) \"Passed\" means that one question was agreed to that day, not that something became law. Tap a vote for what it meant and how far its bill has got.")
                }
            }
            if !people.isEmpty {
                Section(data.isSenate ? "Senators" : data.province == nil ? "Members of Parliament" : "Members") {
                    ForEach(people.prefix(12)) { person in
                        NavigationLink { MemberProfileView(person: person, data: data) } label: { MemberRow(person: person) }
                    }
                }
            }
            if days.isEmpty && people.isEmpty {
                Text(data.votes.isEmpty ? "No recorded votes yet. They'll appear here once the \(data.chamberShort) holds one." : "No votes match.")
                    .foregroundStyle(.secondary)
            }
            ForEach(days, id: \.key) { day, list in
                Section(list[0].displayDate) {
                    ForEach(list) { vote in
                        if let lists = data.lists(for: vote) {
                            NavigationLink { VoteDetailView(vote: vote, lists: lists, data: data) } label: {
                                HouseVoteRow(vote: vote, lists: lists, bill: data.bill(for: vote))
                            }
                        } else {
                            HouseVoteRow(vote: vote, lists: nil, bill: data.bill(for: vote))
                        }
                    }
                }
            }
            Section {
            } footer: {
                Text("From \(data.source), as published on \(CommonsData.displayDate(data.fetched)).\(data.province == nil ? " A bill's progress comes from LEGISinfo." : "")\(data.province == nil ? "" : " Most decisions are made by voice, without names, and aren't here.")\(data.note.map { " " + $0 } ?? "")\(data.isSenate ? " Most Senate decisions are made by voice, so there are far fewer recorded votes than in the House." : "")")
            }
        }
        .listStyle(.insetGrouped)
        .searchable(text: $search, prompt: data.isSenate ? "Search votes, bills or senators" : "Search votes, bills or \(data.memberWord)s")
        #if DEBUG
        .task { await EconomyDebug.run() }
        #endif
    }
}

/// One vote: title, kind and result, its bill's progress, and how the biggest parties voted.
struct HouseVoteRow: View {
    let vote: HouseVote
    let lists: VoteLists?
    var bill: Bill? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(vote.title).font(.subheadline.weight(.medium)).lineLimit(3)
            HStack(spacing: 5) {
                Image(systemName: vote.voteKind.symbol)
                Text(vote.voteKind.label)
            }
            .font(.caption.weight(.medium)).foregroundStyle(.secondary)
            HStack(spacing: 6) {
                ResultChip(vote: vote)
                Text("\(vote.yeas)–\(vote.nays)").font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                if let ab = vote.abstained, ab > 0 {
                    Text("\(ab) abstained").font(.caption).foregroundStyle(.secondary)
                }
                if bill?.isLaw == true {
                    HStack(spacing: 3) {
                        Image(systemName: "checkmark.seal.fill")
                        Text("Now law")
                    }
                    .font(.caption.weight(.semibold)).foregroundStyle(.green)
                }
            }
            if let bill { BillProgressBar(bill: bill).padding(.top, 2) }
            if let lists {
                HStack(spacing: 10) {
                    ForEach(lists.p.prefix(4)) { t in
                        HStack(spacing: 3) {
                            Circle().fill(t.partyValue.color).frame(width: 7, height: 7)
                            Text("\(t.partyValue == .OTH ? t.displayName : t.partyValue.shortName) \(t.position)")
                                .font(.caption2).foregroundStyle(.secondary).lineLimit(1)
                        }
                    }
                }
            }
        }
        .padding(.vertical, 2)
    }
}

/// "Passed" in green, "Didn't pass" in red.
struct ResultChip: View {
    let vote: HouseVote
    var body: some View {
        let color: Color = vote.passed ? .green : vote.isTie ? .orange : .red
        Text(vote.resultLabel)
            .font(.caption2.weight(.bold))
            .padding(.horizontal, 6).padding(.vertical, 2)
            .background(color.opacity(0.2), in: .capsule)
            .foregroundStyle(color)
    }
}

/// An MP in a list: photo or initials, name, riding and party.
struct MemberRow: View {
    let person: MP
    var body: some View {
        HStack(spacing: 12) {
            MemberAvatar(name: person.name, party: person.partyValue)
            VStack(alignment: .leading, spacing: 1) {
                Text(person.name).font(.subheadline)
                Text("\(person.riding) · \(person.partyValue == .OTH ? person.partyName : person.partyValue.shortName)")
                    .font(.caption).foregroundStyle(.secondary).lineLimit(1)
            }
        }
    }
}

// MARK: - The House today

/// Entry at the top of Votes: "The House today · Liberal 176 of 343".
struct HouseTodayRow: View {
    let data: CommonsData
    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: "building.columns.fill")
                .font(.title3).foregroundStyle(.white)
                .frame(width: 40, height: 40)
                .background(Color.indigo.gradient, in: .rect(cornerRadius: 10))
            VStack(alignment: .leading, spacing: 2) {
                Text(data.isPrevious ? "The \(data.chamberShort) then" : "The \(data.chamberShort) today").font(.headline)
                Text(HouseTodayView.headline(data)).font(.caption).foregroundStyle(.secondary)
            }
        }
        .padding(.vertical, 4)
    }
}

/// Who sits in the House of Commons (or the Senate) now: seats by party or group, and every member.
struct HouseTodayView: View {
    let data: CommonsData
    @State private var expanded: Set<String> = []
    @State private var search = ""

    /// "Liberal majority: 176 of 343 seats" or "Liberal minority: 169 of 343 seats".
    static func headline(_ data: CommonsData) -> String {
        guard let lead = data.standings.max(by: { $0.seats < $1.seats }) else { return "" }
        if data.isSenate { return "\(data.people.count) senators, \(data.vacant) \(data.vacant == 1 ? "seat" : "seats") vacant" }
        return "\(lead.label) \(lead.seats >= data.majority ? "majority" : "minority"): \(lead.seats) of \(data.seats) seats"
    }

    var body: some View {
        List {
            Section {
                VStack(alignment: .leading, spacing: 8) {
                    Text(Self.headline(data)).font(.headline)
                    StandingsBar(data: data)
                }
                .padding(.vertical, 4)
                ForEach(data.standings) { s in
                    HStack {
                        Circle().fill(s.partyValue.color).frame(width: 10, height: 10)
                        Text(s.label).font(.subheadline)
                        Spacer()
                        Text("\(s.seats)").font(.subheadline.monospacedDigit().weight(.semibold))
                    }
                }
                if data.vacant > 0 {
                    HStack {
                        Circle().strokeBorder(.secondary).frame(width: 10, height: 10)
                        Text("Vacant").font(.subheadline)
                        Spacer()
                        Text("\(data.vacant)").font(.subheadline.monospacedDigit().weight(.semibold))
                    }
                }
            } header: {
                Text(data.isSenate ? "Seats by group" : "Seats by party")
            } footer: {
                Text(data.isSenate ? "Senators are appointed by the Governor General on the prime minister's advice, and sit until they turn 75. Most belong to a group rather than a party's caucus, and groups don't tell their members how to vote. Only the Conservatives sit as a party." : "\(data.majority) seats is a majority. \(data.isPrevious ? "These are the numbers when that legislature ended" : "These are today's numbers"), so they include by-elections and \(data.memberWord)s who changed party after being elected. The Speaker is counted with their party but votes only to break a tie.")
            }

            Section {
                ForEach(data.standings) { s in
                    DisclosureGroup(isExpanded: binding(s.id)) {
                        ForEach(people(in: s)) { person in
                            NavigationLink { MemberProfileView(person: person, data: data) } label: { MemberRow(person: person) }
                        }
                    } label: {
                        HStack {
                            Circle().fill(s.partyValue.color).frame(width: 10, height: 10)
                            Text(s.label).font(.subheadline.weight(.semibold))
                            Spacer()
                            Text("\(people(in: s).count)").font(.subheadline.monospacedDigit()).foregroundStyle(.secondary)
                        }
                    }
                }
            } header: {
                Text("Members")
            } footer: {
                Text("From \(data.source), as published on \(CommonsData.displayDate(data.fetched)).")
            }
        }
        .listStyle(.insetGrouped)
        .searchable(text: $search, prompt: data.isSenate ? "Search senators or provinces" : "Search \(data.memberWord)s or ridings")
        .navigationTitle(data.isPrevious ? "The \(data.chamberShort) before the election" : "The \(data.chamberShort) today")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func people(in s: CommonsData.Standing) -> [MP] {
        data.people.filter { p in
            p.party == s.party && (s.partyValue != .OTH || p.partyName == s.name)
                && (search.isEmpty || p.name.localizedStandardContains(search) || p.riding.localizedStandardContains(search))
        }
    }

    /// Open while searching, so matches show without tapping each party.
    private func binding(_ id: String) -> Binding<Bool> {
        Binding(get: { !search.isEmpty || expanded.contains(id) },
                set: { if $0 { expanded.insert(id) } else { expanded.remove(id) } })
    }
}

/// Today's seats as one bar, left to right across the political benches, with the halfway line.
struct StandingsBar: View {
    let data: CommonsData
    var body: some View {
        let groups = data.standings.sorted { $0.partyValue.benchOrder < $1.partyValue.benchOrder }
        let total = max(data.seats, 1)
        VStack(alignment: .leading, spacing: 4) {
            GeometryReader { geo in
                let w = { (n: Int) in max(geo.size.width * Double(n) / Double(total) - 1, 1) }
                HStack(spacing: 1) {
                    ForEach(groups) { s in s.partyValue.color.frame(width: w(s.seats)) }
                    if data.vacant > 0 { Color.secondary.opacity(0.25) }
                }
                .clipShape(.rect(cornerRadius: 4))
                .overlay {
                    // The halfway line: a party whose block crosses it has a majority.
                    Rectangle().fill(.primary).frame(width: 2, height: 30)
                }
            }
            .frame(height: 22)
            Text(data.isSenate ? "\(data.majority) is half the Senate's \(data.seats) seats, plus one" : "\(data.majority) seats needed for a majority").font(.caption).foregroundStyle(.secondary)
                .frame(maxWidth: .infinity)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(data.standings.map { "\($0.label) \($0.seats)" }.joined(separator: ", "))
    }
}
