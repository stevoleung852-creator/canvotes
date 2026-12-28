import SwiftUI

/// One MP or senator: who they are, how often they vote and with whom, the votes where they broke from their party,
/// their riding's result, and their recent votes.
struct MemberProfileView: View {
    @Environment(DataStore.self) private var store
    let person: MP
    let data: CommonsData

    /// How this MP voted in one vote.
    private struct Record: Identifiable {
        let vote: HouseVote
        let lists: VoteLists
        let cast: VoteLists.Cast
        let rebel: Bool
        var id: Int { vote.n }
    }

    /// Every vote since they were elected that has a member list, newest first.
    private var records: [Record] {
        guard let i = data.index(of: person) else { return [] }
        return data.votes.compactMap { vote in
            guard vote.date >= person.since, let lists = data.lists(for: vote) else { return nil }
            return Record(vote: vote, lists: lists, cast: lists.cast(i), rebel: (lists.r ?? []).contains(i))
        }
    }

    var body: some View {
        let all = records
        let voted = all.filter { $0.cast == .yes || $0.cast == .no }
        let abstained = all.count { $0.cast == .abstained }
        let paired = all.count { $0.cast == .paired }
        let rebels = all.filter(\.rebel)
        let moved = data.votes.filter { $0.moverId != 0 && $0.moverId == person.id }
        List {
            Section {
                header
                if let until = person.until {
                    LabeledContent("Appointed", value: CommonsData.displayDate(person.since)).font(.subheadline)
                    if let pm = person.advice, !pm.isEmpty {
                        LabeledContent("On the advice of", value: pm).font(.subheadline)
                    }
                    LabeledContent("Must retire by", value: CommonsData.displayDate(until)).font(.subheadline)
                }
            }

            if !all.isEmpty {
                Section {
                    AskAIRow(prompt: askPrompt(all, voted: voted.count, rebels: rebels),
                             subtitle: "A plain-English summary of this \(data.memberWord)'s voting record")
                }

                Section {
                    stat("Took part in", "\(voted.count + abstained) of \(all.count) votes", share: Double(voted.count + abstained) / Double(all.count))
                    if !voted.isEmpty {
                        stat("Voted with most of their \(data.groupWord)", "\(voted.count - rebels.count) of \(voted.count)",
                             share: Double(voted.count - rebels.count) / Double(voted.count))
                    }
                    if abstained > 0 {
                        LabeledContent("Abstained", value: "\(abstained) \(abstained == 1 ? "vote" : "votes")").font(.subheadline)
                    }
                    if paired > 0 {
                        LabeledContent("Paired", value: "\(paired) \(paired == 1 ? "vote" : "votes")").font(.subheadline)
                    }
                } header: {
                    Text("Voting record")
                } footer: {
                    Text(data.isSenate ? "Recorded votes this session since they were appointed. Senators aren't told how to vote by their group, and they miss votes for many reasons, such as committee travel." : "Recorded votes since \(CommonsData.displayDate(countedFrom)). Missing a vote isn't always absence without reason: ministers travel\(data.province == nil ? ", MPs can be paired with one on the other side," : "") and the Speaker doesn't vote.")
                }
            }

            if !rebels.isEmpty {
                Section {
                    ForEach(rebels) { r in voteLink(r) }
                } header: {
                    Text("Voted against \(data.isSenate ? "most of their group" : "their party")")
                } footer: {
                    Text("Votes where they went the other way from most \(data.isSenate ? "of the \(person.partyLabel)" : "\(person.partyLabel) \(data.memberWord)s").")
                }
            }

            if !data.isSenate, let (seat, election) = seat() {
                Section("\(election.title) result") {
                    NavigationLink { SeatDetailView(seat: seat, election: election) } label: {
                        VStack(alignment: .leading, spacing: 3) {
                            Text(seat.name).font(.subheadline.weight(.semibold))
                            if let mine = seat.candidates.first(where: { $0.elected == true }) {
                                Text("\(mine.name) · \(mine.pct, specifier: "%.1f")% · \(mine.votes.formatted()) votes")
                                    .font(.caption).foregroundStyle(.secondary)
                            }
                            if let m = seat.margin {
                                Text("Won by \(m, specifier: "%.1f") points").font(.caption).foregroundStyle(.secondary)
                            }
                        }
                    }
                }
            }

            if !all.isEmpty {
                Section {
                    ForEach(all.prefix(20)) { r in voteLink(r) }
                } header: {
                    Text("Recent votes")
                } footer: {
                    Text("Their latest 20 recorded votes. Tap one to see how everyone voted.")
                }
            }

            let quotes = data.isSenate || data.province != nil ? [] : store.speeches?.by(person.name) ?? []
            if !quotes.isEmpty {
                Section {
                    ForEach(quotes.prefix(8)) { SpeechRow(speech: $0, showsName: false) }
                } header: {
                    Text("In Parliament")
                } footer: {
                    Text("Quotes from their speeches on the app's policies, word for word from Hansard, the official record.")
                }
            }

            if !moved.isEmpty {
                Section("Votes they brought on") {
                    ForEach(moved.prefix(15)) { vote in
                        if let lists = data.lists(for: vote) {
                            NavigationLink { VoteDetailView(vote: vote, lists: lists, data: data) } label: { movedLabel(vote) }
                        } else {
                            movedLabel(vote)
                        }
                    }
                }
            }

            Section {
                if let url = data.profileURL(person) {
                    Link(destination: url) { Label("Profile on \(data.siteName)", systemImage: "arrow.up.right.square") }
                }
            } footer: {
                Text("From \(data.source). Sitting \(data.memberWord)s only. Photos from Wikimedia Commons: touch and hold a photo for its credit.")
            }
        }
        .listStyle(.insetGrouped)
        .navigationTitle(person.name)
        .navigationBarTitleDisplayMode(.inline)
    }

    private var header: some View {
        HStack(spacing: 14) {
            MemberAvatar(name: person.name, party: person.partyValue, size: 64)
            VStack(alignment: .leading, spacing: 3) {
                Text(person.honorific.isEmpty ? person.name : "\(person.honorific) \(person.name)").font(.title3.bold())
                HStack(spacing: 6) {
                    Circle().fill(person.partyValue.color).frame(width: 9, height: 9)
                    Text(person.partyLabel).font(.subheadline)
                }
                Text(person.isSenator && person.riding == person.province ? person.roleLine : "\(data.role(of: person)), \(person.province)").font(.subheadline).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.vertical, 4)
    }

    /// Their first day, or the first vote the app has: for a province that can be only the latest session or 150 votes.
    private var countedFrom: String {
        data.province == nil ? person.since : max(person.since, data.votes.map(\.date).min() ?? person.since)
    }

    private func stat(_ title: String, _ value: String, share: Double) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack {
                Text(title).font(.subheadline)
                Spacer()
                // 100% and 0% only when it's every vote or none: 249 of 250 is 99%.
                Text("\(share <= 0 || share >= 1 ? Int(share * 100) : min(99, max(1, Int((share * 100).rounded()))))%")
                    .font(.subheadline.weight(.semibold).monospacedDigit())
            }
            ProgressView(value: min(max(share, 0), 1)).tint(person.partyValue.color)
            Text(value).font(.caption).foregroundStyle(.secondary)
        }
        .padding(.vertical, 2)
    }

    private func voteLink(_ r: Record) -> some View {
        NavigationLink { VoteDetailView(vote: r.vote, lists: r.lists, data: data) } label: {
            HStack(spacing: 10) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(r.vote.title).font(.subheadline).lineLimit(2)
                    Text("\(r.vote.displayDate) · \(r.vote.resultLabel)").font(.caption).foregroundStyle(.secondary)
                    if r.rebel {
                        Text(data.isSenate ? "Against most of their group" : "Against most \(person.partyLabel) \(data.memberWord)s").font(.caption.weight(.semibold)).foregroundStyle(.orange)
                    }
                }
                Spacer()
                VoteChip(cast: r.cast, rebel: r.rebel)
            }
        }
    }

    private func movedLabel(_ vote: HouseVote) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(vote.title).font(.subheadline).lineLimit(2)
            HStack(spacing: 6) {
                ResultChip(vote: vote)
                Text(vote.displayDate).font(.caption).foregroundStyle(.secondary)
            }
        }
    }

    private func askPrompt(_ all: [Record], voted: Int, rebels: [Record]) -> AskAIPrompt {
        var facts = ["\(person.name), \(person.partyLabel), \(data.role(of: person)), \(person.province)",
                     "Took part in \(voted) of \(all.count) recorded votes since \(CommonsData.displayDate(countedFrom))",
                     "Voted against most of their \(data.groupWord) \(rebels.count) times"]
        facts += rebels.prefix(6).map { "Against party: \($0.cast == .yes ? "Yes" : "No") on \($0.vote.title) (\($0.vote.displayDate))" }
        facts += all.filter { $0.cast == .yes || $0.cast == .no }.prefix(12).map {
            "\($0.cast == .yes ? "Yes" : "No"): \($0.vote.title) (\($0.vote.displayDate), \($0.vote.resultLabel.lowercased()))"
        }
        return AskAIPrompt(question: "Summarise how \(person.name) has voted in the \(data.chamberName).",
                           context: facts, source: data.source)
    }

    /// Their riding at the general election that chose this Parliament or legislature.
    private func seat() -> (Seat, Election)? {
        guard let info = (data.isPrevious ? store.elections(for: data.jurisdiction).dropLast() : store.elections(for: data.jurisdiction)[...]).last, let election = store.election(info.id),
              let seat = election.seats.first(where: { $0.name == person.electionRiding }) else { return nil }
        return (seat, election)
    }
}

// MARK: - Search from Home

/// MPs, senators and provincial and territorial members whose name or riding matches.
struct MemberSearchResults: View {
    @Environment(DataStore.self) private var store
    let search: String

    /// Names first ("Oakville" the riding comes after anybody called Oakville).
    private func matches(_ data: CommonsData?) -> [MP] {
        (data?.people ?? []).filter { $0.name.localizedStandardContains(search) || $0.riding.localizedStandardContains(search) }
            .sorted { a, b in
                let an = a.name.localizedStandardContains(search), bn = b.name.localizedStandardContains(search)
                return an == bn ? a.name.localizedStandardCompare(b.name) == .orderedAscending : an
            }
    }

    private var provincial: [(Jurisdiction, Chamber.Member)] {
        let all = Jurisdiction.allCases.flatMap { j in (store.chambers[j.rawValue]?.members ?? []).map { (j, $0) } }
        return all.filter { $0.1.name.localizedStandardContains(search) }
            + all.filter { !$0.1.name.localizedStandardContains(search) && ($0.1.riding ?? "").localizedStandardContains(search) }
    }

    var body: some View {
        let mps = matches(store.commons), senators = matches(store.senate), others = provincial
        List {
            if mps.isEmpty && senators.isEmpty && others.isEmpty {
                Text("No current member matches “\(search)”.").foregroundStyle(.secondary)
            }
            if !mps.isEmpty, let data = store.commons { section("House of Commons", mps, data) }
            if !senators.isEmpty, let data = store.senate { section("Senate", senators, data) }
            if !others.isEmpty {
                Section("Provinces and territories") {
                    ForEach(Array(others.prefix(60).enumerated()), id: \.offset) { _, item in
                        NavigationLink {
                            CurrentParliamentScreen(embedded: true, jurisdiction: item.0)
                        } label: {
                            row(item.1.name, item.1.partyValue, "\(item.1.riding.map { "\($0), " } ?? "")\(item.0.label) · \(item.1.label)")
                        }
                    }
                }
            }
        }
        .listStyle(.insetGrouped)
    }

    private func section(_ title: String, _ people: [MP], _ data: CommonsData) -> some View {
        Section(title) {
            ForEach(people) { p in
                NavigationLink { MemberProfileView(person: p, data: data) } label: {
                    row(p.name, p.partyValue, "\(p.riding) · \(p.partyLabel)")
                }
            }
        }
    }

    private func row(_ name: String, _ party: Party, _ detail: String) -> some View {
        HStack(spacing: 12) {
            MemberAvatar(name: name, party: party)
            VStack(alignment: .leading, spacing: 1) {
                Text(name).font(.subheadline)
                Text(detail).font(.caption).foregroundStyle(.secondary).lineLimit(2)
            }
        }
        .accessibilityElement(children: .combine)
    }
}
