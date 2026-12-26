import AppKit
import Foundation
import Vision

struct Options {
    var imagePath = ""
    var fast = false
    var maxWidth = 0
    var languages = ["zh-Hans", "en-US"]
}

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data("\(message)\n".utf8))
    exit(2)
}

func parseArgs() -> Options {
    var options = Options()
    var index = 1
    let args = CommandLine.arguments

    while index < args.count {
        switch args[index] {
        case "--fast":
            options.fast = true
            index += 1
        case "--max-width":
            guard index + 1 < args.count, let width = Int(args[index + 1]), width > 0 else {
                fail("--max-width requires a positive integer")
            }
            options.maxWidth = width
            index += 2
        case "--langs":
            guard index + 1 < args.count else {
                fail("--langs requires a comma-separated list")
            }
            options.languages = args[index + 1]
                .split(separator: ",")
                .map { String($0).trimmingCharacters(in: .whitespaces) }
                .filter { !$0.isEmpty }
            index += 2
        case "--help", "-h":
            print("usage: vision_ocr [--fast] [--max-width N] [--langs zh-Hans,en-US] IMAGE")
            exit(0)
        default:
            guard options.imagePath.isEmpty else {
                fail("only one image path is supported")
            }
            options.imagePath = args[index]
            index += 1
        }
    }

    guard !options.imagePath.isEmpty else {
        fail("usage: vision_ocr [--fast] [--max-width N] [--langs zh-Hans,en-US] IMAGE")
    }
    return options
}

func scaledImage(_ image: CGImage, maxWidth: Int) -> CGImage {
    guard maxWidth > 0, image.width > maxWidth else {
        return image
    }

    let scale = CGFloat(maxWidth) / CGFloat(image.width)
    let height = Int((CGFloat(image.height) * scale).rounded())
    guard let context = CGContext(
        data: nil,
        width: maxWidth,
        height: height,
        bitsPerComponent: 8,
        bytesPerRow: 0,
        space: CGColorSpaceCreateDeviceRGB(),
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
    ) else {
        fail("failed to create bitmap context")
    }

    context.interpolationQuality = .high
    context.draw(image, in: CGRect(x: 0, y: 0, width: maxWidth, height: height))
    guard let output = context.makeImage() else {
        fail("failed to resize image")
    }
    return output
}

let options = parseArgs()
let url = URL(fileURLWithPath: options.imagePath)
guard let image = NSImage(contentsOf: url),
      let source = image.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    fail("failed to read image: \(options.imagePath)")
}

let cgImage = scaledImage(source, maxWidth: options.maxWidth)
let request = VNRecognizeTextRequest()
request.recognitionLevel = options.fast ? .fast : .accurate
request.recognitionLanguages = options.languages
request.usesLanguageCorrection = true

let started = CFAbsoluteTimeGetCurrent()
do {
    try VNImageRequestHandler(cgImage: cgImage, options: [:]).perform([request])
} catch {
    fail("Vision request failed: \(error)")
}
let elapsed = CFAbsoluteTimeGetCurrent() - started
let results = request.results ?? []

print(String(
    format: "# elapsed=%.3f level=%@ size=%dx%d count=%d",
    elapsed,
    options.fast ? "fast" : "accurate",
    cgImage.width,
    cgImage.height,
    results.count
))

for observation in results {
    guard let candidate = observation.topCandidates(1).first else {
        continue
    }
    let box = observation.boundingBox
    print(String(
        format: "%.3f\t%.3f\t%.3f\t%.3f\t%.3f\t%@",
        box.origin.x,
        box.origin.y,
        box.size.width,
        box.size.height,
        candidate.confidence,
        candidate.string
    ))
}
