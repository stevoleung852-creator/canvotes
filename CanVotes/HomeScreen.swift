import SwiftUI

/// The app's sections. Each can be a tile on Home, a tab, or both.
enum AppModule: String, CaseIterable, Identifiable, Hashable {
    case map, results, history, votes, policies, economy, current, parties, taxes, promises, donations, cyber, watch
    var id: String { rawValue }

    var title: String {
        switch self {
        case .map: "Map"
        case .results: "Results"
        case .history: "History"
        case .votes: "Votes"
        case .policies: "Policies"
        case .economy: "Economy"
        case .current: "Current Parliament"
        case .parties: "Parties"
        case .watch: "Watch"
        case .taxes: "Tax changes"
        case .promises: "Promise tracker"
        case .donations: "Political Donations"
        case .cyber: "Cyber Security"
        }
    }

    /// Shorter names for the tab bar.
    var tabTitle: String {
        switch self {
        case .current: "Parliament"
        case .taxes: "Tax"
        case .promises: "Promises"
        case .donations: "Donations"
        default: title
        }
    }

    var symbol: String {
        switch self {
        case .map: "map"
        case .results: "chart.bar.xaxis"
        case .history: "clock.arrow.circlepath"
        case .votes: "checkmark.rectangle.stack"
        case .policies: "checklist"
        case .economy: "chart.line.uptrend.xyaxis"
        case .current: "person.3.fill"
        case .parties: "flag.2.crossed"
        case .watch: "play.rectangle.fill"
        case .taxes: "building.columns.fill"
        case .promises: "checkmark.seal.fill"
        case .donations: "banknote.fill"
        case .cyber: "lock.shield.fill"
        }
    }

    var color: Color {
        switch self {
        case .map: .teal
        case .results: .blue
        case .history: .indigo
        case .votes: .purple
        case .policies: .green
        case .economy: .orange
        case .current: Color(hex: 0x444F9D)
        case .parties: .pink
        case .watch: .red
        case .taxes: .brown
        case .promises: .mint
        case .donations: Color(hex: 0x23754B)
        case .cyber: Color(hex: 0x007B82)
        }
    }

    /// The section's screen. `embedded` means it's pushed inside Home's navigation, so it skips its own.
    @MainActor @ViewBuilder
    func screen(embedded: Bool) -> some View {
        switch self {
        case .map: MapScreen(embedded: embedded)
        case .results: ResultsScreen(embedded: embedded)
        case .history: HistoryScreen(embedded: embedded)
        case .votes: VotesScreen(embedded: embedded)
        case .policies: PoliciesScreen(embedded: embedded)
        case .economy: EconomyScreen(embedded: embedded)
        case .current: CurrentParliamentScreen(embedded: embedded)
        case .parties: PartiesScreen(embedded: embedded)
        case .watch: WatchScreen(embedded: embedded)
        case .taxes: TaxesScreen(embedded: embedded)
        case .promises: PromisesScreen(embedded: embedded)
        case .donations: DonationsScreen(embedded: embedded)
        case .cyber: CyberSecurityScreen(embedded: embedded)
        }
    }
}

/// Wraps a screen in its own NavigationStack when it's a tab, or not at all when pushed from Home.
struct StackRoot<Content: View>: View {
    let embedded: Bool
    @ViewBuilder var content: Content
    var body: some View {
        if embedded { content } else { NavigationStack { content } }
    }
}

/// List + detail side by side on wide screens when it's a tab; just the list when pushed from Home.
struct SplitRoot<Content: View, Detail: View>: View {
    let embedded: Bool
    @ViewBuilder var content: Content
    @ViewBuilder var detail: Detail
    var body: some View {
        if embedded { content } else { NavigationSplitView { content } detail: { detail } }
    }
}

// MARK: - Saved layout

/// Which tiles Home shows and in what order. Stored as comma-separated ids so it survives updates;
/// sections added in a later version appear at the end.
enum HomeLayout {
    static let orderKey = "home.tileOrder"
    static let hiddenKey = "home.hiddenTiles"
    /// Whether Home shows the "Economy" card of headline figures.
    static let showEconomyKey = "home.showEconomyCard"
    static let showTaxesKey = "home.showTaxCard"

    static func ordered(_ saved: String) -> [AppModule] {
        var seen = Set<AppModule>()
        var list = ids(saved).compactMap(AppModule.init(rawValue:)).filter { seen.insert($0).inserted }
        list += AppModule.allCases.filter { !seen.contains($0) }
        return list
    }
    static func hidden(_ saved: String) -> Set<AppModule> { Set(ids(saved).compactMap(AppModule.init(rawValue:))) }
    static func visible(order: String, hidden: String) -> [AppModule] {
        let h = Self.hidden(hidden)
        return ordered(order).filter { !h.contains($0) }
    }
    static func encode(_ modules: [AppModule]) -> String { modules.map(\.rawValue).joined(separator: ",") }
    static func encode(_ modules: Set<AppModule>) -> String { encode(AppModule.allCases.filter(modules.contains)) }
    static func ids(_ saved: String) -> [String] { saved.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) } }
}

/// Which sections are tabs after Home, in order.
enum TabBarLayout {
    static let key = "tabs.order"
    /// Up to 4 tabs after Home, so iPhone never hides any behind "More".
    static let maximum = 4
    static let defaults: [AppModule] = [.map, .results, .votes, .history]

    static func tabs(_ saved: String) -> [AppModule] {
        guard !saved.isEmpty else { return defaults }
        var seen = Set<AppModule>()
        return Array(HomeLayout.ids(saved).compactMap(AppModule.init(rawValue:)).filter { seen.insert($0).inserted }.prefix(maximum))
    }
}

// MARK: - Home

struct HomeScreen: View {
    @Environment(DataStore.self) private var store
    @Environment(AppState.self) private var app
    @AppStorage(HomeLayout.orderKey) private var tileOrder = ""
    @AppStorage(HomeLayout.hiddenKey) private var hiddenTiles = ""
    @AppStorage(TabBarLayout.key) private var savedTabs = ""
    @AppStorage(HomeLayout.showEconomyKey) private var showEconomyCard = true
    @AppStorage(HomeLayout.showTaxesKey) private var showTaxCard = true
    /// The province picked on the economy card: its tax changes join the federal ones.
    @AppStorage("economy.region") private var economyRegion = ""
    @Environment(\.horizontalSizeClass) private var sizeClass
    @Environment(\.dynamicTypeSize) private var typeSize
    /// How many parties fit side by side under the seats bar.
    private var seatColumns: Int { typeSize.isAccessibilitySize ? (sizeClass == .regular ? 3 : 2) : sizeClass == .regular ? 6 : 3 }
    @State private var fullScreen: AppModule?
    @State private var customizing = false
    @State private var path: [AppModule] = []
    /// Searching MPs, senators and provincial members by name or riding.
    @State private var memberSearch = ""

    private var visible: [AppModule] { HomeLayout.visible(order: tileOrder, hidden: hiddenTiles) }
    /// Two tiles across on iPhone; three or more when there's room (iPad).
    private let columns = [GridItem(.adaptive(minimum: 160), spacing: 12)]

    var body: some View {
        NavigationStack(path: $path) {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    Text(Date.now.formatted(.dateTime.weekday(.wide).day().month(.wide).year()))
                        .font(.subheadline).foregroundStyle(.secondary)
                    if let live = store.live, live.isCounting, !live.isGeneral { ByElectionCard(count: live) }
                    latestResultCard
                    governsStrip
                    HStack(alignment: .top, spacing: 12) {
                        NavigationLink { UpcomingElectionsView() } label: { nextElectionCard }.buttonStyle(.plain)
                        latestVoteCard
                    }
                    .fixedSize(horizontal: false, vertical: true)
                    if showEconomyCard { EconomyGlance { open(.economy) } }
                    if showTaxCard, let taxes = TaxChangesStore.shared.data, !taxes.changes.isEmpty {
                        VStack(alignment: .leading, spacing: 8) {
                            SectionHeader(title: "Tax changes", action: "See all") { open(.taxes) }
                            TaxChangesCard(taxes: taxes, province: economyRegion.isEmpty ? nil : economyRegion) { open(.taxes) }
                        }
                    }
                    SectionHeader(title: "Explore")
                    LazyVGrid(columns: columns, spacing: 12) {
                        ForEach(visible) { module in
                            // A section that's in the tab bar opens its tab, so it looks exactly the same
                            // (two columns on iPad); other sections open inside Home.
                            Button { open(module) } label: {
                                ModuleTile(module: module, subtitle: subtitle(module))
                            }
                            .buttonStyle(.plain)
                            .contextMenu {
                                Button("Hide from Home", systemImage: "eye.slash") { hide(module) }
                                    .disabled(visible.count <= 1)
                                Button("Customise Home", systemImage: "square.grid.2x2") { customizing = true }
                            }
                        }
                    }
                    Button { customizing = true } label: {
                        Label("Customise Home", systemImage: "square.grid.2x2").frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.large)
                }
                .padding()
            }
            .background(Color(.systemGroupedBackground))
            .overlay {
                if !memberSearch.trimmingCharacters(in: .whitespaces).isEmpty {
                    MemberSearchResults(search: memberSearch.trimmingCharacters(in: .whitespaces))
                }
            }
            .searchable(text: $memberSearch, prompt: "Search MPs, senators and MLAs")
            .navigationTitle("CanVotes")
            .navigationDestination(for: AppModule.self) { $0.screen(embedded: true) }
            .sheet(isPresented: $customizing) {
                NavigationStack {
                    HomeCustomizeView()
                        .toolbar {
                            ToolbarItem(placement: .confirmationAction) {
                                Button("Done") { customizing = false }
                            }
                        }
                }
            }
            .fullScreenCover(item: $fullScreen) { module in
                module.screen(embedded: false)
                    .overlay(alignment: .topTrailing) {
                        Button("Done") { fullScreen = nil }
                            .buttonStyle(.borderedProminent)
                            .padding()
                    }
            }
            .animation(.snappy, value: visible)
        }
    }

    /// Opens a section: its tab if it has one (so it looks the same), otherwise inside Home.
    private func open(_ module: AppModule) {
        if TabBarLayout.tabs(savedTabs).contains(module) {
            app.selectedTab = module
        } else if sizeClass == .regular, [.results, .policies].contains(module) {
            // Two-column screens can't sit inside Home's stack; show them full screen.
            fullScreen = module
        } else {
            path.append(module)
        }
    }

    // MARK: Cards

    /// The newest federal election: the seat bar and each party's seats. Tap for the map.
    /// (Seats as won on election night; by-elections and MPs changing party since aren't counted here.)
    @ViewBuilder private var latestResultCard: some View {
        if let info = store.elections(for: .federal).last, let full = store.election(info.id) {
            let all = full.summary.filter { $0.seats > 0 }.sorted { $0.seats > $1.seats }
            Button {
                app.jurisdiction = .federal
                app.select(info.id)
                open(.map)
            } label: {
                VStack(alignment: .leading, spacing: 12) {
                    HStack(spacing: 8) {
                        if info.isProvisional {
                            Text("LIVE").font(.caption.weight(.heavy))
                                .padding(.horizontal, 7).padding(.vertical, 3)
                                .background(.orange, in: .capsule).foregroundStyle(.white)
                        }
                        Text(info.isProvisional ? "Counting in progress" : "Latest federal election · \(info.date)")
                            .font(.caption.weight(.medium)).foregroundStyle(.secondary)
                        Spacer()
                        Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
                    }
                    Text(info.title).font(.title3.bold()).foregroundStyle(.primary).multilineTextAlignment(.leading)
                    SeatsBar(election: full)
                    let cells = all.count > 6 ? Array(all.prefix(5)) : all
                    let rest = all.count > 6 ? all.dropFirst(5).reduce(0) { $0 + $1.seats } : 0
                    LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 8), count: seatColumns), spacing: 12) {
                        ForEach(cells) { t in
                            SeatCell(color: t.party.color, seats: t.seats, name: t.party.shortName)
                        }
                        if rest > 0 {
                            SeatCell(color: .gray, seats: rest, name: "\(all.count - cells.count) others")
                        }
                    }
                    if let c = store.commons, !info.isProvisional {
                        // Today's House, where it differs from election night.
                        Text("Seats as won at the election. Today: \(c.standings.prefix(5).map { "\($0.partyValue == .OTH ? $0.name : $0.partyValue.shortName) \($0.seats)" }.joined(separator: ", "))\(c.vacant > 0 ? ", vacant \(c.vacant)" : "") (see Votes).")
                            .font(.caption2).foregroundStyle(.secondary).multilineTextAlignment(.leading)
                    } else if !info.isProvisional {
                        Text("Seats as won at the election. By-elections and MPs who changed party since aren't counted.")
                            .font(.caption2).foregroundStyle(.secondary).multilineTextAlignment(.leading)
                    }
                }
                .padding()
                .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 22, style: .continuous))
            }
            .buttonStyle(.plain)
            .accessibilityLabel("\(info.title). \(full.majorityCaption). " + all.map { "\($0.party.name) \($0.seats)" }.joined(separator: ", "))
        }
    }

    /// Who governs each legislature now, in a strip you can scroll sideways (like a scores ticker).
    @ViewBuilder private var governsStrip: some View {
        let all = Jurisdiction.allCases.compactMap { GovernsChip(jurisdiction: $0, store: store) }
        if !all.isEmpty {
            VStack(alignment: .leading, spacing: 8) {
                SectionHeader(title: "Who governs", action: "All members") { open(.current) }
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(alignment: .top, spacing: 10) {
                        ForEach(all, id: \.jurisdiction) { chip in
                            NavigationLink {
                                CurrentParliamentScreen(embedded: true, jurisdiction: chip.jurisdiction)
                            } label: { chip }
                            .buttonStyle(.plain)
                        }
                    }
                    .padding(.horizontal, 1)
                }
                .scrollClipDisabled()
            }
        }
    }

    /// The newest recorded vote in Parliament, saying which chamber it was in.
    @ViewBuilder private var latestVoteCard: some View {
        let newest = [store.commons, store.senate].compactMap { d in d.flatMap { d in d.votes.first.map { (d, $0) } } }
            .max { $0.1.date < $1.1.date }
        if let (data, vote) = newest {
            NavigationLink {
                if let lists = data.lists(for: vote) {
                    VoteDetailView(vote: vote, lists: lists, data: data)
                } else {
                    VotesScreen(embedded: true)
                }
            } label: {
                VStack(alignment: .leading, spacing: 6) {
                    Label("Latest vote", systemImage: "building.columns").font(.caption.weight(.semibold)).foregroundStyle(.purple)
                    Text(vote.title).font(.subheadline.weight(.semibold)).foregroundStyle(.primary)
                        .lineLimit(4).multilineTextAlignment(.leading)
                    // What was voted on: "Passed" on a debate motion doesn't mean the bill in the title passed.
                    Text(vote.voteKind.label).font(.caption.weight(.medium)).foregroundStyle(.secondary)
                        .multilineTextAlignment(.leading)
                    Spacer(minLength: 0)
                    Text(vote.resultLabel).font(.caption2.weight(.bold))
                        .foregroundStyle(vote.passed ? .green : .red)
                        .padding(.horizontal, 6).padding(.vertical, 2)
                        .background((vote.passed ? Color.green : .red).opacity(0.15), in: .capsule)
                        .fixedSize()
                    Text("\(data.isSenate ? "Senate" : "House of Commons") · \(vote.displayDate)")
                        .font(.caption).foregroundStyle(.secondary).lineLimit(2).multilineTextAlignment(.leading)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                .padding()
                .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 20, style: .continuous))
            }
            .buttonStyle(.plain)
        }
    }

    /// The soonest scheduled election coming up, as a countdown.
    @ViewBuilder private var nextElectionCard: some View {
        if let (j, date) = Jurisdiction.upcoming.first {
            let days = Calendar.current.dateComponents([.day], from: Calendar.current.startOfDay(for: .now),
                                                       to: Calendar.current.startOfDay(for: date)).day ?? 0
            VStack(alignment: .leading, spacing: 6) {
                Label("Next election ›", systemImage: "calendar").font(.caption.weight(.semibold)).foregroundStyle(.blue)
                HStack(alignment: .firstTextBaseline, spacing: 4) {
                    Text("\(days)").font(.system(.largeTitle, design: .rounded).weight(.bold)).monospacedDigit()
                    Text(days == 1 ? "day" : "days").font(.subheadline).foregroundStyle(.secondary)
                }
                Text(j.label).font(.subheadline.weight(.semibold)).lineLimit(1).minimumScaleFactor(0.8)
                Text(date.formatted(.dateTime.weekday(.abbreviated).day().month(.abbreviated).year()))
                    .font(.caption).foregroundStyle(.secondary)
                Text("Fixed by law, but it can be called sooner.")
                    .font(.caption2).foregroundStyle(.secondary)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .padding()
            .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 20, style: .continuous))
            .accessibilityElement(children: .combine)
        }
    }

    // MARK: Tiles

    private func subtitle(_ m: AppModule) -> String {
        switch m {
        case .map:
            return "\(app.jurisdiction.label) by riding"
        case .results:
            if let info = store.elections(for: .federal).last, let e = store.election(info.id),
               let lead = e.summary.max(by: { $0.seats < $1.seats }) {
                return "Federal \(String(info.year)): \(lead.party.name) \(lead.seats)"
            }
            return "Seats and votes"
        case .history:
            let first = store.elections.map(\.year).min()
            return "\(store.elections.count) elections" + (first.map { " since \(String($0))" } ?? "")
        case .votes:
            if let c = store.commons, let newest = c.votes.first {
                return "\(c.votes.count) House votes · newest \(newest.displayDate)"
            }
            return "How MPs voted"
        case .policies:
            return store.policies.map { "How parties voted on \($0.policies.count) policies" } ?? "How parties voted, by topic"
        case .economy:
            if let r = EconomyStore.shared.data?.cashRate.latest {
                return "Policy rate \(String(format: "%.2f", r.rate))%"
            }
            return "Prices, jobs, budget, crime"
        case .current:
            return "Who sits in all \(store.chambers.count + 1) legislatures now"
        case .parties:
            return "Official websites"
        case .watch:
            let n = WatchStore.shared.videos.videos.count
            return n == 0 ? "Parliament on video" : "\(n.formatted()) videos"
        case .taxes:
            return "\(TaxChangesStore.shared.data?.changes.count ?? 0) changes since 2006"
        case .promises:
            let n = PromiseStore.shared.promiseCount
            return n == 0 ? "Governments' promises" : "\(n) promises · \(PromiseStore.shared.governments.count) governments"
        case .donations:
            return "Donors and spending"
        case .cyber:
            return "Alerts and help"
        }
    }

    private func hide(_ m: AppModule) {
        var h = HomeLayout.hidden(hiddenTiles)
        h.insert(m)
        hiddenTiles = HomeLayout.encode(h)
    }
}

/// A section title with an optional link on the right ("See all").
private struct SectionHeader: View {
    let title: String
    var action: String? = nil
    var perform: () -> Void = {}

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(title).font(.title3.bold())
            Spacer()
            if let action {
                Button(action, action: perform).font(.subheadline)
            }
        }
        .padding(.top, 6)
    }
}

/// One legislature in the "Who governs" strip: who governs, then its seats as they are today
/// (federally the House and the Senate; the provinces and territories have one house).
private struct GovernsChip: View {
    let jurisdiction: Jurisdiction
    private let name: String
    private let color: Color
    private let houses: [(name: String, colors: [Color], majority: Int, line: String, color: Color)]

    @MainActor init?(jurisdiction j: Jurisdiction, store: DataStore) {
        jurisdiction = j
        // The government is the party of the premier or prime minister in office.
        let leader = store.leaders(of: j).last { $0.isCurrent }
        func house(_ name: String, _ members: [Party], seats: Int, majority: Int) -> (name: String, colors: [Color], majority: Int, line: String, color: Color)? {
            guard !members.isEmpty else { return nil }
            let sorted = members.sorted { $0.benchOrder < $1.benchOrder }.map(\.color)
            let empty = Array(repeating: Hemicycle.uncalledColor, count: max(0, seats - members.count))
            let governing = leader.map(\.party) ?? .OTH
            let own = members.count { $0 == governing }
            return (name, sorted + empty, majority, j.hasNoParties ? "\(seats) members" : "\(own)/\(seats)", j.hasNoParties ? Party.NON.color : governing.color)
        }
        if j == .federal {
            guard let c = store.commons, let h = house("House", c.people.map(\.partyValue), seats: c.seats, majority: c.seats / 2 + 1) else { return nil }
            let groups = store.senate.map { s in s.people.map(\.partyValue).sorted { $0.benchOrder < $1.benchOrder } } ?? []
            let largest = Dictionary(grouping: groups, by: \.self).max { $0.value.count < $1.value.count }
            houses = [h] + (largest.map { top in
                [("Senate", groups.map(\.color) + Array(repeating: Hemicycle.uncalledColor, count: max(0, (store.senate?.seats ?? 0) - groups.count)), 0,
                  "\(groups.count)/\(store.senate?.seats ?? 0)", Color.secondary)]
            } ?? [])
        } else {
            guard let c = store.chambers[j.rawValue],
                  let h = house(j == .qc ? "Assembly" : j == .on ? "Legislature" : "Assembly", c.members.map(\.partyValue), seats: c.seats,
                                majority: j.hasNoParties ? 0 : c.seats / 2 + 1) else { return nil }
            houses = [h]
        }
        name = j.hasNoParties ? "No parties" : leader.map { $0.party == .OTH ? $0.partyName : $0.party.shortName } ?? ""
        color = houses[0].color
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                // Place and government at the same size; the place in grey so the government stands out.
                Text(jurisdiction == .federal ? "Canada" : jurisdiction.shortLabel).foregroundStyle(.secondary)
                Circle().fill(color).frame(width: 7, height: 7)
                Text(name).lineLimit(1)
            }
            .font(.subheadline.weight(.semibold))
            HStack(alignment: .top, spacing: 10) {
                ForEach(houses, id: \.name) { h in
                    VStack(alignment: .leading, spacing: 3) {
                        Hemicycle(colors: h.colors, majority: h.majority).frame(width: 72).allowsHitTesting(false)
                        HStack(spacing: 3) {
                            Circle().fill(h.color).frame(width: 5, height: 5)
                            Text(jurisdiction == .federal ? "\(h.name) \(h.line)" : h.line).font(.caption2).foregroundStyle(.secondary).monospacedDigit()
                                .lineLimit(1).fixedSize()
                        }
                    }
                }
            }
        }
        .padding(.horizontal, 12).padding(.vertical, 10)
        .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 16, style: .continuous))
        .contentShape(.rect(cornerRadius: 16))
        .accessibilityElement(children: .combine)
    }
}

private struct ModuleTile: View {
    let module: AppModule
    let subtitle: String

    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: module.symbol)
                .font(.system(size: 16, weight: .semibold))
                .foregroundStyle(.white)
                .frame(width: 34, height: 34)
                .background(module.color.gradient, in: .rect(cornerRadius: 9, style: .continuous))
            VStack(alignment: .leading, spacing: 1) {
                Text(module.title).font(.subheadline.weight(.semibold)).foregroundStyle(.primary)
                    .fixedSize(horizontal: false, vertical: true)
                // Wraps rather than cutting off with "…" (the tiles in a row stay the same height).
                Text(subtitle).font(.caption).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 0)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
        .padding(12)
        .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 20, style: .continuous))
        .contentShape(.rect(cornerRadius: 20))
        .accessibilityElement(children: .combine)
    }
}

private struct IconBadge: View {
    let module: AppModule
    var body: some View {
        Image(systemName: module.symbol)
            .font(.system(size: 13, weight: .semibold)).foregroundStyle(.white)
            .frame(width: 28, height: 28)
            .background(module.color.gradient, in: .rect(cornerRadius: 7, style: .continuous))
    }
}

// MARK: - Customise Home

struct HomeCustomizeView: View {
    @AppStorage(HomeLayout.orderKey) private var savedOrder = ""
    @AppStorage(HomeLayout.hiddenKey) private var savedHidden = ""
    @State private var order: [AppModule] = []
    @State private var hidden: Set<AppModule> = []
    /// Switches can't be flipped while rows are draggable, so reordering is its own mode.
    @State private var editMode = EditMode.inactive
    @AppStorage(HomeLayout.showEconomyKey) private var showEconomyCard = true
    @AppStorage(HomeLayout.showTaxesKey) private var showTaxCard = true

    var body: some View {
        List {
            Section {
                Toggle(isOn: $showEconomyCard) {
                    Label("Economy at a glance", systemImage: "chart.line.uptrend.xyaxis")
                }
                Toggle(isOn: $showTaxCard) {
                    Label("Tax changes", systemImage: "building.columns")
                }
            } header: {
                Text("Cards on Home")
            } footer: {
                Text("The other cards always show.")
            }
            Section {
                ForEach(order) { module in
                    if editMode.isEditing {
                        Label { Text(module.title).foregroundStyle(hidden.contains(module) ? .secondary : .primary) }
                              icon: { IconBadge(module: module).opacity(hidden.contains(module) ? 0.4 : 1) }
                    } else {
                        Toggle(isOn: binding(module)) {
                            Label { Text(module.title) } icon: { IconBadge(module: module) }
                        }
                    }
                }
                .onMove(perform: editMode.isEditing ? { order.move(fromOffsets: $0, toOffset: $1); savedOrder = HomeLayout.encode(order) } : nil)
            } header: {
                Text("Tiles on Home")
            } footer: {
                Text(editMode.isEditing ? "Drag the handles to change the order, then tap Done Reordering."
                                        : "Switch off what you don't use. Tabs at the bottom of the screen are set separately.")
            }

            Section {
                NavigationLink {
                    TabBarCustomizeView()
                } label: {
                    Label("Customise Tab Bar", systemImage: "dock.rectangle")
                }
            } footer: {
                Text("Choose which sections are tabs at the bottom of the screen.")
            }

            Section {
                Button(editMode.isEditing ? "Done Reordering" : "Reorder Tiles",
                       systemImage: editMode.isEditing ? "checkmark" : "arrow.up.arrow.down") {
                    withAnimation { editMode = editMode.isEditing ? .inactive : .active }
                }
                Button("Show All and Reset Order", systemImage: "arrow.counterclockwise") {
                    withAnimation { savedOrder = ""; savedHidden = ""; showTaxCard = true; load() }
                }
                .disabled(savedOrder.isEmpty && savedHidden.isEmpty && showTaxCard)
            }
        }
        .environment(\.editMode, $editMode)
        .navigationTitle("Customise Home")
        .navigationBarTitleDisplayMode(.inline)
        .onAppear(perform: load)
    }

    private func load() {
        order = HomeLayout.ordered(savedOrder)
        hidden = HomeLayout.hidden(savedHidden)
    }

    private func binding(_ m: AppModule) -> Binding<Bool> {
        Binding(get: { !hidden.contains(m) }, set: { on in
            // Keep at least one tile so Home is never empty.
            if on { hidden.remove(m) } else if hidden.count < AppModule.allCases.count - 1 { hidden.insert(m) }
            savedHidden = HomeLayout.encode(hidden)
        })
    }
}

// MARK: - Customise Tab Bar

struct TabBarCustomizeView: View {
    @AppStorage(TabBarLayout.key) private var saved = ""
    @State private var tabs: [AppModule] = []

    private var others: [AppModule] { AppModule.allCases.filter { !tabs.contains($0) } }
    private var isFull: Bool { tabs.count >= TabBarLayout.maximum }

    var body: some View {
        List {
            Section {
                Label {
                    Text("Home")
                } icon: {
                    Image(systemName: "house.fill").font(.system(size: 13, weight: .semibold)).foregroundStyle(.white)
                        .frame(width: 28, height: 28).background(Color.blue.gradient, in: .rect(cornerRadius: 7))
                }
                .foregroundStyle(.secondary)
                .moveDisabled(true)
                ForEach(tabs) { tab in
                    HStack(spacing: 12) {
                        Button {
                            withAnimation { tabs.removeAll { $0 == tab }; save() }
                        } label: {
                            Image(systemName: "minus.circle.fill").font(.title3).foregroundStyle(.white, .red)
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel("Remove \(tab.title)")
                        Label { Text(tab.title) } icon: { IconBadge(module: tab) }
                    }
                }
                .onMove { tabs.move(fromOffsets: $0, toOffset: $1); save() }
            } header: {
                Text("In the Tab Bar")
            } footer: {
                Text("Home is always first. Drag the handles to reorder. Up to \(TabBarLayout.maximum) tabs after Home.")
            }

            Section {
                ForEach(others) { tab in
                    Button {
                        withAnimation { tabs.append(tab); save() }
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "plus.circle.fill").font(.title3)
                                .foregroundStyle(isFull ? Color.secondary : Color.green)
                            Label { Text(tab.title).foregroundStyle(.primary) } icon: { IconBadge(module: tab) }
                        }
                    }
                    .buttonStyle(.plain)
                    .disabled(isFull)
                }
            } header: {
                Text("More Tabs")
            } footer: {
                Text(isFull ? "Remove a tab above to add another." : "Sections not in the tab bar are always on Home.")
            }

            Section {
                Button("Reset to Default", systemImage: "arrow.counterclockwise") {
                    withAnimation { saved = ""; tabs = TabBarLayout.tabs("") }
                }
                .disabled(saved.isEmpty)
            }
        }
        .environment(\.editMode, .constant(.active))
        .navigationTitle("Customise Tab Bar")
        .navigationBarTitleDisplayMode(.inline)
        .onAppear { tabs = TabBarLayout.tabs(saved) }
    }

    private func save() { saved = HomeLayout.encode(tabs) }
}


/// One party's seats on the result card, on one line: "● 169 Liberal".
private struct SeatCell: View {
    let color: Color
    let seats: Int
    let name: String
    var body: some View {
        HStack(spacing: 5) {
            Circle().fill(color).frame(width: 8, height: 8)
            Text("\(seats)").font(.subheadline.weight(.semibold)).monospacedDigit().foregroundStyle(.primary).fixedSize()
            Text(name).font(.subheadline).foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.75)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}


