import SwiftUI

// MARK: - Data (built by tools/build_policies.py from House of Commons Open Data)

/// Policies the person has marked as read, kept on this device ("12,45,301").
enum ReadPolicies {
    static let key = "policies.read"
    static func ids(_ raw: String) -> Set<Int> { Set(raw.split(separator: ",").compactMap { Int($0) }) }
    static func toggle(_ id: Int, in raw: String) -> String {
        var s = ids(raw)
        if s.contains(id) { s.remove(id) } else { s.insert(id) }
        return s.sorted().map(String.init).joined(separator: ",")
    }
}

/// House votes grouped by the policy they were for or against. The grouping is this app's own (tools/data/policies.json).
struct PolicyData: Codable, Sendable {
    let source: String
    let sourceURL: String
    let fetched: String
    /// The session whose votes are in commons.json ("45-1").
    let current: String
    let policies: [Policy]
    /// Votes from earlier sessions. Their lists hold person ids, not positions in `CommonsData.people`.
    let sessions: [String: Session]

    struct Session: Codable, Sendable {
        let votes: [HouseVote]
        let lists: [String: VoteLists]
        let bills: [String: Bill]
    }

    /// The vote a policy refers to, with the data its page needs. Today's members are matched by person id.
    func vote(_ ref: Policy.Ref, commons: CommonsData) -> (vote: HouseVote, lists: VoteLists, data: CommonsData)? {
        if ref.s == current {
            guard let v = commons.votes.first(where: { $0.n == ref.n }), let l = commons.lists(for: v) else { return nil }
            return (v, l, commons)
        }
        guard let s = sessions[ref.s], let v = s.votes.first(where: { $0.n == ref.n }), let l = s.lists[String(ref.n)] else { return nil }
        let place = Dictionary(uniqueKeysWithValues: commons.people.enumerated().map { ($1.id, $0) })
        let ids = { (list: [Int]) in list.compactMap { place[$0] } }
        let lists = VoteLists(a: ids(l.a), n: ids(l.n), pr: l.pr.map(ids), r: l.r.map(ids), x: l.x, p: l.p)
        let parts = ref.s.split(separator: "-").compactMap { Int($0) }
        let data = CommonsData(source: source, sourceURL: sourceURL, fetched: fetched, parliament: parts.first ?? 0,
                               session: parts.last ?? 0, seats: commons.seats, standings: commons.standings,
                               people: commons.people, votes: s.votes, lists: [String(ref.n): lists], bills: s.bills)
        return (v, lists, data)
    }
}

struct Policy: Codable, Sendable, Identifiable {
    /// One of the policy's votes, and whether a Yes supported the policy.
    struct Ref: Codable, Sendable, Identifiable {
        let s: String
        let n: Int
        let yes: Bool
        var id: String { "\(s)/\(n)" }
    }
    /// How a party's MPs voted across the policy's votes, counting everyone who sat with the party that day.
    struct Stance: Codable, Sendable, Identifiable {
        let party: String
        /// Set for groups shown under "Other".
        let name: String
        let `for`: Int
        let of: Int
        /// 0–100.
        let share: Double
        /// Rounded for display, keeping 100% and 0% for parties that really were always for or always against.
        var wholeShare: Int { share == 0 || share == 100 ? Int(share) : min(99, max(1, Int(share.rounded()))) }
        let stance: String
        var id: String { party + name }
        var partyValue: Party { Party(rawValue: party) ?? .OTH }
        var displayName: String { name.isEmpty ? partyValue.name : name }
    }
    let id: Int
    let topic: String
    let name: String
    /// Finishes the sentence "Supporters of this policy believe…".
    let description: String
    let first: String
    let last: String
    let years: [Int]
    let parties: [Stance]
    /// Sitting MPs: [person id, votes for the policy, votes cast on it].
    let members: [[Int]]
    /// Newest first.
    let votes: [Ref]
    /// Something to know about how the votes were counted.
    var note: String? = nil

    /// How today's MPs split: mostly for (60%+ of their votes), mixed, mostly against (under 40%).
    var split: (forCount: Int, mixed: Int, against: Int) {
        var f = 0, m = 0, a = 0
        for v in members where v.count == 3 && v[2] > 0 {
            let share = 100 * Double(v[1]) / Double(v[2])
            if share >= 60 { f += 1 } else if share < 40 { a += 1 } else { m += 1 }
        }
        return (f, m, a)
    }
    func stance(of party: Party) -> Stance? { parties.first { $0.partyValue == party } }

    static let topicSymbols = ["Climate and energy": "leaf", "Health": "cross.case", "Crime and justice": "building.columns",
                               "Economy and taxes": "dollarsign.circle", "Work and income": "briefcase",
                               "Immigration and citizenship": "person.text.rectangle", "Media and internet": "play.rectangle",
                               "Democracy and rights": "checkmark.square", "World and defence": "globe.americas"]
}

/// Green for "for", red for "against", grey in the middle.
func agreementColor(_ a: Double) -> Color {
    switch a {
    case 60...: .green
    case ..<40: .red
    default: .gray
    }
}

// MARK: - List

enum PolicySort: String, CaseIterable, Identifiable {
    case topic, recent, alphabetical, support
    var id: String { rawValue }
    func label(_ party: Party?) -> String {
        switch self {
        case .topic: "By topic"
        case .recent: "Most recently voted on"
        case .alphabetical: "A to Z"
        case .support: "Most support from \(party?.name ?? "party")"
        }
    }
    var icon: String {
        switch self {
        case .topic: "square.grid.2x2"
        case .recent: "calendar.badge.clock"
        case .alphabetical: "textformat"
        case .support: "hand.thumbsup"
        }
    }
}

struct PoliciesScreen: View {
    var embedded = false
    @Environment(DataStore.self) private var store
    @Environment(\.horizontalSizeClass) private var sizeClass
    @State private var search = ""
    @State private var focusParty: Party?
    @State private var sort: PolicySort = .topic
    @AppStorage(ReadPolicies.key) private var readRaw = ""
    @AppStorage("policies.hideRead") private var hideRead = false
    /// The policy open in the right-hand column on wide screens.
    @State private var selected: Int?
    /// `selected` when the list of votes is open there instead of a policy.
    private static let votesSelection = -1
    /// Wide screens: goes back to the legislature tiles (narrow screens use the normal Back button).
    var onBack: (() -> Void)? = nil
    private let partyChoices: [Party] = [.LIB, .CON, .BQ, .NDP, .GRN]

    var body: some View {
        SplitRoot(embedded: embedded) {
            Group {
                if let data = store.policies, let commons = store.commons {
                    #if DEBUG
                    // `-debug.policy 21` opens that policy directly (for screenshots).
                    if embedded == false, sizeClass != .regular,
                       let p = data.policies.first(where: { $0.id == UserDefaults.standard.integer(forKey: "debug.policy") }) {
                        NavigationStack { PolicyDetailView(policy: p, data: data, commons: commons) }
                    } else {
                        list(data, commons)
                    }
                    #else
                    list(data, commons)
                    #endif
                } else if !store.policiesLoaded {
                    ProgressView("Loading voting records…")
                } else {
                    ContentUnavailableView("No voting records", systemImage: "checklist",
                                           description: Text("The policy data couldn't be loaded."))
                }
            }
            .navigationTitle("Federal")
            .navigationBarTitleDisplayMode(.inline)
            .onChange(of: focusParty) { _, p in if p == nil && sort == .support { sort = .topic } }
            .navigationSplitViewColumnWidth(min: 360, ideal: 400, max: 460)
            .toolbar {
                if let onBack {
                    ToolbarItem(placement: .topBarLeading) {
                        Button("Parliaments", systemImage: "chevron.left", action: onBack)
                    }
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Menu {
                        Picker("Sort", selection: $sort) {
                            ForEach(PolicySort.allCases.filter { $0 != .support || focusParty != nil }) { s in
                                Label(s.label(focusParty), systemImage: s.icon).tag(s)
                            }
                        }
                        Toggle("Hide policies I've read", isOn: $hideRead)
                    } label: {
                        Label("Sort", systemImage: "arrow.up.arrow.down")
                    }
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Menu {
                        Picker("Show party", selection: $focusParty) {
                            Text("No party").tag(Party?.none)
                            ForEach(partyChoices) { Text($0.name).tag(Party?.some($0)) }
                        }
                    } label: {
                        HStack(spacing: 4) {
                            if let p = focusParty { Circle().fill(p.color).frame(width: 9, height: 9) }
                            Text(focusParty?.shortName ?? "Show party").font(.subheadline.weight(.medium))
                        }
                    }
                }
            }
        } detail: {
            if let data = store.policies, let commons = store.commons, let id = selected,
               let policy = data.policies.first(where: { $0.id == id }) {
                NavigationStack { PolicyDetailView(policy: policy, data: data, commons: commons) }.id(id)
            } else if selected == Self.votesSelection {
                NavigationStack { VotesScreen(embedded: true, isFixed: true) }
            } else {
                NavigationStack { CurrentParliamentScreen(embedded: true, jurisdiction: .federal) }
            }
        }
    }

    private func list(_ data: PolicyData, _ commons: CommonsData) -> some View {
        let shown = filtered(data)
        return List {
            if search.isEmpty, focusParty == nil {
                if let seats = ParliamentSeats(.federal, store: store) {
                    Section {
                        topRow(nil) { ParliamentSummaryRow(seats: seats) } destination: {
                            CurrentParliamentScreen(embedded: true, jurisdiction: .federal)
                        }
                    }
                }
                if let newest = commons.votes.first {
                    Section {
                        topRow(Self.votesSelection) {
                            VStack(alignment: .leading, spacing: 3) {
                                Label("Latest votes", systemImage: "list.bullet.rectangle").font(.headline)
                                Text("\(commons.votes.count) in the House\(store.senate.map { ", \($0.votes.count) in the Senate" } ?? "") · newest \(newest.displayDate)")
                                    .font(.caption).foregroundStyle(.secondary)
                            }
                            .padding(.vertical, 4)
                        } destination: { VotesScreen(embedded: true, isFixed: true) }
                    }
                }
            }
            Section {
                Text(focusParty.map { "How \($0.name) MPs voted on each policy. Green means mostly for, red mostly against." }
                     ?? "What MPs have voted for and against in the House of Commons since 2016, policy by policy. Bars show how today's MPs voted: green mostly for, red mostly against, grey mixed.")
                    .font(.footnote).foregroundStyle(.secondary)
            }
            if shown.isEmpty { Text("No policies match.").foregroundStyle(.secondary) }
            if sort == .topic {
                ForEach(topics(shown), id: \.self) { topic in
                    Section {
                        ForEach(shown.filter { $0.topic == topic }) { row($0, data, commons) }
                    } header: {
                        Label(topic, systemImage: Policy.topicSymbols[topic] ?? "checklist")
                    }
                }
            } else {
                Section { ForEach(shown) { row($0, data, commons) } }
            }
            Section {
            } footer: {
                Text("Votes from \(data.source), up to \(CommonsData.displayDate(data.fetched)). Nobody sorts Canada's votes by policy officially, so the grouping is CanVotes' own: a vote is used only where its question was clearly for or against the policy.")
            }
        }
        .listStyle(.insetGrouped)
        .searchable(text: $search, prompt: "Search policies")
    }

    /// A row above the policies: opens on its own page, or in the right-hand column on wide screens.
    @ViewBuilder private func topRow(_ tag: Int?, @ViewBuilder label: () -> some View, destination: () -> some View) -> some View {
        if sizeClass == .regular && !embedded {
            Button { selected = tag } label: {
                HStack {
                    label()
                    Spacer(minLength: 0)
                    Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
                }
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .listRowBackground(selected == tag ? Color.selectedRow : nil)
        } else {
            NavigationLink { destination() } label: { label() }
        }
    }

    @ViewBuilder private func row(_ policy: Policy, _ data: PolicyData, _ commons: CommonsData) -> some View {
        let label = PolicyRow(policy: policy, focusParty: focusParty, isRead: ReadPolicies.ids(readRaw).contains(policy.id))
        if sizeClass == .regular && !embedded {
            Button { selected = policy.id } label: {
                HStack {
                    label
                    Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
                }
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .listRowBackground(selected == policy.id ? Color.selectedRow : nil)
            .accessibilityAddTraits(selected == policy.id ? .isSelected : [])
        } else {
            NavigationLink { PolicyDetailView(policy: policy, data: data, commons: commons) } label: { label }
        }
    }

    /// Topics in the order the policy file lists them.
    private func topics(_ list: [Policy]) -> [String] {
        var seen = Set<String>()
        return list.map(\.topic).filter { seen.insert($0).inserted }
    }

    private func filtered(_ data: PolicyData) -> [Policy] {
        var list = data.policies
        if !search.isEmpty {
            list = list.filter { $0.name.localizedStandardContains(search) || $0.description.localizedStandardContains(search)
                || $0.topic.localizedStandardContains(search) }
        }
        if let p = focusParty { list = list.filter { $0.stance(of: p) != nil } }
        if hideRead {
            let read = ReadPolicies.ids(readRaw)
            list = list.filter { !read.contains($0.id) }
        }
        switch sort {
        case .topic:
            let order = topics(data.policies)
            let place = Dictionary(uniqueKeysWithValues: order.enumerated().map { ($1, $0) })
            list.sort { (place[$0.topic] ?? 0, $1.last) < (place[$1.topic] ?? 0, $0.last) }
        case .recent: list.sort { ($0.last, $1.name) > ($1.last, $0.name) }
        case .alphabetical: list.sort { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
        case .support:
            if let p = focusParty { list.sort { ($0.stance(of: p)?.share ?? 0) > ($1.stance(of: p)?.share ?? 0) } }
        }
        return list
    }
}

/// One bar: green = MPs who mostly voted for, grey = mixed, red = mostly against.
struct SplitBar: View {
    let split: (forCount: Int, mixed: Int, against: Int)

    var body: some View {
        let total = max(split.forCount + split.mixed + split.against, 1)
        let f = Double(split.forCount) / Double(total), m = Double(split.mixed) / Double(total)
        let pct = { (n: Int) in Int((100 * Double(n) / Double(total)).rounded()) }
        VStack(alignment: .leading, spacing: 3) {
            GeometryReader { geo in
                HStack(spacing: 0) {
                    Rectangle().fill(.green).frame(width: geo.size.width * f)
                    Rectangle().fill(Color.gray.opacity(0.5)).frame(width: geo.size.width * m)
                    Rectangle().fill(.red)
                }
                .clipShape(.capsule)
            }
            .frame(height: 8)
            // "for" under the left end, "mixed" centred, "against" under the right end of the bar.
            ZStack {
                Text("\(pct(split.forCount))% for").foregroundStyle(.green)
                    .frame(maxWidth: .infinity, alignment: .leading)
                if pct(split.mixed) > 0 {
                    Text("\(pct(split.mixed))% mixed").foregroundStyle(.secondary)
                }
                Text("\(pct(split.against))% against").foregroundStyle(.red)
                    .frame(maxWidth: .infinity, alignment: .trailing)
            }
            .font(.caption2.weight(.medium).monospacedDigit())
            .lineLimit(1)
        }
        .padding(.top, 2)
        .accessibilityElement()
        .accessibilityLabel("Today's MPs: \(pct(split.forCount)) percent mostly for, \(pct(split.mixed)) percent mixed, \(pct(split.against)) percent mostly against")
    }
}

private struct PolicyRow: View {
    let policy: Policy
    let focusParty: Party?
    var isRead = false

    /// "3 votes, 2018–2023"
    private var voteRange: String {
        let n = policy.votes.count
        let span = policy.years.first == policy.years.last ? "\(policy.years.first ?? 0)" : "\(policy.years.first ?? 0)–\(policy.years.last ?? 0)"
        return "\(n) \(n == 1 ? "vote" : "votes"), \(span)"
    }

    var body: some View {
        HStack(alignment: .center, spacing: 10) {
            VStack(alignment: .leading, spacing: 3) {
                HStack(alignment: .firstTextBaseline, spacing: 5) {
                    if isRead {
                        Image(systemName: "checkmark.circle.fill").foregroundStyle(.green).font(.caption)
                            .accessibilityLabel("Read")
                    }
                    Text(policy.name).font(.subheadline.weight(.semibold)).foregroundStyle(isRead ? .secondary : .primary)
                }
                Text(voteRange).font(.caption2).foregroundStyle(.secondary)
                if let p = focusParty, let s = policy.stance(of: p) {
                    Text(s.stance).font(.caption).foregroundStyle(agreementColor(s.share))
                } else {
                    SplitBar(split: policy.split)
                }
            }
            Spacer(minLength: 0)
            if let p = focusParty, let s = policy.stance(of: p) {
                Text("\(s.wholeShare)%")
                    .font(.subheadline.monospacedDigit().weight(.semibold))
                    .foregroundStyle(agreementColor(s.share))
                    .accessibilityLabel("\(s.wholeShare) percent of its votes in favour")
            }
        }
    }
}

// MARK: - Detail

struct PolicyDetailView: View {
    @Environment(DataStore.self) private var store
    let policy: Policy
    let data: PolicyData
    let commons: CommonsData
    @State private var expanded: Set<String> = []
    @State private var showAllVotes = false
    @State private var showAssistant = false
    @AppStorage(ReadPolicies.key) private var readRaw = ""
    private var isRead: Bool { ReadPolicies.ids(readRaw).contains(policy.id) }

    /// A sitting MP and how many of the policy's votes they backed.
    private struct Member: Identifiable {
        let person: MP
        let good: Int
        let of: Int
        var id: Int { person.id }
        var share: Double { 100 * Double(good) / Double(max(of, 1)) }
    }

    var body: some View {
        List {
            Section {
                Text(policy.name).font(.title2.bold()).fixedSize(horizontal: false, vertical: true)
                Text("Supporters of this policy believe \(policy.description).").font(.subheadline)
                if let note = policy.note {
                    Label(note, systemImage: "info.circle").font(.footnote).foregroundStyle(.secondary)
                }
            }

            Section {
                Button { showAssistant = true } label: {
                    HStack(spacing: 12) {
                        Image(systemName: "sparkles")
                            .font(.title3.weight(.semibold)).foregroundStyle(.white)
                            .frame(width: 36, height: 36)
                            .background(LinearGradient(colors: [.indigo, .purple], startPoint: .topLeading, endPoint: .bottomTrailing),
                                        in: .rect(cornerRadius: 9))
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Hear each side").font(.headline).foregroundStyle(.primary)
                            Text("AI explains what each party stood for and why it voted that way")
                                .font(.caption).foregroundStyle(.secondary)
                        }
                        Spacer()
                        Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
                    }
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
            }

            Section {
                let everyone = members
                ForEach(policy.parties) { s in
                    let mine = everyone.filter { $0.person.party == s.party && (s.name.isEmpty || $0.person.partyName == s.name) }
                    if mine.isEmpty {
                        PartyStanceRow(stance: s, sitting: 0)
                    } else {
                        DisclosureGroup(isExpanded: binding(for: s.id)) {
                            ForEach(mine) { m in memberRow(m) }
                        } label: {
                            PartyStanceRow(stance: s, sitting: mine.count)
                        }
                    }
                }
                let others = everyone.filter { m in !policy.parties.contains { $0.party == m.person.party && ($0.name.isEmpty || $0.name == m.person.partyName) } }
                ForEach(others) { m in memberRow(m) }
            } header: {
                Text("How each party voted")
            } footer: {
                Text("Tap a party to see the MPs now in it who voted on this, whichever party they were in then.")
            }

            Section {
                ForEach(showAllVotes ? policy.votes : Array(policy.votes.prefix(6))) { ref in
                    if let (vote, lists, session) = data.vote(ref, commons: commons) {
                        NavigationLink { VoteDetailView(vote: vote, lists: lists, data: session) } label: {
                            PolicyVoteRow(vote: vote, supports: ref.yes)
                        }
                    }
                }
                if policy.votes.count > 6 {
                    Button(showAllVotes ? "Show fewer" : "Show all \(policy.votes.count) votes") {
                        withAnimation { showAllVotes.toggle() }
                    }
                    .font(.subheadline)
                }
            } header: {
                Text("The votes behind this")
            } footer: {
                Text("Every House vote counted here, and which side supported the policy. Tap one for the full result.")
            }

            if let speeches = store.speeches?.policies[String(policy.id)], !speeches.isEmpty {
                Section {
                    ForEach(speeches) { SpeechRow(speech: $0) }
                } header: {
                    Text("In Parliament")
                } footer: {
                    Text("One quote per party, chosen by CanVotes from its first full speeches in the debate before one of these votes. It's one MP's words, and others in the party may have spoken or voted differently. Word for word from Hansard, the official record; French is in the House's own translation. Tap one for the whole speech.")
                }
            }

            Section("What the percentage means") {
                Text("It's the share of all the votes a party's MPs cast on this policy that were **in favour** of it: 100% means they always backed it, 0% means they always voted against it. It counts everyone who sat with the party at the time, including MPs who have since left.")
                    .font(.footnote)
                Text("Absences aren't counted. Votes on a budget or on how a debate runs aren't used, because they're about more than one policy.")
                    .font(.footnote).foregroundStyle(.secondary)
            }

            Section {
                if let url = URL(string: data.sourceURL) {
                    Link(destination: url) { Label("All votes on ourcommons.ca", systemImage: "arrow.up.right.square") }
                }
            } footer: {
                Text("Votes from \(data.source). The choice of votes for each policy is CanVotes' own. Photos from Wikimedia Commons: touch and hold a photo for its credit.")
            }
        }
        .listStyle(.insetGrouped)
        .sheet(isPresented: $showAssistant) { 
            PolicyAssistantView(policy: policy, votes: policy.votes.compactMap { ref in
                data.vote(ref, commons: commons).map { ($0.vote, ref.yes) }
            }, speeches: store.speeches?.policies[String(policy.id)] ?? [])
        }
        .navigationTitle(policy.name)
        .toolbar(removing: .title)
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button { withAnimation { readRaw = ReadPolicies.toggle(policy.id, in: readRaw) } } label: {
                    Label(isRead ? "Read" : "Mark as read", systemImage: isRead ? "checkmark.circle.fill" : "checkmark.circle")
                        .labelStyle(.titleAndIcon)
                }
                .tint(isRead ? .green : nil)
                .accessibilityHint(isRead ? "Marks this policy as not read" : "Marks this policy as read")
            }
        }
        .navigationBarTitleDisplayMode(.inline)
    }

    private var members: [Member] {
        let people = Dictionary(uniqueKeysWithValues: commons.people.map { ($0.id, $0) })
        return policy.members.compactMap { v in
            guard v.count == 3, let p = people[v[0]] else { return nil }
            return Member(person: p, good: v[1], of: v[2])
        }
        .sorted { ($0.share, $1.person.last) > ($1.share, $0.person.last) }
    }

    private func binding(for id: String) -> Binding<Bool> {
        Binding(get: { expanded.contains(id) },
                set: { if $0 { expanded.insert(id) } else { expanded.remove(id) } })
    }

    private func memberRow(_ m: Member) -> some View {
        NavigationLink { MemberProfileView(person: m.person, data: commons) } label: {
            HStack(spacing: 12) {
                MemberAvatar(name: m.person.name, party: m.person.partyValue)
                VStack(alignment: .leading, spacing: 1) {
                    Text(m.person.name).font(.subheadline)
                    Text(m.person.roleLine).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer()
                Text(m.of == 1 ? (m.good == 1 ? "For" : "Against") : "For \(m.good) of \(m.of)")
                    .font(.caption.monospacedDigit().weight(.semibold))
                    .foregroundStyle(agreementColor(m.share))
            }
            .accessibilityElement(children: .combine)
        }
    }
}

private struct PartyStanceRow: View {
    let stance: Policy.Stance
    let sitting: Int
    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack {
                Circle().fill(stance.partyValue.color).frame(width: 10, height: 10)
                Text(stance.displayName).font(.subheadline.weight(.semibold))
                if sitting > 0 {
                    Text("\(sitting) \(sitting == 1 ? "MP" : "MPs") now").font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
            }
            AgreementBar(value: stance.share)
            HStack {
                Text(stance.stance).foregroundStyle(agreementColor(stance.share))
                Spacer()
                Text("\(stance.wholeShare)% in favour").monospacedDigit().foregroundStyle(.secondary)
            }
            .font(.caption)
        }
        .padding(.vertical, 2)
        .accessibilityElement(children: .combine)
    }
}

private struct AgreementBar: View {
    let value: Double
    var body: some View {
        GeometryReader { geo in
            ZStack(alignment: .leading) {
                Capsule().fill(Color.gray.opacity(0.15))
                Capsule().fill(agreementColor(value)).frame(width: max(4, geo.size.width * value / 100))
                Rectangle().fill(.secondary).frame(width: 1).offset(x: geo.size.width / 2)
            }
        }
        .frame(height: 6)
    }
}

private struct PolicyVoteRow: View {
    let vote: HouseVote
    /// True when a Yes supported the policy.
    let supports: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(vote.title).font(.subheadline).lineLimit(3)
            HStack(spacing: 6) {
                ResultChip(vote: vote)
                Text("\(vote.displayDate) · \(vote.yeas)–\(vote.nays)").font(.caption.monospacedDigit()).foregroundStyle(.secondary)
            }
            Text(supports ? "Yes was for the policy" : "No was for the policy")
                .font(.caption.weight(.medium)).foregroundStyle(supports ? .green : .orange)
            if !vote.mover.isEmpty {
                HStack(spacing: 5) {
                    Circle().fill((Party(rawValue: vote.moverParty) ?? .OTH).color).frame(width: 7, height: 7)
                    Text("Moved by \(vote.moverLabel)").font(.caption).foregroundStyle(.secondary)
                }
            }
        }
        .padding(.vertical, 2)
    }
}
