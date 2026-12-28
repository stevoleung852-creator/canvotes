import SwiftUI

struct CyberChecklist: View {
    static let key = "cyber.businessChecklist"
    @AppStorage(Self.key) private var completed = 0
    @State private var confirmingReset = false

    private struct Step: Identifiable {
        let id: Int
        let title, detail: String
        var mask: Int { 1 << id }
    }

    // IDs are persisted bit positions. Keep them stable when reordering the checklist.
    private static let groups: [(String, [Step])] = [
        ("Passwords and sign-in", [
            Step(id: 0, title: "Use a unique login for every service",
                 detail: "Use passkeys where available. Store long, unique passphrases in a password manager."),
            Step(id: 1, title: "Turn on multi-factor authentication",
                 detail: "Start with email, banking, payroll and administrator accounts.")
        ]),
        ("Backups and recovery", [
            Step(id: 2, title: "Schedule regular backups",
                 detail: "Include customer records, accounts and cloud files. Encrypt the copies and keep one offline."),
            Step(id: 3, title: "Test a restore",
                 detail: "Recover a sample file from backup and check that it opens correctly.")
        ]),
        ("Phishing and invoice fraud", [
            Step(id: 4, title: "Practise spotting suspicious messages",
                 detail: "Show staff how to report unexpected links, attachments and requests for login codes."),
            Step(id: 5, title: "Check changes to payment details",
                 detail: "Call the supplier on a number you already trust before changing bank details.")
        ]),
        ("Ransomware readiness", [
            Step(id: 6, title: "Keep devices up to date",
                 detail: "Enable automatic updates for operating systems, browsers and business apps."),
            Step(id: 7, title: "Rehearse an incident response",
                 detail: "Decide who will contact IT, the bank, police and the Cyber Centre. Keep the plan and contact numbers offline.")
        ])
    ]

    private static let steps = groups.flatMap { $0.1 }
    private static func count(_ bits: Int) -> Int { steps.count { bits & $0.mask != 0 } }
    static func progress(_ bits: Int) -> String { "\(count(bits))/\(steps.count)" }

    var body: some View {
        List {
            Section {
                VStack(alignment: .leading, spacing: 10) {
                    Text("\(Self.count(completed)) of \(Self.steps.count) steps complete").font(.headline)
                    ProgressView(value: Double(Self.count(completed)), total: Double(Self.steps.count))
                        .tint(.teal)
                }
                .padding(.vertical, 6)
            } footer: {
                Text("Tick each step as you complete it. Progress is saved on this device.")
            }
            ForEach(Self.groups, id: \.0) { name, steps in
                Section(name) {
                    ForEach(steps) { step in
                        let done = completed & step.mask != 0
                        Button {
                            completed ^= step.mask
                        } label: {
                            HStack(alignment: .top, spacing: 12) {
                                Image(systemName: done ? "checkmark.circle.fill" : "circle")
                                    .font(.title2).foregroundStyle(done ? Color.teal : .secondary)
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(step.title).font(.body.weight(.medium))
                                    Text(step.detail).font(.subheadline).foregroundStyle(.secondary)
                                }
                            }
                            .padding(.vertical, 4)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .contentShape(.rect)
                        }
                        .buttonStyle(.plain)
                        .accessibilityValue(done ? "Complete" : "Incomplete")
                    }
                }
            }
            Section {
                Link("Top measures for small and medium organizations",
                     destination: URL(string: "https://www.cyber.gc.ca/en/guidance/top-measures-enhance-cyber-security-small-and-medium-organizations-itsap10035")!)
                Link("Developing your incident response plan",
                     destination: URL(string: "https://www.cyber.gc.ca/en/guidance/developing-your-incident-response-plan-itsap40003")!)
                Link("Ransomware playbook",
                     destination: URL(string: "https://www.cyber.gc.ca/en/guidance/ransomware-playbook-itsm00099")!)
            } header: {
                Text("Cyber Centre guidance")
            } footer: {
                Text("This is a short starting list by CanVotes. The Cyber Centre’s guides cover more steps.")
            }
            if completed != 0 {
                Button("Reset checklist", role: .destructive) { confirmingReset = true }
                    .confirmationDialog("Clear all completed steps?", isPresented: $confirmingReset, titleVisibility: .visible) {
                        Button("Reset checklist", role: .destructive) { completed = 0 }
                    }
            }
        }
        .navigationTitle("Business checklist")
        .navigationBarTitleDisplayMode(.inline)
    }
}

struct CyberGovernment: View {
    @Environment(DataStore.self) private var store
    @State private var expanded = true

    private let pillars = [
        "Work with partners to protect Canadians and Canadian businesses from cyber threats",
        "Make Canada a global cyber security industry leader",
        "Detect and disrupt cyber threat actors"
    ]

    /// Word for word from the assessment's list of key judgements: the first sentence of each.
    private let judgements = [
        "Canada's state adversaries are preparing to use offensive cyber operations in conflict.",
        "Canadian critical infrastructure is very likely viewed as a high value target during conflict.",
        "Cyber espionage conducted by sophisticated state actors is a significant threat to Canada's economic security and prosperity.",
        "Canada's reliance on foreign technology providers limits its control over digital systems that are critical to economic and national security.",
        "Rapid advances in AI are fundamentally changing the global cyber landscape for both attackers and defenders."
    ]

    var body: some View {
        List {
            Section("Federal legislation") {
                VStack(alignment: .leading, spacing: 8) {
                    Text("An Act respecting cyber security (Bill C-8)").font(.headline)
                    Text("Became law on 15 June 2026. It changed the Telecommunications Act right away. It also created the Critical Cyber Systems Protection Act, which sets cyber security duties for designated operators in finance, telecommunications, energy and transportation. That part is being brought into force in stages.")
                        .font(.subheadline)
                    Link("Bill C-8 at LEGISinfo ↗", destination: URL(string: "https://www.parl.ca/legisinfo/en/bill/45-1/c-8")!)
                        .font(.subheadline.weight(.medium))
                    Link("Public Safety Canada news release ↗", destination: URL(string: "https://www.canada.ca/en/public-safety-canada/news/2026/06/government-of-canada-strengthens-cyber-security-and-critical-infrastructure-with-royal-assent-of-bill-c8.html")!)
                        .font(.subheadline.weight(.medium))
                }
                .padding(.vertical, 4)
            }
            Section("National Cyber Security Strategy") {
                DisclosureGroup(isExpanded: $expanded) {
                    ForEach(Array(pillars.enumerated()), id: \.offset) { i, pillar in
                        Label(pillar, systemImage: "\(i + 1).circle").font(.subheadline)
                    }
                } label: {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("$37.8 million").font(.title2.bold())
                        Text("Initial federal investment over six years").font(.subheadline)
                        Text("Announced 6 Feb 2025 · Actual spending may differ.")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                    .padding(.vertical, 4)
                }
                VStack(alignment: .leading, spacing: 4) {
                    Text("Cyber Security Cooperation Program").font(.subheadline.weight(.semibold))
                    Text("Up to $10.3 million over five years for projects by non-profits, researchers, businesses, Indigenous organizations and other governments. Announced 14 Aug 2025.")
                        .font(.subheadline).foregroundStyle(.secondary)
                }
                .padding(.vertical, 2)
                Link("Read the strategy",
                     destination: URL(string: "https://www.publicsafety.gc.ca/cnt/rsrcs/pblctns/ntnl-cbr-scrt-strtg-2025/index-en.aspx")!)
                    .font(.subheadline)
                Link("Strategy funding announcement",
                     destination: URL(string: "https://www.canada.ca/en/public-safety-canada/news/2025/02/government-of-canada-introduces-new-national-cyber-security-strategy.html")!)
                    .font(.subheadline)
                Link("Cooperation program announcement",
                     destination: URL(string: "https://www.canada.ca/en/public-safety-canada/news/2025/08/government-of-canada-launches-cyber-security-cooperation-program-2025.html")!)
                    .font(.subheadline)
            }
            Section {
                ForEach(judgements, id: \.self) { Text("“\($0)”").font(.subheadline) }
                Link("Read the assessment",
                     destination: URL(string: "https://www.cyber.gc.ca/en/guidance/national-cyber-threat-assessment-2027-2028")!)
                    .font(.subheadline)
            } header: {
                Text("National Cyber Threat Assessment 2027–2028")
            } footer: {
                Text("The Cyber Centre’s key judgements, quoted from its report. It is based on information available on 25 November 2026.")
            }
            Section {
                if let data = store.commons {
                    let votes = relatedVotes(data)
                    if votes.isEmpty {
                        Text("No recorded votes found.").foregroundStyle(.secondary)
                    }
                    ForEach(votes) { vote in
                        if let lists = data.lists(for: vote) {
                            NavigationLink {
                                VoteDetailView(vote: vote, lists: lists, data: data)
                            } label: {
                                HouseVoteRow(vote: vote, lists: lists, bill: data.bill(for: vote))
                            }
                        } else {
                            HouseVoteRow(vote: vote, lists: nil, bill: data.bill(for: vote))
                        }
                    }
                } else {
                    Text("Voting records are unavailable.").foregroundStyle(.secondary)
                }
            } header: {
                Text("Related House of Commons votes")
            } footer: {
                Text("Votes on cyber security, online safety, fraud and data breaches in this session of Parliament, found by their titles. Our records hold no recorded vote on Bill C-8.")
            }
        }
        .navigationTitle("Laws, funding and votes")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func relatedVotes(_ data: CommonsData) -> [HouseVote] {
        let terms = ["cyber", "ransomware", "data breach", "privacy act", "online harm", "online safety", "fraud", "(c-8)"]
        return data.votes.filter { vote in
            let title = vote.title.lowercased()
            return terms.contains { title.contains($0) }
        }
    }
}
