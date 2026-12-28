import SwiftUI

/// What MPs said in the House about each policy: short quotes from Hansard, one per party (tools/fetch_speeches.py).
struct SpeechData: Codable, Sendable {
    let source: String
    /// By policy id.
    let policies: [String: [Speech]]

    /// One MP's quotes, newest first. The same speech can cover two policies; it's listed once.
    func by(_ person: String) -> [Speech] {
        let key = MemberPhotos.key(person)
        var seen = Set<String>()
        return policies.values.flatMap { $0 }.filter { MemberPhotos.key($0.name) == key }
            .sorted { $0.date > $1.date }.filter { seen.insert($0.url).inserted }
    }
}

struct Speech: Codable, Sendable, Identifiable {
    let name: String
    /// The party they sat with that day (a `Party` raw value).
    let party: String
    /// Their riding, or their job for a minister.
    let of: String
    /// "2023-05-18"
    let date: String
    /// "Canadian Net-Zero Emissions Accountability Act (C-12)"
    let debate: String
    /// Whole sentences, word for word.
    let quote: String
    /// The speech itself in Hansard.
    let url: String
    var id: String { url + quote.prefix(20) }
    var partyValue: Party { Party(rawValue: party) ?? .OTH }
}

/// A quote with who said it, when and in which debate. Tapping it opens the full speech on ourcommons.ca.
struct SpeechRow: View {
    let speech: Speech
    /// Off on the speaker's own page.
    var showsName = true

    var body: some View {
        if let url = URL(string: speech.url) {
            Link(destination: url) { content }
                .buttonStyle(.plain)
                .accessibilityHint("Opens the full speech on ourcommons.ca")
        } else {
            content
        }
    }

    private var content: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline) {
                Circle().fill(speech.partyValue.color).frame(width: 8, height: 8)
                if showsName {
                    Text(speech.name).font(.subheadline.weight(.semibold))
                } else {
                    Text(speech.partyValue.name).font(.subheadline.weight(.semibold))
                }
                Spacer()
                Text(CommonsData.displayDate(speech.date)).font(.caption).foregroundStyle(.secondary)
            }
            if showsName {
                Text("\(speech.partyValue.name) · \(speech.of)").font(.caption).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Text("\u{201C}\(speech.quote)\u{201D}").font(.footnote).italic()
                .fixedSize(horizontal: false, vertical: true)
            HStack(alignment: .top) {
                HStack(alignment: .firstTextBaseline, spacing: 4) {
                    Image(systemName: "building.columns")
                    Text(speech.debate).lineLimit(2)
                }
                .font(.caption2).foregroundStyle(.secondary)
                Spacer(minLength: 4)
                HStack(spacing: 3) {
                    Text("Full speech")
                    Image(systemName: "arrow.up.right")
                }
                .font(.caption2.weight(.semibold)).foregroundStyle(.tint).fixedSize()
            }
        }
        .padding(.vertical, 3)
        .contentShape(.rect)
    }
}
