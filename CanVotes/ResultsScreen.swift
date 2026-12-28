import SwiftUI

struct ResultsScreen: View {
    @Environment(\.dynamicTypeSize) private var typeSize
    var embedded = false
    @Environment(DataStore.self) private var store
    @Environment(AppState.self) private var app
    @State private var search = ""
    @State private var regionFilter = "All"
    @Environment(\.horizontalSizeClass) private var sizeClass
    /// What's open in the right-hand column on wide screens: a seat's name, or "leaders".
    @State private var picked: String?
    private var sideBySide: Bool { sizeClass == .regular && !embedded }

    var body: some View {
        let election = app.electionID(in: store).flatMap(store.election)
        SplitRoot(embedded: embedded) {
            List {
                let leaders = store.leaders(of: app.jurisdiction)
                // While searching, show only the matching ridings.
                if search.isEmpty, let election, let shown = leaders.after(election: election.id, date: election.date, provisional: election.isProvisional) {
                    let now = leaders.last(where: \.isCurrent)
                    let isLatest = election.isProvisional || shown == now
                    Section {
                        pickable("leaders") {
                            leadersList
                        } label: {
                            CurrentLeaderRow(jurisdiction: app.jurisdiction, leader: shown,
                                             context: isLatest ? nil : "after the \(String(election.year)) election",
                                             now: isLatest ? nil : now)
                        }
                    }
                }
                if let election, search.isEmpty {
                    Section {
                        VotingGuideButton(jurisdiction: election.jurisdiction)
                        // The election's debates, in one row next to the guide (all debates are also in Watch).
                        let debates = WatchStore.shared.debates(for: election.id)
                        if !debates.isEmpty {
                            pickable("debates") {
                                ElectionDebatesView(debates: debates, title: "\(String(election.year)) debates")
                            } label: { ElectionDebatesRow(debates: debates) }
                        }
                    }
                }
                if let election, search.isEmpty {
                    Section(election.isProvisional ? "Seats leading (count in progress)" : "Seats won") {
                        // One row with tight lines (no list dividers) so the card stays short.
                        VStack(alignment: .leading, spacing: 7) {
                        SeatsBar(election: election).padding(.bottom, 4)
                        ForEach(election.summary.filter { $0.seats > 0 || $0.pct >= 1 }) { t in
                            HStack(alignment: .firstTextBaseline) {
                                Circle().fill(t.party.color).frame(width: 8, height: 8)
                                if typeSize.isAccessibilitySize {
                                    VStack(alignment: .leading) {
                                        Text(t.party.name)
                                        Text("\(seatText(t, in: election)) · \(t.pct, specifier: "%.1f")%").foregroundStyle(.secondary)
                                    }
                                } else {
                                    Text(t.party.name)
                                    Spacer()
                                    Text(seatText(t, in: election)).monospacedDigit().frame(minWidth: 70, alignment: .trailing)
                                    Text("\(t.pct, specifier: "%.1f")%").monospacedDigit()
                                        .foregroundStyle(.secondary).frame(minWidth: 56, alignment: .trailing)
                                }
                            }
                            .font(.subheadline)
                        }
                        Text(election.jurisdiction == .federal
                             ? "Percentages are each party's share of the valid votes across the country."
                             : "Percentages are each party's share of the valid votes across \(election.jurisdiction.label)."
                               + (election.source.map { " Results: \($0)." } ?? ""))
                            .font(.caption).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(.top, 2)
                        if election.isProvisional {
                            Text("Seats are leading until the returning officer validates the result.")
                                .font(.caption).foregroundStyle(.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        }
                        .padding(.vertical, 4)
                    }
                }
                if let election {
                    let matches = filteredSeats(election)
                    Section(search.isEmpty ? "\(app.jurisdiction.seatWord.capitalized)s"
                                           : "\(matches.count) \(matches.count == 1 ? "match" : "matches") for “\(search)”") {
                        if election.jurisdiction == .federal {
                            Picker("Province or territory", selection: $regionFilter) {
                                ForEach(["All"] + regions(election), id: \.self) { Text($0) }
                            }
                        }
                        if matches.isEmpty {
                            Text("No \(app.jurisdiction.seatWord)s or candidates match “\(search)”.").foregroundStyle(.secondary)
                        }
                        ForEach(matches) { seat in
                            pickable(seat.name) {
                                SeatDetailView(seat: seat, election: election)
                            } label: {
                                SeatRow(seat: seat, candidate: matchedCandidate(seat))
                            }
                        }
                    }
                }
            }
            // Card style everywhere: on iPad the sidebar style fills the selected row with solid blue.
            .listStyle(.insetGrouped)
            .searchable(text: $search, prompt: "Search \(app.jurisdiction.seatWord) or candidate")
            .safeAreaInset(edge: .top) {
                VStack(spacing: 0) {
                    YearStrip()
                    if let election { CountingBanner(election: election) }
                }
                .background(.bar)
            }
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .topBarLeading) { JurisdictionMenu() } }
            .onChange(of: app.jurisdiction) { regionFilter = "All"; picked = nil }
            .onChange(of: election?.id) { if picked != "leaders" { picked = nil } }
            .navigationSplitViewColumnWidth(min: 360, ideal: 400, max: 460)
        } detail: {
            // Right-hand column on wide screens (iPad).
            if picked == "leaders" {
                NavigationStack { leadersList }
            } else if picked == "debates", let election {
                NavigationStack {
                    ElectionDebatesView(debates: WatchStore.shared.debates(for: election.id), title: "\(String(election.year)) debates")
                }
            } else if let election, let name = picked, let seat = election.seats.first(where: { $0.name == name }) {
                NavigationStack { SeatDetailView(seat: seat, election: election) }.id("\(election.id)-\(name)")
            } else {
                ContentUnavailableView("Pick a riding", systemImage: "list.bullet.rectangle",
                                       description: Text("Candidates, votes and history appear here."))
            }
        }
    }

    private var leadersList: some View {
        List { LeadersSection(jurisdiction: app.jurisdiction, leaders: store.leaders(of: app.jurisdiction)) }
            .navigationTitle(app.jurisdiction.leaderTitlePlural)
            .navigationBarTitleDisplayMode(.inline)
    }

    /// Side by side: a row that opens in the right-hand column, marked in soft grey (the system's selection is
    /// solid blue on iPad). Otherwise an ordinary link that pushes.
    @ViewBuilder
    private func pickable<D: View, L: View>(_ id: String, @ViewBuilder destination: () -> D, @ViewBuilder label: () -> L) -> some View {
        if sideBySide {
            Button { picked = id } label: {
                HStack {
                    label()
                    Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
                }
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .listRowBackground(picked == id ? Color.selectedRow : nil)  // nil keeps the default card colour
            .accessibilityAddTraits(picked == id ? .isSelected : [])
        } else {
            NavigationLink { destination() } label: { label() }
        }
    }

    /// A candidate (not the winner or leader) whose name matches the search, so searching for anyone who
    /// stood finds their seat.
    private func matchedCandidate(_ s: Seat) -> Candidate? {
        guard !search.isEmpty, !s.name.localizedCaseInsensitiveContains(search),
              !(s.winner?.name.localizedCaseInsensitiveContains(search) ?? false) else { return nil }
        return s.candidates.first { $0.name.localizedCaseInsensitiveContains(search) }
    }

    private func regions(_ e: Election) -> [String] {
        Array(Set(e.seats.map(\.region))).sorted()
    }

    /// "12 seats" after the count; "12 leading" while counting.
    private func seatText(_ t: PartyTotal, in e: Election) -> String {
        e.isProvisional && t.seats > 0 ? "\(t.seats) leading" : "\(t.seats) \(t.seats == 1 ? "seat" : "seats")"
    }

    private func filteredSeats(_ e: Election) -> [Seat] {
        e.seats.filter { s in
            (regionFilter == "All" || s.region == regionFilter) &&
            (search.isEmpty || s.name.localizedCaseInsensitiveContains(search) ||
             (s.winner?.name.localizedCaseInsensitiveContains(search) ?? false) ||
             matchedCandidate(s) != nil)
        }
    }
}

struct SeatRow: View {
    let seat: Seat
    /// While searching: a candidate other than the leader whose name matched, shown under the seat.
    var candidate: Candidate? = nil
    var body: some View {
        HStack {
            RoundedRectangle(cornerRadius: 3).fill(seat.winner?.party.color ?? .gray)
                .frame(width: 6, height: 34)
            VStack(alignment: .leading, spacing: 2) {
                Text(seat.name).font(.subheadline.weight(.semibold))
                Text("\(seat.winner?.name ?? "—") · \(seat.winner?.partyName ?? "")\(seat.isLeadOnly ? " · leading" : "")")
                .font(.caption).foregroundStyle(.secondary).lineLimit(1)
                if let c = candidate {
                    HStack(spacing: 5) {
                        Circle().fill(c.party.color).frame(width: 7, height: 7)
                        Text("\(c.name) · \(c.party == .OTH || c.party == .IND ? c.partyName : c.party.shortName) · \(c.pct, specifier: "%.1f")%")
                    }
                    .font(.caption.weight(.medium)).lineLimit(1)
                }
            }
            Spacer()
            // The winner's lead over the runner-up, in points.
            if let m = seat.margin {
                Text("+\(m, specifier: "%.1f")").font(.caption.monospacedDigit()).foregroundStyle(.secondary)
            } else if seat.isAcclaimed {
                Text("Acclaimed").font(.caption).foregroundStyle(.secondary)
            }
        }
    }
}

/// Horizontal bar of every seat, grouped by party, with a majority marker.
struct SeatsBar: View {
    let election: Election
    var body: some View {
        let won = election.summary.filter { $0.seats > 0 }.sorted { $0.party.benchOrder < $1.party.benchOrder }
        let total = max(election.seatCount, 1)
        VStack(alignment: .leading, spacing: 4) {
            GeometryReader { geo in
                let w = { (n: Int) in max(geo.size.width * Double(n) / Double(total) - 1, 1) }
                HStack(spacing: 1) {
                    ForEach(won) { t in t.party.color.frame(width: w(t.seats)) }
                }
                // Seats nobody leads in yet (a count in progress) stay grey, so the halfway line is halfway of them all.
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Color(.systemFill))
                .clipShape(.rect(cornerRadius: 4))
                .overlay {
                    // The halfway line: a party whose block crosses it has a majority.
                    if !election.jurisdiction.hasNoParties { Rectangle().fill(.primary).frame(width: 2, height: 30) }
                }
            }
            .frame(height: 22)
            Text(election.majorityCaption).font(.caption).foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity)
        }
        .padding(.vertical, 4)
    }
}
