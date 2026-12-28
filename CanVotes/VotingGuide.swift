import SwiftUI

/// How each parliament or legislature is elected. Shown from the Results screen and each riding's page.
struct VotingGuide {
    struct House {
        let name: String
        let role: String
        let members: String
        let howYouVote: String
        let howSeatsAreWon: String
    }
    let lower: House
    let upper: House?
    /// Why there's no upper house, where there isn't one.
    let noUpper: String?

    private static let fptp = "Each riding elects one member. The candidate with the most votes wins, even with less than half of them. This is called first past the post. There are no preferences and no second round."
    private static let mark = "Mark one candidate only. A ballot with more than one mark, or none, isn't counted."

    static func `for`(_ j: Jurisdiction) -> VotingGuide {
        switch j {
        case .federal:
            return .init(lower: .init(name: "House of Commons",
                                      role: "The party that can win votes of confidence in the House forms government, and its leader is prime minister. With more than half the seats it has a majority; with fewer it governs as a minority and needs other parties' votes.",
                                      members: "343 members of Parliament (MPs), one for each riding (electoral district). 172 seats make a majority.",
                                      howYouVote: mark, howSeatsAreWon: fptp),
                         upper: .init(name: "Senate",
                                      role: "Reviews and can amend bills passed by the House of Commons. By convention it rarely blocks them outright.",
                                      members: "105 senators, in set numbers for each province and territory. They can serve until they turn 75.",
                                      howYouVote: "You don't. Senators aren't elected.",
                                      howSeatsAreWon: "The Governor General appoints senators on the prime minister's advice."),
                         noUpper: nil)
        case .nt, .nu:
            return .init(lower: .init(name: j.houseName,
                                      role: "There are no political parties. Every member is elected as an independent, and after the election the members choose the premier and the ministers from among themselves by secret ballot. This is called consensus government.",
                                      members: "One member (\(j.memberWord)) for each district.",
                                      howYouVote: mark, howSeatsAreWon: fptp),
                         upper: nil,
                         noUpper: "\(j.label) has one house. No province or territory has an upper house today.")
        default:
            return .init(lower: .init(name: j.houseName,
                                      role: "The party that can win votes of confidence in the house forms government, and its leader is premier. With more than half the seats it has a majority.",
                                      members: "One member (\(j.memberWord)) for each riding.",
                                      howYouVote: mark, howSeatsAreWon: fptp),
                         upper: nil,
                         noUpper: "\(j.label) has one house. No province or territory has an upper house today.")
        }
    }
}

/// The guide for one parliament: both houses side by side in plain words.
struct VotingGuideView: View {
    let jurisdiction: Jurisdiction
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        let g = VotingGuide.for(jurisdiction)
        NavigationStack {
            List {
                Section {
                    Text(g.upper == nil
                         ? "\(jurisdiction.label) has one house. Every member is elected at the same election."
                         : "Parliament has two houses. You vote only for the House of Commons; senators are appointed.")
                    Text("Results in this app show the \(g.lower.name).")
                        .foregroundStyle(.secondary)
                }
                house(g.lower, title: g.lower.name, symbol: "building.columns")
                if let u = g.upper {
                    house(u, title: u.name, symbol: "building.columns.fill")
                } else if let why = g.noUpper {
                    Section("No upper house") { Text(why) }
                }
            }
            .navigationTitle("How voting works")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
        }
    }

    private func house(_ h: VotingGuide.House, title: String, symbol: String) -> some View {
        Section {
            row("What it does", h.role)
            row("Members", h.members)
            row("How you vote", h.howYouVote)
            row("How seats are won", h.howSeatsAreWon)
        } header: {
            Label(title, systemImage: symbol)
        }
    }

    private func row(_ label: String, _ text: String) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(label).font(.caption.weight(.semibold)).foregroundStyle(.secondary)
            Text(text).font(.subheadline)
        }
        .padding(.vertical, 2)
    }
}

/// A row that opens the guide: "How voting works · First past the post".
struct VotingGuideButton: View {
    let jurisdiction: Jurisdiction
    @State private var showing = false

    var body: some View {
        Button { showing = true } label: {
            HStack {
                Image(systemName: "questionmark.circle").foregroundStyle(Color.accentColor)
                VStack(alignment: .leading, spacing: 2) {
                    Text("How voting works").font(.subheadline.weight(.medium)).foregroundStyle(.primary)
                    Text("First past the post")
                        .font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
            }
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .sheet(isPresented: $showing) { VotingGuideView(jurisdiction: jurisdiction) }
    }
}
