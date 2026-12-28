import SwiftUI

enum Jurisdiction: String, Codable, CaseIterable, Identifiable {
    case federal, bc, ab, sk, mb, on, qc, nb, ns, pe, nl, yt, nt, nu
    var id: String { rawValue }
    var label: String {
        switch self {
        case .federal: "Federal"
        case .bc: "British Columbia"
        case .ab: "Alberta"
        case .sk: "Saskatchewan"
        case .mb: "Manitoba"
        case .on: "Ontario"
        case .qc: "Quebec"
        case .nb: "New Brunswick"
        case .ns: "Nova Scotia"
        case .pe: "Prince Edward Island"
        case .nl: "Newfoundland and Labrador"
        case .yt: "Yukon"
        case .nt: "Northwest Territories"
        case .nu: "Nunavut"
        }
    }

    /// When the next general election is held. A fixed-date law sets the day in most places, but an election
    /// can always be called sooner (and a minority government can fall), so fixed dates read "scheduled".
    /// Each entry is checked against the electoral agency or the legislation; see `ElectionCalendar`.
    var nextElection: String { ElectionCalendar.caption[self] ?? "" }

    /// Scheduled election dates still to come, soonest first.
    static var upcoming: [(Jurisdiction, Date)] {
        let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd"; f.locale = Locale(identifier: "en_CA")
        // The reader's own time zone: an election is on a calendar day, and midnight in Toronto is still the day before in BC.
        return ElectionCalendar.scheduled.compactMap { j, s in f.date(from: s).map { (j, $0) } }
            .filter { $0.1 >= Calendar.current.startOfDay(for: .now) }
            .sorted { $0.1 < $1.1 }
    }

    var shortLabel: String {
        switch self {
        case .federal: "Federal"
        case .pe: "PEI"
        case .nt: "NWT"
        default: rawValue.uppercased()
        }
    }
    /// What people call an electoral district here.
    var seatWord: String { "riding" }
    /// The Northwest Territories and Nunavut have consensus government: every candidate runs without a party.
    var hasNoParties: Bool { self == .nt || self == .nu }
    /// What an elected member is called.
    var memberWord: String {
        switch self {
        case .federal: "MP"
        case .on: "MPP"
        case .qc: "MNA"
        case .nl: "MHA"
        default: "MLA"
        }
    }
    var houseName: String {
        switch self {
        case .federal: "House of Commons"
        case .qc: "National Assembly"
        case .ns, .nl: "House of Assembly"
        default: "Legislative Assembly"
        }
    }
    /// "Legislative Assembly of the Northwest Territories".
    var fullHouseName: String {
        switch self {
        case .federal: "House of Commons"
        case .yt, .nt: "\(houseName) of the \(label)".replacingOccurrences(of: "the Yukon", with: "Yukon")
        default: "\(houseName) of \(label)"
        }
    }
}

struct ElectionInfo: Codable, Identifiable, Hashable {
    let id: String
    let jurisdiction: Jurisdiction
    let title: String
    let year: Int
    let date: String
    let boundarySet: String
    let seatCount: Int
    /// True while votes are still being counted (results are leads, not winners).
    let provisional: Bool?
    let updated: String?
    let counted: Double?
    var isProvisional: Bool { provisional == true }
}

struct Election: Codable {
    let id: String
    let jurisdiction: Jurisdiction
    let title: String
    let year: Int
    let date: String
    let boundarySet: String
    let seatCount: Int
    let summary: [PartyTotal]
    let seats: [Seat]
    let provisional: Bool?
    /// The electoral agency's "last updated" time for a live count.
    let updated: String?
    /// Average share of registered electors counted so far, for a live count.
    let counted: Double?
    /// Who published the results (provincial and territorial elections; federal ones are Elections Canada's).
    let source: String?
    let sourceURL: String?
    var isProvisional: Bool { provisional == true }
}

extension Election {
    /// Seats needed for a majority of the house.
    var majority: Int { seatCount / 2 + 1 }

    /// "172 seats needed for a majority", or who has one.
    var majorityCaption: String {
        if jurisdiction.hasNoParties { return "No parties · the \(seatCount) members choose the premier" }
        if let top = summary.max(by: { $0.seats < $1.seats }), top.seats >= majority, !isProvisional {
            return "\(top.party.name) majority · \(top.seats) of \(seatCount) seats · \(majority) needed"
        }
        return "\(majority) seats needed for a majority"
    }
}

struct PartyTotal: Codable, Identifiable {
    let party: Party
    let votes: Int
    let pct: Double
    let seats: Int
    var id: Party { party }
}

struct Seat: Codable, Identifiable {
    let name: String
    /// Province or territory code ("ON") for a federal riding; the region for a provincial one.
    let region: String
    let mapName: String
    /// Stable identity across renames (a riding keeps one history when Parliament changes its name).
    let key: String
    let candidates: [Candidate]
    let winner: Winner?
    /// Valid votes cast.
    let formal: Int
    /// The winner's lead over the runner-up, in percentage points of the valid votes.
    let margin: Double?
    /// Live counts only: share of registered electors counted, and whether the result is confirmed.
    var counted: Double? = nil
    var declared: Bool? = nil
    /// Something unusual about this result (e.g. a tied vote that led to a new election).
    var note: String? = nil
    /// Elected unopposed: no vote was held.
    var isAcclaimed: Bool { formal == 0 && winner != nil }
    var id: String { name }
    /// Ahead in a count that isn't finished: show "leading" rather than "won".
    var isLeadOnly: Bool { declared == false }

    /// Vote share for one party.
    func share(of party: Party) -> Double {
        candidates.filter { $0.party == party }.reduce(0) { $0 + $1.pct }
    }
}

struct Candidate: Codable, Identifiable {
    let name: String
    let party: Party
    let partyName: String
    let votes: Int
    let pct: Double
    let swing: Double?
    let elected: Bool?
    var id: String { name + partyName }
}

struct Winner: Codable {
    let name: String
    let party: Party
    let partyName: String
}

enum Party: String, Codable, CaseIterable, Identifiable {
    case LIB, CON, NDP, BQ, GRN, PPC, IND, OTH
    // Provincial and territorial parties. LIB, CON, NDP and GRN also stand for their provincial namesakes
    // (BC NDP, Conservative Party of BC, Quebec Liberal Party...); each candidate keeps the party's own name.
    case PC, UCP, SKP, CAQ, PQ, QS, YP, ADQ, WRP, ABP, PANB
    /// Candidates in the Northwest Territories and Nunavut, where there are no parties.
    case NON
    // Senate groups. Most senators sit in one of these instead of a party.
    case ISG, CSG, PSG, SCC, GRO, NAF

    var id: String { rawValue }

    var name: String {
        switch self {
        case .LIB: "Liberal"
        case .CON: "Conservative"
        case .NDP: "New Democratic"
        case .BQ: "Bloc Québécois"
        case .GRN: "Green"
        case .PPC: "People's Party"
        case .IND: "Independent"
        case .OTH: "Other"
        case .PC: "Progressive Conservative"
        case .UCP: "United Conservative"
        case .SKP: "Saskatchewan Party"
        case .CAQ: "Coalition Avenir Québec"
        case .PQ: "Parti Québécois"
        case .QS: "Québec solidaire"
        case .YP: "Yukon Party"
        case .ADQ: "Action démocratique"
        case .WRP: "Wildrose"
        case .ABP: "Alberta Party"
        case .PANB: "People's Alliance"
        case .NON: "No party"
        case .ISG: "Independent Senators Group"
        case .CSG: "Canadian Senators Group"
        case .PSG: "Progressive Senate Group"
        case .SCC: "Senate Centrist Coalition"
        case .GRO: "Government Representative's Office"
        case .NAF: "Non-affiliated"
        }
    }

    /// Compact name for tight spaces (chips, small labels).
    var shortName: String {
        switch self {
        case .CON: "Cons."
        case .NDP: "NDP"
        case .BQ: "Bloc"
        case .PPC: "PPC"
        case .IND: "Ind."
        case .PC: "PC"
        case .UCP: "UCP"
        case .SKP: "Sask. Party"
        case .CAQ: "CAQ"
        case .PQ: "PQ"
        case .QS: "QS"
        case .ADQ: "ADQ"
        case .ABP: "Alta. Party"
        case .PANB: "PANB"
        case .ISG: "ISG"
        case .CSG: "CSG"
        case .PSG: "PSG"
        case .SCC: "Centrists"
        case .GRO: "Gov't rep."
        case .NAF: "None"
        default: name
        }
    }

    /// Official party website. Each address was checked by loading it (Dec 2026).
    var website: URL? {
        let s: String? = switch self {
        case .LIB: "https://liberal.ca"
        case .CON: "https://www.conservative.ca"
        case .NDP: "https://www.ndp.ca"
        case .BQ: "https://www.blocquebecois.org"
        case .GRN: "https://www.greenparty.ca"
        case .PPC: "https://www.peoplespartyofcanada.ca"
        default: nil   // provincial parties: each province's own party site, not listed here
        }
        return s.flatMap(URL.init(string:))
    }

    /// Where the party sits left to right in a seats bar: NDP, Greens, Liberals, Bloc, others, Conservatives.
    var benchOrder: Int {
        [.NDP, .QS, .GRN, .LIB, .ABP, .PQ, .BQ, .NON, .IND, .OTH, .PANB, .CAQ, .ADQ, .PC, .SKP, .YP, .UCP, .WRP, .PPC,
         .GRO, .PSG, .SCC, .ISG, .NAF, .CSG, .CON].firstIndex(of: self) ?? 99
    }

    var color: Color {
        switch self {
        case .LIB: Color(hex: 0xD71920)
        case .CON: Color(hex: 0x1A4782)
        case .NDP: Color(hex: 0xF37021)
        case .BQ: Color(hex: 0x33B2CC)
        case .GRN: Color(hex: 0x3D9B35)
        case .PPC: Color(hex: 0x4E5180)
        case .IND: Color(hex: 0x1FA9A0)
        case .OTH: Color(hex: 0x9A9AA0)
        case .PC: Color(hex: 0x3A6FC4)
        case .UCP: Color(hex: 0x0B5E8E)
        case .SKP: Color(hex: 0x0E7C4A)
        case .CAQ: Color(hex: 0x12B5C9)
        case .PQ: Color(hex: 0x3D8FE0)
        case .QS: Color(hex: 0xFF5A1F)
        case .YP: Color(hex: 0x2456A6)
        case .ADQ: Color(hex: 0x6A3FA0)
        case .WRP: Color(hex: 0x1B5E20)
        case .ABP: Color(hex: 0x00AEEF)
        case .PANB: Color(hex: 0x8E3FA8)
        case .NON: Color(hex: 0x6E7F8D)
        case .ISG: Color(hex: 0x8E5BB5)
        case .CSG: Color(hex: 0x2E8B7A)
        case .PSG: Color(hex: 0xC75B8A)
        case .SCC: Color(hex: 0xD9952B)
        case .GRO: Color(hex: 0xB5443C)
        case .NAF: Color(hex: 0x8A9099)
        }
    }
}

extension Color {
    init(hex: UInt32) {
        self.init(.sRGB,
                  red: Double((hex >> 16) & 0xFF) / 255,
                  green: Double((hex >> 8) & 0xFF) / 255,
                  blue: Double(hex & 0xFF) / 255)
    }

    /// The row open in the right-hand column on wide screens (the system's selection is solid blue on iPad).
    static let selectedRow = Color(UIColor { $0.userInterfaceStyle == .dark ? .systemGray2 : .systemGray4 })
}
