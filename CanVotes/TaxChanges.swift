import SwiftUI

/// Main tax changes by government since 2006 (new taxes, rises, cuts, repeals), from tools/data/tax_changes.json via
/// tools/build_taxes.py (taxes.json).
struct TaxChanges: Codable, Sendable {
    struct Change: Codable, Identifiable, Sendable {
        let id: String
        /// "federal" or a province's Jurisdiction raw value ("on").
        let place: String
        /// When it took effect (or is due to), "yyyy-mm-dd".
        let date: String
        /// The party in government that day (a `Party` raw value; "NON" where there are no parties).
        let party: String
        let government: String
        /// "new", "increase", "cut" or "repeal".
        let kind: String
        /// "inForce", "ended", "announced", "paused" or "cancelled".
        let status: String
        /// When a change that's no longer in force stopped ("2025-04-01").
        var ended: String? = nil
        let title: String
        let detail: String
        let source: String
        let url: String?

        var year: String { String(date.prefix(4)) }
        var partyValue: Party { Party(rawValue: party) ?? .OTH }
        /// "Trudeau (Liberal)", or just the name where there are no parties.
        var governmentLabel: String { partyValue == .NON ? "\(government) (no parties)" : "\(government) (\(Self.partyName(partyValue)))" }
        static func partyName(_ p: Party) -> String { p == .NDP ? "NDP" : p.name }
        var kindLabel: String {
            switch kind {
            case "new": "New tax"
            case "increase": "Increase"
            case "cut": "Tax cut"
            case "repeal": "Abolished"
            default: kind.capitalized
            }
        }
        var kindSymbol: String {
            switch kind {
            case "new": "plus.circle.fill"
            case "increase": "arrow.up.circle.fill"
            case "cut": "arrow.down.circle.fill"
            case "repeal": "xmark.circle.fill"
            default: "circle.fill"
            }
        }
        /// Shown for changes that aren't simply in force: "Ended Apr 2025", "Announced", "On hold", "Cancelled".
        var statusLabel: String? {
            switch status {
            case "ended": "Ended" + (ended.flatMap(Self.day).map { " " + $0.formatted(.dateTime.month(.abbreviated).year()) } ?? "")
            case "announced": "Announced"
            case "paused": "On hold"
            case "cancelled": "Cancelled"
            default: nil
            }
        }
        var placeName: String { Jurisdiction(rawValue: place)?.shortLabel ?? place.uppercased() }
        /// "1 Jul 2006"
        var dateLabel: String { Self.day(date)?.formatted(.dateTime.day().month(.abbreviated).year()) ?? year }
        private static func day(_ s: String) -> Date? {
            let p = s.split(separator: "-").compactMap { Int($0) }
            return p.count == 3 ? Calendar(identifier: .gregorian).date(from: DateComponents(year: p[0], month: p[1], day: p[2])) : nil
        }
    }
    let generated: String
    let note: String
    let changes: [Change]

    /// Federal and, when given, one province's changes, newest first.
    func list(province: String?) -> [Change] {
        changes.filter { $0.place == "federal" || $0.place == province }.sorted { $0.date > $1.date }
    }
    /// Federal, then the provinces and territories in the app's usual order, where there are entries.
    var places: [String] {
        let have = Set(changes.map(\.place))
        return Jurisdiction.allCases.map(\.rawValue).filter { have.contains($0) }
    }
    /// The parties that made this place's changes, most recent first (none where there are no parties).
    func parties(in place: String) -> [Party] {
        var seen = Set<Party>()
        return changes.filter { $0.place == place }.sorted { $0.date > $1.date }.map(\.partyValue)
            .filter { $0 != .NON && seen.insert($0).inserted }
    }
}

/// The tax timeline's data, read the first time a screen asks for it (newest of the downloaded and bundled copies).
@MainActor @Observable
final class TaxChangesStore {
    static let shared = TaxChangesStore()
    private(set) var data: TaxChanges? = DataStore.loadNewest("taxes.json", as: TaxChanges.self)
    /// After a data update.
    func reload() { data = DataStore.loadNewest("taxes.json", as: TaxChanges.self) ?? data }
}

/// Home: the newest tax changes. Home draws the section header; tapping opens the timeline.
struct TaxChangesCard: View {
    let taxes: TaxChanges
    /// A province to show beside the federal changes, or nil for federal only.
    let province: String?
    let onOpen: () -> Void

    var body: some View {
        Button(action: onOpen) {
            VStack(alignment: .leading, spacing: 10) {
                ForEach(Array(taxes.list(province: province).prefix(3))) { c in TaxChangeRow(change: c, compact: true) }
            }
            .padding()
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 22, style: .continuous))
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
    }
}

private struct TaxChangeRow: View {
    let change: TaxChanges.Change
    var compact = false

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: change.kindSymbol).foregroundStyle(change.partyValue.color).font(.title3)
            VStack(alignment: .leading, spacing: 3) {
                Text(change.title).font(.subheadline.weight(.semibold)).foregroundStyle(.primary)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                Text(caption).font(.caption).foregroundStyle(.secondary)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                if !compact {
                    Text(change.detail).font(.footnote).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                    if let s = change.url, let url = URL(string: s) {
                        Link(destination: url) {
                            HStack(alignment: .firstTextBaseline, spacing: 4) {
                                Image(systemName: "building.columns")
                                Text(change.source).multilineTextAlignment(.leading)
                            }
                            .font(.caption)
                        }
                        .padding(.top, 2)
                    }
                    AskAIButton(prompt: askPrompt).padding(.top, 4)
                }
            }
            Spacer(minLength: 0)
        }
        .accessibilityElement(children: .contain)
    }

    private var askPrompt: AskAIPrompt {
        let place = change.place == "federal" ? "Canada (federal)" : Jurisdiction(rawValue: change.place)?.label ?? change.place.uppercased()
        return AskAIPrompt(
            question: "Explain this tax change in \(place): what it does, who pays or benefits, why the government made it, and what supporters and critics said.",
            context: ["\(change.kindLabel): \(change.title)", "When: \(change.date)", "Government: \(change.governmentLabel)",
                      "Details: \(change.detail)", "Source: \(change.source)"] + (change.ended.map { ["No longer in force since \($0)"] } ?? []))
    }

    /// "2023 · Federal · Trudeau (Liberal) · Tax cut"; the full timeline gives the day and leaves out the place it's
    /// already filtered to.
    private var caption: String {
        let when = compact ? change.year : change.dateLabel
        return ([when] + (compact ? [change.placeName] : []) + [change.governmentLabel, change.kindLabel] + [change.statusLabel].compactMap { $0 })
            .joined(separator: " · ")
    }
}

/// The full timeline: federal or a province or territory, optionally one party, newest first.
struct TaxChangesView: View {
    let taxes: TaxChanges
    @State var place: String
    /// A party's raw value, or "all".
    @State private var party = "all"

    init(taxes: TaxChanges, initialPlace: String) {
        self.taxes = taxes
        _place = State(initialValue: taxes.places.contains(initialPlace) ? initialPlace : "federal")
    }

    var body: some View {
        let rows = taxes.changes.filter { $0.place == place && (party == "all" || $0.party == party) }.sorted { $0.date > $1.date }
        let parties = taxes.parties(in: place)
        List {
            Section {
                // Federal, then each province and territory with entries, as chips that scroll sideways.
                ScrollViewReader { proxy in
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 8) {
                            ForEach(taxes.places, id: \.self) { p in
                                let selected = p == place
                                Button { place = p; party = "all" } label: {
                                    Text(Jurisdiction(rawValue: p)?.shortLabel ?? p.uppercased())
                                        .font(.subheadline.weight(.medium))
                                        .padding(.horizontal, 14).padding(.vertical, 7)
                                        .background(selected ? Color.accentColor : Color(.tertiarySystemFill), in: .capsule)
                                        .foregroundStyle(selected ? .white : .primary)
                                }
                                .buttonStyle(.plain)
                                .accessibilityLabel(Jurisdiction(rawValue: p)?.label ?? p)
                                .accessibilityAddTraits(selected ? .isSelected : [])
                                .id(p)
                            }
                        }
                    }
                    .scrollClipDisabled()
                    .onAppear { proxy.scrollTo(place, anchor: .center) }
                }
                // Only the parties that made changes here; no choice to make with one party or none.
                if parties.count > 1 {
                    Picker("Party", selection: $party) {
                        Text("All").tag("all")
                        ForEach(parties) { p in Text(p.shortName).tag(p.rawValue) }
                    }
                    .pickerStyle(.segmented)
                }
                // Each icon right beside its word (a List gives Labels a wide icon column); stacked when the text is too
                // large for one line.
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: 14) { key }
                    VStack(alignment: .leading, spacing: 6) { key }
                }
            } header: {
                if let j = Jurisdiction(rawValue: place), j != .federal { Text(j.label) }
            } footer: {
                if parties.isEmpty {
                    Text("There are no parties here, so the icons are grey.")
                } else {
                    // The icons' colours, for the parties in this list.
                    parties.reduce(Text("Icons are coloured by the party in government:")) { line, p in
                        Text("\(line)  \(Text(Image(systemName: "circle.fill")).foregroundStyle(p.color))\u{00A0}\(TaxChanges.Change.partyName(p).replacingOccurrences(of: " ", with: "\u{00A0}"))")
                    }
                }
            }
            Section {
                if rows.isEmpty {
                    Text("No changes listed for this choice.").foregroundStyle(.secondary)
                }
                ForEach(rows) { c in TaxChangeRow(change: c).padding(.vertical, 4) }
            } footer: {
                Text(taxes.note)
            }
        }
        .navigationTitle("Tax changes")
        .navigationBarTitleDisplayMode(.inline)
    }

    /// What each icon means.
    private var key: some View {
        ForEach(["new", "increase", "cut", "repeal"], id: \.self) { k in
            let sample = TaxChanges.Change(id: k, place: "", date: "", party: "NON", government: "", kind: k, status: "inForce",
                                           title: "", detail: "", source: "", url: nil)
            HStack(spacing: 4) {
                Image(systemName: sample.kindSymbol)
                Text(sample.kindLabel)
            }
            .font(.caption).foregroundStyle(.secondary)
            .lineLimit(1).fixedSize()
        }
    }
}

/// The Tax changes section (Home tile or tab): the full timeline, starting with the province picked on Home.
struct TaxesScreen: View {
    var embedded = false
    /// The province picked on Home's economy card and the Economy page.
    @AppStorage("economy.region") private var region = ""

    var body: some View {
        StackRoot(embedded: embedded) {
            if let taxes = TaxChangesStore.shared.data, !taxes.changes.isEmpty {
                TaxChangesView(taxes: taxes, initialPlace: initialPlace)
            } else {
                ContentUnavailableView("No tax changes yet", systemImage: "building.columns",
                                       description: Text("They'll appear after the next data update."))
            }
        }
    }

    private var initialPlace: String {
        #if DEBUG
        // Debug builds: `-debug.taxPlace qc` opens on a province (for screenshots).
        if let p = UserDefaults.standard.string(forKey: "debug.taxPlace") { return p }
        #endif
        return region.isEmpty ? "federal" : region
    }
}
