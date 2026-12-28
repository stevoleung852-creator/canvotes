#if DEBUG
import SwiftUI

/// Debug builds: `-debug.page guide -debug.jurisdiction ab` opens a page that's normally a few taps in, so it can be
/// screenshotted from the command line.
struct DebugPage: View {
    static var requested: String? { UserDefaults.standard.string(forKey: "debug.page") }
    @Environment(DataStore.self) private var store
    @Environment(AppState.self) private var app

    var body: some View {
        let j = app.jurisdiction
        let last = store.elections(for: j).last.flatMap { store.election($0.id) }
        NavigationStack {
            switch Self.requested {
            case "upcoming": UpcomingElectionsView()
            case "guide": ElectionGuideView(jurisdiction: j)
            case "calculator": if let last { MajorityCalculator(jurisdiction: j, last: last) }
            case "summary": if let last { ElectionSummaryView(election: last) }
            case "search": MemberSearchResults(search: UserDefaults.standard.string(forKey: "debug.search") ?? "Smith")
            case "customise": HomeCustomizeView()
            case "speeches":
                let id = UserDefaults.standard.string(forKey: "debug.policy") ?? "1"
                List { Section("In Parliament") { ForEach(store.speeches?.policies[id] ?? []) { SpeechRow(speech: $0) } } }
            case "policyai":
                if let data = store.policies, let commons = store.commons, let p = data.policies.first {
                    PolicyAssistantView(policy: p, votes: p.votes.compactMap { ref in data.vote(ref, commons: commons).map { ($0.vote, ref.yes) } }, speeches: store.speeches?.policies[String(p.id)] ?? [])
                }
            default: Text("No page called \(Self.requested ?? "")")
            }
        }
        .task { await store.loadLocalData() }
    }
}
#endif
