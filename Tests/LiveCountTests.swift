import Foundation
import Testing
@testable import CanVotes

private final class Here {}

/// A real file: Elections Canada's download two weeks after the 26 Oct 2020 by-elections in Toronto Centre and
/// York Centre (from the Internet Archive).
private func sample() throws -> String {
    let url = try #require(Bundle(for: Here.self).url(forResource: "enr-2020-byelections", withExtension: "txt"))
    return try String(contentsOf: url, encoding: .utf8)
}

struct LiveCountTests {
    @Test func readsTheByElectionFile() throws {
        let c = try #require(LiveCount(try sample()))
        #expect(c.updated == "November 11, 2020 at 12:05 p.m. ET")
        #expect(c.ridings.map(\.name) == ["Toronto Centre", "York Centre"])
        #expect(!c.isGeneral)
        // Both ridings have validated rows, which replace election night's.
        #expect(!c.isCounting)
        let toronto = c.ridings[0]
        #expect(toronto.entries.count == 9)
        #expect(toronto.leader?.name == "Marci Ien")
        #expect(toronto.leader?.votes == 10581)
        #expect(toronto.entries[1].name == "Annamie Paul")
        #expect(toronto.entries[1].party == .GRN)
    }

    @Test func electionNightIsStillCounting() throws {
        let night = try sample().components(separatedBy: "\r\n").filter { !$0.contains("\tvalidated\t") }.joined(separator: "\r\n")
        let c = try #require(LiveCount(night))
        #expect(c.isCounting)
        #expect(c.ridings[0].leader?.votes == 10579)
    }

    @Test func maintenancePageIsNotACount() {
        #expect(LiveCount("<!doctype html>\n<html><title>Elections Canada - Maintenance period</title></html>") == nil)
        #expect(LiveCount("") == nil)
    }

    /// A made-up general election: last time's candidates in the live file's format, with the Conservatives and
    /// Liberals swapped, so that the winners differ.
    @MainActor @Test func generalElectionBecomesAnElection() throws {
        let store = DataStore()
        let info = try #require(store.elections(for: .federal).last)
        let last = try #require(store.election(info.id))
        func file(swap: Bool) -> String {
            var lines = ["These results were downloaded and refreshed on October   15, 2029 at 11:32 p.m. ET. / Ces résultats", "header"]
            for (i, s) in last.seats.enumerated() {
                for c in s.candidates {
                    let party = switch c.party { case .LIB: swap ? "Conservative" : "Liberal"; case .CON: swap ? "Liberal" : "Conservative"
                                                 case .NDP: "NDP-New Democratic Party"; case .BQ: "Bloc Québécois"; default: "Independent" }
                    lines.append([String(10000 + i), s.name, s.name, "preliminary", "préliminaires", swap ? "Newcomer" : c.name, "", "", party, party,
                                  String(c.votes), "0", "0", "0"].joined(separator: "\t"))
                }
            }
            return lines.joined(separator: "\r\n")
        }
        let c = try #require(LiveCount(file(swap: true)))
        #expect(c.isGeneral && c.isCounting)
        let e = try #require(c.election(after: last))
        #expect(e.year == 2029 && e.isProvisional && e.seats.count == 343)
        #expect(e.summary.reduce(0) { $0 + $1.seats } == 343)
        #expect(e.summary.first { $0.party == .CON }?.seats == last.summary.first { $0.party == .LIB }?.seats)
        // Every riding finds its shape and its own history.
        #expect(Set(e.seats.map(\.mapName)) == Set(last.seats.map(\.mapName)))
        // The election the app already has isn't added a second time.
        #expect(try #require(LiveCount(file(swap: false))).election(after: last) == nil)

        store.show(c)
        #expect(store.elections(for: .federal).last?.id == "fed-live")
        #expect(store.elections(for: .federal).last?.isProvisional == true)
    }
}

/// Every bundled file must decode and agree with itself: a bad data refresh fails here, not on somebody's phone.
@MainActor struct BundledDataTests {
    @Test func everyElectionAddsUp() throws {
        let store = DataStore()
        #expect(store.elections.count > 20)
        for info in store.elections {
            let e = try #require(store.election(info.id), "\(info.id)")
            #expect(e.seats.count == e.seatCount, "\(info.id) seats")
            #expect(e.summary.reduce(0) { $0 + $1.seats } == e.seats.count { $0.winner != nil }, "\(info.id) summary")
            #expect(Set(e.seats.map(\.name)).count == e.seats.count, "\(info.id) names")
            if !e.boundarySet.isEmpty {
                let shapes = Set(store.shapes(e.boundarySet).map(\.name))
                let missing = e.seats.filter { !shapes.contains($0.mapName) }.map(\.name)
                #expect(missing.isEmpty, "\(info.id) not on the map: \(missing)")
            }
        }
    }

    @Test func membersVotesAndPolicies() async throws {
        let store = DataStore()
        for data in [try #require(store.commons), try #require(store.senate)] {
            #expect(data.people.count + data.vacant == data.seats)
            #expect(!data.votes.isEmpty)
        }
        #expect(store.chambers.count == 13)
        for (id, c) in store.chambers {
            #expect(c.members.count <= c.seats, "\(id)")
            #expect(Jurisdiction(rawValue: id) != nil)
            #expect(!store.leaders(of: try #require(Jurisdiction(rawValue: id))).isEmpty, "\(id) has no premier")
        }
        await store.loadLocalData()
        let policies = try #require(store.policies), commons = try #require(store.commons)
        #expect(policies.policies.count > 50)
        for p in policies.policies {
            #expect(!p.votes.isEmpty && !p.parties.isEmpty, "\(p.name)")
            for ref in p.votes { #expect(policies.vote(ref, commons: commons) != nil, "\(p.name) \(ref.s)/\(ref.n)") }
        }
    }

    /// Each quote belongs to a policy, a party that voted on it, and a speech on ourcommons.ca.
    @MainActor @Test func speechesMatchPolicies() async throws {
        let store = DataStore()
        await store.loadLocalData()
        let policies = try #require(store.policies), speeches = try #require(store.speeches)
        #expect(speeches.policies.count == policies.policies.count)
        for (id, list) in speeches.policies {
            #expect(policies.policies.contains { String($0.id) == id }, "\(id)")
            #expect(Set(list.map(\.party)).count == list.count, "\(id) has two quotes from one party")
            for q in list {
                #expect(q.partyValue != .OTH && q.quote.count >= 80 && q.quote.count <= 340, "\(id) \(q.name)")
                #expect(q.url.hasPrefix("https://www.ourcommons.ca/DocumentViewer/en/") && q.url.contains("#Int-"), "\(q.url)")
            }
        }
    }

    /// Provincial votes: the names listed on each side add up to the recorded totals.
    @MainActor @Test func provincialVotesAddUp() throws {
        let store = DataStore()
        for j in store.votingProvinces {
            for data in [store.votes(in: j), store.votes(in: j, previous: true)].compactMap({ $0 }) {
                #expect(data.jurisdiction == j)
                for v in data.votes {
                    let l = try #require(data.lists(for: v), "\(j) \(v.n)")
                    #expect((l.a + l.n).allSatisfy { data.people.indices.contains($0) }, "\(j) \(v.n)")
                    #expect(Set(l.a).isDisjoint(with: l.n), "\(j) \(v.n): someone voted both ways")
                    #expect(v.passed == (v.yeas > v.nays) || v.yeas == v.nays, "\(j) \(v.n)")
                }
            }
        }
    }

    /// What the AI is given about a policy fits: 9,000 characters on the device (AIClient), 1,800 in a link.
    @MainActor @Test func policyBriefsFit() async throws {
        let store = DataStore()
        await store.loadLocalData()
        let policies = try #require(store.policies), commons = try #require(store.commons), speeches = try #require(store.speeches)
        var longest = (device: 0, link: 0)
        for p in policies.policies {
            let votes = p.votes.compactMap { ref in policies.vote(ref, commons: commons).map { ($0.vote, ref.yes) } }
            let quotes = speeches.policies[String(p.id)] ?? []
            let device = PolicyBrief.rules + PolicyBrief.facts(p, votes: votes, speeches: quotes, compact: true)
            let link = PolicyBrief.handoff(p, votes: votes, speeches: quotes, compact: true)
            longest = (max(longest.device, device.count), max(longest.link, link.count))
        }
        #expect(longest.device <= 9000)
        #expect(longest.link <= 1800)
    }

    /// Watch's files load, and every debate belongs to an election in the app.
    @MainActor @Test func watchFilesLoad() async throws {
        let store = DataStore(), watch = WatchStore.shared
        await watch.load()
        #expect(watch.videos.videos.count > 10_000)
        #expect(watch.videos.channels.count == 11)
        #expect(!watch.sittings.isEmpty)
        #expect(!watch.debates.isEmpty)
        for d in watch.debates { #expect(store.elections.contains { $0.id == d.election }, "\(d.election)") }
    }

    /// The figures behind Donations, Cyber Security and Economy load.
    @MainActor @Test func otherFilesLoad() throws {
        #expect(DataStore.loadNewest("donations.json", as: DonationData.self) != nil)
        #expect(DataStore.loadNewest("cyber.json", as: CyberSnapshot.self) != nil)
        #expect(DataStore.loadNewest("economy.json", as: EconomyData.self) != nil)
    }
}
