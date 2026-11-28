import AppKit
import Foundation

guard CommandLine.arguments.count > 1 else {
    fputs("Usage: make_icon.swift <output_png_1024>\n", stderr)
    exit(1)
}

let outputPath = CommandLine.arguments[1]
let size = 1024
let rep = NSBitmapImageRep(
    bitmapDataPlanes: nil,
    pixelsWide: size,
    pixelsHigh: size,
    bitsPerSample: 8,
    samplesPerPixel: 4,
    hasAlpha: true,
    isPlanar: false,
    colorSpaceName: .deviceRGB,
    bytesPerRow: 0,
    bitsPerPixel: 0
)!

NSGraphicsContext.saveGraphicsState()
let ctx = NSGraphicsContext(bitmapImageRep: rep)!
NSGraphicsContext.current = ctx

let rect = NSRect(x: 48, y: 48, width: size - 96, height: size - 96)
let path = NSBezierPath(roundedRect: rect, xRadius: 210, yRadius: 210)

let gradient = NSGradient(
    starting: NSColor(calibratedRed: 0.11, green: 0.31, blue: 0.85, alpha: 1.0),
    ending: NSColor(calibratedRed: 0.09, green: 0.22, blue: 0.65, alpha: 1.0)
)!
gradient.draw(in: path, angle: -90)

// İnce iç çerçeve
NSColor(calibratedWhite: 1.0, alpha: 0.18).setStroke()
path.lineWidth = 10
path.stroke()

// Kalın beyaz "P" harfi
let font = NSFont.systemFont(ofSize: 600, weight: .heavy)
let attrs: [NSAttributedString.Key: Any] = [
    .font: font,
    .foregroundColor: NSColor.white
]
let letter = NSAttributedString(string: "P", attributes: attrs)
let textSize = letter.size()
let textPoint = NSPoint(
    x: (CGFloat(size) - textSize.width) / 2.0,
    y: (CGFloat(size) - textSize.height) / 2.0 + 36
)
letter.draw(at: textPoint)

// Alt kısımda sade barkod çizgileri
let barHeights: CGFloat = 58
let barWidths: [CGFloat] = [14, 8, 20, 8, 12, 22, 8, 16, 10, 20, 8, 14]
let gaps: [CGFloat] = [10, 12, 8, 14, 10, 8, 12, 10, 14, 8, 12, 0]
let totalBarW = barWidths.reduce(0, +) + gaps.reduce(0, +)
var curX = (CGFloat(size) - totalBarW) / 2.0
let baseY: CGFloat = 148
NSColor(calibratedWhite: 1.0, alpha: 0.9).setFill()
for i in 0..<barWidths.count {
    NSBezierPath(roundedRect: NSRect(x: curX, y: baseY, width: barWidths[i], height: barHeights), xRadius: 3, yRadius: 3).fill()
    curX += barWidths[i] + gaps[i]
}

NSGraphicsContext.restoreGraphicsState()

let pngData = rep.representation(using: .png, properties: [:])!
try pngData.write(to: URL(fileURLWithPath: outputPath))
print("Icon PNG written:", outputPath)
