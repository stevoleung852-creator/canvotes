import SwiftUI

// MARK: - Data (built by tools/build_commons.py from House of Commons Open Data and LEGISinfo)

/// Everything the Votes section shows for one chamber: its members, party standings, and every recorded vote this
/// session. The Senate's file (tools/build_senate.py) has the same shape, with groups where the House has parties.
struct CommonsData: Codable, Sendable {
    /// "senate", a province's code ("bc"), or nil for the House of Commons.
    var chamber: String? = nil
    /// Set when this is the legislature before a province's latest election (its new one has hardly voted yet).
    var previous: Bool? = nil
    let source: String
    let sourceURL: String
    let fetched: String
    /// What a province's votes leave out, in a sentence.
    var note: String? = nil
    let parliament: Int
    let session: Int
    /// Seats in the House, filled or vacant.
    let seats: Int
    let standings: [Standing]
    let people: [MP]
    /// Newest first.
    let votes: [HouseVote]
    /// How everyone voted, keyed by vote number. A vote can be missing here if its list wasn't published yet.
    let lists: [String: VoteLists]
    let bills: [String: Bill]

    struct Standing: Codable, Sendable, Identifiable {
        let party: String
        /// The caucus name, for groups shown under "Other".
        let name: String
        let seats: Int
        var id: String { party + name }
        var partyValue: Party { Party(rawValue: party) ?? .OTH }
        var label: String { partyValue == .OTH ? name : partyValue.name }
    }

    var vacant: Int { max(0, seats - people.count) }
    var majority: Int { seats / 2 + 1 }
    func lists(for vote: HouseVote) -> VoteLists? { lists[String(vote.n)] }
    func bill(for vote: HouseVote) -> Bill? { vote.bill.flatMap { bills[$0] } }
    func index(of person: MP) -> Int? { people.firstIndex { $0.id == person.id } }

    var isSenate: Bool { chamber == "senate" }
    /// The province whose legislature this is; nil for the federal Parliament.
    var province: Jurisdiction? { chamber.flatMap(Jurisdiction.init(rawValue:)) }
    var jurisdiction: Jurisdiction { province ?? .federal }
    var isPrevious: Bool { previous == true }
    /// "House of Commons", "Senate", "Legislative Assembly of Alberta".
    var chamberName: String { province.map(\.fullHouseName) ?? (isSenate ? "Senate" : "House of Commons") }
    /// "House", "Senate", "Assembly".
    var chamberShort: String { province != nil ? "Assembly" : isSenate ? "Senate" : "House" }
    func role(of person: MP) -> String { province == nil ? person.roleLine : "\(memberWord) for \(person.riding)" }
    /// The member's own page on the legislature's site.
    func profileURL(_ person: MP) -> URL? { province == nil ? person.profileURL : person.link.flatMap(URL.init(string:)) }
    /// "MP" / "senator", and what its members sit in.
    var memberWord: String { isSenate ? "senator" : jurisdiction.memberWord }
    var groupWord: String { isSenate ? "group" : "party" }
    /// Where its votes are published.
    var siteName: String { province != nil ? "the legislature's site" : isSenate ? "sencanada.ca" : "ourcommons.ca" }

    /// "45th Parliament, 1st session"
    var sessionLabel: String { "\(Self.ordinal(parliament)) \(province == nil ? "Parliament" : "Legislature")\(session > 0 ? ", \(Self.ordinal(session)) session" : "")" }
    static func ordinal(_ n: Int) -> String {
        let f = NumberFormatter(); f.numberStyle = .ordinal; f.locale = Locale(identifier: "en_CA")
        return f.string(from: n as NSNumber) ?? String(n)
    }
    static func displayDate(_ iso: String) -> String {
        let inF = DateFormatter(); inF.dateFormat = "yyyy-MM-dd"; inF.locale = Locale(identifier: "en_CA")
        guard let d = inF.date(from: iso) else { return iso }
        let out = DateFormatter(); out.dateFormat = "d MMM yyyy"; out.locale = Locale(identifier: "en_CA")
        return out.string(from: d)
    }
}

/// A sitting member of the House of Commons, or a senator (`riding` is then the province or division they represent).
struct MP: Codable, Sendable, Identifiable, Hashable {
    let id: Int
    let name: String
    let last: String
    /// "Hon." or "Right Hon.", where the member has the title.
    let honorific: String
    let party: String
    let partyName: String
    let riding: String
    let province: String
    /// When they were (most recently) elected.
    let since: String
    /// The riding's name in the election results, where it was renamed afterwards.
    var seat: String? = nil
    /// Senators only: when they must retire (at 75), the prime minister who advised their appointment, and their page.
    var until: String? = nil
    var advice: String? = nil
    var link: String? = nil

    var isSenator: Bool { until != nil }
    var partyValue: Party { Party(rawValue: party) ?? .OTH }
    var partyLabel: String { partyValue == .OTH ? partyName : partyValue.name }
    var electionRiding: String { seat ?? riding }
    var profileURL: URL? { URL(string: link ?? "https://www.ourcommons.ca/Members/en/\(id)") }
    /// "MP for Papineau" or "Senator for Quebec (De Salaberry)".
    var roleLine: String { "\(isSenator ? "Senator" : "MP") for \(riding)" }
}

/// One recorded vote (division) in the House of Commons or the Senate.
struct HouseVote: Codable, Sendable, Identifiable, Hashable {
    let n: Int
    let date: String
    /// Ottawa time, "HH:mm".
    let time: String
    /// A short heading; `subject` is the House's own wording.
    let title: String
    let subject: String
    let kind: String
    /// The House's own category ("Legislative Process", "Supply"…).
    let type: String
    /// "Agreed To", "Negatived" or "Tie".
    let result: String
    let passed: Bool
    let yeas: Int
    let nays: Int
    let paired: Int
    let mover: String
    let moverId: Int
    let moverParty: String
    let moverPartyName: String
    /// The words of the motion, where the House has published them.
    var text: String? = nil
    /// That day's Journals (the official record).
    var journals: String? = nil
    /// Bill number ("C-44"), when the vote was about a bill.
    var bill: String? = nil
    /// Senate votes only: how many abstained (senators can, MPs can't), and the vote's own page.
    var abstained: Int? = nil
    var link: String? = nil

    var id: Int { n }
    var voteKind: VoteKind { VoteKind(rawValue: kind) ?? .motion }
    var displayDate: String { CommonsData.displayDate(date) }
    var isTie: Bool { result == "Tie" }
    var resultLabel: String { passed ? "Passed" : isTie ? "Tied" : "Didn't pass" }
    var moverLabel: String {
        guard !mover.isEmpty else { return "" }
        let p = Party(rawValue: moverParty) ?? .OTH
        let party = p == .OTH ? moverPartyName : p.name
        return party.isEmpty ? mover : "\(mover) (\(party))"
    }
    func url(parliament: Int, session: Int) -> URL? {
        URL(string: link ?? "https://www.ourcommons.ca/Members/en/votes/\(parliament)/\(session)/\(n)")
    }
}

/// Yes/No lists for one vote.
struct VoteLists: Codable, Sendable {
    struct Tally: Codable, Sendable, Identifiable {
        let party: String
        /// Set for groups shown under "Other".
        let name: String
        let a: Int
        let n: Int
        /// Paired: agreed with a member on the other side that neither would vote.
        let p: Int
        /// Abstained (Senate only).
        var ab: Int? = nil
        var id: String { party + name }
        var partyValue: Party { Party(rawValue: party) ?? .OTH }
        var displayName: String { name.isEmpty ? partyValue.name : name }
        var position: String { a > n ? "Yes" : n > a ? "No" : a == 0 ? "didn't vote" : "split" }
    }
    /// Sitting MPs (indices into `CommonsData.people`) who voted Yes / No.
    let a: [Int]
    let n: [Int]
    /// Sitting MPs who were paired.
    var pr: [Int]? = nil
    /// Sitting MPs who voted against most of their party.
    var r: [Int]? = nil
    /// Former MPs who did: name, party key, party name, riding, "a" or "n".
    var x: [[String]]? = nil
    /// Senators who abstained.
    var ab: [Int]? = nil
    let p: [Tally]

    enum Cast { case yes, no, paired, abstained, absent }
    func cast(_ i: Int) -> Cast {
        if a.contains(i) { return .yes }
        if n.contains(i) { return .no }
        if (pr ?? []).contains(i) { return .paired }
        if (ab ?? []).contains(i) { return .abstained }
        return .absent
    }
}

/// A bill a vote was about, and how far it has got (LEGISinfo).
struct Bill: Codable, Sendable, Hashable {
    let id: String
    let title: String
    let short: String
    let government: Bool
    /// "House Government Bill", "Private Member's Bill", "Senate Public Bill"…
    let type: String
    /// LEGISinfo's own status line ("At second reading in the Senate").
    let status: String
    let senateFirst: Bool
    /// 1 introduced, 2 passed the chamber it started in, 3 passed both, 4 Royal Assent.
    let reached: Int
    let defeated: Bool
    var passedHouse: String? = nil
    var passedSenate: String? = nil
    var assent: String? = nil
    let url: String
    /// Provincial bills: there's only one house, so `reached` is 1 introduced, 2 passed, 3 Royal Assent.
    var oneHouse: Bool? = nil

    var name: String { short.isEmpty ? title : short }
    var isLaw: Bool { assent != nil || (oneHouse == true && reached >= 3) }
    var steps: [String] {
        oneHouse == true ? ["Introduced", "Passed", "Law"] : ["Introduced", senateFirst ? "Senate" : "House", senateFirst ? "House" : "Senate", "Law"]
    }
    var summary: String {
        if let assent { return "Became law on \(CommonsData.displayDate(assent))" }
        if defeated { return status }
        return status.isEmpty ? "Not law yet" : status
    }
}

// MARK: - Kinds of vote

/// What kind of vote this was (worked out by tools/build_commons.py from the House's subject line).
enum VoteKind: String, CaseIterable, Identifiable {
    case secondReading, readingAmendment, amendment, reportStage, thirdReading, senateAmendments, bill
    case money, throne, opposition, procedure, committee, motion
    var id: String { rawValue }

    /// Short label shown on every vote.
    var label: String {
        switch self {
        case .secondReading: "Vote to support a bill in principle"
        case .readingAmendment: "Attempt to stop or delay a bill"
        case .amendment: "Vote to change a bill"
        case .reportStage: "Vote to accept a bill after committee"
        case .thirdReading: "Final vote on a bill"
        case .senateAmendments: "Vote on the Senate's changes"
        case .bill: "Vote on a bill"
        case .money: "Vote on spending or taxes"
        case .throne: "Vote on the government's agenda"
        case .opposition: "Opposition day motion"
        case .procedure: "Vote about the debate"
        case .committee: "Vote on a committee report"
        case .motion: "Motion"
        }
    }

    var symbol: String {
        switch self {
        case .secondReading, .thirdReading, .bill, .reportStage: "doc.text"
        case .readingAmendment: "hand.raised.slash"
        case .amendment, .senateAmendments: "pencil.line"
        case .money: "dollarsign.circle"
        case .throne: "crown"
        case .opposition: "megaphone"
        case .procedure: "arrow.triangle.branch"
        case .committee: "person.3"
        case .motion: "hand.raised"
        }
    }

    /// Whether the vote is about a bill, for the "laws only" filter.
    var isAboutLaw: Bool {
        [.secondReading, .readingAmendment, .amendment, .reportStage, .thirdReading, .senateAmendments, .bill].contains(self)
    }

    /// What a Yes (Yea) vote meant, in the chamber it was held in.
    func yesMeans(in data: CommonsData) -> String {
        if data.province != nil {
            return switch self {
            case .thirdReading: "Yes means passing the bill. With only one house, all that's left is Royal Assent, the Lieutenant Governor's approval, which makes it law."
            case .amendment: "Yes means making this change to the bill. The bill itself still has to pass."
            case .motion: "Yes means agreeing with the motion. Motions express a view or make a decision for the legislature; they don't change the law."
            default: yesMeans
            }
        }
        guard data.isSenate else { return yesMeans }
        return switch self {
        case .amendment, .readingAmendment:
            "Yes means agreeing to a change to the bill, or to a motion that would stop or delay it. The bill itself still has to be voted on. If the Senate changes a House bill, the House has to agree to the change."
        case .thirdReading:
            "Yes means passing the bill in the Senate. It becomes law once both chambers have passed the same words and it gets Royal Assent."
        case .motion:
            "Yes means agreeing with the motion. Motions express a view or make a decision for the Senate; they don't change the law."
        case .procedure:
            "Yes means agreeing to a step in how the Senate runs, such as limiting debate or adjourning. It isn't about what the law should be."
        case .committee:
            "Yes means the Senate adopts a committee's report. When the report is about a bill, that includes any changes the committee made to it."
        case .senateAmendments:
            "Yes means agreeing to the motion about changes to the bill that the two chambers haven't settled yet."
        case .opposition, .throne, .money, .bill, .secondReading, .reportStage: yesMeans
        }
    }

    var yesMeans: String {
        switch self {
        case .secondReading:
            "Yes means agreeing with the bill's main idea and sending it to a committee to study the details. It's an early step, not the final vote."
        case .readingAmendment:
            "Yes means agreeing to a motion that would stop the bill, delay it, or send it back to committee, instead of letting it move to its next step."
        case .amendment:
            "Yes means making this change to the bill at report stage, after the committee has finished with it. The bill itself still has to pass."
        case .reportStage:
            "Yes means accepting the bill as it came back from committee, with any changes made there. The final vote (third reading) comes next."
        case .thirdReading:
            "Yes means passing the bill in the House of Commons. It still has to pass the Senate and get Royal Assent to become law."
        case .senateAmendments:
            "Yes means agreeing to the motion about changes the Senate made to the bill. Both chambers have to agree on the same words before it can become law."
        case .bill:
            "Yes means agreeing to the question about the bill shown below. It's one step in the bill's journey, not necessarily the final vote."
        case .money:
            "Yes means approving government spending, taxes or the budget. These are confidence votes: a government that loses one is expected to resign or call an election."
        case .throne:
            "Yes means agreeing to the motion about the Speech from the Throne, which sets out the government's plans. The main motion is a confidence vote; amendments to it are the opposition's criticisms."
        case .opposition:
            "Yes means agreeing with a motion an opposition party chose to put forward on one of its days. It states the House's opinion and doesn't change the law, unless it's worded as a vote of no confidence."
        case .procedure:
            "Yes means agreeing to a step in how the House runs, such as limiting debate on a bill (time allocation or closure), ending the day's sitting, or moving on to other business. It isn't about what the law should be."
        case .committee:
            "Yes means the House endorses a committee's report and what it recommends. It's a statement, not a change to the law."
        case .motion:
            "Yes means agreeing with the motion. Motions express a view or make a decision for the House; they don't change the law."
        }
    }
}

// MARK: - Bill progress

/// Four steps joined by a line, filled up to how far the bill has got, with its status underneath.
struct BillProgressBar: View {
    let bill: Bill

    var body: some View {
        let reached = bill.reached
        let tint: Color = bill.defeated ? .red : bill.isLaw ? .green : .accentColor
        let labels = bill.steps
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 0) {
                ForEach(0..<labels.count, id: \.self) { i in
                    if i > 0 {
                        Rectangle().fill(i < reached ? tint : Color.secondary.opacity(0.3)).frame(height: 2)
                    }
                    ZStack {
                        Circle().fill(i < reached ? tint : Color.secondary.opacity(0.3)).frame(width: 9, height: 9)
                        if bill.defeated && i == reached {
                            Image(systemName: "xmark").font(.system(size: 7, weight: .heavy)).foregroundStyle(.red)
                        }
                    }
                    // Each label sits under its own dot (the end ones line up with the ends of the bar).
                    .overlay(alignment: i == 0 ? .topLeading : i == labels.count - 1 ? .topTrailing : .top) {
                        Text(labels[i]).font(.system(size: 9))
                            .foregroundStyle(i < reached ? .primary : .secondary)
                            .fixedSize()
                            .offset(y: 13)
                    }
                }
            }
            .padding(.bottom, 13)
            Text("Bill \(bill.id): \(bill.summary)").font(.caption2.weight(.medium)).foregroundStyle(tint)
        }
        .frame(maxWidth: 280, alignment: .leading)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Bill \(bill.id) progress: \(bill.summary)")
    }
}

// MARK: - Guide

/// Opens the guide as its own sheet with a Done button, so it works the same wherever it's tapped from.
struct LawGuideButton: View {
    let title: String
    @State private var showing = false
    var body: some View {
        Button { showing = true } label: {
            HStack {
                Label(title, systemImage: "questionmark.circle").font(.subheadline)
                Spacer()
                Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
            }
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .foregroundStyle(.primary)
        .sheet(isPresented: $showing) {
            NavigationStack {
                LawGuideView()
                    .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { showing = false } } }
            }
        }
    }
}

/// A short guide for people new to politics.
struct LawGuideView: View {
    private let steps: [(String, String, String)] = [
        ("1", "A bill is introduced", "A bill is a proposed law. Most start in the House of Commons (numbered C-), introduced by a minister; some start in the Senate (S-). First reading is a formality with no debate."),
        ("2", "Second reading", "MPs debate the bill's main idea, then vote on whether to support it in principle and send it to a committee."),
        ("3", "Committee", "A committee of MPs hears from experts and the public, goes through the bill clause by clause, and can change it."),
        ("4", "Report stage", "The whole House looks at the bill as the committee left it. MPs can propose more changes, each voted on separately."),
        ("5", "Third reading", "A final vote to pass the bill in that chamber."),
        ("6", "The Senate", "The Senate goes through the same steps. If it makes changes, the House has to agree to them."),
        ("7", "Royal Assent", "Once both chambers have passed the same words, the Governor General approves it. The bill is now an Act: a law."),
    ]
    private let glossary: [(String, String)] = [
        ("Recorded vote (division)", "A vote where each MP's name is written down. Many questions are decided by voice instead, or \"on division\", with no record of who voted which way."),
        ("Yea and Nay", "Yes and No. Each vote is on one question, read out just before. Yes agrees with that question, which might be about a change or a step, not the whole bill."),
        ("Agreed to / Negatived", "The House's words for passed and didn't pass. Passed means that one question was agreed to that day. It doesn't mean something became law."),
        ("Paired", "An agreement between two MPs on opposite sides that neither will vote, so an absence doesn't change the result. Paired MPs are listed but not counted."),
        ("House of Commons", "343 MPs, one per riding. The party that can win votes here forms government."),
        ("Senate", "105 senators, appointed rather than elected. Bills must pass here too. It rarely defeats a bill the House has passed, but it does propose changes."),
        ("Confidence vote", "A vote the government must win to stay in office: the budget, spending (supply), the Speech from the Throne, and any motion that says the House has lost confidence in it."),
        ("Opposition day", "A day when an opposition party chooses the topic and puts its own motion to a vote. There are about 22 a year."),
        ("Time allocation and closure", "Ways for the government to limit how long a bill is debated, so it can come to a vote."),
        ("Free vote", "A vote where a party lets its MPs vote however they personally choose. Common on private members' bills."),
        ("Senate groups", "Most senators don't belong to a party's caucus. They sit in groups, such as the Independent Senators Group, that don't tell them how to vote."),
        ("Abstain", "Senators can be recorded as abstaining: present, but voting neither way. MPs can't."),
        ("Private member's bill", "A bill from an MP who isn't a minister. Few become law."),
        ("Royal Assent", "The Governor General's approval that turns a bill passed by both chambers into law."),
    ]

    var body: some View {
        List {
            Section {
                Text("Parliament votes on many things besides laws. Here's how a bill becomes law, what each kind of vote means, and some words you'll see.")
                    .font(.subheadline).foregroundStyle(.secondary)
            }
            Section("How a bill becomes law") {
                ForEach(steps, id: \.0) { n, title, text in
                    HStack(alignment: .top, spacing: 12) {
                        Text(n).font(.subheadline.weight(.bold)).foregroundStyle(.white)
                            .frame(width: 26, height: 26).background(Color.indigo, in: .circle)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(title).font(.subheadline.weight(.semibold))
                            Text(text).font(.subheadline).foregroundStyle(.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .padding(.vertical, 2)
                }
            }
            Section {
                ForEach(VoteKind.allCases) { kind in
                    VStack(alignment: .leading, spacing: 3) {
                        Label(kind.label, systemImage: kind.symbol).font(.subheadline.weight(.semibold))
                        Text(kind.yesMeans).font(.caption).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.vertical, 2)
                }
            } header: {
                Text("Kinds of vote")
            } footer: {
                Text("A good share of votes aren't about laws at all: they're about how the debate runs, opposition motions, or committee reports.")
            }
            Section("Words you'll see") {
                ForEach(glossary, id: \.0) { term, meaning in
                    VStack(alignment: .leading, spacing: 2) {
                        Text(term).font(.subheadline.weight(.semibold))
                        Text(meaning).font(.subheadline).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.vertical, 2)
                }
            }
        }
        .listStyle(.insetGrouped)
        .navigationTitle("How voting works")
        .navigationBarTitleDisplayMode(.inline)
    }
}
