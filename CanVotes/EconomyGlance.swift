import SwiftUI

/// Home's economy card: the policy rate, inflation, unemployment, wages and two crime rates, each with its direction on a
/// year earlier, for Canada or the province picked here or on the Economy page.
struct EconomyGlance: View {
    /// Opens the Economy page.
    let open: () -> Void
    private let economy = EconomyStore.shared
    /// Shared with the Economy page: "" for Canada, or a province's Jurisdiction raw value.
    @AppStorage("economy.region") private var regionRaw = ""
    @Environment(\.horizontalSizeClass) private var sizeClass

    private var region: Jurisdiction? { Jurisdiction(rawValue: regionRaw).flatMap { $0 == .federal ? nil : $0 } }

    var body: some View {
        let series = economy.headline(for: region)
        VStack(alignment: .leading, spacing: 8) {
            if !series.isEmpty {
                HStack(alignment: .firstTextBaseline) {
                    Text("Economy").font(.title3.bold())
                    Spacer()
                    Button("See all", action: open).font(.subheadline)
                }
                .padding(.top, 6)
                regionPicker
                Button(action: open) {
                    VStack(alignment: .leading, spacing: 12) {
                        if sizeClass == .regular {
                            // All in one row where each figure has room, otherwise three across.
                            ViewThatFits(in: .horizontal) {
                                HStack(alignment: .top, spacing: 14) {
                                    ForEach(series) { s in GlanceFigure(series: s).frame(minWidth: 160) }
                                }
                                grid(series, [GridItem](repeating: GridItem(.flexible(), spacing: 14), count: 3))
                            }
                        } else {
                            grid(series, [GridItem(.adaptive(minimum: 140), spacing: 0)])
                        }
                        if let region {
                            Text(note(region)).font(.caption2).foregroundStyle(.secondary).multilineTextAlignment(.leading)
                        }
                    }
                    .padding()
                    .background(Color(.secondarySystemGroupedBackground), in: .rect(cornerRadius: 20, style: .continuous))
                }
                .buttonStyle(.plain)
            }
        }
        .task { await economy.load() }
        #if DEBUG
        .task { if UserDefaults.standard.string(forKey: "debug.startTab") == nil { await EconomyDebug.run() } }
        #endif
    }

    private func grid(_ series: [EconSeries], _ columns: [GridItem]) -> some View {
        LazyVGrid(columns: columns, spacing: 14) {
            ForEach(series) { s in GlanceFigure(series: s) }
        }
    }

    private func note(_ region: Jurisdiction) -> String {
        guard let city = ProvinceEconomy.priceCity[region] else { return "The policy rate is set for all of Canada." }
        return "The policy rate is set for all of Canada. Inflation is measured in \(city), and unemployment is a three-month average."
    }

    /// Canada or one province or territory, as small chips.
    private var regionPicker: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach([Jurisdiction.federal] + Jurisdiction.allCases.filter { $0 != .federal }) { j in
                    let selected = (region ?? .federal) == j
                    Button { withAnimation(.snappy) { regionRaw = j == .federal ? "" : j.rawValue } } label: {
                        Text(j == .federal ? "Canada" : j.shortLabel)
                            .font(.caption.weight(.medium))
                            .padding(.horizontal, 11).padding(.vertical, 5)
                            .background(selected ? Color.accentColor : Color(.secondarySystemGroupedBackground), in: .capsule)
                            .foregroundStyle(selected ? .white : .primary)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(j == .federal ? "Canada" : j.label)
                    .accessibilityAddTraits(selected ? .isSelected : [])
                }
            }
        }
        .scrollClipDisabled()
    }
}

/// A headline economy figure: latest value and whether it's up or down on a year earlier.
private struct GlanceFigure: View {
    let series: EconSeries

    var body: some View {
        let last = series.points.last
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 5) {
                Circle().fill(series.color).frame(width: 7, height: 7)
                Text(series.chip).font(.caption).foregroundStyle(.secondary).lineLimit(1)
            }
            Text(last.map { series.format($0.value) } ?? "–")
                .font(.system(.title2, design: .rounded).weight(.bold)).monospacedDigit()
                .foregroundStyle(.primary).lineLimit(1).minimumScaleFactor(0.7)
            if let last, let then = series.yearEarlier {
                let d = last.value - then.value
                let same = series.format(last.value) == series.format(then.value)
                Label(same ? "No change on a year ago" : "\(series.difference(d).replacingOccurrences(of: " per 100k", with: "")) on a year ago",
                      systemImage: same ? "arrow.right" : d > 0 ? "arrow.up.right" : "arrow.down.right")
                    .font(.caption2).foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.8)
            }
            // Which month or year it covers: the crime rates are a year or more behind the rest.
            Text(series.latest).font(.caption2).foregroundStyle(.tertiary).lineLimit(1)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
    }
}
