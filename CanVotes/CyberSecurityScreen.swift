import Charts
import SwiftUI

/// Only relative Cyber Centre paths come from the data. Reporting and phone destinations are fixed.
private let cyberCentre = URL(string: "https://www.cyber.gc.ca")!

struct CyberSnapshot: Decodable {
    struct Bulletin: Decodable, Identifiable {
        let kind, serial, title, path, date: String
        var id: String { path }
        var isAlert: Bool { kind == "alert" }
        var day: String {
            guard let day = try? Date(date, strategy: Date.ISO8601FormatStyle(timeZone: .gmt).year().month().day()) else { return date }
            var style = Date.FormatStyle.dateTime.day().month(.abbreviated).year()
            style.timeZone = .gmt
            return day.formatted(style)
        }
    }

    struct Feed: Decodable {
        let updated: String
        let items: [Bulletin]
        /// The latest alert and the latest advisory.
        var newest: [Bulletin] { [items.first { $0.isAlert }, items.first { !$0.isAlert }].compactMap { $0 } }
    }

    struct Point: Decodable, Identifiable {
        let year: Int
        let value: Double
        /// "Over ", where the source gives a rounded figure.
        let prefix: String?
        var id: Int { year }
        var label: String { String(year) }
    }

    struct Size: Decodable, Identifiable {
        let name: String
        let points: [Point]
        var id: String { name }
    }

    struct Series: Decodable, Identifiable {
        let id, title, caption, unit, note, source, url: String
        let points: [Point]
        let sizes: [Size]?

        func text(_ point: Point) -> String {
            let amount = switch unit {
            case "millions": "$\(point.value.formatted(.number.precision(.fractionLength(0...1)))) million"
            case "percent": "\(Int(point.value.rounded()))%"
            default: Int(point.value).formatted()
            }
            return (point.prefix ?? "") + amount
        }
    }

    let bulletins: Feed
    let series: [Series]
    var updated: Date? { try? Date(bulletins.updated, strategy: .iso8601) }
}

struct CyberSecurityScreen: View {
    let embedded: Bool
    @Environment(\.scenePhase) private var scene
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var snapshot = DataStore.loadNewest("cyber.json", as: CyberSnapshot.self)
    @State private var failed = false
    @State private var refreshing = false
    @State private var opened: String?
    @AppStorage(CyberChecklist.key) private var completed = 0

    init(embedded: Bool) {
        self.embedded = embedded
        #if DEBUG
        _opened = State(initialValue: UserDefaults.standard.string(forKey: "debug.cyberPage"))
        #endif
    }

    var body: some View {
        StackRoot(embedded: embedded) {
            List {
                help
                Section {
                    NavigationLink {
                        CyberChecklist()
                    } label: {
                        HStack {
                            Label("Business checklist", systemImage: "checklist")
                            Spacer()
                            Text(CyberChecklist.progress(completed))
                                .foregroundStyle(.secondary).monospacedDigit()
                        }
                    }
                    NavigationLink {
                        CyberGovernment()
                    } label: {
                        Label("Laws, funding and votes", systemImage: "building.columns")
                    }
                }
                Section {
                    if let snapshot, !snapshot.bulletins.items.isEmpty {
                        // Several routine advisories come out most days, so the newest alert always has a place here.
                        ForEach(snapshot.bulletins.newest) { bulletin in
                            BulletinRow(item: bulletin)
                        }
                        NavigationLink("All alerts and advisories") {
                            BulletinList(feed: snapshot.bulletins)
                        }
                    }
                    Link("See the newest on cyber.gc.ca", destination: cyberCentre.appending(path: "en/alerts-advisories"))
                } header: {
                    Text("Canadian Centre for Cyber Security")
                } footer: {
                    VStack(alignment: .leading, spacing: 4) {
                        if let date = snapshot?.updated {
                            Text("List saved \(date.formatted(date: .abbreviated, time: .shortened)). The Cyber Centre may have published more since then.")
                        }
                        if failed {
                            Label("Couldn’t refresh. Pull down to try again.", systemImage: "wifi.exclamationmark")
                        }
                    }
                }
                if let series = snapshot?.series, !series.isEmpty {
                    Section("Cybercrime and fraud in Canada") {
                        CyberTrends(series: series)
                    }
                }
                Section {
                    Link("Visit cyber.gc.ca", destination: cyberCentre.appending(path: "en"))
                    Link("Visit getcybersafe.gc.ca", destination: URL(string: "https://www.getcybersafe.gc.ca/en")!)
                } footer: {
                    Text("The Canadian Centre for Cyber Security (Cyber Centre) is part of the Communications Security Establishment. It publishes the alerts and business guides used here. Get Cyber Safe is the federal government’s public awareness campaign.")
                }
            }
            .navigationTitle("Cyber Security")
            .navigationDestination(item: $opened) { page in
                switch page {
                case "checklist": CyberChecklist()
                case "government": CyberGovernment()
                default: if let snapshot { BulletinList(feed: snapshot.bulletins) }
                }
            }
            .refreshable { await refresh() }
            .debugScroll()
            .task(id: scene) {
                guard scene == .active else { return }
                while !Task.isCancelled {
                    await refresh()
                    try? await Task.sleep(for: .seconds(600))
                }
            }
        }
    }

    private func refresh() async {
        guard RemoteData.isConfigured, !refreshing else { return }
        refreshing = true
        defer { refreshing = false }
        do {
            try await RemoteData.sync(["cyber.json"])
            guard let data = DataStore.loadNewest("cyber.json", as: CyberSnapshot.self) else {
                failed = true
                return
            }
            snapshot = data
            failed = false
        } catch {
            if !Task.isCancelled { failed = true }
        }
    }

    @ViewBuilder private var help: some View {
        Section {
            let layout = typeSize.isAccessibilitySize ? AnyLayout(VStackLayout(spacing: 10)) : AnyLayout(HStackLayout(spacing: 10))
            layout {
                Link(destination: URL(string: "https://reportcyberandfraud.canada.ca/")!) {
                    action("Report online", detail: "Cybercrime, fraud", icon: "arrow.up.right.square.fill")
                }
                .environment(\.openURL, OpenURLAction { _ in .systemAction })
                Link(destination: URL(string: "tel:18884958501")!) {
                    action("1-888-495-8501", detail: "Anti-Fraud Centre", icon: "phone.fill")
                }
                .accessibilityLabel("Call the Canadian Anti-Fraud Centre, 1-888-495-8501")
            }
            .buttonStyle(.plain)
            .listRowInsets(EdgeInsets())
            .listRowBackground(Color.clear)
        } footer: {
            Text("If someone is in danger, call 911. The phone line is open Monday to Friday, 10 am to 4:45 pm Eastern time, except holidays. Reports go directly to the federal government’s site. CanVotes never receives your incident details.")
        }
        Section("Help for organizations") {
            Link(destination: cyberCentre.appending(path: "en/incident-management")) {
                Label("Report to the Cyber Centre", systemImage: "exclamationmark.bubble")
            }
            Link(destination: URL(string: "tel:18332923788")!) {
                Label("Call 1-833-292-3788", systemImage: "phone")
            }
            .accessibilityLabel("Call the Cyber Centre, 1-833-292-3788")
        }
    }

    private func action(_ title: String, detail: String, icon: String) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            Image(systemName: icon).font(.title2).foregroundStyle(Color(hex: 0x98F1E1)).padding(.bottom, 4)
            Text(title).font(.headline).minimumScaleFactor(0.85)
            Text(detail).font(.subheadline).foregroundStyle(.white.opacity(0.9))
        }
        .foregroundStyle(.white)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .padding(16)
        .background(LinearGradient(colors: [Color(hex: 0x08636D), Color(hex: 0x103954)],
                                   startPoint: .topLeading, endPoint: .bottomTrailing),
                    in: .rect(cornerRadius: 18))
    }
}

private struct BulletinRow: View {
    let item: CyberSnapshot.Bulletin

    var body: some View {
        Link(destination: cyberCentre.appending(path: item.path)) {
            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Label(item.isAlert ? "Alert" : "Advisory",
                          systemImage: item.isAlert ? "exclamationmark.triangle.fill" : "info.circle.fill")
                        .foregroundStyle(item.isAlert ? Color.orange : .blue)
                        .fontWeight(.semibold)
                    Text(item.day).foregroundStyle(.secondary)
                    Spacer()
                    Text(item.serial).foregroundStyle(.secondary).monospacedDigit()
                    Image(systemName: "arrow.up.right").foregroundStyle(.secondary)
                }
                .font(.caption)
                Text(item.title).font(.subheadline.weight(.medium)).foregroundStyle(.primary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.vertical, 3)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
    }
}

private struct BulletinList: View {
    let feed: CyberSnapshot.Feed
    @State private var filter = 0

    var body: some View {
        List {
            Picker("Type", selection: $filter) {
                Text("All").tag(0)
                Text("Alerts").tag(1)
                Text("Advisories").tag(2)
            }
            .pickerStyle(.segmented)
            .listRowInsets(EdgeInsets())
            .listRowBackground(Color.clear)
            Section {
                Link("Get the Cyber Centre’s web feed", destination: URL(string: "https://www.cyber.gc.ca/en/contact-cyber-centre#stay-connected")!)
                Link("Full Cyber Centre list", destination: cyberCentre.appending(path: "en/alerts-advisories"))
            } footer: {
                Text("Alerts are for urgent threats. Advisories are routine notices about security updates, mostly for IT staff.")
            }
            Section("Canadian Centre for Cyber Security") {
                ForEach(feed.items.filter { filter == 0 || $0.isAlert == (filter == 1) }) {
                    BulletinRow(item: $0)
                }
            }
        }
        .navigationTitle("Alerts and advisories")
        .navigationBarTitleDisplayMode(.inline)
    }
}

private struct CyberTrends: View {
    let series: [CyberSnapshot.Series]
    @State private var chosen = ""
    @State private var selection: String?

    init(series: [CyberSnapshot.Series]) {
        self.series = series
        #if DEBUG
        _chosen = State(initialValue: UserDefaults.standard.string(forKey: "debug.cyberSeries") ?? "")
        #endif
    }

    var body: some View {
        if let metric = series.first(where: { $0.id == chosen }) ?? series.first,
           let point = metric.points.first(where: { $0.label == selection }) ?? metric.points.last {
            VStack(alignment: .leading, spacing: 12) {
                Picker("Compare", selection: Binding(get: { metric.id }, set: { chosen = $0; selection = nil })) {
                    ForEach(series) { Text($0.title).tag($0.id) }
                }
                .pickerStyle(.menu)
                .buttonStyle(.bordered)

                VStack(alignment: .leading, spacing: 3) {
                    Text(metric.caption).foregroundStyle(.secondary).font(.subheadline).fixedSize(horizontal: false, vertical: true)
                    Text(metric.text(point)).font(.largeTitle.bold()).monospacedDigit().minimumScaleFactor(0.7)
                    Text("\(point.label)\(comparison(point, in: metric))").font(.subheadline.weight(.medium))
                        .fixedSize(horizontal: false, vertical: true)
                }
                .accessibilityElement(children: .combine)
                Chart(metric.points) { row in
                    BarMark(x: .value("Year", row.label),
                            y: .value(metric.title, row.value), width: .ratio(0.65))
                        .foregroundStyle(row.id == point.id ? Color.teal : Color.teal.opacity(0.35))
                        .cornerRadius(5)
                        .accessibilityLabel(row.label)
                        .accessibilityValue(metric.text(row))
                }
                .chartTextSize()
                .chartXAxis {
                    AxisMarks { value in
                        // Every second year, ending on the newest, when there are too many to fit.
                        if metric.points.count < 8 || (metric.points.count - 1 - value.index).isMultiple(of: 2) {
                            AxisValueLabel(collisionResolution: .disabled) {
                                Text(value.as(String.self) ?? "").fixedSize()
                            }
                        }
                    }
                }
                .chartYAxis { AxisMarks(position: .leading, values: .automatic(desiredCount: 4)) }
                .pressAndHoldSelection($selection)
                .frame(height: 174)
                .dynamicTypeSize(...DynamicTypeSize.xLarge)
                Text("Tap a bar to compare years. \(metric.note)")
                    .foregroundStyle(.secondary).font(.caption).fixedSize(horizontal: false, vertical: true)
                if let sizes = metric.sizes {
                    Divider()
                    ForEach(sizes) { size in
                        if let value = size.points.first(where: { $0.year == point.year }) {
                            LabeledContent(size.name, value: metric.text(value)).font(.subheadline).monospacedDigit()
                        }
                    }
                }
                if let url = URL(string: metric.url) {
                    Link("\(metric.source) ↗", destination: url).font(.footnote.weight(.medium))
                }
            }
            .padding(.vertical, 6)
        }
    }

    /// Change from the point before. Left out where either figure is rounded by its source.
    private func comparison(_ point: CyberSnapshot.Point, in metric: CyberSnapshot.Series) -> String {
        guard let i = metric.points.firstIndex(where: { $0.id == point.id }), i > 0 else { return "" }
        let prior = metric.points[i - 1]
        guard prior.prefix == nil, point.prefix == nil, prior.value > 0 else { return "" }
        if metric.unit == "percent" { return " · \(metric.text(prior)) in \(prior.label)" }
        let rate = point.value / prior.value - 1
        let delta = abs(rate).formatted(.percent.precision(.fractionLength(0...1)))
        return " · \(rate == 0 ? "Unchanged" : "\(rate < 0 ? "Down" : "Up") \(delta)") from \(prior.label)"
    }
}
