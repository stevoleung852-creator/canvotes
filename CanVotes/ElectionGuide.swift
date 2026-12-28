import SwiftUI
import UserNotifications

/// The agency that runs each jurisdiction's elections and its own pages for voters. Every address was loaded and
/// checked on 29 Dec 2026, except New Brunswick's and Yukon's, which turn away automated checks.
struct ElectionAgency {
    let name: String
    let site: String
    /// How, when and where to vote.
    var voting: String? = nil
    /// Register or check your registration.
    var register: String? = nil

    static func `for`(_ j: Jurisdiction) -> ElectionAgency {
        switch j {
        case .federal: .init(name: "Elections Canada", site: "https://www.elections.ca/",
                             voting: "https://www.elections.ca/content2.aspx?section=vot&dir=vote&document=index&lang=e", register: "https://ereg.elections.ca/")
        case .bc: .init(name: "Elections BC", site: "https://elections.bc.ca/", voting: "https://elections.bc.ca/voting/")
        case .ab: .init(name: "Elections Alberta", site: "https://www.elections.ab.ca/", voting: "https://www.elections.ab.ca/voters/",
                        register: "https://www.elections.ab.ca/voters/register-to-vote/")
        case .sk: .init(name: "Elections Saskatchewan", site: "https://www.elections.sk.ca/", voting: "https://www.elections.sk.ca/voters/")
        case .mb: .init(name: "Elections Manitoba", site: "https://www.electionsmanitoba.ca/en", voting: "https://www.electionsmanitoba.ca/en/Voting",
                        register: "https://www.electionsmanitoba.ca/en/Voting/Register")
        case .on: .init(name: "Elections Ontario", site: "https://www.elections.on.ca/home", voting: "https://www.elections.on.ca/voting-in-ontario",
                        register: "https://www.registertovoteon.ca/")
        case .qc: .init(name: "Élections Québec", site: "https://www.electionsquebec.qc.ca/en/")
        case .nb: .init(name: "Elections New Brunswick", site: "https://www.electionsnb.ca/")
        case .ns: .init(name: "Elections Nova Scotia", site: "https://electionsnovascotia.ca/")
        case .pe: .init(name: "Elections PEI", site: "https://www.electionspei.ca/")
        case .nl: .init(name: "Elections NL", site: "https://www.elections.gov.nl.ca/", voting: "https://www.elections.gov.nl.ca/voters/")
        case .yt: .init(name: "Elections Yukon", site: "https://electionsyukon.ca/en")
        case .nt: .init(name: "Elections NWT", site: "https://www.electionsnwt.ca/")
        case .nu: .init(name: "Elections Nunavut", site: "https://www.elections.nu.ca/en")
        }
    }
}

// MARK: - Every upcoming election

/// When each place votes next, soonest first. Opened from the countdown on Home.
struct UpcomingElectionsView: View {
    @Environment(DataStore.self) private var store

    var body: some View {
        let dated = Jurisdiction.upcoming
        let undated = Jurisdiction.allCases.filter { j in !dated.contains { $0.0 == j } }
        List {
            Section {
                ForEach(dated, id: \.0) { j, date in
                    NavigationLink { ElectionGuideView(jurisdiction: j) } label: {
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(j == .federal ? "Federal election" : j.label).font(.subheadline.weight(.semibold))
                                Text(date.formatted(.dateTime.weekday(.wide).day().month(.wide).year())).font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                            Text(ElectionGuideView.countdown(to: date)).font(.subheadline.monospacedDigit()).foregroundStyle(.secondary)
                        }
                    }
                }
            } header: {
                Text("Scheduled")
            } footer: {
                Text("Most places set the day by law, but a premier or prime minister can ask for an election sooner, and a government that loses a confidence vote may have to.")
            }
            Section("No fixed day") {
                ForEach(undated) { j in
                    NavigationLink { ElectionGuideView(jurisdiction: j) } label: {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(j.label).font(.subheadline.weight(.semibold))
                            Text(j.nextElection).font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
            }
        }
        .listStyle(.insetGrouped)
        .navigationTitle("Upcoming elections")
        .navigationBarTitleDisplayMode(.inline)
    }
}

// MARK: - One place's next election

struct ElectionGuideView: View {
    let jurisdiction: Jurisdiction
    @Environment(DataStore.self) private var store
    @AppStorage private var first: String
    @AppStorage private var second: String

    init(jurisdiction: Jurisdiction) {
        self.jurisdiction = jurisdiction
        _first = AppStorage(wrappedValue: "", "guide.\(jurisdiction.rawValue).first")
        _second = AppStorage(wrappedValue: "", "guide.\(jurisdiction.rawValue).second")
    }

    private var date: Date? { Jurisdiction.upcoming.first { $0.0 == jurisdiction }?.1 }
    private var last: Election? { store.elections(for: jurisdiction).last.flatMap { store.election($0.id) } }

    /// "279 days", "2 years 9 months".
    static func countdown(to date: Date) -> String {
        let cal = Calendar.current, today = cal.startOfDay(for: .now)
        let days = cal.dateComponents([.day], from: today, to: date).day ?? 0
        if days <= 365 { return days == 0 ? "Today" : days == 1 ? "Tomorrow" : "\(days) days" }
        let c = cal.dateComponents([.year, .month], from: today, to: date)
        let y = c.year ?? 0, m = c.month ?? 0
        return "\(y) year\(y == 1 ? "" : "s")" + (m > 0 ? " \(m) month\(m == 1 ? "" : "s")" : "")
    }

    var body: some View {
        let agency = ElectionAgency.for(jurisdiction)
        List {
            Section {
                if let date {
                    LabeledContent {
                        Text(Self.countdown(to: date)).monospacedDigit()
                    } label: {
                        Label(date.formatted(.dateTime.weekday(.wide).day().month(.wide).year()), systemImage: "calendar").font(.headline)
                    }
                    ElectionReminders(jurisdiction: jurisdiction, date: date)
                } else {
                    Label(jurisdiction.nextElection, systemImage: "calendar").font(.headline)
                }
            } footer: {
                Text(date == nil ? "There's no fixed election day here. It's called by \(jurisdiction == .federal ? "the prime minister" : "the premier")."
                                 : "Set by law, but an election can be called sooner. Candidates are known a few weeks before the day.")
            }

            Section {
                if let r = agency.register.flatMap(URL.init) { Link("Register or check your registration", destination: r) }
                if let v = agency.voting.flatMap(URL.init) { Link("Ways to vote, and what ID to bring", destination: v) }
                if let s = URL(string: agency.site) { Link(agency.name, destination: s) }
                VotingGuideButton(jurisdiction: jurisdiction)
            } header: {
                Text("How to vote")
            } footer: {
                Text("You need to be a Canadian citizen aged 18 or over\(jurisdiction == .federal ? "" : " who lives in \(jurisdiction.label). How long you must have lived there differs"). \(agency.name) has the rules, dates and places.")
            }

            if let last {
                Section {
                    ridingPicker("First \(jurisdiction.seatWord)", $first, last)
                    ridingPicker("Second \(jurisdiction.seatWord)", $second, last)
                    comparison(last)
                } header: {
                    Text("Compare two \(jurisdiction.seatWord)s")
                } footer: {
                    Text("From the \(last.title). The lead is the winner's margin over the runner-up in percentage points.")
                }
                ForEach([first, second].filter { !$0.isEmpty }.uniqued(), id: \.self) { member($0, last) }

                Section {
                    NavigationLink("Result of the \(last.title)") { ElectionSummaryView(election: last) }
                    if !jurisdiction.hasNoParties {
                        NavigationLink("Majority calculator") { MajorityCalculator(jurisdiction: jurisdiction, last: last) }
                    }
                }
            }
        }
        .listStyle(.insetGrouped)
        .navigationTitle(jurisdiction == .federal ? "Next federal election" : "Next \(jurisdiction.shortLabel) election")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func ridingPicker(_ title: String, _ selection: Binding<String>, _ election: Election) -> some View {
        Picker(title, selection: selection) {
            Text("Choose").tag("")
            ForEach(election.seats.map(\.name).sorted { $0.localizedStandardCompare($1) == .orderedAscending }, id: \.self) { Text($0).tag($0) }
        }
        .pickerStyle(.navigationLink)
    }

    @ViewBuilder private func comparison(_ election: Election) -> some View {
        if let a = election.seats.first(where: { $0.name == first }), let b = election.seats.first(where: { $0.name == second }) {
            let parties = election.summary.filter { t in t.party != .OTH && t.party != .IND && a.share(of: t.party) + b.share(of: t.party) > 0 }.prefix(5).map(\.party)
            Grid(alignment: .trailing, horizontalSpacing: 12, verticalSpacing: 10) {
                row("", a.name, b.name).fontWeight(.semibold)
                row("Won by", a.winner?.name ?? "–", b.winner?.name ?? "–")
                if !jurisdiction.hasNoParties { row("Party", a.winner?.party.shortName ?? "–", b.winner?.party.shortName ?? "–") }
                row("Lead", points(a.margin), points(b.margin))
                if !jurisdiction.hasNoParties {
                    ForEach(parties) { p in row(p.shortName, percent(a.share(of: p)), percent(b.share(of: p))) }
                }
                row("Votes", a.formal.formatted(), b.formal.formatted())
            }
            .font(.subheadline.monospacedDigit())
            .frame(maxWidth: .infinity)
        }
    }

    private func row(_ title: String, _ a: String, _ b: String) -> some View {
        GridRow {
            Text(title).foregroundStyle(.secondary).gridColumnAlignment(.leading)
            Text(a).multilineTextAlignment(.trailing)
            Text(b).multilineTextAlignment(.trailing)
        }
    }
    private func percent(_ n: Double) -> String { String(format: "%.1f%%", n) }
    private func points(_ n: Double?) -> String { n.map { String(format: "%.1f pts", $0) } ?? "–" }

    /// Who represents the riding now, and its last result.
    @ViewBuilder private func member(_ name: String, _ election: Election) -> some View {
        if let seat = election.seats.first(where: { $0.name == name }) {
            Section(name) {
                if jurisdiction == .federal {
                    if let data = store.commons, let mp = data.people.first(where: { $0.electionRiding == name }) {
                        NavigationLink { MemberProfileView(person: mp, data: data) } label: {
                            LabeledContent("MP now", value: "\(mp.name) · \(mp.partyValue == .OTH ? mp.partyLabel : mp.partyValue.shortName)")
                        }
                    }
                } else if let m = store.chambers[jurisdiction.rawValue]?.members.first(where: { $0.riding == name }) {
                    LabeledContent("\(jurisdiction.memberWord) now", value: jurisdiction.hasNoParties ? m.name : "\(m.name) · \(m.partyValue == .OTH ? m.label : m.partyValue.shortName)")
                }
                NavigationLink("\(String(election.year)) candidates and result") { SeatDetailView(seat: seat, election: election) }
            }
        }
    }
}

private extension Array where Element: Hashable {
    func uniqued() -> [Element] { var seen = Set<Element>(); return filter { seen.insert($0).inserted } }
}

// MARK: - Reminders

/// Switches for a notification a week before election day and on the morning itself.
private struct ElectionReminders: View {
    let jurisdiction: Jurisdiction
    let date: Date
    @Environment(\.scenePhase) private var phase
    @State private var scheduled = Set<String>()
    @State private var error: String?
    @State private var busy = false
    private let center = UNUserNotificationCenter.current()

    private struct Moment { let key: String, label: String, days: Int, hour: Int, body: String }
    private var moments: [Moment] {
        let agency = ElectionAgency.for(jurisdiction).name
        return [Moment(key: "week", label: "Remind me a week before", days: -7, hour: 9, body: "A week to go. Check your registration and where to vote with \(agency)."),
                Moment(key: "day", label: "Remind me on election day", days: 0, hour: 8, body: "It's election day. Check your voting place and its hours with \(agency).")]
    }
    /// The date is part of the id, so a reminder for a day that has since moved doesn't count as this one.
    private func id(_ m: Moment) -> String { "election.\(jurisdiction.rawValue).\(ElectionCalendar.scheduled[jurisdiction] ?? "").\(m.key)" }

    var body: some View {
        ForEach(moments, id: \.key) { m in
            Toggle(m.label, isOn: Binding(get: { scheduled.contains(id(m)) }, set: { set(m, $0) })).disabled(busy)
        }
        .task(id: phase) {
            guard phase == .active else { return }
            scheduled = Set(await center.pendingNotificationRequests().map(\.identifier))
        }
        if let error {
            Text(error).font(.footnote).foregroundStyle(.secondary)
            if let url = URL(string: UIApplication.openNotificationSettingsURLString) { Link("Notification settings", destination: url) }
        }
    }

    private func set(_ m: Moment, _ on: Bool) {
        busy = true
        Task {
            defer { busy = false }
            guard on else {
                center.removePendingNotificationRequests(withIdentifiers: [id(m)])
                scheduled.remove(id(m))
                return
            }
            do {
                guard try await center.requestAuthorization(options: [.alert, .sound]) else {
                    error = "Allow notifications for CanVotes in Settings to get reminders."
                    return
                }
                let content = UNMutableNotificationContent()
                content.title = jurisdiction == .federal ? "Federal election" : "\(jurisdiction.label) election"
                content.body = m.body
                content.sound = .default
                let day = Calendar.current.date(byAdding: .day, value: m.days, to: date) ?? date
                var at = Calendar.current.dateComponents([.year, .month, .day], from: day)
                at.hour = m.hour
                try await center.add(UNNotificationRequest(identifier: id(m), content: content,
                                                           trigger: UNCalendarNotificationTrigger(dateMatching: at, repeats: false)))
                scheduled.insert(id(m))
                error = nil
            } catch {
                self.error = "The reminder couldn't be set. Check notifications for CanVotes in Settings."
            }
        }
    }
}

// MARK: - Majority calculator

/// Give each party some seats and see which of them could reach a majority, alone or together.
struct MajorityCalculator: View {
    let jurisdiction: Jurisdiction
    let last: Election
    @State private var seats: [Party: Int] = [:]
    @State private var together: Set<Party> = []

    private var parties: [Party] { last.summary.filter { $0.seats > 0 || $0.pct >= 4 }.map(\.party).filter { $0 != .OTH } }
    private var given: Int { seats.values.reduce(0, +) }
    private var support: Int { together.reduce(0) { $0 + (seats[$1] ?? 0) } }

    var body: some View {
        let order = parties.sorted { $0.benchOrder < $1.benchOrder }
        let front = order.filter(together.contains), back = order.filter { !together.contains($0) }
        let colors = (front + back).flatMap { p in Array(repeating: together.isEmpty || together.contains(p) ? p.color : p.color.opacity(0.3), count: seats[p] ?? 0) }
        List {
            Section {
                VStack(alignment: .leading, spacing: 10) {
                    Hemicycle(colors: Array((colors + Array(repeating: Hemicycle.uncalledColor, count: max(0, last.seatCount - given))).prefix(last.seatCount)),
                              majority: last.majority)
                        .frame(maxWidth: 420).frame(maxWidth: .infinity)
                    Text(verdict).font(.headline)
                    if given != last.seatCount {
                        Text(given < last.seatCount ? "\(last.seatCount - given) seats not given to anyone yet" : "\(given - last.seatCount) more than the \(last.seatCount) seats there are")
                            .font(.footnote).foregroundStyle(given > last.seatCount ? .red : .secondary)
                    }
                }
                .padding(.vertical, 6)
            }
            Section {
                ForEach(parties) { p in
                    HStack {
                        Button {
                            if together.contains(p) { together.remove(p) } else { together.insert(p) }
                        } label: {
                            Image(systemName: together.contains(p) ? "checkmark.circle.fill" : "circle").foregroundStyle(p.color).font(.title3)
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel("\(p.name) \(together.contains(p) ? "counted" : "not counted")")
                        Stepper(value: Binding(get: { seats[p] ?? 0 }, set: { seats[p] = $0 }), in: 0...last.seatCount) {
                            HStack {
                                Text(p.name)
                                Spacer()
                                Text("\(seats[p] ?? 0)").monospacedDigit().foregroundStyle(.secondary)
                            }
                        }
                    }
                    .font(.subheadline)
                }
            } header: {
                Text("Tick the parties voting together")
            } footer: {
                Text("Starts with the \(last.title). A majority is \(last.majority) of \(last.seatCount) seats. This is arithmetic, not a forecast.")
            }
            Section { Button("Start again", systemImage: "arrow.counterclockwise", action: reset) }
        }
        .listStyle(.insetGrouped)
        .navigationTitle("Majority calculator")
        .navigationBarTitleDisplayMode(.inline)
        .onAppear { if seats.isEmpty { reset() } }
    }

    private var verdict: String {
        guard !together.isEmpty else { return "Tick a party below" }
        let names = parties.filter(together.contains).map(\.shortName).formatted(.list(type: .and).locale(Locale(identifier: "en_CA")))
        return support >= last.majority ? "\(names): \(support) seats, a majority" : "\(names): \(support) seats, \(last.majority - support) short of a majority"
    }

    private func reset() {
        seats = Dictionary(last.summary.map { ($0.party, $0.seats) }, uniquingKeysWith: +)
        together = Set(last.summary.max { $0.seats < $1.seats }.map { [$0.party] } ?? [])
    }
}
