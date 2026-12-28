import Foundation

/// When each jurisdiction next votes. Fixed-date laws set a day in most places, but none of them stops an
/// earlier election (the Governor General or Lieutenant Governor can dissolve the house at any time, and a
/// minority government can lose a confidence vote): BC voted two years early in 2026, Ontario in 2025.
/// Checked 28 Dec 2026 against Wikipedia's "Fixed election dates in Canada" and each next-election article;
/// the federal date is Canada Elections Act s. 56.1 and the NWT date is from Elections NWT.
enum ElectionCalendar {
    /// Shown in the jurisdiction menu.
    static let caption: [Jurisdiction: String] = [
        .federal: "Scheduled for 15 Oct 2029 · can be called sooner",
        .bc: "Scheduled for 19 Oct 2030",
        .ab: "Scheduled for 18 Oct 2027",
        .sk: "Scheduled for 30 Oct 2028",
        .mb: "Scheduled for 5 Oct 2027",
        .on: "Due by April 2030 (no fixed date)",      // fixed dates repealed Nov 2025
        .qc: "Scheduled for 7 Oct 2030",
        .nb: "Scheduled for 16 Oct 2028",
        .ns: "Due by December 2029 (no fixed date)",   // fixed dates repealed Mar 2025
        .pe: "Scheduled for 4 Oct 2027",
        .nl: "Due in October 2029",                    // sources disagree on the day (9 or 14 Oct)
        .yt: "Scheduled for 5 Nov 2029",
        .nt: "Scheduled for 5 Oct 2027",
        .nu: "Scheduled for 29 Oct 2029",
    ]

    /// Fixed election dates (yyyy-MM-dd) used for the countdown on Home. Only places with a set day.
    static let scheduled: [Jurisdiction: String] = [
        .federal: "2029-10-15", .bc: "2030-10-19", .ab: "2027-10-18", .sk: "2028-10-30", .mb: "2027-10-05",
        .qc: "2030-10-07", .nb: "2028-10-16", .pe: "2027-10-04", .yt: "2029-11-05", .nt: "2027-10-05",
        .nu: "2029-10-29",
    ]
}
