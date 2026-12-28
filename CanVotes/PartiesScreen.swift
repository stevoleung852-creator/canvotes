import SwiftUI

/// The federal parties that won seats or a sizeable vote, with links to their official websites.
struct PartiesScreen: View {
    @Environment(DataStore.self) private var store
    var embedded = false

    private let order: [Party] = [.LIB, .CON, .BQ, .NDP, .GRN, .PPC]

    var body: some View {
        StackRoot(embedded: embedded) {
            List {
                Section {
                    ForEach(order) { party in
                        PartyRow(party: party, house: latest?.seats[party] ?? 0, share: latest?.share[party] ?? 0, year: latest?.year ?? 0)
                    }
                } header: {
                    Text("Read each party in its own words")
                } footer: {
                    Text("The globe opens the party's official website. Seats and vote share are from the latest federal election in the app; by-elections and MPs who changed party since aren't counted.")
                }

                Section {
                    Label("Independents don't have a party website. Search for an independent MP by name to find their own site.",
                          systemImage: "person.fill.questionmark")
                        .font(.footnote)
                }
            }
            .navigationTitle("Parties")
            .navigationBarTitleDisplayMode(.inline)
        }
    }

    /// Seats won and vote share at the newest federal election in the app.
    private var latest: (year: Int, seats: [Party: Int], share: [Party: Double])? {
        guard let info = store.elections(for: .federal).last, let e = store.election(info.id) else { return nil }
        return (info.year,
                Dictionary(uniqueKeysWithValues: e.summary.map { ($0.party, $0.seats) }),
                Dictionary(uniqueKeysWithValues: e.summary.map { ($0.party, $0.pct) }))
    }
}

/// One party: a badge in its colour, its name and seats, and round buttons for its website and policies.
private struct PartyRow: View {
    let party: Party
    let house: Int
    let share: Double
    let year: Int

    var body: some View {
        HStack(spacing: 12) {
            Text(party.rawValue)
                .font(.system(.footnote, design: .rounded).weight(.heavy))
                .minimumScaleFactor(0.6).lineLimit(1)
                .foregroundStyle(.white)
                .padding(.horizontal, 4)
                .frame(width: 46, height: 46)
                .background(party.color.gradient, in: .rect(cornerRadius: 12))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(party.name).font(.headline)
                    .fixedSize(horizontal: false, vertical: true)
                Text(detail).font(.caption).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            HStack(spacing: 8) {
                if let url = party.website {
                    linkButton(url, symbol: "globe", label: "\(party.name) website")
                }
            }
        }
        .padding(.vertical, 4)
        .accessibilityElement(children: .contain)
    }

    private func linkButton(_ url: URL, symbol: String, label: String) -> some View {
        Link(destination: url) {
            Image(systemName: symbol)
                .font(.body.weight(.semibold))
                .foregroundStyle(party.color)
                .frame(width: 40, height: 40)
                .background(party.color.opacity(0.16), in: .circle)
        }
        .buttonStyle(.borderless)
        .accessibilityLabel(label)
    }

    private var detail: String {
        guard year > 0 else { return "" }
        let seats = house == 0 ? "no seats" : "\(house) \(house == 1 ? "seat" : "seats")"
        return "\(String(year)): \(seats) · \(String(format: "%.1f", share))% of the vote"
    }
}
