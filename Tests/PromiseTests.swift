import Foundation
import Testing
@testable import CanVotes

/// The Promise tracker's rules, on small made-up figures, and a check that every bundled promise can be judged.
struct PromiseTests {
    private func series(_ points: [(String, Double)], freq: String = "Y", unit: String = "%") throws -> [String: PromiseSeries] {
        let pts = points.map { "[\"\($0.0)\", \($0.1)]" }.joined(separator: ",")
        let json = "{\"title\":\"T\",\"unit\":\"\(unit)\",\"freq\":\"\(freq)\",\"source\":\"S\",\"url\":\"https://example.org\",\"notes\":\"\",\"points\":[\(pts)]}"
        return ["s": try JSONDecoder().decode(PromiseSeries.self, from: Data(json.utf8))]
    }
    private func promise(kind: String, target: Double, direction: String, start: String, deadline: String?, unit: String = "%") throws -> Promise {
        let d = deadline.map { "\"deadline\":\"\($0)\"," } ?? ""
        let json = """
        {"id":"p","title":"P","wording":"W","how":"quote","made":"\(start)",\(d)"category":"C","source":"S","sourceUrl":"https://example.org",
         "measure":{"series":"s","kind":"\(kind)","start":"\(start)","target":\(target),"unit":"\(unit)","direction":"\(direction)"}}
        """
        return try JSONDecoder().decode(Promise.self, from: Data(json.utf8))
    }

    @Test func levelAtAPassedDeadline() throws {
        let p = try promise(kind: "level", target: 5, direction: "atMost", start: "2015-01-01", deadline: "2019-12-31")
        #expect(PromiseChecker.check(p, series: try series([("2014-12-31", 9), ("2019-12-31", 4.9)]))?.status == .delivered)
        #expect(PromiseChecker.check(p, series: try series([("2014-12-31", 9), ("2019-12-31", 6)]))?.status == .notDelivered)
        #expect(PromiseChecker.check(p, series: try series([("2014-12-31", 9), ("2019-12-31", 6), ("2020-12-31", 5)]))?.status == .late)
        // The figure for the deadline isn't out: no verdict.
        #expect(PromiseChecker.check(p, series: try series([("2014-12-31", 9), ("2018-12-31", 6)]))?.status == .awaiting)
    }

    @Test func alreadyMetWhenPromisedThenMissed() throws {
        let p = try promise(kind: "level", target: 0, direction: "atLeast", start: "2015-06-01", deadline: "2020-03-31", unit: "$B")
        let c = try #require(PromiseChecker.check(p, series: try series([("2015-03-31", 1.9), ("2020-03-31", -39)], freq: "FY", unit: "$B")))
        #expect(c.status == .notDelivered)
        #expect(c.progress == nil)   // no distance to measure, so no bar
    }

    @Test func aRateStaysInForce() throws {
        // Unchanged since before the deadline: that's the rate at the deadline, not missing data.
        let p = try promise(kind: "level", target: 14, direction: "atMost", start: "2020-01-01", deadline: "2023-01-01")
        #expect(PromiseChecker.check(p, series: try series([("2007-01-01", 15)], freq: "irregular"))?.status == .notDelivered)
        #expect(PromiseChecker.check(p, series: try series([("2007-01-01", 15), ("2021-07-01", 14)], freq: "irregular"))?.status == .delivered)
    }

    @Test func governmentThatLeftEarly() throws {
        let p = try promise(kind: "level", target: 5, direction: "atMost", start: "2020-01-01", deadline: "2030-12-31")
        // Later figures don't count for or against it.
        #expect(PromiseChecker.check(p, series: try series([("2019-12-31", 9), ("2021-12-31", 7), ("2024-12-31", 4)]), ended: "2022-06-01")?.status == .unfinished)
        let total = try promise(kind: "cumulative", target: 10, direction: "atLeast", start: "2020-01-01", deadline: "2030-12-31", unit: "homes")
        #expect(PromiseChecker.check(total, series: try series([("2020-12-31", 6), ("2021-12-31", 6)], unit: "homes"), ended: "2022-06-01")?.status == .delivered)
    }

    @Test func everyYear() throws {
        let p = try promise(kind: "every", target: 3, direction: "atLeast", start: "2007-03-31", deadline: "2009-03-31", unit: "$B")
        #expect(PromiseChecker.check(p, series: try series([("2007-03-31", 13), ("2008-03-31", 9), ("2009-03-31", -5)], unit: "$B"))?.status == .notDelivered)
        #expect(PromiseChecker.check(p, series: try series([("2007-03-31", 1), ("2008-03-31", 9), ("2009-03-31", 5)], unit: "$B"))?.status == .delivered)
    }

    @Test @MainActor func everyBundledPromiseIsJudged() {
        let all = PromiseStore.shared.governments
        #expect(all.count >= 12)
        for g in all {
            #expect(Jurisdiction(rawValue: g.place) != nil && Party(rawValue: g.party) != nil)
            for p in g.promises {
                let c = PromiseChecker.check(p, series: g.series, ended: g.to)
                #expect(c != nil, "\(p.id) can't be judged")
                if let c {
                    print("VERDICT|\(p.id)|\(c.status.rawValue)|\(c.progress.map { String(format: "%.2f", $0) } ?? "-")|\(c.expected.map { String(format: "%.2f", $0) } ?? "-")|\(c.latest)|\(c.target)|\(PromiseChecker.dateLabel(c.asOf))|\(c.explanation)")
                }
            }
        }
        #expect(!PromiseStore.shared.rule.isEmpty)
        let ids = Set(all.flatMap { $0.promises.map(\.id) })
        #expect(PromiseStore.shared.requests.keys.allSatisfy(ids.contains))
    }

    @Test @MainActor func taxChangesLoad() throws {
        let t = try #require(TaxChangesStore.shared.data)
        #expect(t.changes.count > 100)
        #expect(t.changes.allSatisfy { Party(rawValue: $0.party) != nil && Jurisdiction(rawValue: $0.place) != nil })
        #expect(t.parties(in: "nu").isEmpty)
        #expect(t.list(province: nil).allSatisfy { $0.place == "federal" })
    }
}
