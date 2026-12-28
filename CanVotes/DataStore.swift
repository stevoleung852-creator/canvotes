import Foundation
import MapKit
import Observation

/// One riding's shape on the map, made of one or more polygons (islands etc.).
struct SeatShape: Identifiable {
    let name: String
    let polygons: [MKPolygon]
    /// Where to put the riding's name: centre of its biggest polygon.
    let labelPoint: MKMapPoint
    /// Size of the biggest polygon, used to decide if the label fits at the current zoom.
    let labelRect: MKMapRect
    var id: String { name }

    init(name: String, polygons: [MKPolygon]) {
        self.name = name
        self.polygons = polygons
        let biggest = polygons.max {
            $0.boundingMapRect.size.width * $0.boundingMapRect.size.height <
            $1.boundingMapRect.size.width * $1.boundingMapRect.size.height
        }
        labelRect = biggest?.boundingMapRect ?? .null
        labelPoint = biggest.map(Self.centroid) ?? MKMapPoint(x: labelRect.midX, y: labelRect.midY)
    }

    /// Area-weighted centroid; falls back to the bounding-box centre if that lands outside the shape.
    private static func centroid(_ poly: MKPolygon) -> MKMapPoint {
        let pts = poly.points()
        let n = poly.pointCount
        var a = 0.0, cx = 0.0, cy = 0.0
        for i in 0..<n {
            let p = pts[i], q = pts[(i + 1) % n]
            let cross = p.x * q.y - q.x * p.y
            a += cross; cx += (p.x + q.x) * cross; cy += (p.y + q.y) * cross
        }
        let box = poly.boundingMapRect
        guard abs(a) > 0 else { return MKMapPoint(x: box.midX, y: box.midY) }
        let c = MKMapPoint(x: cx / (3 * a), y: cy / (3 * a))
        return ringContains(poly, c) ? c : MKMapPoint(x: box.midX, y: box.midY)
    }

    func contains(_ point: MKMapPoint) -> Bool {
        polygons.contains { poly in
            guard poly.boundingMapRect.contains(point), Self.ringContains(poly, point) else { return false }
            let inHole = (poly.interiorPolygons ?? []).contains { Self.ringContains($0, point) }
            return !inHole
        }
    }

    fileprivate static func ringContains(_ poly: MKPolygon, _ p: MKMapPoint) -> Bool {
        let pts = poly.points()
        let n = poly.pointCount
        var inside = false
        var j = n - 1
        for i in 0..<n {
            let a = pts[i], b = pts[j]
            if (a.y > p.y) != (b.y > p.y),
               p.x < (b.x - a.x) * (p.y - a.y) / (b.y - a.y) + a.x {
                inside.toggle()
            }
            j = i
        }
        return inside
    }
}

@MainActor
@Observable
final class DataStore {
    private(set) var elections: [ElectionInfo] = []
    private var electionCache: [String: Election] = [:]
    private var shapeCache: [String: [SeatShape]] = [:]
    var loadError: String?

    init() {
        do {
            elections = try Self.decode([ElectionInfo].self, file: "elections").filter { Self.has("\($0.id).json") }
        } catch {
            loadError = "Couldn't load election list: \(error.localizedDescription)"
        }
    }

    /// Read the larger bundled files (photos) off the main thread, so launch isn't held up.
    func loadLocalData() async {
        let photoData = await Task.detached(priority: .utility) {
            DataStore.loadNewest("photos.json", as: PhotoData.self)
        }.value
        photos = MemberPhotos(photoData)
        policies = await Task.detached(priority: .utility) {
            DataStore.loadNewest("policies.json", as: PolicyData.self)
        }.value
        policiesLoaded = true
        speeches = await Task.detached(priority: .utility) {
            DataStore.loadNewest("speeches.json", as: SpeechData.self)
        }.value
    }

    /// House of Commons votes, MPs and standings (read at launch: Home shows today's seats).
    private(set) var commons: CommonsData? = DataStore.loadNewest("commons.json", as: CommonsData.self)

    /// The Senate's votes, senators and standings, in the same shape as the House's.
    private(set) var senate: CommonsData? = DataStore.loadNewest("senate.json", as: CommonsData.self)
    /// Provinces whose recorded votes are bundled, and those votes (each file is read the first time it's opened).
    private(set) var votingProvinces = DataStore.provincesWithVotes()

    private static func provincesWithVotes() -> [Jurisdiction] {
        Jurisdiction.allCases.filter { $0 != .federal && has("votes-\($0.rawValue).json") }
    }
    private var provincialVotes: [String: CommonsData] = [:]

    /// A province's recorded votes. `previous`: those of the legislature before its latest election, where bundled.
    func votes(in j: Jurisdiction, previous: Bool = false) -> CommonsData? {
        let key = "votes-\(j.rawValue)\(previous ? "-prev" : "")"
        if let d = provincialVotes[key] { return d }
        guard var d = Self.loadNewest("\(key).json", as: CommonsData.self) else { return nil }
        if previous { d.previous = true }
        provincialVotes[key] = d
        return d
    }

    /// Who sits in each provincial and territorial legislature now, by jurisdiction id.
    private(set) var chambers: [String: Chamber] = DataStore.loadNewest("current.json", as: [String: Chamber].self) ?? [:]
    /// House votes grouped by policy (a larger file: read after launch).
    private(set) var policies: PolicyData?
    private(set) var policiesLoaded = false
    /// What MPs said in the House about each policy.
    private(set) var speeches: SpeechData?

    /// Photos of prime ministers and members (Wikimedia Commons), newest of downloaded and bundled.
    private(set) var photos = MemberPhotos(nil)
    /// Prime ministers and premiers since 2005, by jurisdiction id.
    private(set) var leaders: [String: [Leader]] = DataStore.loadNewest("leaders.json", as: [String: [Leader]].self) ?? [:]

    /// A federal count in progress, from Elections Canada (nil when there's nothing being counted).
    private(set) var live: LiveCount?

    /// Asks Elections Canada once at launch, then every minute for as long as votes are being counted.
    func followLiveCount() async {
        while !Task.isCancelled {
            show(await LiveCount.fetch())
            guard live?.isCounting == true else { return }
            try? await Task.sleep(for: .seconds(60))
        }
    }

    /// Puts a count on the screens: by-elections on Home, a general election as the newest federal election.
    func show(_ count: LiveCount?) {
        guard let count else { return }   // keep the last good figures if one request fails
        live = count
        guard let last = elections(for: .federal).last(where: { $0.id != "fed-live" }).flatMap({ election($0.id) }),
              let e = count.election(after: last) else { return }
        electionCache[e.id] = e
        elections.removeAll { $0.id == e.id }
        elections.append(ElectionInfo(id: e.id, jurisdiction: .federal, title: e.title, year: e.year, date: e.date, boundarySet: e.boundarySet,
                                      seatCount: e.seatCount, provisional: e.provisional, updated: e.updated, counted: nil))
    }

    func leaders(of j: Jurisdiction) -> [Leader] { leaders[j.rawValue] ?? [] }

    /// Check the data site for newer files (cheap: one small manifest request if nothing changed).
    func refreshRemote() async {
        guard RemoteData.isConfigured else { return }
        let provincial = Jurisdiction.allCases.filter { $0 != .federal }.flatMap { ["votes-\($0.rawValue).json", "votes-\($0.rawValue)-prev.json"] }
        let updated = (try? await RemoteData.sync(["photos.json", "leaders.json", "commons.json", "senate.json", "current.json", "policies.json", "speeches.json", "taxes.json", "promises.json", "elections.json"]
                                                 + provincial, skippingFailures: true)) ?? []
        await refreshElections()
        if !Set(updated).isDisjoint(with: provincial) {
            provincialVotes = [:]
            votingProvinces = Self.provincesWithVotes()
        }
        if updated.contains("leaders.json") {
            leaders = Self.loadNewest("leaders.json", as: [String: [Leader]].self) ?? leaders
        }
        if updated.contains("commons.json") {
            commons = Self.loadNewest("commons.json", as: CommonsData.self) ?? commons
        }
        if updated.contains("senate.json") {
            senate = Self.loadNewest("senate.json", as: CommonsData.self) ?? senate
        }
        if updated.contains("current.json") {
            chambers = Self.loadNewest("current.json", as: [String: Chamber].self) ?? chambers
        }
        if updated.contains("taxes.json") { TaxChangesStore.shared.reload() }
        if updated.contains("promises.json") { PromiseStore.shared.reload() }
        if !Set(updated).isDisjoint(with: ["photos.json", "policies.json", "speeches.json"]) { await loadLocalData() }
    }

    /// Elections held since this version of the app: downloads the results (and map, if the ridings changed) of any
    /// election on the newest list that isn't bundled, then shows them. Bundled elections are left as they are.
    private func refreshElections() async {
        guard let list = Self.loadNewest("elections.json", as: [ElectionInfo].self) else { return }
        let new = list.filter { !Self.isBundled("\($0.id).json") }
        guard !new.isEmpty else { return }
        let maps = Set(new.map { "geo-\($0.boundarySet).json" }).filter { !Self.isBundled($0) }
        let updated = (try? await RemoteData.sync(new.map { "\($0.id).json" } + maps, skippingFailures: true)) ?? []
        for name in updated { electionCache[(name as NSString).deletingPathExtension] = nil }
        for info in new where Self.has("\(info.id).json") {
            elections.removeAll { $0.id == info.id }
            elections.append(info)
        }
    }

    nonisolated private static func isBundled(_ name: String) -> Bool {
        Bundle.main.url(forResource: (name as NSString).deletingPathExtension, withExtension: "json", subdirectory: "Data") != nil
    }

    /// Bundled with the app, or downloaded since.
    nonisolated private static func has(_ name: String) -> Bool { isBundled(name) || RemoteData.cachedFile(name) != nil }

    /// Newer of the downloaded and bundled copies of a data file.
    nonisolated static func loadNewest<T: Decodable>(_ name: String, as: T.Type) -> T? {
        let base = (name as NSString).deletingPathExtension
        let remote = RemoteData.cachedFile(name)
        let candidates = [remote,
                          Bundle.main.url(forResource: base, withExtension: "json", subdirectory: "Data")].compactMap { $0 }
        // The downloaded copy counts from when the site built it, not when it was downloaded: otherwise a copy
        // downloaded after an app update would win over newer data bundled in the update.
        let remoteBuilt = RemoteData.builtDate(name)
        func modified(_ u: URL) -> Date {
            if u == remote, let d = remoteBuilt { return d }
            return (try? u.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
        }
        for url in candidates.sorted(by: { modified($0) > modified($1) }) {
            if let d = try? Data(contentsOf: url), let v = try? JSONDecoder().decode(T.self, from: d) { return v }
        }
        return nil
    }

    /// Jurisdictions that have at least one election bundled, in display order.
    var availableJurisdictions: [Jurisdiction] {
        let have = Set(elections.map(\.jurisdiction))
        return Jurisdiction.allCases.filter(have.contains)
    }

    func elections(for j: Jurisdiction) -> [ElectionInfo] {
        elections.filter { $0.jurisdiction == j }.sorted { $0.year < $1.year }
    }

    func election(_ id: String) -> Election? {
        if let e = electionCache[id] { return e }
        do {
            let e = try Self.decode(Election.self, file: id)
            electionCache[id] = e
            return e
        } catch {
            loadError = "Couldn't load \(id): \(error.localizedDescription)"
            return nil
        }
    }

    func shapes(_ boundarySet: String) -> [SeatShape] {
        if let s = shapeCache[boundarySet] { return s }
        guard let url = Bundle.main.url(forResource: "geo-\(boundarySet)", withExtension: "json", subdirectory: "Data")
                ?? RemoteData.cachedFile("geo-\(boundarySet).json"),
              let data = try? Data(contentsOf: url),
              let objects = try? MKGeoJSONDecoder().decode(data) else { return [] }
        // Group polygons by riding name so each riding is exactly one shape (unique map IDs).
        var byName: [String: [MKPolygon]] = [:]
        var order: [String] = []
        for case let feature as MKGeoJSONFeature in objects {
            guard let props = feature.properties,
                  let dict = try? JSONSerialization.jsonObject(with: props) as? [String: Any],
                  let name = dict["name"] as? String else { continue }
            var polys: [MKPolygon] = []
            for g in feature.geometry {
                if let p = g as? MKPolygon { polys.append(p) }
                if let mp = g as? MKMultiPolygon { polys.append(contentsOf: mp.polygons) }
            }
            if byName[name] == nil { order.append(name) }
            byName[name, default: []].append(contentsOf: polys)
        }
        let shapes = order.map { SeatShape(name: $0, polygons: byName[$0] ?? []) }
        shapeCache[boundarySet] = shapes
        return shapes
    }

    /// Every result for a riding across all elections in a jurisdiction (oldest first).
    func history(of seatKey: String, in j: Jurisdiction) -> [(ElectionInfo, Seat)] {
        elections(for: j).compactMap { info in
            guard let e = election(info.id),
                  let s = e.seats.first(where: { $0.key == seatKey }) else { return nil }
            return (info, s)
        }
    }

    private static func decode<T: Decodable>(_ type: T.Type, file: String) throws -> T {
        if RemoteData.cachedFile("\(file).json") != nil, let newest = loadNewest("\(file).json", as: type) { return newest }
        guard let url = Bundle.main.url(forResource: file, withExtension: "json", subdirectory: "Data") else {
            throw CocoaError(.fileNoSuchFile)
        }
        return try JSONDecoder().decode(T.self, from: Data(contentsOf: url))
    }
}
