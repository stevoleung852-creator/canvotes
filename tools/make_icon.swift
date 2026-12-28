import CoreGraphics
import ImageIO
import UniformTypeIdentifiers
import Foundation
// App icon: a white Canada (from the app's federal riding boundaries, all filled the same colour) on dark navy
// with a red tick. Also writes the launch logo: the same picture with rounded corners on a clear background.
//   make_icon <geo-fed2023.json> <AppIcon.png> <LaunchLogo-1024.png>
let geo = try! JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))) as! [String: Any]

// Lambert conformal conic (the projection Canadian maps usually use), so the north isn't stretched sideways.
let rad = Double.pi / 180
let phi1 = 49 * rad, phi2 = 77 * rad, phi0 = 63 * rad, lam0 = -95 * rad
let n = log(cos(phi1) / cos(phi2)) / log(tan(.pi / 4 + phi2 / 2) / tan(.pi / 4 + phi1 / 2))
let bigF = cos(phi1) * pow(tan(.pi / 4 + phi1 / 2), n) / n
let rho0 = bigF / pow(tan(.pi / 4 + phi0 / 2), n)
func project(_ lon: Double, _ lat: Double) -> (Double, Double) {
    let rho = bigF / pow(tan(.pi / 4 + lat * rad / 2), n)
    let theta = n * (lon * rad - lam0)
    return (rho * sin(theta), rho0 - rho * cos(theta))
}

var rings: [[(Double, Double)]] = []
for f in geo["features"] as! [[String: Any]] {
    let g = f["geometry"] as! [String: Any]
    let polys: [[[[Double]]]] = (g["type"] as! String) == "MultiPolygon" ? g["coordinates"] as! [[[[Double]]]] : [g["coordinates"] as! [[[Double]]]]
    for p in polys { rings.append(p[0].map { project($0[0], $0[1]) }) }
}
func area(_ r: [(Double, Double)]) -> Double {
    var a = 0.0; for i in 0..<r.count { let p = r[i], q = r[(i + 1) % r.count]; a += p.0 * q.1 - q.0 * p.1 }; return abs(a) / 2
}
rings = rings.filter { area($0) > 0.00002 }      // drop specks; keeps PEI and the big Arctic islands
let xs = rings.flatMap { $0.map(\.0) }, ys = rings.flatMap { $0.map(\.1) }
let xMin = xs.min()!, xMax = xs.max()!, yMin = ys.min()!, yMax = ys.max()!
let s = 1024.0, box = 800.0
let scale = box / max(xMax - xMin, yMax - yMin)
let ox = (s - (xMax - xMin) * scale) / 2, oy = (s - (yMax - yMin) * scale) / 2 - 10
func pt(_ c: (Double, Double)) -> CGPoint { CGPoint(x: ox + (c.0 - xMin) * scale, y: oy + (c.1 - yMin) * scale) }

let cs = CGColorSpace(name: CGColorSpace.sRGB)!
func c(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat, _ a: CGFloat = 1) -> CGColor { CGColor(colorSpace: cs, components: [r, g, b, a])! }

func draw(rounded: Bool) -> CGImage {
    let ctx = CGContext(data: nil, width: 1024, height: 1024, bitsPerComponent: 8, bytesPerRow: 0, space: cs,
                        bitmapInfo: (rounded ? CGImageAlphaInfo.premultipliedLast : CGImageAlphaInfo.noneSkipLast).rawValue)!
    if rounded {
        ctx.addPath(CGPath(roundedRect: CGRect(x: 0, y: 0, width: 1024, height: 1024), cornerWidth: 230, cornerHeight: 230, transform: nil))
        ctx.clip()
    }
    // Dark navy (the launch screen's colour) with a red glow from the top left and a blue one from the bottom right.
    ctx.setFillColor(c(0.039, 0.071, 0.133)); ctx.fill(CGRect(x: 0, y: 0, width: 1024, height: 1024))
    let red = CGGradient(colorsSpace: cs, colors: [c(0.84, 0.10, 0.13, 0.60), c(0.84, 0.10, 0.13, 0)] as CFArray, locations: [0, 1])!
    ctx.drawRadialGradient(red, startCenter: CGPoint(x: 0, y: 1024), startRadius: 0, endCenter: CGPoint(x: 0, y: 1024), endRadius: 800, options: [])
    let blue = CGGradient(colorsSpace: cs, colors: [c(0.10, 0.28, 0.51, 0.75), c(0.10, 0.28, 0.51, 0)] as CFArray, locations: [0, 1])!
    ctx.drawRadialGradient(blue, startCenter: CGPoint(x: 1024, y: 0), startRadius: 0, endCenter: CGPoint(x: 1024, y: 0), endRadius: 760, options: [])
    // Fill each ring on its own inside a transparency layer, so the whole silhouette casts one shadow.
    // A thin same-colour stroke hides the seams between ridings.
    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -10), blur: 24, color: c(0, 0, 0, 0.45))
    ctx.beginTransparencyLayer(auxiliaryInfo: nil)
    ctx.setFillColor(c(0.98, 0.98, 1.0)); ctx.setStrokeColor(c(0.98, 0.98, 1.0))
    ctx.setLineWidth(2.5); ctx.setLineJoin(.round)
    for r in rings { ctx.addLines(between: r.map(pt)); ctx.closePath(); ctx.drawPath(using: .eoFillStroke) }
    ctx.endTransparencyLayer()
    ctx.restoreGState()
    // Tick badge over the middle of the country (northern Manitoba).
    let centre = pt(project(-98, 56.5))
    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -6), blur: 16, color: c(0, 0, 0, 0.35))
    ctx.setFillColor(c(0.84, 0.10, 0.13))
    ctx.fillEllipse(in: CGRect(x: centre.x - 120, y: centre.y - 120, width: 240, height: 240))
    ctx.restoreGState()
    ctx.setStrokeColor(c(1, 1, 1)); ctx.setLineWidth(40); ctx.setLineCap(.round); ctx.setLineJoin(.round)
    ctx.move(to: CGPoint(x: centre.x - 58, y: centre.y + 2)); ctx.addLine(to: CGPoint(x: centre.x - 14, y: centre.y - 42))
    ctx.addLine(to: CGPoint(x: centre.x + 62, y: centre.y + 52)); ctx.strokePath()
    return ctx.makeImage()!
}
func save(_ image: CGImage, _ path: String) {
    let out = CGImageDestinationCreateWithURL(URL(fileURLWithPath: path) as CFURL, UTType.png.identifier as CFString, 1, nil)!
    CGImageDestinationAddImage(out, image, nil); CGImageDestinationFinalize(out)
}
save(draw(rounded: false), CommandLine.arguments[2])
save(draw(rounded: true), CommandLine.arguments[3])
