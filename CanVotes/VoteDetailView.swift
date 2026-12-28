import SwiftUI

/// One vote in the House of Commons or the Senate: the result, what kind of vote it was, its bill's progress,
/// who voted against their own party, and every party's Yes/No with its members listed.
struct VoteDetailView: View {
    let vote: HouseVote
    let lists: VoteLists
    let data: CommonsData
    @State private var expanded: Set<String> = []
    /// The motion's words start at six lines: some run to pages.
    @State private var showFullText = false

    @Environment(DataStore.self) private var store

    private var bill: Bill? { data.bill(for: vote) }
    /// A member's record always comes from the session in progress, also when this vote is from an older one.
    private var profileData: CommonsData { data.province != nil ? data : (data.isSenate ? store.senate : store.commons) ?? data }

    /// The question for Ask AI, with this vote's result, how each party voted and the bill's progress.
    private var askPrompt: AskAIPrompt {
        var facts = ["Vote: \(vote.subject)", "Date: \(vote.displayDate), \(data.chamberName)\(data.province == nil ? " of Canada" : "")",
                     "Result: \(vote.resultLabel.lowercased()), \(vote.yeas) Yes to \(vote.nays) No",
                     "Kind of vote: \(vote.voteKind.label)"]
        if !vote.mover.isEmpty { facts.append("Moved by \(vote.moverLabel)") }
        facts += lists.p.prefix(8).map { "\($0.displayName): \($0.a) Yes, \($0.n) No" }
        if let bill { facts.append("Bill \(bill.id) (\(bill.type)): \(bill.summary)") }
        if let text = vote.text { facts.append("Motion: \(text.prefix(500))") }
        return AskAIPrompt(question: "Explain this vote: what it was about, why \(data.isSenate ? "senators" : "each party") voted the way they did, and what happens next.",
                           context: facts, source: data.source)
    }

    var body: some View {
        ScrollViewReader { proxy in
            content
                #if DEBUG
                // `-debug.scrollToParties YES` jumps to the party tallies (for screenshots).
                .task {
                    guard UserDefaults.standard.bool(forKey: "debug.scrollToParties") else { return await EconomyDebug.run() }
                    try? await Task.sleep(for: .seconds(1))
                    proxy.scrollTo("parties", anchor: .center)
                }
                #endif
        }
    }

    private var content: some View {
        List {
            Section {
                VStack(alignment: .leading, spacing: 8) {
                    Text(vote.title).font(.title3.bold()).fixedSize(horizontal: false, vertical: true)
                    Text(data.isSenate || data.province != nil ? "\(vote.displayDate) · \(data.chamberName)" : "\(vote.displayDate) · House of Commons · Vote No. \(vote.n)")
                        .font(.subheadline).foregroundStyle(.secondary)
                    if !vote.mover.isEmpty {
                        Text("Moved by \(vote.moverLabel)").font(.subheadline)
                    }
                    ResultBar(vote: vote, member: data.memberWord).padding(.top, 4)
                }
                .padding(.vertical, 4)
            }

            Section {
                AskAIRow(prompt: askPrompt, subtitle: "What this vote was about and why \(data.isSenate ? "senators" : "each party") voted the way they did")
            }

            Section {
                VStack(alignment: .leading, spacing: 6) {
                    Label(vote.voteKind.label, systemImage: vote.voteKind.symbol).font(.subheadline.weight(.semibold))
                    Text(vote.voteKind.yesMeans(in: data)).font(.subheadline).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.vertical, 2)
                LawGuideButton(title: "How a law is made")
            } header: {
                Text("What this vote was")
            }

            if let bill { BillStatusSection(bill: bill) }

            Section("The question") {
                VStack(alignment: .leading, spacing: 6) {
                    Text(vote.subject).font(.subheadline).fixedSize(horizontal: false, vertical: true)
                    if let text = vote.text {
                        Text(text).font(.subheadline).foregroundStyle(.secondary)
                            .lineLimit(showFullText ? nil : 6)
                            .fixedSize(horizontal: false, vertical: true)
                        if text.count > 300 {
                            Button(showFullText ? "Show less" : "Show more") {
                                withAnimation { showFullText.toggle() }
                            }
                            .font(.subheadline)
                            .buttonStyle(.borderless)
                        }
                    }
                }
            }

            if !rebels.isEmpty || !(lists.x ?? []).isEmpty {
                Section {
                    ForEach(rebels, id: \.self) { i in memberRow(i, rebel: true) }
                    ForEach(Array((lists.x ?? []).enumerated()), id: \.offset) { _, row in formerRow(row) }
                } header: {
                    Text("Voted against \(data.isSenate ? "most of their group" : "their party")")
                } footer: {
                    Text(data.isSenate ? "Senators who voted the other way from most of their own group. Groups don't tell their members how to vote, so this is not breaking ranks. Where a group split more evenly than three to one, nobody is listed."
                         : "\(data.memberWord)s who voted the other way from most of their own party. Where a party split more evenly than three to one it was in effect a free vote, so nobody is listed.")
                }
            }

            Section {
                ForEach(lists.p) { tally in
                    DisclosureGroup(isExpanded: binding(tally.id)) {
                        let members = members(of: tally)
                        ForEach(members, id: \.self) { i in memberRow(i, rebel: rebels.contains(i)) }
                        let former = tally.a + tally.n + tally.p + (tally.ab ?? 0) - members.count
                        if former > 0 {
                            Text("\(former) \(data.memberWord)\(former == 1 ? "" : "s") who voted with this \(data.groupWord) then aren't listed: they have since left the \(data.chamberShort) or changed \(data.groupWord).")
                                .font(.caption).foregroundStyle(.secondary)
                        }
                    } label: {
                        HStack {
                            Circle().fill(tally.partyValue.color).frame(width: 10, height: 10)
                            Text(tally.displayName).font(.subheadline.weight(.semibold))
                            Spacer()
                            Text("\(tally.a) Yes").foregroundStyle(tally.a > 0 ? .green : .secondary)
                            Text("–").foregroundStyle(.secondary)
                            Text("\(tally.n) No").foregroundStyle(tally.n > 0 ? .red : .secondary)
                        }
                        .font(.subheadline.monospacedDigit())
                    }
                }
            } header: {
                Text("How each \(data.groupWord) voted").id("parties")
            } footer: {
                Text("\(data.isSenate ? "Group" : "Party") at the time of the vote. Tap a \(data.groupWord) to see its members; tap a member for their voting record.\((vote.abstained ?? 0) > 0 ? " \(vote.abstained ?? 0) abstained." : "")\(vote.paired > 0 ? " \(vote.paired) paired \(data.memberWord)s agreed not to vote and aren't counted." : "")")
            }

            Section {
                if let url = vote.url(parliament: data.parliament, session: data.session) {
                    Link(destination: url) { Label("See this vote on \(data.siteName)", systemImage: "arrow.up.right.square") }
                }
                if let j = vote.journals, let url = URL(string: j) {
                    Link(destination: url) { Label("Read the official record (Journals)", systemImage: "book") }
                }
            } footer: {
                Text("From \(data.source).")
            }
            WatchVoteSection(vote: vote, data: data)
        }
        .listStyle(.insetGrouped)
        .navigationTitle(vote.displayDate)
        .navigationBarTitleDisplayMode(.inline)
    }

    private var rebels: [Int] { (lists.r ?? []).filter { $0 < data.people.count } }

    /// Sitting MPs in this party's tally who are still in that party, Yes voters first.
    private func members(of tally: VoteLists.Tally) -> [Int] {
        (lists.a + lists.n + (lists.ab ?? []) + (lists.pr ?? [])).filter { i in
            guard i < data.people.count else { return false }
            let p = data.people[i]
            return p.party == tally.party && (tally.name.isEmpty || p.partyName == tally.name)
        }
    }

    private func memberRow(_ i: Int, rebel: Bool) -> some View {
        let person = data.people[i]
        return NavigationLink { MemberProfileView(person: person, data: profileData) } label: {
            HStack(spacing: 12) {
                MemberAvatar(name: person.name, party: person.partyValue)
                VStack(alignment: .leading, spacing: 1) {
                    Text(person.name).font(.subheadline)
                    Text(person.roleLine).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer()
                VoteChip(cast: lists.cast(i), rebel: rebel)
            }
        }
    }

    private func formerRow(_ row: [String]) -> some View {
        let name = row.count > 0 ? row[0] : ""
        let party = Party(rawValue: row.count > 1 ? row[1] : "") ?? .OTH
        let partyName = row.count > 2 ? row[2] : ""
        let riding = row.count > 3 ? row[3] : ""
        return HStack(spacing: 12) {
            MemberAvatar(name: name, party: party)
            VStack(alignment: .leading, spacing: 1) {
                Text(name).font(.subheadline)
                Text("\(partyName) · \(riding) · no longer \(data.province != nil ? "a member" : data.isSenate ? "a senator" : "an MP")").font(.caption).foregroundStyle(.secondary).lineLimit(1)
            }
            Spacer()
            VoteChip(cast: row.count > 4 && row[4] == "a" ? .yes : .no, rebel: true)
        }
    }

    private func binding(_ id: String) -> Binding<Bool> {
        Binding(get: { expanded.contains(id) },
                set: { if $0 { expanded.insert(id) } else { expanded.remove(id) } })
    }
}

/// "Yes" or "No", filled in when the member voted against their party; grey for paired or absent.
struct VoteChip: View {
    let cast: VoteLists.Cast
    var rebel = false
    var body: some View {
        let (label, color): (String, Color) = switch cast {
        case .yes: ("Yes", .green)
        case .no: ("No", .red)
        case .paired: ("Paired", .gray)
        case .abstained: ("Abstained", .orange)
        case .absent: ("Didn't vote", .gray)
        }
        Text(label)
            .font(.caption.weight(.bold))
            .padding(.horizontal, 10).padding(.vertical, 4)
            .background(color.opacity(rebel ? 0.9 : 0.2), in: .capsule)
            .foregroundStyle(rebel ? .white : color)
            .accessibilityLabel(rebel ? "Voted \(label.lowercased()), against their party" : label)
    }
}

/// Yes against No for the whole chamber.
private struct ResultBar: View {
    let vote: HouseVote
    /// "senator", "MNA"
    let member: String
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            GeometryReader { geo in
                let total = max(1, vote.yeas + vote.nays)
                HStack(spacing: 2) {
                    Color.green.frame(width: geo.size.width * CGFloat(vote.yeas) / CGFloat(total))
                    Color.red
                }
                .clipShape(.capsule)
            }
            .frame(height: 12)
            HStack {
                Text("\(vote.yeas) Yes").foregroundStyle(.green)
                Spacer()
                Text(vote.resultLabel).fontWeight(.semibold)
                Spacer()
                Text("\(vote.nays) No").foregroundStyle(.red)
            }
            .font(.subheadline.monospacedDigit())
            if let ab = vote.abstained, ab > 0 {
                Text("\(ab) \(member)\(ab == 1 ? "" : "s") abstained").font(.caption).foregroundStyle(.secondary)
            }
            if vote.isTie {
                Text("On a tie the Speaker casts the deciding vote.").font(.caption).foregroundStyle(.secondary)
            }
        }
    }
}

/// Vote page: the bill, how far it has got, and whether it became law.
struct BillStatusSection: View {
    let bill: Bill
    var body: some View {
        Section {
            VStack(alignment: .leading, spacing: 6) {
                if bill.isLaw {
                    Label("Became law", systemImage: "checkmark.seal.fill")
                        .font(.subheadline.weight(.semibold)).foregroundStyle(.green)
                } else if bill.defeated {
                    Label("Defeated", systemImage: "xmark.seal.fill")
                        .font(.subheadline.weight(.semibold)).foregroundStyle(.red)
                } else {
                    Label("Not law yet", systemImage: "hourglass")
                        .font(.subheadline.weight(.semibold)).foregroundStyle(.orange)
                }
                Text("Bill \(bill.id): \(bill.name)").font(.subheadline)
                if !bill.short.isEmpty {
                    Text(bill.title).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
                Text(bill.type).font(.caption).foregroundStyle(.secondary)
                BillProgressBar(bill: bill).padding(.top, 2)
                if !bill.isLaw && !bill.defeated {
                    Text(bill.oneHouse == true ? "It becomes law only after passing third reading and receiving Royal Assent."
                                               : "It becomes law only after passing both the House and the Senate in the same words and receiving Royal Assent.")
                        .font(.caption).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(.vertical, 2)
            if let url = URL(string: bill.url) {
                Link(destination: url) { Label(bill.oneHouse == true ? "Read the bill" : "Read the bill on LEGISinfo", systemImage: "doc.text.magnifyingglass").font(.subheadline) }
            }
        } header: {
            Text("Did the bill become law?")
        } footer: {
            Text(bill.oneHouse == true ? "From the legislature's own list of bills." : "From LEGISinfo, Parliament's record of every bill.")
        }
    }
}
