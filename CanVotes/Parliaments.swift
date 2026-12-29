import SwiftUI

// The Policies tab starts with a tile for every legislature, each with a half-circle chart of its seats.
// Tapping one opens that legislature's votes, and for the federal Parliament its policies too.

/// Who holds the seats in one legislature today.
struct ParliamentSeats: Identifiable {
    struct Row: Identifiable {
        let name: String
        let color: Color
        let seats: Int
        var id: String { name }
    }
    struct House {
        let name: String
        let seats: Int
        /// One colour per seat, left to right across the benches, then any vacant seats.
        let colors: [Color]
        /// 0 where a majority means nothing: the Senate, and legislatures without parties.
        let majority: Int
        /// Parties or groups, most seats first.
        let rows: [Row]
        let vacant: Int

        @MainActor init(name: String, seats: Int, members: [(party: Party, label: String)], majority: Int) {
            self.name = name
            self.seats = seats
            self.majority = majority
            vacant = max(0, seats - members.count)
            colors = members.sorted { $0.party.benchOrder < $1.party.benchOrder }.map(\.party.color)
                + Array(repeating: Hemicycle.uncalledColor, count: vacant)
            rows = Dictionary(grouping: members, by: \.label)
                .map { Row(name: $1[0].party == .OTH ? $0 : $1[0].party.shortName, color: $1[0].party.color, seats: $1.count) }
                .sorted { $0.seats == $1.seats ? $0.name < $1.name : $0.seats > $1.seats }
        }
    }

    let jurisdiction: Jurisdiction
    let lower: House
    /// Only the federal Parliament has one.
    let upper: House?
    /// "Liberal", "NDP"; nil where there are no parties.
    let government: String?
    let governmentColor: Color
    let governmentSeats: Int
    let hasVotes: Bool
    var id: Jurisdiction { jurisdiction }
    var isMajority: Bool { governmentSeats >= lower.seats / 2 + 1 }

    @MainActor init?(_ j: Jurisdiction, store: DataStore) {
        let members: [(party: Party, label: String)]
        let seats: Int
        if j == .federal {
            guard let c = store.commons else { return nil }
            members = c.people.map { ($0.partyValue, $0.partyLabel) }
            seats = c.seats
            upper = store.senate.map { s in
                House(name: "Senate", seats: s.seats, members: s.people.map { ($0.partyValue, $0.partyLabel) }, majority: 0)
            }
        } else {
            guard let c = store.chambers[j.rawValue] else { return nil }
            members = c.members.map { ($0.partyValue, $0.label) }
            seats = c.seats
            upper = nil
        }
        guard !members.isEmpty else { return nil }
        jurisdiction = j
        lower = House(name: j.houseName, seats: seats, members: members,
                      majority: j.hasNoParties ? 0 : seats / 2 + 1)
        // The government is the party of the premier or prime minister in office.
        let leader = store.leaders(of: j).last { $0.isCurrent }
        government = j.hasNoParties ? nil : leader.map {
            $0.party == .OTH ? $0.partyName : $0.party.name.count <= 12 ? $0.party.name : $0.party.shortName
        }
        governmentColor = j.hasNoParties ? Party.NON.color : leader?.party.color ?? Party.OTH.color
        governmentSeats = members.count { $0.party == leader?.party }
        hasVotes = j == .federal || store.votingProvinces.contains(j)
    }

    /// What the app can show for this legislature's votes.
    var votesNote: (text: String, icon: String) {
        jurisdiction == .federal ? ("Votes and policies", "checklist")
            : hasVotes ? ("Latest votes", "list.bullet.rectangle") : ("Members (votes not available)", "person.3")
    }
}

/// One legislature on the Policies screen.
struct ParliamentTile: View {
    let seats: ParliamentSeats

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            // The legislature and who governs it.
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(seats.jurisdiction.label).font(.headline).lineLimit(1).minimumScaleFactor(0.7)
                Spacer(minLength: 4)
                HStack(spacing: 5) {
                    Circle().fill(seats.governmentColor).frame(width: 8, height: 8)
                    Text(seats.government.map { "\($0) government" } ?? "No parties")
                        .font(.subheadline.weight(.semibold)).lineLimit(1).minimumScaleFactor(0.8)
                }
            }
            HStack(alignment: .top, spacing: 14) {
                HouseColumn(role: seats.upper == nil ? "One house" : "Lower house", house: seats.lower)
                Divider()
                if let u = seats.upper {
                    HouseColumn(role: "Upper house", house: u)
                } else {
                    VStack(alignment: .leading, spacing: 6) {
                        Text("No upper house").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                        Text("Bills pass with a vote of the \(seats.lower.name) alone.")
                            .font(.caption).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
            Divider()
            HStack {
                Label(seats.votesNote.text, systemImage: seats.votesNote.icon).lineLimit(1).minimumScaleFactor(0.8)
                Spacer(minLength: 0)
                Image(systemName: "chevron.right").font(.caption2.weight(.semibold)).foregroundStyle(.tertiary)
            }
            .font(.caption.weight(.medium))
            .foregroundStyle(seats.hasVotes ? Color.accentColor : .secondary)
        }
        .padding(14)
        .frame(maxHeight: .infinity, alignment: .top)
        .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 16))
        .contentShape(.rect(cornerRadius: 16))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(accessibilityText)
        .accessibilityAddTraits(.isButton)
    }

    private var accessibilityText: String {
        var parts = [seats.jurisdiction.label, seats.government.map { "\($0) government" } ?? "no parties"]
        for h in [seats.lower, seats.upper].compactMap({ $0 }) {
            parts.append("\(h.name) \(h.seats) seats")
            parts += h.rows.prefix(3).map { "\($0.name) \($0.seats)" }
        }
        parts.append(seats.votesNote.text)
        return parts.joined(separator: ", ")
    }
}

/// One house in a tile: its name and size, a half-circle seat chart and the biggest parties.
private struct HouseColumn: View {
    /// "Lower house", "Upper house" or "One house", above the chamber's own name.
    let role: String
    let house: ParliamentSeats.House

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            VStack(alignment: .leading, spacing: 1) {
                Text(role.uppercased()).font(.caption2.weight(.semibold)).foregroundStyle(.secondary)
                Text("\(house.name) · \(house.seats)").font(.caption).foregroundStyle(.secondary)
                    .lineLimit(1).minimumScaleFactor(0.7)
            }
            Hemicycle(colors: house.colors, majority: house.majority)
                .allowsHitTesting(false)   // taps on the chart open the legislature, like the rest of the tile
                .padding(.vertical, 2)
            VStack(alignment: .leading, spacing: 3) {
                ForEach(house.rows.prefix(3)) { line($0.name, $0.color, $0.seats) }
                if house.vacant > 0 { line("Vacant", Hemicycle.uncalledColor, house.vacant) }
            }
            .font(.caption)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func line(_ name: String, _ color: Color, _ seats: Int) -> some View {
        HStack(spacing: 6) {
            RoundedRectangle(cornerRadius: 2).fill(color).frame(width: 8, height: 8)
            Text(name).lineLimit(1)
            Spacer(minLength: 4)
            Text("\(seats)").monospacedDigit().fontWeight(.semibold)
        }
    }
}

/// The first row of a legislature's list: small charts and who governs. Opens its members and what has changed.
struct ParliamentSummaryRow: View {
    let seats: ParliamentSeats

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            VStack(alignment: .leading, spacing: 2) {
                Text(seats.government.map { "\($0) government" } ?? "No parties").font(.headline)
                Text("Members and changes").font(.caption.weight(.medium)).foregroundStyle(Color.accentColor)
            }
            HStack(alignment: .top, spacing: 14) {
                house(role: seats.upper == nil ? "One house" : "Lower house", seats.lower,
                      line: seats.government.map { "\($0) \(seats.governmentSeats) of \(seats.lower.seats) · \(seats.isMajority ? "majority" : "minority")" }
                          ?? "\(seats.lower.seats) members", color: seats.governmentColor)
                if let u = seats.upper, let top = u.rows.first {
                    house(role: "Upper house", u, line: "\(top.name) \(top.seats) of \(u.seats)", color: top.color)
                }
            }
        }
        .padding(.vertical, 4)
    }

    private func house(role: String, _ h: ParliamentSeats.House, line: String, color: Color) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            VStack(alignment: .leading, spacing: 1) {
                Text(role.uppercased()).font(.caption2.weight(.semibold)).foregroundStyle(.secondary)
                Text(h.name).font(.caption).foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.8)
            }
            Hemicycle(colors: h.colors, majority: h.majority).frame(maxWidth: 150).allowsHitTesting(false)
            HStack(spacing: 5) {
                Circle().fill(color).frame(width: 7, height: 7)
                Text(line).lineLimit(1).minimumScaleFactor(0.7)
            }
            .font(.caption).foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// The Policies tab: a tile per legislature. On wide screens the federal tile opens policies side by side with
/// their details; everything else is pushed on with a normal Back button.
struct ParliamentsScreen: View {
    var embedded = false
    @Environment(DataStore.self) private var store
    @Environment(\.horizontalSizeClass) private var sizeClass
    /// The federal Parliament is open in two columns (wide screens).
    @State private var federalOpen = false
    @State private var path: [Jurisdiction] = {
        // Debug builds: `-debug.parliament qc` opens that legislature (for screenshots).
        #if DEBUG
        if let raw = UserDefaults.standard.string(forKey: "debug.parliament"), let j = Jurisdiction(rawValue: raw) { return [j] }
        #endif
        return []
    }()

    private var wide: Bool { sizeClass == .regular && !embedded }

    var body: some View {
        Group {
            if wide, federalOpen {
                PoliciesScreen(onBack: { withAnimation(.snappy) { federalOpen = false } })
                    .transition(.move(edge: .trailing))
            } else if embedded {
                grid
            } else if wide {
                // On iPad the tab bar is placed by the layout the tab starts with. Start as a two-column layout
                // (with the grid filling it) like the policies page, so its toolbar sits below the tab bar.
                NavigationSplitView(columnVisibility: .constant(.detailOnly)) {
                    Color.clear.toolbar(removing: .sidebarToggle)
                } detail: {
                    NavigationStack(path: $path) { grid }
                }
            } else {
                NavigationStack(path: $path) { grid }
            }
        }
        // Switching between the two layouts keeps the federal Parliament open.
        .onChange(of: wide, initial: true) { _, isWide in
            if isWide, path.last == .federal { path = []; federalOpen = true }
            else if !isWide, federalOpen, !embedded {
                federalOpen = false
                // Push once the stack exists, or it shows without a Back button.
                Task { @MainActor in
                    try? await Task.sleep(for: .milliseconds(80))
                    path = [.federal]
                }
            }
        }
    }

    private var grid: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                Text("Who holds the seats in each legislature today. Tap one to see what it's been voting on.")
                    .font(.subheadline).foregroundStyle(.secondary)
                LazyVGrid(columns: [GridItem(.adaptive(minimum: wide ? 420 : 320), spacing: 12)], spacing: 12) {
                    ForEach(Jurisdiction.allCases) { j in
                        if let seats = ParliamentSeats(j, store: store) {
                            if wide, j == .federal {
                                Button { withAnimation(.snappy) { federalOpen = true } } label: { ParliamentTile(seats: seats) }
                                    .buttonStyle(TilePressStyle())
                            } else {
                                NavigationLink(value: j) { ParliamentTile(seats: seats) }
                                    .buttonStyle(TilePressStyle())
                            }
                        }
                    }
                }
                Text("Seats as they stand now, including by-elections and members who changed party. Votes come from each legislature's own records. Ontario, Manitoba, Prince Edward Island and the territories have no votes here: their sites refuse automated requests, or don't publish votes in a form the app can read.")
                    .font(.footnote).foregroundStyle(.secondary)
                    .padding(.top, 4)
            }
            .padding(16)
        }
        .background(Color(.systemGroupedBackground))
        .navigationTitle("Policies")
        .navigationBarTitleDisplayMode(.inline)
        .navigationDestination(for: Jurisdiction.self) { j in
            ParliamentPage(jurisdiction: j)
        }
    }
}

/// One legislature's page: its votes (and federally the policies), or its members where there are no votes to show.
struct ParliamentPage: View {
    let jurisdiction: Jurisdiction
    @Environment(DataStore.self) private var store

    var body: some View {
        if jurisdiction == .federal {
            PoliciesScreen(embedded: true)
        } else if store.votingProvinces.contains(jurisdiction) {
            VotesScreen(embedded: true, place: jurisdiction, isFixed: true)
        } else {
            CurrentParliamentScreen(embedded: true, jurisdiction: jurisdiction)
        }
    }
}

/// Tiles shrink a little while pressed.
private struct TilePressStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed ? 0.97 : 1)
            .animation(.snappy(duration: 0.15), value: configuration.isPressed)
    }
}
