import SwiftUI
import MapKit

enum ColorMode: String, CaseIterable, Identifiable {
    case winner = "Winner"
    case strength = "Party vote %"
    var id: String { rawValue }
}

private struct MapPiece: Identifiable {
    let id: String
    let seatName: String
    let polygon: MKPolygon
}

private struct Place: Identifiable {
    let name: String
    let lat: Double, lon: Double, span: Double
    var id: String { name }
}

private let federalPlaces: [Place] = [
    .init(name: "All of Canada", lat: 63, lon: -96, span: 44),
    .init(name: "Southern Canada", lat: 49.5, lon: -92, span: 30),
    .init(name: "Toronto & GTA", lat: 43.72, lon: -79.4, span: 1.1),
    .init(name: "Montréal", lat: 45.53, lon: -73.65, span: 0.8),
    .init(name: "Vancouver", lat: 49.22, lon: -122.95, span: 0.9),
    .init(name: "Ottawa–Gatineau", lat: 45.38, lon: -75.7, span: 0.8),
    .init(name: "Calgary", lat: 51.05, lon: -114.07, span: 0.7),
    .init(name: "Edmonton", lat: 53.54, lon: -113.5, span: 0.7),
    .init(name: "Winnipeg", lat: 49.88, lon: -97.15, span: 0.6),
    .init(name: "Québec City", lat: 46.82, lon: -71.25, span: 0.7),
    .init(name: "Halifax", lat: 44.67, lon: -63.6, span: 0.7),
    .init(name: "Atlantic Canada", lat: 47.5, lon: -61.5, span: 11),
]
/// Zoom shortcuts for each province and territory, added with its elections.
private let provincePlaces: [Jurisdiction: [Place]] = [
    .bc: [.init(name: "All of British Columbia", lat: 54.3, lon: -125.5, span: 13),
          .init(name: "Metro Vancouver", lat: 49.2, lon: -122.9, span: 0.9),
          .init(name: "Victoria", lat: 48.48, lon: -123.4, span: 0.45),
          .init(name: "Vancouver Island", lat: 49.6, lon: -125.3, span: 3.6),
          .init(name: "Okanagan", lat: 49.9, lon: -119.5, span: 1.8)],
    .ab: [.init(name: "All of Alberta", lat: 54.6, lon: -114.6, span: 12.5),
          .init(name: "Calgary", lat: 51.04, lon: -114.07, span: 0.6),
          .init(name: "Edmonton", lat: 53.54, lon: -113.5, span: 0.6)],
    .sk: [.init(name: "All of Saskatchewan", lat: 54.5, lon: -106, span: 12.5),
          .init(name: "Southern Saskatchewan", lat: 51.3, lon: -106, span: 5.5),
          .init(name: "Regina", lat: 50.45, lon: -104.61, span: 0.3),
          .init(name: "Saskatoon", lat: 52.13, lon: -106.65, span: 0.3)],
    .mb: [.init(name: "All of Manitoba", lat: 54.6, lon: -97.5, span: 12.5),
          .init(name: "Southern Manitoba", lat: 50.3, lon: -98, span: 4),
          .init(name: "Winnipeg", lat: 49.88, lon: -97.15, span: 0.45)],
    .on: [.init(name: "All of Ontario", lat: 49.5, lon: -85, span: 16),
          .init(name: "Southern Ontario", lat: 44, lon: -79.8, span: 5.5),
          .init(name: "Toronto & GTA", lat: 43.72, lon: -79.4, span: 1.1),
          .init(name: "Ottawa", lat: 45.35, lon: -75.7, span: 0.7),
          .init(name: "Hamilton & Niagara", lat: 43.15, lon: -79.55, span: 0.9)],
    .qc: [.init(name: "All of Quebec", lat: 53.7, lon: -71.5, span: 19),
          .init(name: "Southern Quebec", lat: 46.6, lon: -72.5, span: 5),
          .init(name: "Montréal", lat: 45.53, lon: -73.65, span: 0.8),
          .init(name: "Québec City", lat: 46.82, lon: -71.25, span: 0.6)],
    .nb: [.init(name: "All of New Brunswick", lat: 46.55, lon: -66.4, span: 4.7),
          .init(name: "Moncton", lat: 46.09, lon: -64.78, span: 0.35),
          .init(name: "Saint John", lat: 45.28, lon: -66.05, span: 0.35),
          .init(name: "Fredericton", lat: 45.95, lon: -66.65, span: 0.35)],
    .ns: [.init(name: "All of Nova Scotia", lat: 45.4, lon: -63, span: 5.9),
          .init(name: "Halifax", lat: 44.67, lon: -63.6, span: 0.5),
          .init(name: "Cape Breton", lat: 46.25, lon: -60.6, span: 1.8)],
    .pe: [.init(name: "All of Prince Edward Island", lat: 46.45, lon: -63.2, span: 2.2),
          .init(name: "Charlottetown", lat: 46.26, lon: -63.13, span: 0.2)],
    .nl: [.init(name: "All of Newfoundland and Labrador", lat: 53.5, lon: -60, span: 15),
          .init(name: "Newfoundland", lat: 48.7, lon: -56, span: 5.5),
          .init(name: "St. John's", lat: 47.55, lon: -52.78, span: 0.4)],
    .yt: [.init(name: "All of Yukon", lat: 64.6, lon: -132.5, span: 15),
          .init(name: "Whitehorse", lat: 60.72, lon: -135.07, span: 0.3)],
    .nt: [.init(name: "All of the Northwest Territories", lat: 68, lon: -119, span: 29),
          .init(name: "Yellowknife", lat: 62.46, lon: -114.38, span: 0.15)],
    .nu: [.init(name: "All of Nunavut", lat: 70.5, lon: -90, span: 30),
          .init(name: "Iqaluit", lat: 63.75, lon: -68.52, span: 0.15)],
]

struct MapScreen: View {
    var embedded = false
    @Environment(DataStore.self) private var store
    @Environment(AppState.self) private var app

    @State private var colorMode: ColorMode = .winner
    @State private var strengthParty: Party = .LIB
    @State private var selectedSeat: Seat?
    @Environment(\.horizontalSizeClass) private var sizeClass
    @State private var camera: MapCameraPosition = .region(Self.region(federalPlaces[0]))
    @State private var visibleRect: MKMapRect?
    /// Zoom to the selected jurisdiction the first time the map appears (e.g. opened from Home's LIVE card),
    /// but keep the user's own zoom when they come back to it.
    @State private var didFrameInitially = false
    /// Share of the screen the riding panel takes on wide screens (drag the divider to change it).
    @AppStorage("map.panelShare") private var panelShare = 0.5
    /// The share while the divider is being dragged.
    @State private var dragShare: Double?
    /// Finding an riding by name.
    @State private var search = ""
    @State private var searching = false

    private var election: Election? { app.electionID(in: store).flatMap(store.election) }

    var body: some View {
        let election = election
        let seatsByMap = Dictionary((election?.seats ?? []).map { ($0.mapName, $0) }, uniquingKeysWith: { a, _ in a })
        let pieces = pieces(for: election)

        StackRoot(embedded: embedded) {
            // Wide screens (iPad, wide iPhone): the riding's details sit beside the map,
            // which stays usable and undimmed. Map and panel take half the screen each. Narrow screens use a half-height sheet instead.
            GeometryReader { geo in
                let total = geo.size.width + geo.safeAreaInsets.leading + geo.safeAreaInsets.trailing
                HStack(spacing: 0) {
                    MapReader { proxy in
                        Map(position: $camera, interactionModes: [.pan, .zoom]) {
                            // In "Party vote %" mode, grey out the base map so a green or blue party's
                            // shading isn't lost against green land or blue sea. Town names stay on top.
                            if colorMode == .strength {
                                MapPolygon(coordinates: Self.greyWash)
                                    .foregroundStyle(Color(white: 0.9).opacity(0.88))
                                    .mapOverlayLevel(level: .aboveRoads)
                            }
                            ForEach(pieces) { piece in
                                let seat = seatsByMap[piece.seatName]
                                let isSelected = selectedSeat?.mapName == piece.seatName
                                MapPolygon(piece.polygon)
                                    .foregroundStyle(fill(for: seat))
                                    .stroke(isSelected ? Color.primary : Color.white.opacity(0.8),
                                            lineWidth: isSelected ? 2.5 : 0.6)
                            }
                            // Keep place names and road labels drawn on top of the riding colours.
                            .mapOverlayLevel(level: .aboveRoads)

                            ForEach(visibleLabels(election)) { shape in
                                Annotation("", coordinate: shape.labelPoint.coordinate, anchor: .center) {
                                    Text(shape.name)
                                        .font(.caption2.weight(.bold))
                                        .foregroundStyle(.white)
                                        .padding(.horizontal, 5).padding(.vertical, 2)
                                        .background(.black.opacity(0.55), in: .capsule)
                                        .allowsHitTesting(false)
                                }
                                .annotationTitles(.hidden)
                            }
                        }
                        .onMapCameraChange(frequency: .onEnd) { ctx in visibleRect = ctx.rect }
                        .mapStyle(.standard(elevation: .flat, pointsOfInterest: .excludingAll))
                        // Dark-mode map labels (grey text, dark halo) disappear on party colours;
                        // light-mode labels have a white halo that stays readable on any fill.
                        .environment(\.colorScheme, .light)
                        .onTapGesture { point in
                            guard let coord = proxy.convert(point, from: .local),
                                  let election else { return }
                            let mp = MKMapPoint(coord)
                            if let shape = store.shapes(election.boundarySet).first(where: { $0.contains(mp) }) {
                                selectedSeat = seatsByMap[shape.name]
                            }
                        }
                    }
                    .safeAreaInset(edge: .top) {
                        VStack(spacing: 0) {
                            YearStrip()
                            if let election { CountingBanner(election: election) }
                        }
                        .background(.bar)
                    }
                    .safeAreaInset(edge: .bottom) { legend(election).padding(.bottom, 4) }
                    .overlay {
                        if let election, election.boundarySet.isEmpty { noMap(election) }
                    }
                    if sizeClass == .regular, let seat = selectedSeat, let election {
                        let share = dragShare ?? panelShare
                        sidePanel(seat, election)
                            .frame(width: max(300, total * share - geo.safeAreaInsets.trailing))
                            .overlay(alignment: .leading) { PanelDivider(total: total, share: share, dragShare: $dragShare, saved: $panelShare) }
                            .transition(.move(edge: .trailing))
                    }
                }
                .animation(.snappy, value: selectedSeat == nil)
            }
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) { JurisdictionMenu() }
                ToolbarItemGroup(placement: .topBarTrailing) {
                    colourMenu
                    placesMenu
                }
            }
            .searchable(text: $search, isPresented: $searching, prompt: "Search \(app.jurisdiction.seatWord)s")
            .searchSuggestions {
                if let election {
                    if matches(election).isEmpty, !search.trimmingCharacters(in: .whitespaces).isEmpty {
                        Text("No \(app.jurisdiction.seatWord)s match “\(search)”.").foregroundStyle(.secondary)
                    }
                    ForEach(matches(election)) { seat in
                        Button { pick(seat, in: election) } label: { SeatRow(seat: seat) }
                            .buttonStyle(.plain)
                    }
                }
            }
            .onSubmit(of: .search) {
                if let election, let first = matches(election).first { pick(first, in: election) }
            }
            .sheet(item: Binding(get: { sizeClass == .regular ? nil : selectedSeat },
                                 set: { selectedSeat = $0 })) { seat in
                if let election {
                    NavigationStack { SeatDetailView(seat: seat, election: election, showsMiniMap: false) }
                        .presentationDetents([.medium, .large])
                }
            }
            .onChange(of: app.jurisdiction) { _, j in
                selectedSeat = nil
                camera = .region(Self.region(places(for: j)[0]))
            }
            .onAppear {
                guard !didFrameInitially else { return }
                didFrameInitially = true
                camera = .region(Self.region(places(for: app.jurisdiction)[0]))
            }
        }
    }

    /// Ridings whose name matches the search, names that start with it first.
    private func matches(_ election: Election) -> [Seat] {
        let q = search.trimmingCharacters(in: .whitespaces)
        guard !q.isEmpty else { return [] }
        return election.seats
            .filter { $0.name.localizedStandardContains(q) }
            .sorted { a, b in
                let ap = a.name.lowercased().hasPrefix(q.lowercased()), bp = b.name.lowercased().hasPrefix(q.lowercased())
                if ap != bp { return ap }
                return a.name.localizedStandardCompare(b.name) == .orderedAscending
            }
    }

    /// Opens a searched-for riding: zooms the map to it and shows its details.
    private func pick(_ seat: Seat, in election: Election) {
        searching = false
        search = ""
        if let shape = store.shapes(election.boundarySet).first(where: { $0.name == seat.mapName }) {
            let rect = shape.polygons.reduce(MKMapRect.null) { $0.union($1.boundingMapRect) }
            // Pad it so the whole riding shows with some of its neighbours around it.
            let pad = max(rect.size.width, rect.size.height) * 0.35
            var view = rect.insetBy(dx: -pad, dy: -pad)
            // On narrow screens the details sheet covers the lower two-thirds of the map, so keep the riding
            // in the top third.
            if sizeClass != .regular { view.size.height *= 3 }
            withAnimation { camera = .rect(view) }
        }
        selectedSeat = seat
    }

    /// For some older provincial elections we found no digital map of the ridings used.
    private func noMap(_ election: Election) -> some View {
        VStack(spacing: 8) {
            Image(systemName: "map").font(.title2).foregroundStyle(.secondary)
            Text("No riding map for \(String(election.year))").font(.headline)
            Text("We couldn't find a digital map of the ridings used then. The results are all here.")
                .font(.footnote).foregroundStyle(.secondary).multilineTextAlignment(.center)
            NavigationLink("See the results") { ElectionSummaryView(election: election) }.buttonStyle(.borderedProminent)
        }
        .padding(20)
        .frame(maxWidth: 320)
        .background(.regularMaterial, in: .rect(cornerRadius: 20))
        .padding()
    }

    /// Riding details beside the map on wide screens.
    private func sidePanel(_ seat: Seat, _ election: Election) -> some View {
        VStack(spacing: 0) {
            HStack {
                Text(seat.name).font(.title3.bold()).lineLimit(1)
                Spacer()
                Button("Close", systemImage: "xmark") { selectedSeat = nil }
                    .labelStyle(.iconOnly)
                    .buttonStyle(.bordered)
                    .buttonBorderShape(.circle)
            }
            .padding(.horizontal, 36).padding(.top, 16).padding(.bottom, 4)
            // Breathing room between the cards and the map (the divider).
            SeatDetailView(seat: seat, election: election, setsNavigationTitle: false, showsMiniMap: false)
                .padding(.horizontal, 16)
        }
        .id(seat.id)
        .background(Color(.systemGroupedBackground).ignoresSafeArea())
        .overlay(alignment: .leading) { Divider().ignoresSafeArea() }   // the grab handle sits on top (PanelDivider)
    }

    // MARK: Controls

    /// One menu for how ridings are coloured: by winner, or by a chosen party's vote share.
    private var colourMenu: some View {
        Menu {
            Button { colorMode = .winner } label: {
                if colorMode == .winner { Label("Winner", systemImage: "checkmark") } else { Text("Winner") }
            }
            Section("Vote share %") {
                ForEach(strengthChoices) { p in
                    Button { colorMode = .strength; strengthParty = p } label: {
                        if colorMode == .strength && strengthParty == p {
                            Label(p.name, systemImage: "checkmark")
                        } else {
                            Text(p.name)
                        }
                    }
                }
            }
        } label: {
            Label("Colour by", systemImage: colorMode == .winner ? "paintpalette" : "percent")
        }
    }

    private func places(for j: Jurisdiction) -> [Place] {
        provincePlaces[j] ?? federalPlaces
    }

    /// Parties worth shading for the current election: anyone with 3%+ of the vote.
    private var strengthChoices: [Party] {
        guard let election else { return [.LIB, .CON, .NDP] }
        return election.summary.filter { $0.pct >= 3 && $0.party != .OTH && $0.party != .IND }.map(\.party)
    }

    private var placesMenu: some View {
        Menu {
            ForEach(places(for: app.jurisdiction)) { place in
                Button(place.name) { withAnimation { camera = .region(Self.region(place)) } }
            }
        } label: {
            Label("Zoom to", systemImage: "scope")
        }
    }

    @ViewBuilder
    private func legend(_ election: Election?) -> some View {
        if let election {
            Group {
                if colorMode == .winner {
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 12) {
                            ForEach(election.summary.filter { $0.seats > 0 }.sorted { $0.seats > $1.seats }) { t in
                                HStack(spacing: 4) {
                                    RoundedRectangle(cornerRadius: 2).fill(t.party.color).frame(width: 12, height: 12)
                                    Text("\(t.party.name) \(t.seats)").font(.caption.weight(.medium))
                                }
                            }
                        }
                        .padding(.horizontal, 12)
                    }
                } else {
                    HStack(spacing: 6) {
                        Text("0%").font(.caption2)
                        LinearGradient(colors: [Color.gray.opacity(0.15), strengthParty.color],
                                       startPoint: .leading, endPoint: .trailing)
                            .frame(height: 10).clipShape(.capsule)
                        Text("60%+").font(.caption2)
                    }
                    .padding(.horizontal, 12)
                    .overlay(alignment: .top) {
                        Text("\(strengthParty.name) share of the vote").font(.caption2).offset(y: -14)
                    }
                    .padding(.top, 12)
                }
            }
            .padding(.vertical, 8)
            .background(.regularMaterial, in: .rect(cornerRadius: 12))
            .padding(.horizontal)
        }
    }

    // MARK: Drawing

    private func fill(for seat: Seat?) -> Color {
        guard let seat else { return Color.gray.opacity(0.2) }
        switch colorMode {
        case .winner:
            return (seat.winner?.party.color ?? .gray).opacity(0.8)
        case .strength:
            let share = seat.share(of: strengthParty)
            if share <= 0 { return Color.white.opacity(0.35) }
            return strengthParty.color.opacity(0.12 + 0.83 * min(share / 60, 1))
        }
    }

    /// Riding names that are on screen and big enough at this zoom to hold their label, biggest ridings first,
    /// leaving out any that would sit on top of one already placed.
    private func visibleLabels(_ election: Election?) -> [SeatShape] {
        guard let election, let rect = visibleRect else { return [] }
        let minWidth = rect.size.width * 0.12
        // Map points per screen point, taking a phone's width: on wider screens this only spaces labels further apart.
        let scale = rect.size.width / 400
        var placed: [MKMapRect] = []
        return store.shapes(election.boundarySet)
            .filter { rect.contains($0.labelPoint) && $0.labelRect.size.width >= minWidth }
            .sorted { $0.labelRect.size.width * $0.labelRect.size.height > $1.labelRect.size.width * $1.labelRect.size.height }
            .filter { s in
                let w = (Double(s.name.count) * 6.8 + 12) * scale, h = 20 * scale
                let box = MKMapRect(x: s.labelPoint.x - w / 2, y: s.labelPoint.y - h / 2, width: w, height: h)
                guard !placed.contains(where: { $0.intersects(box) }) else { return false }
                placed.append(box)
                return true
            }
    }

    private func pieces(for election: Election?) -> [MapPiece] {
        guard let election else { return [] }
        return store.shapes(election.boundarySet).flatMap { shape in
            shape.polygons.enumerated().map { i, p in
                MapPiece(id: "\(shape.name)#\(i)", seatName: shape.name, polygon: p)
            }
        }
    }

    /// A rectangle covering Canada and its surrounding seas, for the grey wash.
    private static let greyWash: [CLLocationCoordinate2D] = [
        .init(latitude: 86, longitude: -170), .init(latitude: 86, longitude: -40),
        .init(latitude: 36, longitude: -40), .init(latitude: 36, longitude: -170),
    ]

    private static func region(_ p: Place) -> MKCoordinateRegion {
        MKCoordinateRegion(center: .init(latitude: p.lat, longitude: p.lon),
                           span: .init(latitudeDelta: p.span, longitudeDelta: p.span * 1.2))
    }
}


/// The line between the map and the riding panel: drag it to make the panel wider or narrower.
/// Snaps back to half when released close to it.
private struct PanelDivider: View {
    let total: CGFloat
    let share: Double
    @Binding var dragShare: Double?
    @Binding var saved: Double
    @State private var startShare: Double?

    static let range = 0.3...0.7

    var body: some View {
        Capsule()
            .fill(dragShare == nil ? Color.secondary.opacity(0.6) : Color.accentColor)
            .frame(width: 5, height: 44)
            .frame(width: 28, alignment: .leading)  // easier to grab than the line itself
            .frame(maxHeight: .infinity)
            .contentShape(.rect)
            .offset(x: -2)                          // over the panel: the map takes touches on its side
            .gesture(
                DragGesture(minimumDistance: 2, coordinateSpace: .global)
                    .onChanged { g in
                        let start = startShare ?? share
                        startShare = start
                        dragShare = min(max(start - g.translation.width / max(total, 1), Self.range.lowerBound), Self.range.upperBound)
                    }
                    .onEnded { _ in
                        var final = dragShare ?? share
                        if abs(final - 0.5) < 0.03 { final = 0.5 }
                        saved = final
                        dragShare = nil
                        startShare = nil
                    }
            )
            .onTapGesture(count: 2) { withAnimation(.snappy) { saved = 0.5 } }
            .accessibilityElement()
            .accessibilityLabel("Panel width")
            .accessibilityValue("\(Int((share * 100).rounded())) percent of the screen")
            .accessibilityAdjustableAction { dir in
                let step = dir == .increment ? 0.05 : -0.05
                saved = min(max(saved + step, Self.range.lowerBound), Self.range.upperBound)
            }
            .hoverEffect(.highlight)
    }
}
