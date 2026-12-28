import SwiftUI
import Observation

@main
struct CanVotesApp: App {
    @State private var store = DataStore()
    @State private var app = AppState()
    @State private var showSplash = true

    var body: some Scene {
        WindowGroup {
            Group {
                #if DEBUG
                if DebugPage.requested != nil { DebugPage() } else { RootView() }
                #else
                RootView()
                #endif
            }
                .opensLinksInApp()
                .environment(store)
                .environment(app)
                .overlay {
                    if showSplash { SplashView(isShowing: $showSplash) }
                }
        }
    }
}

/// Which jurisdiction and election the user is looking at; shared across tabs.
@MainActor
@Observable
final class AppState {
    var jurisdiction: Jurisdiction = {
        // Debug builds: `-debug.jurisdiction qc` opens on a province (for screenshots).
        #if DEBUG
        if let raw = UserDefaults.standard.string(forKey: "debug.jurisdiction"), let j = Jurisdiction(rawValue: raw) { return j }
        #endif
        return .federal
    }()
    /// The open tab; nil is Home. Home's tiles switch tabs through this.
    var selectedTab: AppModule? = {
        // Debug builds: `-debug.startTab map` on the launch arguments opens a tab (for screenshots).
        #if DEBUG
        if let raw = UserDefaults.standard.string(forKey: "debug.startTab") { return AppModule(rawValue: raw) }
        #endif
        return nil
    }()
    private var selected: [Jurisdiction: String] = {
        // Debug builds: `-debug.election qc-2007` picks that election in its own jurisdiction (for screenshots).
        #if DEBUG
        if let id = UserDefaults.standard.string(forKey: "debug.election"),
           let j = Jurisdiction(rawValue: String(id.prefix { $0 != "-" })) { return [j: id] }
        #endif
        return [:]
    }()

    func electionID(in store: DataStore) -> String? {
        selected[jurisdiction] ?? store.elections(for: jurisdiction).last?.id
    }

    func select(_ id: String) { selected[jurisdiction] = id }
}

struct RootView: View {
    @Environment(DataStore.self) private var store
    @Environment(AppState.self) private var app
    @AppStorage(TabBarLayout.key) private var savedTabs = ""
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        @Bindable var app = app
        TabView(selection: $app.selectedTab) {
            Tab("Home", systemImage: "house", value: AppModule?.none) { HomeScreen() }
            ForEach(TabBarLayout.tabs(savedTabs)) { module in
                Tab(module.tabTitle, systemImage: module.symbol, value: Optional(module)) {
                    module.screen(embedded: false)
                }
            }
        }
        // If the open tab is removed in Customise Tab Bar, go back to Home.
        .onChange(of: savedTabs) {
            if let t = app.selectedTab, !TabBarLayout.tabs(savedTabs).contains(t) { app.selectedTab = nil }
        }
        .task {
            await store.loadLocalData()
            await WatchStore.shared.load()
            await store.refreshRemote()
        }
        // The live count only runs while the app is open on screen.
        .task(id: scenePhase) {
            if scenePhase == .active { await store.followLiveCount() }
        }
        .overlay(alignment: .top) {
            if let err = store.loadError {
                Text(err).font(.footnote).padding(8)
                    .background(.red.opacity(0.9), in: .rect(cornerRadius: 8))
                    .foregroundStyle(.white).padding()
            }
        }
    }
}

/// Toolbar dropdown for Federal / each province and territory. Scales to any number of jurisdictions.
struct JurisdictionMenu: View {
    @Environment(DataStore.self) private var store
    @Environment(AppState.self) private var app

    var body: some View {
        Menu {
            ForEach(store.availableJurisdictions) { j in
                let live = isCounting(j)
                // Menu rows take a title Text, a subtitle Text and an optional icon.
                Button { app.jurisdiction = j } label: {
                    Text(live ? "\(j.label) · LIVE" : j.label)
                    Text(live ? "Counting now · \(j.nextElection)" : j.nextElection)
                    // Selected gets the tick; otherwise mark a live count.
                    if j == app.jurisdiction {
                        Image(systemName: "checkmark")
                    } else if live {
                        Image(systemName: "dot.radiowaves.left.and.right")
                    }
                }
            }
        } label: {
            HStack(spacing: 6) {
                Text(app.jurisdiction.label).font(.headline)
                if isCounting(app.jurisdiction) {
                    Text("LIVE")
                        .font(.caption2.weight(.heavy))
                        .padding(.horizontal, 5).padding(.vertical, 2)
                        .background(.orange, in: .capsule)
                        .foregroundStyle(.white)
                }
                Image(systemName: "chevron.down").font(.caption.weight(.bold))
            }
            .fixedSize()
        }
        .accessibilityLabel("Election: \(app.jurisdiction.label)\(isCounting(app.jurisdiction) ? ", live count" : "")")
    }

    /// True when this jurisdiction has an election still being counted.
    private func isCounting(_ j: Jurisdiction) -> Bool {
        store.elections(for: j).contains(where: \.isProvisional)
    }
}

/// Shown under the year strip while an election is still being counted.
struct CountingBanner: View {
    let election: Election

    var body: some View {
        if election.isProvisional {
            HStack(alignment: .top, spacing: 6) {
                Circle().fill(.orange).frame(width: 8, height: 8).padding(.top, 4)
                Text(summary).font(.caption.weight(.medium))
                Spacer(minLength: 0)
            }
            .padding(.horizontal).padding(.bottom, 6)
        }
    }

    private var summary: String {
        var parts = ["Counting in progress: seats show who's leading"]
        if let c = election.counted { parts.append("about \(Int(c.rounded()))% counted") }
        if let u = election.updated { parts.append("updated \(u)") }
        return parts.joined(separator: " · ")
    }
}

/// One horizontally scrolling row of election years; scrolls to keep the selected year visible.
struct YearStrip: View {
    @Environment(DataStore.self) private var store
    @Environment(AppState.self) private var app

    var body: some View {
        let list = store.elections(for: app.jurisdiction)
        let selected = app.electionID(in: store)
        ScrollViewReader { proxy in
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    ForEach(list) { e in
                        let isOn = e.id == selected
                        Button { app.select(e.id) } label: {
                            HStack(spacing: 4) {
                                if e.isProvisional {
                                    Circle().fill(.orange).frame(width: 7, height: 7)
                                }
                                Text(String(e.year))
                            }
                                .font(.subheadline.weight(.semibold).monospacedDigit())
                                .padding(.horizontal, 12).padding(.vertical, 6)
                                .background(isOn ? Color.accentColor : Color.secondary.opacity(0.15), in: .capsule)
                                .foregroundStyle(isOn ? Color.white : Color.primary)
                        }
                        .buttonStyle(.plain)
                        .accessibilityAddTraits(isOn ? .isSelected : [])
                        .accessibilityHint(e.isProvisional ? "Counting in progress" : "")
                        .id(e.id)
                    }
                }
                .padding(.horizontal)
            }
            .onAppear { proxy.scrollTo(selected, anchor: .trailing) }
            .onChange(of: selected) { _, id in withAnimation { proxy.scrollTo(id, anchor: .center) } }
        }
        .padding(.vertical, 6)
    }
}
