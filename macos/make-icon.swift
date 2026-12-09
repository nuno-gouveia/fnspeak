// Draws the fnspeak app icon (1024x1024 PNG): a light "fn" keycap with a microphone on it.
// Everything is drawn from shapes, including the "fn" letters, so no font or emoji artwork ends up in the icon.
// Usage: swift macos/make-icon.swift out.png. scripts/build-app.sh runs it when macos/AppIcon.icns is missing.

import AppKit

let size = 1024.0
let out = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "icon.png"

func rgb(_ hex: Int, _ alpha: Double = 1) -> NSColor {
    NSColor(srgbRed: Double((hex >> 16) & 0xFF) / 255, green: Double((hex >> 8) & 0xFF) / 255,
            blue: Double(hex & 0xFF) / 255, alpha: alpha)
}

let bgTop = rgb(0x3A4256), bgBottom = rgb(0x161A24)
let keyLip = rgb(0xA9AEB8), keyTop = rgb(0xFBFBFC), keyBottom = rgb(0xE3E5EA)
let legend = rgb(0x4A4F5C)
let mic = rgb(0xFF4F45), micDark = rgb(0xC9322A), wave = rgb(0xFF4F45, 0.5)

let rep = NSBitmapImageRep(
    bitmapDataPlanes: nil, pixelsWide: Int(size), pixelsHigh: Int(size), bitsPerSample: 8, samplesPerPixel: 4,
    hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)

func stroke(_ path: NSBezierPath, _ color: NSColor, _ width: Double) {
    path.lineWidth = width
    path.lineCapStyle = .round
    path.lineJoinStyle = .round
    color.setStroke()
    path.stroke()
}

// Background tile (Apple's icon grid: an 824 rounded square centred on the 1024 canvas).
let tile = NSBezierPath(roundedRect: NSRect(x: 100, y: 100, width: 824, height: 824), xRadius: 185, yRadius: 185)
NSGradient(starting: bgTop, ending: bgBottom)!.draw(in: tile, angle: -90)

// Keycap: a darker lip under the raised face, with a soft drop shadow.
let shadow = NSShadow()
shadow.shadowColor = rgb(0x000000, 0.45)
shadow.shadowBlurRadius = 40
shadow.shadowOffset = NSSize(width: 0, height: -18)
NSGraphicsContext.saveGraphicsState()
shadow.set()
keyLip.setFill()
NSBezierPath(roundedRect: NSRect(x: 196, y: 186, width: 632, height: 640), xRadius: 110, yRadius: 110).fill()
NSGraphicsContext.restoreGraphicsState()
let face = NSBezierPath(roundedRect: NSRect(x: 196, y: 222, width: 632, height: 604), xRadius: 110, yRadius: 110)
NSGradient(starting: keyTop, ending: keyBottom)!.draw(in: face, angle: -90)

// "fn" legend in the top left of the key.
let f = NSBezierPath()
f.move(to: NSPoint(x: 282, y: 646))
f.line(to: NSPoint(x: 282, y: 742))
f.curve(to: NSPoint(x: 336, y: 790), controlPoint1: NSPoint(x: 282, y: 778), controlPoint2: NSPoint(x: 302, y: 790))
f.move(to: NSPoint(x: 252, y: 718))
f.line(to: NSPoint(x: 322, y: 718))
stroke(f, legend, 30)
let n = NSBezierPath()
n.move(to: NSPoint(x: 372, y: 646))
n.line(to: NSPoint(x: 372, y: 730))
n.move(to: NSPoint(x: 372, y: 694))
n.curve(to: NSPoint(x: 416, y: 732), controlPoint1: NSPoint(x: 372, y: 718), controlPoint2: NSPoint(x: 392, y: 732))
n.curve(to: NSPoint(x: 458, y: 692), controlPoint1: NSPoint(x: 442, y: 732), controlPoint2: NSPoint(x: 458, y: 716))
n.line(to: NSPoint(x: 458, y: 646))
stroke(n, legend, 30)

// Microphone: capsule with grille slots, a U-shaped holder, stem and base.
let cx = 584.0
let body = NSBezierPath(roundedRect: NSRect(x: cx - 72, y: 430, width: 144, height: 236), xRadius: 72, yRadius: 72)
NSGradient(starting: mic, ending: micDark)!.draw(in: body, angle: -90)
for y in [600.0, 560.0, 520.0] {
    let slot = NSBezierPath()
    slot.move(to: NSPoint(x: cx - 36, y: y))
    slot.line(to: NSPoint(x: cx + 36, y: y))
    stroke(slot, keyBottom.withAlphaComponent(0.55), 14)
}
let holder = NSBezierPath()
holder.appendArc(withCenter: NSPoint(x: cx, y: 520), radius: 112, startAngle: 180, endAngle: 360, clockwise: false)
stroke(holder, mic, 26)
let stand = NSBezierPath()
stand.move(to: NSPoint(x: cx, y: 408))
stand.line(to: NSPoint(x: cx, y: 344))
stand.move(to: NSPoint(x: cx - 64, y: 330))
stand.line(to: NSPoint(x: cx + 64, y: 330))
stroke(stand, mic, 26)

// Two sound waves to the right of the microphone.
for (radius, strength) in [(162.0, 1.0), (214.0, 0.6)] {
    let arc = NSBezierPath()
    arc.appendArc(withCenter: NSPoint(x: cx, y: 560), radius: radius, startAngle: -32, endAngle: 32, clockwise: false)
    stroke(arc, wave.withAlphaComponent(wave.alphaComponent * strength), 22)
}

NSGraphicsContext.restoreGraphicsState()
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: out))
