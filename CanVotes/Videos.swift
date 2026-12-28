import SwiftUI
import WebKit

// MARK: - Store

/// Everything the Watch section shows: recordings (videos.json), election debates (debates.json) and the sitting
/// calendars (sittings.json), plus what the channels have posted since those files were built.
@MainActor
@Observable
final class WatchStore {
    static let shared = WatchStore()

    private(set) var videos = VideoLibrary(nil)
    private(set) var debates: [Debate] = []
    private(set) var sittings: [ChamberSittings] = []
    /// The day the calendars were read, yyyy-MM-dd.
    private(set) var sittingsRead: String?
    /// When every channel was last asked for new videos, and how many didn't answer.
    private(set) var checked: Date?
    private(set) var unanswered = 0
    private var data: VideoData?
    private var newer: [String: [ParliamentVideo]] = [:]
    private var loading: Task<Void, Never>?
    private var refreshing = false
    private static let files = ["videos.json", "debates.json", "sittings.json"]
    /// Recordings found through the feeds are kept, so one seen last week doesn't drop out when newer ones push it off.
    private static var saved: URL { URL.cachesDirectory.appending(path: "watch-newer.json") }

    func debates(for electionID: String) -> [Debate] { debates.filter { $0.election == electionID } }

    /// Reads the files once, off the main thread.
    func load() async {
        if loading == nil { loading = Task { await read() } }
        await loading?.value
    }

    private func read() async {
        let kept = Self.saved
        let (data, newer, debates, sittings) = await Task.detached(priority: .utility) {
            (DataStore.loadNewest("videos.json", as: VideoData.self),
             (try? Data(contentsOf: kept)).flatMap { try? JSONDecoder().decode([String: [ParliamentVideo]].self, from: $0) } ?? [:],
             DataStore.loadNewest("debates.json", as: DebateData.self)?.debates ?? [],
             DataStore.loadNewest("sittings.json", as: SittingData.self))
        }.value
        self.data = data
        self.newer = newer
        self.debates = debates
        self.sittings = sittings?.chambers ?? []
        sittingsRead = sittings?.read
        await rebuild()
    }

    private func rebuild() async {
        let data = data, newer = newer
        videos = await Task.detached(priority: .utility) { VideoLibrary(data, newer: newer) }.value
    }

    /// Asks each channel's public feed for its newest videos: at most every ten minutes, unless `now`.
    func refresh(now force: Bool = false) async {
        await load()
        guard !refreshing, force || checked.map({ -$0.timeIntervalSinceNow > 590 }) ?? true else { return }
        refreshing = true
        defer { refreshing = false }
        if RemoteData.isConfigured, let updated = try? await RemoteData.sync(Self.files, skippingFailures: true), !updated.isEmpty {
            await read()
        }
        var missed = 0
        await withTaskGroup(of: (String, [ParliamentVideo]?).self) { group in
            for feed in data?.feeds ?? [] {
                group.addTask {
                    guard let url = ChannelFeed.url(feed.channel), let xml = try? await BroadcastService.read(url) else { return (feed.channel, nil) }
                    return (feed.channel, ChannelFeed.videos(xml, for: feed))
                }
            }
            for await (channel, found) in group {
                guard let found else { missed += 1; continue }
                let ids = Set(found.map(\.id))
                newer[channel] = Array((found + (newer[channel] ?? []).filter { !ids.contains($0.id) }).prefix(400))
            }
        }
        guard !Task.isCancelled else { return }
        checked = .now
        unanswered = missed
        if let json = try? JSONEncoder().encode(newer) { try? json.write(to: Self.saved, options: .atomic) }
        await rebuild()
    }
}

// MARK: - Debates (built by tools/build_debates.py from official broadcaster uploads)

struct DebateData: Codable { let debates: [Debate] }

struct Debate: Codable, Identifiable, Hashable {
    let election: String
    let title: String
    let date: String
    let host: String
    let note: String
    let videos: [DebateVideo]
    var id: String { election + title }
    /// "Federal 2025", "Quebec 2026".
    var electionLabel: String {
        let parts = election.split(separator: "-")
        let j = String(parts.first ?? "")
        let name = j == "fed" ? "Federal" : (Jurisdiction(rawValue: j)?.label ?? j.uppercased())
        return "\(name) \(parts.last ?? "")"
    }
    /// The video to lead with: the full debate if there is one.
    var featured: DebateVideo? { videos.first { $0.part == "full" } ?? videos.first }
    /// The length of the video it leads with, from where the debate begins.
    var fullLength: Int { featured.map { $0.len - ($0.start ?? 0) } ?? 0 }
    /// "Full debate" or "14 videos". Two full recordings are two broadcasters' uploads of the same debate.
    var contentsLabel: String { videos.count == 1 && videos[0].part == "full" ? "Full debate" : "\(videos.count) video\(videos.count == 1 ? "" : "s")" }
    var shortDate: String {
        VideoLibrary.day.date(from: date)?.formatted(.dateTime.day().month(.abbreviated).year()) ?? date
    }
    var dateLabel: String {
        VideoLibrary.day.date(from: date)?.formatted(.dateTime.weekday(.wide).day().month(.wide).year()) ?? date
    }
}

struct DebateVideo: Codable, Identifiable, Hashable {
    let id: String
    /// full | segment | closing | after | analysis | report
    let part: String
    let t: String
    /// The channel that posted it ("CPAC", "CBC News").
    let ch: String
    let d: String
    let len: Int
    /// Where the debate itself begins (seconds), when the recording opens with a pre-show.
    var start: Int? = nil
    var externalOnly: Bool? = nil
    var asVideo: ParliamentVideo { ParliamentVideo(id: id, t: t, k: "other", d: d, len: len, up: true, externalOnly: externalOnly) }
    var playback: VideoToPlay {
        let start = start ?? 0
        return VideoToPlay(video: asVideo, seconds: start,
                           note: start > 0 ? "Starts where the debate begins, \(start / 3600 > 0 ? "\(start / 3600) hr " : "")\(start % 3600 / 60) min into the recording." : nil,
                           channel: ch)
    }

    static let parts: [(key: String, title: String)] = [
        ("full", "Full debate"), ("segment", "From the debate"), ("closing", "Closing statements"),
        ("after", "Leaders speak to reporters"), ("analysis", "Analysis"), ("report", "News reports"),
    ]
}

/// One debate's videos, grouped by part, as list sections.
struct DebateSections: View {
    let debate: Debate
    @Binding var playing: VideoToPlay?
    var showsHeading = true

    var body: some View {
        if showsHeading {
            Section {
                VStack(alignment: .leading, spacing: 4) {
                    Text(debate.title).font(.headline)
                    Text("\(debate.dateLabel) · \(debate.host)").font(.subheadline).foregroundStyle(.secondary)
                    Text(debate.note).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
                .padding(.vertical, 2)
            }
        }
        ForEach(DebateVideo.parts, id: \.key) { part in
            let videos = debate.videos.filter { $0.part == part.key }
            if !videos.isEmpty {
                Section {
                    ForEach(videos) { v in
                        Button { playing = v.playback } label: { DebateVideoRow(video: v) }
                            .buttonStyle(.plain)
                    }
                } header: {
                    Text(part.title)
                } footer: {
                    if part.key == "full", videos.count > 1 { Text("The same debate, posted by more than one broadcaster or in more than one language.") }
                }
            }
        }
    }
}

private struct DebateVideoRow: View {
    let video: DebateVideo
    var body: some View {
        HStack(spacing: 12) {
            AsyncImage(url: video.asVideo.thumbnail) { image in
                image.resizable().scaledToFill()
            } placeholder: {
                Rectangle().fill(.quaternary).overlay { Image(systemName: "play.fill").foregroundStyle(.secondary) }
            }
            .frame(width: 112, height: 63)
            .clipShape(.rect(cornerRadius: 8))
            VStack(alignment: .leading, spacing: 3) {
                Text(video.t).font(.subheadline.weight(.medium)).lineLimit(3)
                Label([video.ch, video.asVideo.lengthLabel].compactMap(\.self).joined(separator: " · "), systemImage: "tv")
                    .labelStyle(.tight).font(.caption).foregroundStyle(.secondary).lineLimit(2)
            }
            Spacer(minLength: 0)
        }
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
        .accessibilityHint("Plays the video")
    }
}

/// A debate on its own page (opened from an election's results).
struct DebateView: View {
    let debate: Debate
    @State private var playing: VideoToPlay?
    var body: some View {
        List { DebateSections(debate: debate, playing: $playing) }
            .listStyle(.insetGrouped)
            .navigationTitle("Leaders’ debate")
            .navigationBarTitleDisplayMode(.inline)
            .sheet(item: $playing) { VideoPlayerSheet(item: $0) }
    }
}

// MARK: - Watch page

/// Chamber broadcasts, then the most recent recording across the legislatures.
struct WatchScreen: View {
    @State private var board = BroadcastBoard()
    @Environment(\.scenePhase) private var phase
    var embedded = false
    private let store = WatchStore.shared
    @State private var search = ""
    @State private var playing: VideoToPlay?

    private var debates: [Debate] { store.debates.sorted { $0.date > $1.date } }
    private let rows: [(VideoListScreen.Filter, String)] = [
        (.all, "Recent recordings"), (.qt, "Question Period"), (.press, "Press conferences"),
        (.committees, "Committees and hearings"), (.sittings, "Sittings"),
    ]

    var body: some View {
        StackRoot(embedded: embedded) {
            Group {
                if search.trimmingCharacters(in: .whitespaces).isEmpty {
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 26) {
                            LiveNowSection(board: board)
                            if let newest = store.videos.videos.first {
                                Button { playing = VideoToPlay(video: newest, seconds: 0) } label: {
                                    VStack(alignment: .leading, spacing: 8) {
                                        Thumb(id: newest.id, len: newest.len, high: true)
                                        Label("Latest recording · \(newest.publisher)", systemImage: "play.circle.fill")
                                            .font(.subheadline.weight(.semibold)).foregroundStyle(.blue)
                                        Text(newest.t).font(.title3.bold()).multilineTextAlignment(.leading)
                                        Text(newest.dateLabel).font(.subheadline).foregroundStyle(.secondary)
                                    }
                                    .frame(maxWidth: 740, alignment: .leading)
                                    .padding(.horizontal)
                                }
                                .buttonStyle(.plain)
                            }
                            ParliamentBrowser(library: store.videos)
                            recordingShelves
                            if let first = debates.first, store.videos.isEmpty { FeaturedDebate(debate: first) }
                            ForEach(DebateScope.allCases) { scope in
                                let list = debates.filter(scope.includes)
                                if !list.isEmpty {
                                    ShelfHeader(title: scope.title, subtitle: scope.subtitle(list)) { DebatesListView(scope: scope) }
                                    Shelf { ForEach(list) { d in NavigationLink { DebateView(debate: d) } label: { DebateCard(debate: d) }.buttonStyle(.plain) } }
                                }
                            }
                            NavigationLink { VideoListScreen() } label: {
                                Label("All \(store.videos.videos.count.formatted()) recordings", systemImage: "list.bullet")
                                    .frame(maxWidth: .infinity)
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.large)
                            .padding(.horizontal)
                            Text(sourceNote)
                                .font(.caption).foregroundStyle(.secondary).padding(.horizontal)
                        }
                        .padding(.vertical, 12)
                    }
                    .background(Color(.systemGroupedBackground))
                    #if DEBUG
                    .modifier(DebugScroll())
                    #endif
                } else {
                    searchResults
                }
            }
            #if DEBUG
            .modifier(DebugRoute(search: $search, playing: $playing))
            #endif
            .searchable(text: $search, prompt: "Search videos or paste a YouTube link")
            .navigationTitle("Watch")
            .navigationBarTitleDisplayMode(.inline)
            .task(id: phase) {
                guard phase == .active else { return }
                while !Task.isCancelled {
                    await store.refresh()
                    try? await Task.sleep(for: .seconds(600))
                }
            }
            .task(id: phase) {
                if phase == .active { await board.monitor() }
            }
            .refreshable {
                async let live: Void = board.refresh()
                await store.refresh(now: true)
                await live
            }
            .sheet(item: $playing) { VideoPlayerSheet(item: $0) }
        }
    }

    private var sourceNote: String {
        var parts = ["Recordings and pictures come from the YouTube channels of CPAC, Parliament and the legislatures. CPAC’s go back to May 26, 2025, when this Parliament opened. Ontario, Saskatchewan, New Brunswick, Prince Edward Island, Yukon and Nunavut show their recordings on their own sites."]
        if let built = store.videos.fetched.flatMap(VideoLibrary.day.date(from:)) {
            parts.append("Channels were listed in full on \(built.formatted(.dateTime.month(.wide).day().year())). After that the app adds each channel’s newest 15 videos when you open Watch, so some in between can be missing.")
        }
        if store.unanswered > 0 { parts.append("\(store.unanswered) channel\(store.unanswered == 1 ? "" : "s") didn’t answer the last check.") }
        parts.append("Leaders’ debates are from the organizers’ and broadcasters’ own uploads; none was found for 2008 or 2011.")
        return parts.joined(separator: " ")
    }

    @ViewBuilder private var recordingShelves: some View {
        ForEach(rows, id: \.1) { filter, title in
            let videos = Array(store.videos.videos.dropFirst().lazy.filter { filter.includes($0) }.prefix(12))
            if !videos.isEmpty {
                ShelfHeader(title: title, subtitle: nil) { VideoListScreen(filter: filter) }
                Shelf {
                    ForEach(videos) { v in
                        Button { playing = VideoToPlay(video: v, seconds: 0) } label: { VideoCard(video: v) }
                            .buttonStyle(.plain)
                    }
                }
            }
        }
    }

    private var searchResults: some View {
        let q = search.trimmingCharacters(in: .whitespaces)
        let ds = debates.filter { $0.matches(q) }
        let selected = Jurisdiction.matching(q)
        let vs = store.videos.videos.filter { video in
            if let selected { return video.jurisdiction == selected }
            return video.matches(q)
        }
        return List {
            if let place = selected {
                ParliamentDestination(place: place) {
                    Label(place.label + (store.videos.counts[place] == nil ? " broadcasts" : " recordings"), systemImage: "building.columns")
                }
            }
            if !ds.isEmpty {
                Section("Debates") {
                    ForEach(ds) { d in NavigationLink { DebateView(debate: d) } label: { DebateListRow(debate: d) } }
                }
            }
            if !vs.isEmpty {
                Section("Recordings") {
                    ForEach(vs.prefix(100)) { v in
                        Button { playing = v.playback(for: search) } label: { VideoRow(video: v) }.buttonStyle(.plain)
                    }
                }
            }
            if ds.isEmpty && vs.isEmpty && selected == nil { ContentUnavailableView.search(text: q) }
        }
    }
}

/// Icon right beside its text: a list gives a Label's icon a wide column of its own.
struct TightLabelStyle: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 5) { configuration.icon; configuration.title }
    }
}

extension LabelStyle where Self == TightLabelStyle {
    static var tight: TightLabelStyle { TightLabelStyle() }
}

/// A row title with "See all".
private struct ShelfHeader<Destination: View>: View {
    let title: String
    let subtitle: String?
    @ViewBuilder var destination: () -> Destination
    var body: some View {
        NavigationLink { destination() } label: {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: 4) {
                        Text(title).font(.title3.bold()).foregroundStyle(.primary)
                        Image(systemName: "chevron.right").font(.subheadline.weight(.bold)).foregroundStyle(.secondary)
                    }
                    if let subtitle { Text(subtitle).font(.caption).foregroundStyle(.secondary) }
                }
                Spacer()
            }
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .padding(.horizontal)
        .padding(.bottom, -14)
        .accessibilityHint("See all")
    }
}

/// A horizontally scrolling row of cards.
private struct Shelf<Content: View>: View {
    @ViewBuilder var content: Content
    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            LazyHStack(alignment: .top, spacing: 12) { content }
                .padding(.horizontal)
        }
        .scrollClipDisabled()
    }
}

/// A 16:9 YouTube thumbnail with a length badge.
private struct Thumb: View {
    let id: String
    let len: Int
    var high = false
    var body: some View {
        Color(.tertiarySystemFill)
            .aspectRatio(16 / 9, contentMode: .fit)
            .overlay {
                AsyncImage(url: URL(string: "https://i.ytimg.com/vi/\(id)/\(high ? "hqdefault" : "mqdefault").jpg")) { image in
                    image.resizable().scaledToFill()
                } placeholder: {
                    Image(systemName: "play.fill").foregroundStyle(.secondary)
                }
            }
            .clipped()
            .overlay(alignment: .bottomTrailing) {
                if let length = ParliamentVideo(id: id, t: "", k: "other", d: "", len: len).lengthLabel {
                    Text(length)
                        .font(.caption2.weight(.semibold)).monospacedDigit()
                        .padding(.horizontal, 5).padding(.vertical, 2)
                        .background(.black.opacity(0.75), in: .rect(cornerRadius: 4))
                        .foregroundStyle(.white)
                        .padding(6)
                }
            }
            .clipShape(.rect(cornerRadius: 12, style: .continuous))
    }
}

/// The newest debate, big.
private struct FeaturedDebate: View {
    let debate: Debate
    var body: some View {
        NavigationLink { DebateView(debate: debate) } label: {
            VStack(alignment: .leading, spacing: 10) {
                if let v = debate.featured {
                    Thumb(id: v.id, len: debate.fullLength, high: true)
                        .overlay(alignment: .topLeading) {
                            Text("LATEST DEBATE").font(.caption2.weight(.heavy))
                                .padding(.horizontal, 7).padding(.vertical, 3)
                                .background(.red, in: .capsule).foregroundStyle(.white)
                                .padding(10)
                        }
                        .overlay {
                            Image(systemName: "play.fill").font(.title).foregroundStyle(.white)
                                .frame(width: 60, height: 60).background(.black.opacity(0.45), in: .circle)
                        }
                }
                VStack(alignment: .leading, spacing: 3) {
                    Text(debate.title).font(.title3.bold()).foregroundStyle(.primary).multilineTextAlignment(.leading)
                    Text("\(debate.electionLabel) · \(debate.shortDate) · \(debate.contentsLabel)")
                        .font(.subheadline).foregroundStyle(.secondary)
                }
            }
            .padding(.horizontal)
            .frame(maxWidth: 720, alignment: .leading)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
    }
}

/// One debate in the "Leaders' debates" row.
private struct DebateCard: View {
    let debate: Debate
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            if let v = debate.featured { Thumb(id: v.id, len: debate.fullLength) }
            Text(debate.title).font(.subheadline.weight(.semibold)).lineLimit(2).multilineTextAlignment(.leading)
                .frame(maxWidth: .infinity, alignment: .leading)
            Text("\(debate.electionLabel) · \(debate.shortDate)").font(.caption).foregroundStyle(.secondary).lineLimit(1)
        }
        .frame(width: 230)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }
}

/// One Parliament video in a row.
private struct VideoCard: View {
    let video: ParliamentVideo
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Thumb(id: video.id, len: video.len)
            Text(video.t).font(.subheadline.weight(.medium)).lineLimit(3).multilineTextAlignment(.leading)
                .frame(maxWidth: .infinity, alignment: .leading)
            Text((video.sourceLabel + " · ") + (VideoLibrary.day.date(from: video.d)?.formatted(.dateTime.day().month(.abbreviated).year()) ?? video.d))
                .font(.caption).foregroundStyle(.secondary)
        }
        .frame(width: 200)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }
}

/// Federal or provincial and territorial debates.
enum DebateScope: String, CaseIterable, Identifiable {
    case federal, provincial
    var id: String { rawValue }
    var title: String { self == .federal ? "Federal leaders’ debates" : "Provincial leaders’ debates" }
    func includes(_ d: Debate) -> Bool { d.isFederal == (self == .federal) }
    /// "2015 to 2025" or "BC, AB, SK".
    func subtitle(_ list: [Debate]) -> String {
        let years = list.compactMap { Int($0.date.prefix(4)) }
        if self == .federal, let lo = years.min(), let hi = years.max() { return "\(lo) to \(hi)" }
        let places = Jurisdiction.allCases.filter { j in list.contains { $0.election.hasPrefix(j.rawValue + "-") } }
        return places.map(\.shortLabel).joined(separator: ", ")
    }
}

extension Debate {
    var isFederal: Bool { election.hasPrefix("fed-") }
    func matches(_ q: String) -> Bool {
        q.isEmpty || "\(title) \(electionLabel) \(note) \(host)".localizedCaseInsensitiveContains(q)
    }
}

/// One election's debates, oldest first (opened from that election's results).
struct ElectionDebatesView: View {
    let debates: [Debate]
    let title: String
    var body: some View {
        List {
            Section {
                ForEach(debates.sorted { $0.date < $1.date }) { d in
                    NavigationLink { DebateView(debate: d) } label: { DebateListRow(debate: d) }
                }
            } footer: {
                Text("From the organizers’ and broadcasters’ own YouTube channels. All debates are also in Watch.")
            }
        }
        .listStyle(.insetGrouped)
        .navigationTitle(title)
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// The row on an election's results that opens its debates.
struct ElectionDebatesRow: View {
    let debates: [Debate]
    var body: some View {
        HStack {
            Image(systemName: "play.rectangle.fill").foregroundStyle(.red)
            VStack(alignment: .leading, spacing: 2) {
                Text(debates.count == 1 ? debates[0].title : "Leaders’ debates").font(.subheadline.weight(.medium)).foregroundStyle(.primary)
                Text(debates.count == 1 ? "\(debates[0].contentsLabel) · \(debates[0].shortDate)"
                     : "\(debates.count) debates · " + debates.sorted { $0.date < $1.date }.map(\.shortDate).joined(separator: ", "))
                    .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 0)
        }
    }
}

/// Every federal, or provincial and territorial, debate, grouped by election.
struct DebatesListView: View {
    var scope: DebateScope = .federal
    private let store = WatchStore.shared
    init(scope: DebateScope = .federal) { self.scope = scope }
    var body: some View {
        let groups = Dictionary(grouping: store.debates.filter(scope.includes), by: \.election).sorted { ($0.value.first?.date ?? "") > ($1.value.first?.date ?? "") }
        List {
            ForEach(groups, id: \.key) { _, debates in
                Section(debates.first?.electionLabel ?? "") {
                    ForEach(debates.sorted { $0.date < $1.date }) { d in
                        NavigationLink { DebateView(debate: d) } label: { DebateListRow(debate: d) }
                    }
                }
            }
            Section {} footer: {
                Text(scope == .federal ? "Only uploads by the organizer, a broadcaster that showed the debate, CPAC or a news network are listed. None was found for the 2008 and 2011 debates."
                     : "Only uploads by the organizer, a broadcaster that showed the debate, CPAC or a news network are listed, so some debates are missing. None was found for Yukon, the Northwest Territories or Nunavut.")
            }
        }
        .listStyle(.insetGrouped)
        .navigationTitle(scope.title)
        .navigationBarTitleDisplayMode(.inline)
    }
}

private struct DebateListRow: View {
    let debate: Debate
    var body: some View {
        HStack(spacing: 12) {
            if let v = debate.featured { Thumb(id: v.id, len: debate.fullLength).frame(width: 112) }
            VStack(alignment: .leading, spacing: 3) {
                Text(debate.title).font(.subheadline.weight(.semibold)).lineLimit(2)
                Text("\(debate.shortDate) · \(debate.host)").font(.caption).foregroundStyle(.secondary).lineLimit(2)
            }
        }
        .accessibilityElement(children: .combine)
    }
}

private extension Jurisdiction {
    /// The legislature's own page for live and past video.
    var broadcast: URL? { ChamberBroadcast.directory.first { $0.place == self }?.url }

    /// Where its past sittings are, when that isn't the same page.
    var pastSittings: URL? {
        self == .qc ? URL(string: "https://www.assnat.qc.ca/en/video-audio/archives-parlementaires/travaux-assemblee/index.html") : broadcast
    }

    static func matching(_ text: String) -> Jurisdiction? {
        allCases.first {
            // "on" on the way to another word isn't Ontario; "ON" is.
            ($0.shortLabel.caseInsensitiveCompare(text) == .orderedSame && !["on", "On"].contains(text)) ||
            $0.label.caseInsensitiveCompare(text) == .orderedSame
        }
    }
}

private struct ParliamentDestination<Content: View>: View {
    let place: Jurisdiction
    @ViewBuilder var label: () -> Content
    var body: some View {
        // No official YouTube channel was found for some legislatures: open their own video page.
        if WatchStore.shared.videos.counts[place] == nil, let url = place.broadcast {
            Link(destination: url, label: label)
                .accessibilityHint("Opens the legislature’s own video page")
        } else {
            NavigationLink { VideoListScreen(parliament: place) } label: { label() }
        }
    }
}

private struct ParliamentBrowser: View {
    let library: VideoLibrary
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .firstTextBaseline) {
                Text("Browse by legislature").font(.headline)
                Spacer()
                NavigationLink("All videos") { VideoListScreen() }.font(.subheadline)
            }
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 9),
                                      count: textSize.isAccessibilitySize ? 2 : 3), spacing: 9) {
                ForEach(Jurisdiction.allCases) { place in
                    let external = library.counts[place] == nil
                    let count = library.counts[place, default: 0]
                    ParliamentDestination(place: place) {
                        VStack(alignment: .leading, spacing: 4) {
                            HStack(spacing: 2) {
                                Text(place.shortLabel).font(.subheadline.bold()).foregroundStyle(.primary)
                                Spacer(minLength: 0)
                                Image(systemName: external ? "arrow.up.right" : "chevron.right")
                                    .font(.caption2.weight(.semibold)).foregroundStyle(.secondary)
                            }
                            Text(external ? "Broadcasts" : "\(count.formatted()) videos")
                                .font(.caption).foregroundStyle(external ? Color.accentColor : Color.secondary)
                                .lineLimit(1).minimumScaleFactor(0.8)
                        }
                        .padding(.horizontal, 12).padding(.vertical, 11)
                        .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 14))
                        .contentShape(.rect)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(place.label + (external ? " broadcasts" : " · \(count) videos"))
                    .accessibilityIdentifier("watch.\(place.rawValue)")
                }
            }
        }
        .padding(.horizontal)
    }
}

/// Every recording, with separate selectors for legislature and type of recording.
struct VideoListScreen: View {
    private let store = WatchStore.shared
    @State var filter: Filter = .all
    @State var parliament: Jurisdiction?
    @State private var search = ""
    @State private var playing: VideoToPlay?
    @State private var dayLimit = 45

    init(filter: Filter = .all, parliament: Jurisdiction? = nil) {
        _filter = State(initialValue: filter)
        _parliament = State(initialValue: parliament)
    }

    enum Filter: String, CaseIterable, Identifiable {
        case all = "All", qt = "Question Period", press = "Press conferences", committees = "Committees", sittings = "Sittings",
             statements = "Members’ statements", programs = "Programs", debates = "Leaders’ debates"
        var id: String { rawValue }
        func includes(_ v: ParliamentVideo) -> Bool {
            switch self {
            case .all: true
            case .debates: false
            case .sittings: v.k == "sitting"
            case .statements: v.k == "statement"
            case .programs: v.k == "program"
            case .qt: v.k == "qt"
            case .committees: v.k == "committee"
            case .press: v.k == "press"
            }
        }
    }

    /// What the list doesn't have, so that an old newest date isn't read as "nothing since".
    private var leftOut: String {
        guard let parliament, let n = store.videos.undated[parliament], n > 0 else { return "" }
        return " About \(n.formatted()) more had no known date when this list was built, so they aren’t in it."
    }

    private var recordings: [ParliamentVideo] {
        guard let parliament else { return store.videos.videos }
        return store.videos.videos.filter { $0.jurisdiction == parliament }
    }

    var body: some View {
        let scope = recordings
        let q = search.trimmingCharacters(in: .whitespacesAndNewlines)
        let selected = Jurisdiction.matching(q)
        let shown = scope.filter { video in
            guard filter.includes(video) else { return false }
            if let selected { return video.jurisdiction == selected }
            return video.matches(q)
        }
        let days = Dictionary(grouping: shown, by: \.d).sorted { $0.key > $1.key }
        List {
            controls(scope)
            if filter == .debates {
                if store.debates.isEmpty {
                    ContentUnavailableView("No debates yet", systemImage: "person.2.wave.2")
                }
                ForEach(store.debates.filter { $0.matches(q) }.sorted { $0.date > $1.date }) { d in DebateSections(debate: d, playing: $playing) }
            } else if scope.isEmpty {
                ContentUnavailableView("No videos yet", systemImage: "play.rectangle",
                                       description: Text("Pull down to check for updates."))
            } else if shown.isEmpty {
                ContentUnavailableView.search(text: search)
            } else {
                ForEach(Array(days.prefix(dayLimit)), id: \.key) { day, videos in
                    Section(videos[0].dayLabel) {
                        ForEach(videos) { v in
                            Button { playing = v.playback(for: search) } label: { VideoRow(video: v) }
                                .buttonStyle(.plain)
                        }
                    }
                }
                if days.count > dayLimit {
                    Button("Show older recordings") { dayLimit += 45 }
                }
            }
        }
        .searchable(text: $search, prompt: "Search videos or paste a link")
        .navigationTitle(parliament?.label ?? (filter == .all ? "All recordings" : filter.rawValue))
        .navigationBarTitleDisplayMode(.inline)
        .onChange(of: search) { dayLimit = 45 }
        .onChange(of: filter) { dayLimit = 45 }
        .onChange(of: parliament) { filter = .all; dayLimit = 45; search = "" }
        .task { await store.refresh() }
        .refreshable { await store.refresh(now: true) }
        .sheet(item: $playing) { VideoPlayerSheet(item: $0) }
    }

    private func controls(_ scope: [ParliamentVideo]) -> some View {
        Section {
            Picker("Legislature", selection: $parliament) {
                Text("All").tag(Jurisdiction?.none)
                ForEach(Jurisdiction.allCases.filter { store.videos.counts[$0] != nil }) { j in
                    Text(j.label).tag(Optional(j))
                }
            }
            if let parliament {
                ForEach(store.videos.channels.filter { $0.jurisdiction == parliament }) { source in
                    Link(destination: source.url) {
                        HStack {
                            Label(source.name, systemImage: "play.rectangle.fill").font(.subheadline)
                            Spacer(minLength: 4)
                            Image(systemName: "arrow.up.right").font(.caption)
                        }
                    }
                }
            }
            let options = Filter.allCases.filter { f in
                parliament == nil || f == .all || scope.contains(where: f.includes)
            }
            if options.count > 1 {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach(options) { f in
                            Button { filter = f } label: {
                                Text(f.rawValue).font(.subheadline.weight(.medium))
                                    .padding(.horizontal, 14).padding(.vertical, 7)
                                    .background(filter == f ? Color.accentColor : Color.secondary.opacity(0.15), in: .capsule)
                                    .foregroundStyle(filter == f ? .white : .primary)
                            }
                            .buttonStyle(.borderless)
                            .accessibilityAddTraits(filter == f ? .isSelected : [])
                        }
                    }
                }
                .listRowInsets(EdgeInsets(top: 8, leading: 12, bottom: 8, trailing: 12))
            }
        } footer: {
            if filter == .debates {
                Text("Debates come from the organizers’ and broadcasters’ YouTube channels.")
            } else if parliament == .federal {
                Text("\(scope.count.formatted()) recordings. CPAC posts Question Period, news conferences and programs on YouTube, not whole sittings or committee meetings: those are on ParlVU and Senate ParlVU, linked under Live Now.\(leftOut)")
            } else if parliament != nil {
                Text("\(scope.count.formatted()) recordings. The date is the one in the title or, where it says uploaded, the day it was posted. Some videos can only play on YouTube.\(leftOut)")
            } else {
                Text("Recordings and pictures load from YouTube. The date is the one in the title or, where it says uploaded, the day it was posted.")
            }
        }
    }
}

struct VideoRow: View {
    let video: ParliamentVideo
    var body: some View {
        HStack(spacing: 12) {
            AsyncImage(url: video.thumbnail) { image in
                image.resizable().scaledToFill()
            } placeholder: {
                Rectangle().fill(.quaternary).overlay { Image(systemName: "play.fill").foregroundStyle(.secondary) }
            }
            .frame(width: 112, height: 63)
            .clipShape(.rect(cornerRadius: 8))
            VStack(alignment: .leading, spacing: 3) {
                Text(video.t).font(.subheadline.weight(.medium)).lineLimit(5)
                Label(subtitle, systemImage: video.kind.symbol)
                    .labelStyle(.tight).font(.caption).foregroundStyle(.secondary)
                if video.externalOnly == true {
                    Label("Watch on YouTube", systemImage: "arrow.up.right").labelStyle(.tight).font(.caption).foregroundStyle(.blue)
                }
            }
            Spacer(minLength: 0)
        }
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
        .accessibilityHint("Plays the video")
    }

    private var subtitle: String {
        [video.sourceLabel, video.kind == .other || video.t.hasPrefix(video.kind.label) ? nil : video.kind.label, video.lengthLabel, video.up == true ? "uploaded" : nil]
            .compactMap(\.self).joined(separator: " · ")
    }
}

#if DEBUG
/// Launch arguments for screenshots: `-debug.watchScroll 1200` scrolls the page; `-debug.watch` opens a sub-screen:
/// `list:bc`, `list:qt`, `debates:federal`, `debate:fed-2025`, `video:<id>`, `search:<text>`. Live Now has its own.
private struct DebugScroll: ViewModifier {
    @State private var position = ScrollPosition()
    func body(content: Content) -> some View {
        content.scrollPosition($position).task {
            let y = UserDefaults.standard.double(forKey: "debug.watchScroll")
            guard y > 0 else { return }
            // In steps, so the lazy rows on the way are laid out.
            for step in 1...8 {
                try? await Task.sleep(for: .seconds(0.6))
                position.scrollTo(y: y * Double(step) / 8)
            }
        }
    }
}

private struct DebugRoute: ViewModifier {
    @Binding var search: String
    @Binding var playing: VideoToPlay?
    @State private var page: String?
    func body(content: Content) -> some View {
        content.navigationDestination(item: $page) { route in
            let parts = route.split(separator: ":").map(String.init), value = parts.last ?? ""
            let store = WatchStore.shared
            switch parts[0] {
            case "debates": DebatesListView(scope: DebateScope(rawValue: value) ?? .federal)
            case "election": ElectionDebatesView(debates: store.debates(for: value), title: value)
            case "debate": if let d = store.debates.first(where: { $0.election == value }) { DebateView(debate: d) }
            default:
                if let place = Jurisdiction(rawValue: value) { VideoListScreen(parliament: place) }
                else { VideoListScreen(filter: ["qt": .qt, "press": .press, "debates": .debates, "sittings": .sittings][value] ?? .all) }
            }
        }
        .task {
            guard let route = UserDefaults.standard.string(forKey: "debug.watch") else { return }
            await WatchStore.shared.load()
            let value = String(route.split(separator: ":", maxSplits: 1).last ?? "")
            if route.hasPrefix("search:") { search = value }
            else if route.hasPrefix("video:") {
                playing = WatchStore.shared.debates.flatMap(\.videos).first { $0.id == value }?.playback
                    ?? WatchStore.shared.videos.videos.first { $0.id == value }.map { VideoToPlay(video: $0, seconds: 0) }
            } else { page = route }
        }
    }
}
#endif

// MARK: - Player

extension ParliamentVideo {
    /// Plays from the start, or from the moment in a pasted YouTube link.
    func playback(for search: String) -> VideoToPlay {
        let text = search.trimmingCharacters(in: .whitespacesAndNewlines)
        if text.contains(id), let link = URLComponents(string: text),
           let time = link.queryItems?.first(where: { $0.name == "t" || $0.name == "start" })?.value,
           let seconds = Int(time.hasSuffix("s") ? String(time.dropLast()) : time),
           seconds > 0, len == 0 || seconds < len {
            return VideoToPlay(video: self, seconds: seconds,
                               note: String(format: "Starting at %d:%02d from your link", seconds / 60, seconds % 60))
        }
        return VideoToPlay(video: self, seconds: 0)
    }
}

struct VideoToPlay: Identifiable {
    let video: ParliamentVideo
    let seconds: Int
    var note: String?
    /// The channel that posted it, when it isn't one of the legislatures' (debates).
    var channel: String? = nil
    var sourceName: String { channel ?? video.publisher }
    var id: String { "\(video.id)@\(seconds)" }
}

/// The official YouTube player (privacy-enhanced, no cookies until it plays), starting at a moment.
struct VideoPlayerSheet: View {
    let item: VideoToPlay
    @Environment(\.dismiss) private var dismiss
    @State private var unavailable = false

    var body: some View {
        NavigationStack {
            List {
                Section {
                    if unavailable || item.video.externalOnly == true, let url = item.video.youtubeURL(at: item.seconds) {
                        Button { UIApplication.shared.open(url) } label: {
                            Thumb(id: item.video.id, len: item.video.len, high: true)
                                .overlay {
                                    Label("Watch on YouTube", systemImage: "play.fill")
                                        .font(.headline).foregroundStyle(.white)
                                        .padding(12).background(.black.opacity(0.8), in: .capsule)
                                }
                        }
                        .buttonStyle(.plain)
                        .listRowInsets(EdgeInsets())
                        if item.video.externalOnly == true {
                            Text("The publisher allows playback on YouTube only.")
                                .font(.subheadline).foregroundStyle(.secondary)
                        } else {
                            Text("The in-app player couldn’t load. Open YouTube or try again here.")
                                .font(.subheadline).foregroundStyle(.secondary)
                            Button("Retry in-app player") { unavailable = false }
                        }
                    } else {
                        YouTubePlayer(id: item.video.id, start: item.seconds) { unavailable = true }
                            .aspectRatio(16 / 9, contentMode: .fit)
                            .listRowInsets(EdgeInsets())
                    }
                }
                Section {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(item.video.t).font(.headline)
                        Text(item.sourceName)
                            .font(.subheadline.weight(.medium))
                        Text(item.video.dateLabel)
                            .font(.subheadline).foregroundStyle(.secondary)
                        if let note = item.note { Text(note).font(.footnote).padding(.top, 2) }
                    }
                    if let url = item.video.youtubeURL(at: item.seconds) {
                        Button { UIApplication.shared.open(url) } label: { Label("Open in YouTube", systemImage: "arrow.up.right.square") }
                    }
                } footer: {
                    Text("From the YouTube channel of \(item.sourceName). Playing a video connects to YouTube.")
                }
            }
            .navigationTitle("Watch")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
        }
        .presentationDetents([.large])
    }
}

struct YouTubePlayer: UIViewRepresentable {
    let id: String
    let start: Int?
    let failed: @MainActor () -> Void

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.allowsInlineMediaPlayback = true
        config.mediaTypesRequiringUserActionForPlayback = []
        config.websiteDataStore = .nonPersistent()
        let web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = context.coordinator
        web.isOpaque = false
        web.backgroundColor = .black
        web.scrollView.isScrollEnabled = false
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) {
        // Omit the seek parameter on an active stream so the player joins at the live edge.
        let seek = start.map { "&start=" + String($0) } ?? ""
        let src = "https://www.youtube-nocookie.com/embed/" + id + "?playsinline=1&rel=0" + seek
        guard context.coordinator.loaded != src else { return }
        context.coordinator.loaded = src
        let html = """
        <!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
        <style>html,body{margin:0;height:100%;background:#000}iframe{position:absolute;inset:0;width:100%;height:100%;border:0}</style>
        </head><body><iframe src="\(src)" allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
        allowfullscreen referrerpolicy="strict-origin-when-cross-origin"></iframe></body></html>
        """
        // YouTube's player refuses requests that don't say who they come from: an app gives its bundle ID.
        web.loadHTMLString(html, baseURL: URL(string: "https://\((Bundle.main.bundleIdentifier ?? "com.stephenleung.canvotes").lowercased())"))
        context.coordinator.waitForPlayer()
    }

    static func dismantleUIView(_ web: WKWebView, coordinator: Coordinator) { coordinator.waiting?.cancel() }

    func makeCoordinator() -> Coordinator { Coordinator(failed: failed) }

    @MainActor final class Coordinator: NSObject, WKNavigationDelegate {
        var loaded = ""
        var waiting: Task<Void, Never>?
        let failed: @MainActor () -> Void
        init(failed: @escaping @MainActor () -> Void) { self.failed = failed }

        /// The player sits in a frame, and WebKit doesn't report a frame that never loads (no network, YouTube blocked):
        /// without an answer in 12 seconds, say so instead of leaving a black box.
        func waitForPlayer() {
            waiting?.cancel()
            waiting = Task { [weak self] in
                try? await Task.sleep(for: .seconds(12))
                if !Task.isCancelled { self?.failed() }
            }
        }

        func webView(_ webView: WKWebView, decidePolicyFor navigationResponse: WKNavigationResponse) async -> WKNavigationResponsePolicy {
            if !navigationResponse.isForMainFrame { waiting?.cancel() }
            return .allow
        }

        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { failed() }
        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
            if (error as NSError).code != NSURLErrorCancelled { failed() }
        }
        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
            if (error as NSError).code != NSURLErrorCancelled { failed() }
        }
    }
}

// MARK: - "Watch" buttons used elsewhere

/// On a recorded vote: what can be watched from that day, at the bottom of the vote's page.
struct WatchVoteSection: View {
    let vote: HouseVote
    let data: CommonsData

    var body: some View {
        Section("Watch") {
            if let place = data.province {
                WatchSittingButton(date: vote.date, time: vote.time, place: place)
            } else {
                if !data.isSenate { WatchVoteButton(date: vote.date, time: vote.time, place: .federal) }
                ParlVULink(date: vote.date, senate: data.isSenate)
            }
        }
    }

    /// "16:30" -> ", which was recorded at 4:30 pm"; nothing when the time isn't published.
    static func clock(_ time: String) -> String {
        let parts = time.split(separator: ":").compactMap { Int($0) }
        guard parts.count >= 2 else { return "" }
        return String(format: ", which was recorded at %d:%02d %@ local time", parts[0] % 12 == 0 ? 12 : parts[0] % 12, parts[1], parts[0] < 12 ? "am" : "pm")
    }
}

/// Question Period from the day of a vote, when it was posted. (For the House, CPAC doesn't post the votes themselves.)
struct WatchVoteButton: View {
    /// The day of the vote, yyyy-MM-dd.
    let date: String
    /// Local time of the vote, "HH:mm"; empty when it isn't published.
    let time: String
    let place: Jurisdiction

    var body: some View {
        if let v = WatchStore.shared.videos.questionPeriod(in: place, on: date) {
            PlayRow(title: "Watch Question Period from that day", video: v,
                    note: "Question Period from the day of the vote. It isn’t a recording of the vote\(WatchVoteSection.clock(time)).\(place == .federal ? " Whole sittings are on ParlVU, the House’s own service." : "")")
        }
    }
}

/// On a provincial or territorial vote: the legislature's own recordings of that day's sitting, or else that day's
/// Question Period and the legislature's video page.
struct WatchSittingButton: View {
    let date: String
    let time: String
    let place: Jurisdiction

    var body: some View {
        let sittings = WatchStore.shared.videos.sittings(in: place, on: date)
        ForEach(sittings) { v in
            PlayRow(title: "Watch that day’s sitting", detail: [v.t, v.lengthLabel].compactMap(\.self).joined(separator: " · "), video: v,
                    note: "The sitting on the day of the vote\(WatchVoteSection.clock(time)). It plays from the start: the recording isn’t marked with when the vote was taken.")
        }
        if sittings.isEmpty { WatchVoteButton(date: date, time: time, place: place) }
        if sittings.isEmpty, let url = place.pastSittings {
            Link(destination: url) {
                WatchRowLabel(title: "Look for that sitting on the legislature’s video page", detail: "The vote was on \(ChamberSittings.label(date)).", symbol: "play.rectangle")
            }
        }
    }
}

/// The chamber's own recordings, which include whole sittings. ParlVU can't be opened on a given day, so say which to pick.
private struct ParlVULink: View {
    let date: String
    let senate: Bool

    var body: some View {
        if let url = ChamberBroadcast.recordings(senate: senate) {
            let day = VideoLibrary.day.date(from: date)?.formatted(.dateTime.month(.wide).day().year()) ?? date
            Link(destination: url) {
                WatchRowLabel(title: "Find the whole sitting on \(senate ? "Senate ParlVU" : "ParlVU")",
                              detail: "It opens on the newest recordings: set the start and end date there to \(day).", symbol: "play.rectangle")
            }
        }
    }
}

/// Opens one recording. Each row owns its player sheet, so several can sit in one list.
private struct PlayRow: View {
    let title: String
    var detail: String? = nil
    let video: ParliamentVideo
    let note: String
    @State private var playing: VideoToPlay?

    var body: some View {
        Button { playing = VideoToPlay(video: video, seconds: 0, note: note) } label: {
            WatchRowLabel(title: title, detail: detail, symbol: "play.rectangle.fill")
        }
        .sheet(item: $playing) { VideoPlayerSheet(item: $0) }
    }
}

private struct WatchRowLabel: View {
    let title: String
    let detail: String?
    let symbol: String
    var body: some View {
        Label {
            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                if let detail { Text(detail).font(.caption).foregroundStyle(Color.secondary) }
            }
        } icon: { Image(systemName: symbol) }
    }
}
