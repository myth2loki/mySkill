import AppKit
import ApplicationServices
import Foundation

struct Options {
    var waitMs = 12_000
}

func usage() {
    print("""
    Usage: allow-chrome-remote-debugging.swift [--wait-ms <milliseconds>]

    Waits for Chrome's native remote-debugging consent dialog and presses
    the exact "Allow" / "允许" accessibility button.
    """)
}

func parseOptions() -> Options {
    var options = Options()
    var index = 1
    while index < CommandLine.arguments.count {
        switch CommandLine.arguments[index] {
        case "--wait-ms":
            index += 1
            guard index < CommandLine.arguments.count,
                  let waitMs = Int(CommandLine.arguments[index]),
                  waitMs >= 0 else {
                fputs("Invalid --wait-ms value\n", stderr)
                exit(64)
            }
            options.waitMs = waitMs
        case "-h", "--help":
            usage()
            exit(0)
        default:
            fputs("Unknown option: \(CommandLine.arguments[index])\n", stderr)
            exit(64)
        }
        index += 1
    }
    return options
}

func attribute(_ element: AXUIElement, _ name: CFString) -> AnyObject? {
    var value: CFTypeRef?
    guard AXUIElementCopyAttributeValue(element, name, &value) == .success else {
        return nil
    }
    return value
}

func stringAttribute(_ element: AXUIElement, _ name: CFString) -> String {
    guard let value = attribute(element, name) else { return "" }
    return String(describing: value)
}

func children(_ element: AXUIElement) -> [AXUIElement] {
    (attribute(element, kAXChildrenAttribute as CFString) as? [AXUIElement]) ?? []
}

func isRemoteDebuggingDialog(_ element: AXUIElement) -> Bool {
    let role = stringAttribute(element, kAXRoleAttribute as CFString)
    let subrole = stringAttribute(element, kAXSubroleAttribute as CFString)
    let title = stringAttribute(element, kAXTitleAttribute as CFString)
    let description = stringAttribute(element, kAXDescriptionAttribute as CFString)
    let text = "\(title) \(description)".lowercased()

    let isDialog = (role == "AXGroup" && subrole == "AXApplicationAlertDialog")
        || role == "AXSheet"
        || role == "AXDialog"
    let isRemoteDebugging = text.contains("远程调试")
        || text.contains("遠端偵錯")
        || text.contains("remote debugging")
    return isDialog && isRemoteDebugging
}

func findRemoteDebuggingDialog(
    _ element: AXUIElement,
    depth: Int = 0
) -> AXUIElement? {
    if depth > 30 { return nil }
    if isRemoteDebuggingDialog(element) { return element }
    for child in children(element) {
        if let dialog = findRemoteDebuggingDialog(child, depth: depth + 1) {
            return dialog
        }
    }
    return nil
}

func findAllowButton(
    _ element: AXUIElement,
    depth: Int = 0
) -> AXUIElement? {
    if depth > 20 { return nil }
    let role = stringAttribute(element, kAXRoleAttribute as CFString)
    let title = stringAttribute(element, kAXTitleAttribute as CFString)
        .trimmingCharacters(in: .whitespacesAndNewlines)
    let description = stringAttribute(element, kAXDescriptionAttribute as CFString)
        .trimmingCharacters(in: .whitespacesAndNewlines)
    let value = stringAttribute(element, kAXValueAttribute as CFString)
        .trimmingCharacters(in: .whitespacesAndNewlines)
    let allowedTitles = ["允许", "允許", "Allow"]
    let labels = [title, description, value]
    if role == "AXButton" && allowedTitles.contains(where: { labels.contains($0) }) {
        return element
    }
    for child in children(element) {
        if let button = findAllowButton(child, depth: depth + 1) {
            return button
        }
    }
    return nil
}

let options = parseOptions()

guard AXIsProcessTrusted() else {
    fputs("""
    Chrome remote-debugging consent was not clicked: Accessibility permission is missing.
    Grant Accessibility to ChatGPT.app or Codex.app in:
    System Settings > Privacy & Security > Accessibility
    """, stderr)
    print("CHROME_REMOTE_DEBUG_CONSENT=accessibility_denied")
    exit(10)
}

let chromeBundleIds = [
    "com.google.Chrome",
    "com.google.Chrome.beta",
    "com.google.Chrome.canary",
    "com.google.Chrome.dev",
    "org.chromium.Chromium",
]
let deadline = Date().addingTimeInterval(Double(options.waitMs) / 1000.0)
let retryInterval: TimeInterval = 0.55
let confirmDuration: TimeInterval = 1.2
let maxClicks = 5
var clickAttempts = 0
var lastClickAt: Date?
var dialogMissingSince: Date?
var effectiveDeadline = deadline

while Date() < effectiveDeadline {
    let now = Date()
    var dialogFoundThisPass = false

    appLoop: for bundleId in chromeBundleIds {
        for app in NSRunningApplication.runningApplications(withBundleIdentifier: bundleId) {
            if app.isTerminated { continue }
            let appElement = AXUIElementCreateApplication(app.processIdentifier)
            let windows = attribute(appElement, kAXWindowsAttribute as CFString)
                as? [AXUIElement] ?? []
            for root in [appElement] + windows {
                guard let dialog = findRemoteDebuggingDialog(root) else {
                    continue
                }
                dialogFoundThisPass = true
                dialogMissingSince = nil

                let clickIsDue = lastClickAt.map {
                    now.timeIntervalSince($0) >= retryInterval
                } ?? true
                guard clickIsDue, clickAttempts < maxClicks,
                      let button = findAllowButton(dialog) else {
                    continue
                }

                let result = AXUIElementPerformAction(button, kAXPressAction as CFString)
                if result == .success {
                    clickAttempts += 1
                    let clickedAt = Date()
                    lastClickAt = clickedAt
                    effectiveDeadline = max(
                        deadline,
                        clickedAt.addingTimeInterval(confirmDuration + 0.8)
                    )
                    print("CHROME_REMOTE_DEBUG_CONSENT_ATTEMPT=\(clickAttempts)/\(maxClicks)")
                    break appLoop
                }
            }
        }
    }

    if clickAttempts > 0 && !dialogFoundThisPass {
        if dialogMissingSince == nil {
            dialogMissingSince = now
        }
        if let missingSince = dialogMissingSince,
           now.timeIntervalSince(missingSince) >= confirmDuration {
            print("CHROME_REMOTE_DEBUG_CONSENT=clicked")
            exit(0)
        }
    } else if dialogFoundThisPass {
        dialogMissingSince = nil
    }

    Thread.sleep(forTimeInterval: 0.15)
}

if clickAttempts > 0 {
    print(
        "CHROME_REMOTE_DEBUG_CONSENT=clicked_unconfirmed",
        "attempts=\(clickAttempts)/\(maxClicks)"
    )
    exit(11)
}

print("CHROME_REMOTE_DEBUG_CONSENT=not_found")
exit(2)
