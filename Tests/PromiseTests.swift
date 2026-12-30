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

    @Test func rateSetBeforeLeavingOffice() throws {
        let p = try promise(kind: "level", target: 8, direction: "atMost", start: "2019-04-30", deadline: "2023-04-30")
        // A tax rate cut in office is done, though the deadline came after the government left; emissions could rise again.
        #expect(PromiseChecker.check(p, series: try series([("2015-07-01", 12), ("2020-07-01", 8)], freq: "irregular"), ended: "2022-10-11")?.status == .delivered)
        #expect(PromiseChecker.check(p, series: try series([("2018-12-31", 12), ("2020-12-31", 8), ("2023-12-31", 8)]), ended: "2022-10-11")?.status == .unfinished)
        // A promise for every year isn't kept when the government left before the last one.
        let e = try promise(kind: "every", target: 0, direction: "atLeast", start: "2017-05-28", deadline: "2021-03-31")
        #expect(PromiseChecker.check(e, series: try series([("2018-03-31", 1), ("2019-03-31", 1), ("2020-03-31", 1), ("2021-03-31", -1)], freq: "FY"), ended: "2021-02-23")?.status == .unfinished)
    }

    @Test func deadlineInsideABudgetYear() throws {
        // The next year's figure is out, so the one before the deadline is final even for a government that has left.
        let p = try promise(kind: "level", target: 0, direction: "atLeast", start: "2010-09-27", deadline: "2014-09-27", unit: "$B")
        let s = try series([("2010-03-31", -0.7), ("2014-03-31", -0.6), ("2015-03-31", -0.4)], freq: "FY", unit: "$B")
        #expect(PromiseChecker.check(p, series: s, ended: "2014-10-07")?.status == .notDelivered)
    }

    @Test func everyYear() throws {
        let p = try promise(kind: "every", target: 3, direction: "atLeast", start: "2007-03-31", deadline: "2009-03-31", unit: "$B")
        #expect(PromiseChecker.check(p, series: try series([("2007-03-31", 13), ("2008-03-31", 9), ("2009-03-31", -5)], unit: "$B"))?.status == .notDelivered)
        #expect(PromiseChecker.check(p, series: try series([("2007-03-31", 1), ("2008-03-31", 9), ("2009-03-31", 5)], unit: "$B"))?.status == .delivered)
    }

    @Test func amountsReadNaturally() {
        #expect(PromiseChecker.format(15, unit: "$ an hour") == "$15 an hour")
        #expect(PromiseChecker.format(1133.42, unit: "$ a month") == "$1,133 a month")
        #expect(PromiseChecker.formatTarget(0, unit: "$ a tonne") == "$0 a tonne")
        #expect(PromiseChecker.format(-356, unit: "$M") == "−$356M")
        #expect(PromiseChecker.format(3.36, unit: "hours") == "3.36 hours")
        #expect(PromiseChecker.format(7.5, unit: "cents a litre") == "7.5 cents a litre")
        #expect(PromiseChecker.format(4.275, unit: "million barrels a day") == "4.28 million barrels a day")
    }

    /// Reads the app's own file, not PromiseStore: the app can be downloading the site's copy while this runs.
    @Test func everyBundledPromiseIsJudged() throws {
        let url = try #require(Bundle.main.url(forResource: "promises", withExtension: "json", subdirectory: "Data"))
        let file = try JSONDecoder().decode(PromiseFile.self, from: Data(contentsOf: url))
        let all = file.governments
        #expect(all.count >= 40)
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
        #expect(!file.rule.isEmpty)
        let ids = Set(all.flatMap { $0.promises.map(\.id) })
        #expect(file.requests.keys.allSatisfy(ids.contains))
    }

    @Test @MainActor func taxChangesLoad() throws {
        let t = try #require(TaxChangesStore.shared.data)
        #expect(t.changes.count > 100)
        #expect(t.changes.allSatisfy { Party(rawValue: $0.party) != nil && Jurisdiction(rawValue: $0.place) != nil })
        #expect(t.parties(in: "nu").isEmpty)
        #expect(t.list(province: nil).allSatisfy { $0.place == "federal" })
    }
}
