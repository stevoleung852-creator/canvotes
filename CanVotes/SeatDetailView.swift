import SwiftUI
import Charts

struct SeatDetailView: View {
    @Environment(DataStore.self) private var store
    let seat: Seat
    let election: Election
    /// Off in the map's side panel, which shows the name in its own header.
    var setsNavigationTitle = true
    /// Off where the full map is already on screen (the Map tab).
    var showsMiniMap = true

    /// The question for Ask AI, with this riding's figures.
    private var askPrompt: AskAIPrompt {
        let place = "\(seat.name), \(election.jurisdiction == .federal ? seat.region : election.jurisdiction.label)"
        var facts = ["Election: \(election.title) (\(election.date))\(election.isProvisional ? ", still being counted" : "")"]
        facts += seat.candidates.prefix(8).map { "\($0.name) (\($0.partyName)) \(String(format: "%.1f", $0.pct))%" }
        if let w = seat.winner {
            facts.append("\(seat.isLeadOnly ? "Leading" : "Winner"): \(w.name) (\(w.partyName))")
        }
        if let m = seat.margin { facts.append("Lead over the runner-up: \(String(format: "%.1f", m)) points") }
        let q = seat.isLeadOnly
            ? "Explain the count so far in the riding of \(place). Make clear that the result isn't confirmed yet."
            : "Explain the result in the riding of \(place) at the \(String(election.year)) election: who won, why, and what the change in each party's vote tells us."
        return AskAIPrompt(question: q, context: facts, source: election.source.map { "\($0)'s results" } ?? "Elections Canada's official voting results")
    }

    var body: some View {
        let history = store.history(of: seat.key, in: election.jurisdiction)
        List {
            Section {
                header(history)
            }

            if showsMiniMap, let shape = store.shapes(election.boundarySet).first(where: { $0.name == seat.mapName }) {
                Section {
                    SeatMiniMap(shape: shape, color: seat.winner?.party.color ?? .gray)
                        .id("\(election.id)-\(seat.name)")
                        .listRowInsets(EdgeInsets())
                }
            }

            Section {
                AskAIRow(prompt: askPrompt,
                         subtitle: "Explain this result and what decided it")
            }

            Section {
                VotingGuideButton(jurisdiction: election.jurisdiction)
            } footer: {
                Text("One member is elected for each riding: whoever gets the most votes wins.")
            }
            if seat.isAcclaimed || seat.note != nil {
                Section {
                    if seat.isAcclaimed {
                        Label("Elected by acclamation: only one candidate stood, so no vote was held.", systemImage: "person.fill.checkmark")
                    }
                    if let note = seat.note { Label(note, systemImage: "info.circle") }
                }
                .font(.subheadline)
            }
            Section("Candidates") {
                ForEach(seat.candidates) { c in
                    VoteRow(title: c.name, subtitle: c.partyName, party: c.party, pct: c.pct,
                            votes: c.votes, swing: c.swing, elected: c.elected == true)
                }
                LabeledContent("Valid votes", value: seat.formal.formatted())
                    .font(.footnote)
            }

            if history.count > 1 {
                let contested = history.filter { !$0.1.isAcclaimed }
                Section("History of \(seat.name)") {
                    ForEach(history, id: \.0.id) { info, s in
                        HStack {
                            Text(String(info.year)).font(.subheadline.monospacedDigit()).frame(width: 44, alignment: .leading)
                            Circle().fill(s.winner?.party.color ?? .gray).frame(width: 10, height: 10)
                            VStack(alignment: .leading) {
                                Text(s.winner?.name ?? "—").font(.subheadline)
                                Text(s.winner?.partyName ?? "").font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                            if s.isAcclaimed {
                                Text("Unopposed").font(.caption).foregroundStyle(.secondary)
                            } else if let top = s.candidates.first {
                                Text(String(format: "%.1f%%", top.pct)).font(.caption.monospacedDigit())
                                    .foregroundStyle(.secondary)
                            }
                        }
                    }
                    // Nobody votes when a member is unopposed, so those years have no share to plot. Without
                    // parties the chart would only add up everyone's votes.
                    if contested.count > 1, !election.jurisdiction.hasNoParties {
                        SeatTrendChart(history: contested)
                            .frame(height: 250)
                            .padding(.vertical, 6)
                    }
                }
            }
        }
        .navigationTitle(setsNavigationTitle ? seat.name : "")
        .navigationBarTitleDisplayMode(.inline)
    }

    @ViewBuilder
    private func header(_ history: [(ElectionInfo, Seat)]) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("\(seat.region) · \(election.title)").font(.caption).foregroundStyle(.secondary)
            if let w = seat.winner {
                let photo = store.photos.photo(for: w.name)
                HStack(spacing: 12) {
                    if photo != nil { MemberAvatar(name: w.name, party: w.party, size: 56) }
                    Text(w.name).font(.title3.bold())
                    Spacer()
                    PartyChip(party: w.party, label: w.partyName)
                }
                if let photo {
                    Text(photo.creditLine).font(.caption2).foregroundStyle(.tertiary).lineLimit(1)
                }
                HStack(spacing: 12) {
                    if let status = status(history) { Text(status).font(.subheadline.weight(.semibold)) }
                    if let m = seat.margin {
                        Text(seat.isLeadOnly ? "Ahead by \(m, specifier: "%.1f") pts"
                                             : "Won by \(m, specifier: "%.1f") pts (\(marginLabel(m)))")
                            .font(.subheadline).foregroundStyle(.secondary)
                    }
                }
            }
        }
        .padding(.vertical, 4)
    }

    /// "Retained" / "Gained from Liberal" compared with the previous election for this seat.
    private func status(_ history: [(ElectionInfo, Seat)]) -> String? {
        if seat.isLeadOnly {
            let counted = seat.counted.map { ", \(Int($0.rounded()))% counted" } ?? ""
            return "Leading\(counted)"
        }
        guard let idx = history.firstIndex(where: { $0.0.id == election.id }), idx > 0,
              let now = seat.winner?.party, let before = history[idx - 1].1.winner?.party else { return nil }
        if now == .NON { return nil }
        return now == before ? "\(now.name) hold" : "\(now.name) gain from \(before.name)"
    }

    private func marginLabel(_ m: Double) -> String {
        switch m {
        case ..<5: "close"
        case ..<15: "comfortable"
        default: "safe"
        }
    }
}

struct PartyChip: View {
    let party: Party
    let label: String
    var body: some View {
        Text(label)
            .font(.caption.weight(.semibold))
            .lineLimit(1)
            .padding(.horizontal, 8).padding(.vertical, 3)
            .background(party.color, in: .capsule)
            .foregroundStyle(.white)
    }
}

struct VoteRow: View {
    let title: String
    let subtitle: String
    let party: Party
    let pct: Double
    let votes: Int
    let swing: Double?
    var elected = false

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 1) {
                    HStack(spacing: 4) {
                        Text(title).font(.subheadline.weight(elected ? .bold : .regular))
                        if elected { Image(systemName: "checkmark.seal.fill").foregroundStyle(party.color).font(.caption) }
                    }
                    Text(subtitle).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer()
                VStack(alignment: .trailing, spacing: 1) {
                    Text("\(pct, specifier: "%.1f")%").font(.subheadline.monospacedDigit().weight(.semibold))
                    HStack(spacing: 6) {
                        Text("\(votes.formatted()) votes")
                            .font(.caption2.monospacedDigit())
                            .foregroundStyle(.secondary)
                        if let swing {
                            Text("\(swing >= 0 ? "+" : "")\(swing, specifier: "%.1f")")
                                .font(.caption2.monospacedDigit())
                                .foregroundStyle(swing >= 0 ? .green : .red)
                        }
                    }
                }
            }
            GeometryReader { geo in
                ZStack(alignment: .leading) {
                    Capsule().fill(Color.gray.opacity(0.15))
                    Capsule().fill(party.color).frame(width: geo.size.width * min(pct / 100, 1))
                }
            }
            .frame(height: 6)
        }
        .accessibilityElement(children: .combine)
    }
}

/// Vote share of the main parties in one riding over time.
struct SeatTrendChart: View {
    let history: [(ElectionInfo, Seat)]

    private struct Point: Identifiable {
        let year: Int, party: Party, pct: Double
        var id: String { "\(year)\(party.rawValue)" }
    }

    var body: some View {
        let parties = topParties
        let points = history.flatMap { info, seat in
            parties.map { p in Point(year: info.year, party: p, pct: seat.share(of: p)) }
        }
        VStack(alignment: .leading, spacing: 8) {
        Chart(points) { pt in
            LineMark(x: .value("Year", String(pt.year)), y: .value("Vote %", pt.pct))
                .foregroundStyle(by: .value("Party", pt.party.name))
                .symbol(by: .value("Party", pt.party.name))
        }
        .chartForegroundStyleScale(domain: parties.map(\.name), range: parties.map(\.color))
        .chartYAxisLabel("Vote %")
        .chartTextSize()
        .chartLegend(.hidden)
        PartyLegend(parties: parties)
        }
    }

    /// The four parties with the most votes over the years, plus any that reached 15% at one election (a party
    /// that surged once, like the NDP in Quebec in 2011, belongs on the chart). At most six.
    private var topParties: [Party] {
        var totals: [Party: Double] = [:], best: [Party: Double] = [:]
        for (_, s) in history {
            for c in s.candidates {
                totals[c.party, default: 0] += c.pct
                best[c.party] = max(best[c.party] ?? 0, s.share(of: c.party))
            }
        }
        let ranked = totals.filter { $0.key != .OTH }.sorted { $0.value > $1.value }.map(\.key)
        let top = Array(ranked.prefix(4))
        let surging = ranked.dropFirst(4).filter { (best[$0] ?? 0) >= 15 }
        return Array((top + surging).prefix(6))
    }
}
