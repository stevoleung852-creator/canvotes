import SwiftUI
import WebKit

/// Whether each chamber is sitting: what the legislature's own site says now, and otherwise its published calendar.
/// Where neither exists the status stays unavailable.
@MainActor @Observable
final class BroadcastBoard {
    private var reports: [Jurisdiction: (time: Date, status: ChamberBroadcast.Status)] = [:]
    private(set) var checked: Date?
    private(set) var checking = false
    /// Legislatures whose site didn't answer the last check.
    private(set) var silent: Set<Jurisdiction> = []
    /// "No answer from the House of Commons, Quebec and Nova Scotia at the last check."
    var silence: String? {
        let names = Jurisdiction.allCases.filter(silent.contains).map { $0 == .federal ? "the House of Commons" : $0.label }
        return names.isEmpty ? nil : "No answer from \(names.formatted(.list(type: .and))) at the last check."
    }

    func rows(at now: Date) -> [ChamberBroadcast] {
        let calendars = WatchStore.shared.sittings
        return ChamberBroadcast.directory.map { entry in
            var row = entry
            let day = ChamberGuide.date(row.place, at: now)
            let calendar = calendars.first { $0.place == row.place && $0.chamber == row.chamber }
            (row.status, row.detail) = calendar?.status(on: day) ?? (.unknown, nil)
            row.note = calendar?.note
            // The House's page speaks for the House only, not the Senate.
            guard row.chamber != .senate, BroadcastService.reporting.contains(row.place) else { return row }
            if let report = reports[row.place], (-30...300).contains(now.timeIntervalSince(report.time)) {
                switch report.status {
                case .site(let words) where calendar != nil: row.detail = row.status == .today ? (row.detail ?? words) : words
                case .live, .broadcasting: (row.status, row.detail) = (report.status, nil)
                default: row.status = report.status
                }
            } else if checking || checked == nil {
                row.status = .checking
            }
            return row
        }
    }

    func refresh() async {
        guard !checking, !Task.isCancelled else { return }
        checking = true
        defer { checking = false }
        await WatchStore.shared.load()
        // A slow or unavailable site must not delay the others.
        await withTaskGroup(of: (Jurisdiction, BroadcastService.Answer?).self) { group in
            for j in BroadcastService.reporting { group.addTask { (j, await BroadcastService.check(j)) } }
            for await (place, answer) in group where !Task.isCancelled {
                reports[place] = answer?.status.map { (.now, $0) }
                if answer == nil { silent.insert(place) } else { silent.remove(place) }
            }
        }
        guard !Task.isCancelled else { return }
        checked = .now
    }

    func monitor() async {
        while !Task.isCancelled {
            await refresh()
            try? await Task.sleep(for: .seconds(120))
        }
    }
}

struct LiveNowSection: View {
    let board: BroadcastBoard
    @State private var showAll = false
    @State private var playing: ChamberBroadcast?

    @ViewBuilder private func heading(live: Bool) -> some View {
        Image(systemName: "dot.radiowaves.left.and.right").foregroundStyle(live ? .red : Color.accentColor)
        Text("Live Now").font(.headline).lineLimit(1).accessibilityAddTraits(.isHeader)
    }

    private var allButton: some View {
        Button { showAll = true } label: {
            HStack(spacing: 4) {
                Text("All legislatures").font(.subheadline).lineLimit(1)
                Image(systemName: "chevron.right").font(.caption.bold())
            }.frame(minHeight: 40)
        }
        .accessibilityIdentifier("live.directory")
    }

    var body: some View {
        TimelineView(.periodic(from: .now, by: 20)) { context in
            let rows = board.rows(at: context.date)
            let live = rows.filter(\.status.isLive)
            let today = rows.filter(\.status.isToday)
            VStack(alignment: .leading, spacing: 8) {
                // Side by side, or one above the other when the text is large.
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: 7) {
                        heading(live: !live.isEmpty)
                        Spacer(minLength: 4)
                        allButton
                    }
                    VStack(alignment: .leading, spacing: 0) {
                        HStack(spacing: 7) { heading(live: !live.isEmpty) }
                        allButton
                    }
                }
                if live.isEmpty {
                    Text(message(rows, at: context.date))
                        .font(.subheadline).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if !live.isEmpty || !today.isEmpty {
                    VStack(spacing: 0) {
                        let visible = live + Array(today.prefix(max(0, 3 - live.count)))
                        ForEach(visible) { row in
                            if row.id != visible.first?.id { Divider().padding(.leading, 14) }
                            ChamberButton(row: row, compact: true, playing: $playing)
                                .padding(.horizontal, 14).padding(.vertical, 10)
                        }
                        if visible.count < live.count + today.count {
                            Divider()
                            Button("More sittings today (\(live.count + today.count - visible.count))") {
                                showAll = true
                            }.font(.subheadline).padding(12)
                        }
                    }
                    .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 16))
                }
            }
            .padding(.horizontal)
        }
        .sheet(isPresented: $showAll) { ChamberDirectory(board: board) }
        #if DEBUG
        // `-debug.live all` or `-debug.live qc.assembly` opens the list or one chamber's page (for screenshots).
        .task {
            guard let id = UserDefaults.standard.string(forKey: "debug.live") else { return }
            try? await Task.sleep(for: .seconds(2))
            if id == "all" { showAll = true } else { playing = ChamberBroadcast.directory.first { $0.id == id } }
        }
        #endif
        .sheet(item: $playing) { LiveStreamSheet(row: $0) }
    }

    private func message(_ rows: [ChamberBroadcast], at now: Date) -> String {
        if rows.contains(where: { $0.status == .checking }) { return "Checking which chambers are sitting…" }
        var text = "No chamber is confirmed to be sitting now."
        if rows.contains(where: { $0.status == .unknown }) { text += " Some legislatures don’t publish this." }
        // The soonest day on any of the calendars, and who sits then.
        let next = WatchStore.shared.sittings.compactMap { c in
            c.next(after: ChamberGuide.date(c.place, at: now)).map { (day: $0, name: c.chamber == .senate ? "Senate" : c.place == .federal ? "House of Commons" : c.place.label) }
        }
        if rows.allSatisfy({ !$0.status.isToday }), let day = next.map(\.day).min() {
            text += " Next on the published calendars: \(next.filter { $0.day == day }.map(\.name).formatted(.list(type: .and))), \(ChamberSittings.label(day))."
        }
        if let silence = board.silence { text += " " + silence }
        return text
    }
}

private struct ChamberDirectory: View {
    let board: BroadcastBoard
    @Environment(\.dismiss) private var dismiss
    @State private var playing: ChamberBroadcast?
    var body: some View {
        NavigationStack {
            TimelineView(.periodic(from: .now, by: 20)) { context in
                let rows = board.rows(at: context.date)
                List {
                    Section {
                        Text("Sitting now means the legislature’s own site says so; only the House of Commons and Quebec publish that. Sitting today is from the published calendar, which can change, and includes breaks. Tap a chamber for its own video page.")
                            .font(.subheadline).foregroundStyle(.secondary)
                        if let checked = board.checked {
                            Label("Last checked \(checked.formatted(date: .omitted, time: .shortened))", systemImage: "clock")
                                .font(.caption).foregroundStyle(.secondary)
                            if let silence = board.silence {
                                Label(silence + " Showing the published calendar where there is one.", systemImage: "wifi.exclamationmark")
                                    .font(.caption).foregroundStyle(.secondary)
                            }
                        }
                    }
                    forPlace(rows)
                    Section {
                        Text("The House, Quebec and Nova Scotia are checked every two minutes while Watch is open; the rest follow calendars read on \(calendarDay). No calendar could be read for Ontario, Prince Edward Island or Yukon, and Nova Scotia doesn’t publish one. Some video pages ask you to choose a chamber or accept viewing terms.")
                            .font(.footnote).foregroundStyle(.secondary)
                    }
                }
                .refreshable { await board.refresh() }
            }
            .navigationTitle("All legislatures")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button { Task { await board.refresh() } } label: {
                        if board.checking { ProgressView() } else { Image(systemName: "arrow.clockwise") }
                    }
                    .accessibilityLabel("Refresh broadcasts").disabled(board.checking)
                }
                ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
            }
        }
        .sheet(item: $playing) { LiveStreamSheet(row: $0) }
    }

    private var calendarDay: String {
        let read = WatchStore.shared.sittingsRead
        return read.flatMap(VideoLibrary.day.date(from:))?.formatted(.dateTime.month(.wide).day().year()) ?? "an earlier day"
    }

    private func forPlace(_ rows: [ChamberBroadcast]) -> some View {
        ForEach(Jurisdiction.allCases) { place in
            Section(place.label) {
                ForEach(rows.filter { $0.place == place }) { row in
                    ChamberButton(row: row, compact: false, playing: $playing)
                }
            }
        }
    }
}

private struct ChamberButton: View {
    let row: ChamberBroadcast
    let compact: Bool
    @Binding var playing: ChamberBroadcast?

    var body: some View {
        Button { playing = row } label: { content }
        .buttonStyle(.plain)
        .accessibilityIdentifier("live." + row.id)
        .accessibilityHint("Opens the legislature’s own video page")
    }

    private var content: some View {
        HStack(spacing: 12) {
            let live = row.status.isLive
            if compact {
                Image(systemName: "play.circle.fill")
                    .font(.title).foregroundStyle(live ? Color.red : Color.accentColor)
                    .accessibilityHidden(true)
            }
            VStack(alignment: .leading, spacing: 4) {
                Text(compact ? "\(row.place.shortLabel) · \(row.name)" : row.name)
                    .font(.subheadline.weight(.semibold)).multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                Label(row.status.label, systemImage: live ? "dot.radiowaves.left.and.right" :
                        row.status.isToday ? "calendar" : "circle")
                    .labelStyle(.tight).font(.caption.weight(live ? .bold : .regular))
                    .foregroundStyle(live ? .red : row.status.isToday ? Color.accentColor : Color.secondary)
                if let detail = row.detail {
                    Text(detail).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
                if !compact, let note = row.note {
                    Text(note).font(.caption2).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: 2)
            Image(systemName: compact ? "chevron.right" : "play.circle")
                .font(compact ? .caption.bold() : .title2)
                .foregroundStyle(compact ? Color.secondary : Color.accentColor)
                .accessibilityHidden(true)
        }
        .frame(maxWidth: .infinity, minHeight: 44)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }
}

private struct LiveStreamSheet: View {
    let row: ChamberBroadcast
    var body: some View {
        NavigationStack { ChamberPage(row: row) }
    }
}

/// The legislature's own site. Leave all sign-in, consent and playback
/// decisions to the viewer, with an independent in-app Safari option.
private struct ChamberPage: View {
    let row: ChamberBroadcast
    @Environment(\.dismiss) private var dismiss
    @State private var state = PlayerPage.State.loading
    @State private var attempt = 0

    var body: some View {
        VStack(spacing: 0) {
            if state == .failed {
                ContentUnavailableView {
                    Label("Couldn’t load the page", systemImage: "tv.slash")
                } description: {
                    Text("The site didn’t answer. Try again or open the official page.")
                } actions: {
                    Button("Try again") { state = .loading; attempt += 1 }
                }
            } else {
                if state == .loading { ProgressView().padding(.vertical, 8) }
                PlayerPage(row: row, state: $state).id(attempt)
            }
            Divider()
            Link(destination: row.url) {
                Label("Open official page", systemImage: "safari").font(.subheadline)
                    .frame(maxWidth: .infinity, minHeight: 46)
            }
        }
        .navigationTitle("\(row.place.shortLabel) · \(row.name)")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
    }
}

private struct PlayerPage: UIViewRepresentable {
    enum State { case loading, ready, failed }
    let row: ChamberBroadcast
    @Binding var state: State

    func makeCoordinator() -> Coordinator { Coordinator(row, $state) }

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.allowsInlineMediaPlayback = true
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = context.coordinator
        view.uiDelegate = context.coordinator
        view.allowsBackForwardNavigationGestures = true
        view.load(URLRequest(url: row.url, timeoutInterval: 25))
        return view
    }
    func updateUIView(_ view: WKWebView, context: Context) {}

    static func dismantleUIView(_ view: WKWebView, coordinator: Coordinator) {
        view.stopLoading()
        view.pauseAllMediaPlayback()
        view.uiDelegate = nil
        view.navigationDelegate = nil
    }

    @MainActor final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate {
        let row: ChamberBroadcast
        @Binding var state: State
        init(_ row: ChamberBroadcast, _ binding: Binding<State>) {
            self.row = row
            _state = binding
        }

        func webView(_ web: WKWebView, didFinish navigation: WKNavigation!) {
            state = .ready
        }

        func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                     for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
            if action.targetFrame == nil, action.request.url?.scheme == "https" { webView.load(action.request) }
            return nil
        }

        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
            if (error as NSError).code != NSURLErrorCancelled { state = .failed }
        }
        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
            if (error as NSError).code != NSURLErrorCancelled { state = .failed }
        }
        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { state = .failed }
    }
}
