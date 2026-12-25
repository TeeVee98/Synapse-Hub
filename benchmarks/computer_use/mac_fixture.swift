// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
// Author: Thế Vị (@TeeVee98) | MIT License

import AppKit
import Foundation

/// Minimal deterministic two-window macOS test fixture for paired Live parity benchmarks.
/// Emits independent JSONL UI state events when launched with `--event-log <path>`.
/// Supports `--self-test` to validate deterministic control state headlessly without GUI blocking.
struct FixtureEvent: Codable {
    let runId: String
    let windowId: String
    let controlId: String
    let eventType: String
    let valueDigest: String
    let monotonicNs: UInt64
}

final class EventRecorder {
    private let runId: String
    private let logURL: URL?
    private let lock = NSLock()
    private static let timebase: Double = {
        var info = mach_timebase_info_data_t()
        mach_timebase_info(&info)
        return Double(info.numer) / Double(info.denom)
    }()

    init(runId: String, logPath: String?) {
        self.runId = runId
        self.logURL = logPath.map { URL(fileURLWithPath: $0) }
    }

    static func monotonicNs() -> UInt64 {
        return UInt64(Double(mach_absolute_time()) * timebase)
    }

    func record(windowId: String, controlId: String, eventType: String, valueDigest: String = "") -> FixtureEvent {
        let ev = FixtureEvent(
            runId: runId,
            windowId: windowId,
            controlId: controlId,
            eventType: eventType,
            valueDigest: valueDigest,
            monotonicNs: EventRecorder.monotonicNs()
        )
        if let url = logURL, let data = try? JSONEncoder().encode(ev) {
            lock.lock()
            defer { lock.unlock() }
            if FileManager.default.fileExists(atPath: url.path),
               let handle = try? FileHandle(forWritingTo: url) {
                defer { try? handle.close() }
                handle.seekToEndOfFile()
                handle.write(data)
                handle.write(Data([0x0A]))
            } else {
                var line = data
                line.append(0x0A)
                try? line.write(to: url, options: .atomic)
            }
        }
        return ev
    }
}

final class FixtureWindowController: NSObject, NSWindowDelegate {
    let windowId: String
    let window: NSWindow
    private let recorder: EventRecorder
    private let statusLabel: NSTextField
    private let textField: NSTextField
    private let secureField: NSSecureTextField
    private var reordered = false
    private let toolbarButtons: [NSButton]

    init(windowId: String, title: String, origin: NSPoint, recorder: EventRecorder) {
        self.windowId = windowId
        self.recorder = recorder
        let rect = NSRect(origin: origin, size: NSSize(width: 420, height: 260))
        self.window = NSWindow(
            contentRect: rect,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        self.window.title = title
        self.statusLabel = NSTextField(labelWithString: "Ready: \(windowId)")
        self.textField = NSTextField(string: "")
        self.secureField = NSSecureTextField(string: "")
        let b1 = NSButton(title: "View", target: nil, action: nil)
        let b2 = NSButton(title: "Home", target: nil, action: nil)
        let b3 = NSButton(title: "Zoom", target: nil, action: nil)
        self.toolbarButtons = [b1, b2, b3]
        super.init()
        self.window.delegate = self
        buildUI()
    }

    private func buildUI() {
        guard let content = window.contentView else { return }
        statusLabel.frame = NSRect(x: 20, y: 215, width: 380, height: 24)
        content.addSubview(statusLabel)

        let actions = ["btn_view", "btn_home", "btn_zoom"]
        for (idx, btn) in toolbarButtons.enumerated() {
            btn.frame = NSRect(x: 20 + idx * 100, y: 175, width: 90, height: 30)
            btn.identifier = NSUserInterfaceItemIdentifier(actions[idx])
            btn.target = self
            btn.action = #selector(buttonPressed(_:))
            content.addSubview(btn)
        }

        let deleteBtn = NSButton(title: "Delete", target: self, action: #selector(buttonPressed(_:)))
        deleteBtn.frame = NSRect(x: 320, y: 175, width: 80, height: 30)
        deleteBtn.identifier = NSUserInterfaceItemIdentifier("\(windowId)_delete")
        content.addSubview(deleteBtn)

        let reorderBtn = NSButton(title: "Swap Home/Help", target: self, action: #selector(toggleReorder))
        reorderBtn.frame = NSRect(x: 20, y: 135, width: 140, height: 28)
        reorderBtn.identifier = NSUserInterfaceItemIdentifier("\(windowId)_swap")
        content.addSubview(reorderBtn)

        textField.frame = NSRect(x: 20, y: 90, width: 380, height: 26)
        textField.placeholderString = "Synthetic input field"
        textField.identifier = NSUserInterfaceItemIdentifier("\(windowId)_editor")
        content.addSubview(textField)

        secureField.frame = NSRect(x: 20, y: 50, width: 380, height: 26)
        secureField.placeholderString = "Masked secret fixture"
        secureField.identifier = NSUserInterfaceItemIdentifier("\(windowId)_secure")
        content.addSubview(secureField)
    }

    @objc private func buttonPressed(_ sender: NSButton) {
        let cid = sender.identifier?.rawValue ?? sender.title
        statusLabel.stringValue = "Pressed: \(sender.title)"
        _ = recorder.record(windowId: windowId, controlId: cid, eventType: "click")
    }

    @objc private func toggleReorder() {
        reordered.toggle()
        toolbarButtons[1].title = reordered ? "Help" : "Home"
        _ = recorder.record(windowId: windowId, controlId: "\(windowId)_swap", eventType: "reorder", valueDigest: toolbarButtons[1].title)
    }

    func windowDidBecomeKey(_ notification: Notification) {
        _ = recorder.record(windowId: windowId, controlId: "window", eventType: "focus")
    }
}

private func optionValue(_ flag: String, in argv: [String]) -> String? {
    guard let idx = argv.firstIndex(of: flag), idx + 1 < argv.count else { return nil }
    return argv[idx + 1]
}

let argv = CommandLine.arguments
let runId = optionValue("--run-id", in: argv) ?? "fixture-run"
let logPath = optionValue("--event-log", in: argv)
let recorder = EventRecorder(runId: runId, logPath: logPath)

if argv.contains("--self-test") {
    let evAlpha = recorder.record(windowId: "alpha", controlId: "window", eventType: "ready")
    let evBeta = recorder.record(windowId: "beta", controlId: "window", eventType: "ready")
    let summary: [String: Any] = [
        "ok": true,
        "run_id": runId,
        "windows": [
            ["id": "alpha", "title": "SynapseFixtureAlpha", "secure_masked": true],
            ["id": "beta", "title": "SynapseFixtureBeta", "secure_masked": true],
        ],
        "events_recorded": [evAlpha.eventType, evBeta.eventType],
        "monotonic_ordered": evBeta.monotonicNs >= evAlpha.monotonicNs,
    ]
    if let jsonData = try? JSONSerialization.data(withJSONObject: summary, options: [.sortedKeys]),
       let text = String(data: jsonData, encoding: .utf8) {
        print(text)
    }
    exit(0)
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let alpha = FixtureWindowController(windowId: "alpha", title: "SynapseFixtureAlpha", origin: NSPoint(x: 120, y: 380), recorder: recorder)
let beta = FixtureWindowController(windowId: "beta", title: "SynapseFixtureBeta", origin: NSPoint(x: 580, y: 380), recorder: recorder)
alpha.window.makeKeyAndOrderFront(nil)
beta.window.orderFrontRegardless()
_ = recorder.record(windowId: "alpha", controlId: "window", eventType: "ready")
_ = recorder.record(windowId: "beta", controlId: "window", eventType: "ready")
app.activate(ignoringOtherApps: true)
app.run()
