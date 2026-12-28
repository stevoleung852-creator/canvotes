import Charts
import SwiftUI

/// One year's federal figure in the Spring Economic Update 2026 and in Budget 2026 (tools/build_economy.py).
struct FiscalMetric: Codable, Identifiable {
    let end, metric: String
    let original, latest, share: Double
    let actual: Bool
    var id: String { end + metric }
    var year: String {
        let n = Int(end.prefix(4)) ?? 0
        return "\(n - 1)–\(String(format: "%02d", n % 100))"
    }
    var name: String {
        switch metric {
        case "budget": "Budgetary balance"
        case "debt": "Federal debt"
        case "spending": "Total expenses"
        default: "Revenues"
        }
    }
    static func label(_ v: Double) -> String {
        (v < 0 ? "−" : "") + "$" + abs(v).formatted(.number.precision(.fractionLength(1))) + "B"
    }
}

struct FiscalComparison: View {
    let metrics: [FiscalMetric]
    @State private var selected = "budget"
    static let spring = "Spring Economic Update", budget = "Budget 2026"
    private var series: [FiscalMetric] { metrics.filter { $0.metric == selected } }

    var body: some View {
        List {
            Section {
                Picker("Measure", selection: $selected) {
                    ForEach(metrics.filter(\.actual)) { row in Text(row.name).tag(row.metric) }
                }
                Chart(series) { row in
                    BarMark(x: .value("Year", row.year), y: .value("Billions of dollars", row.original))
                        .position(by: .value("Release", FiscalComparison.spring))
                        .foregroundStyle(by: .value("Release", FiscalComparison.spring))
                    BarMark(x: .value("Year", row.year), y: .value("Billions of dollars", row.latest))
                        .position(by: .value("Release", FiscalComparison.budget))
                        .foregroundStyle(by: .value("Release", FiscalComparison.budget))
                }
                .chartTextSize()
                .chartForegroundStyleScale([Self.spring: Color.indigo, Self.budget: Color.teal])
                .chartYAxis { AxisMarks { v in
                    AxisGridLine(); AxisValueLabel { if let d = v.as(Double.self) { Text((d < 0 ? "−" : "") + abs(d).formatted()) } }
                } }
                .frame(height: 200).padding(.vertical, 6)
            } footer: {
                Text("In billions of dollars, for fiscal years ending 31 March. The spring update came out in April 2026 and the budget on 5 November 2026. 2025–26 is the final outcome; later years are the government's own forecasts. A negative balance is a deficit. Federal debt here is the accumulated deficit: what the government owes less everything it owns.")
            }
            ForEach(series) { row in
                Section("\(row.year) · \(row.actual ? "Actual outcome" : "Forecast")") {
                    LabeledContent(Self.spring, value: FiscalMetric.label(row.original))
                    LabeledContent(row.actual ? "Final outcome" : "\(Self.budget) forecast", value: FiscalMetric.label(row.latest))
                        .fontWeight(.semibold)
                    LabeledContent("Change", value: (row.latest > row.original ? "+" : "") + FiscalMetric.label(row.latest - row.original))
                    LabeledContent("Share of GDP", value: (row.share < 0 ? "−" : "") + abs(row.share).formatted(.number.precision(.fractionLength(1))) + "%")
                }
                .monospacedDigit()
            }
            Section("Government of Canada") {
                source("Budget 2026 · Annex 1", "https://budget.canada.ca/2026/report-rapport/anx1-en.html")
                source("Spring Economic Update 2026 · Annex 1", "https://budget.canada.ca/update-miseajour/2026/report-rapport/anx1-en.html")
                source("Annual Financial Report 2025–2026", "https://www.canada.ca/en/department-finance/services/publications/annual-financial-report/2026.html")
            }
        }
        .navigationTitle("Federal budget update")
        .navigationBarTitleDisplayMode(.inline)
    }

    @ViewBuilder private func source(_ title: String, _ address: String) -> some View {
        if let url = URL(string: address) { Link(title, destination: url) }
    }
}
