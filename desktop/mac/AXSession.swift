// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
// Author: Thế Vị (@TeeVee98) | MIT License

import AppKit
import ApplicationServices
import Foundation

struct AXWindowIdentity: Equatable {
    let pid: pid_t
    let processStart: UInt64
    let windowId: String
}

struct AXControlNode {
    let role: String
    let label: String
    let parent: String
    let value: String
    let enabled: Bool
}

struct AXSnapshotDTO {
    let windowId: String
    let epoch: Int
    let eventId: Int
    let nodes: Int
    let masked: Bool
}

/// Process-local Accessibility session with stable reorder-safe identity map and pre-serialization secure masking.
final class AXSession {
    private var identityMap: [String: String] = [:]
    private var nextId = 1
    private var observers: [String] = []
    private var eventId = 0
    private var boundWindow: AXWindowIdentity?

    func isTrusted(prompt: Bool = false) -> Bool {
        let options = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: prompt] as CFDictionary
        return AXIsProcessTrustedWithOptions(options)
    }

    func bind(window: AXWindowIdentity) {
        if boundWindow != window {
            identityMap.removeAll()
            nextId = 1
        }
        boundWindow = window
    }

    func validateBinding(current: AXWindowIdentity) -> Bool {
        guard let bound = boundWindow else { return false }
        guard current.pid == bound.pid else { return false }
        guard current.processStart == bound.processStart else { return false }
        guard current.windowId == bound.windowId else { return false }
        return true
    }

    func isSecureField(role: String, label: String) -> Bool {
        if role == "AXSecureTextField" { return true }
        let low = label.lowercased()
        return low.contains("password") || low.contains("passwd") || low.contains("otp") || low.contains("secret") || low.contains("passcode")
    }

    func maskValue(role: String, label: String, rawValue: String) -> String {
        if isSecureField(role: role, label: label) { return "[REDACTED_PASSWORD_FIELD]" }
        return rawValue
    }

    func stableNodeId(role: String, label: String, parent: String) -> String {
        let stableKey = "\(role)|\(parent)|\(label)"
        if let existing = identityMap[stableKey] { return existing }
        let minted = "@ax\(nextId)"
        nextId += 1
        identityMap[stableKey] = minted
        return minted
    }

    func registerObserver(_ name: String) {
        if !observers.contains(name) {
            observers.append(name)
        }
    }

    func observerCount() -> Int {
        return observers.count
    }

    func snapshot(window: AXWindowIdentity, epoch: Int, controls: [AXControlNode]) -> (AXSnapshotDTO, [[String: Any]]) {
        eventId += 1
        var serialized: [[String: Any]] = []
        for c in controls {
            let safeLabel = isSecureField(role: c.role, label: c.label) ? "[REDACTED_PASSWORD_FIELD]" : c.label
            let safeValue = maskValue(role: c.role, label: c.label, rawValue: c.value)
            let nid = stableNodeId(role: c.role, label: c.label, parent: c.parent)
            serialized.append([
                "node_id": nid,
                "role": c.role,
                "label": safeLabel,
                "parent": c.parent,
                "value": safeValue,
                "enabled": c.enabled,
                "sensitive": isSecureField(role: c.role, label: c.label),
            ])
        }
        let dto = AXSnapshotDTO(
            windowId: window.windowId,
            epoch: epoch,
            eventId: eventId,
            nodes: serialized.count,
            masked: true
        )
        return (dto, serialized)
    }

    func close() {
        observers.removeAll()
        identityMap.removeAll()
        boundWindow = nil
    }

    static func selfTestJSON() -> String {
        let sess = AXSession()
        let win = AXWindowIdentity(pid: 404, processStart: 10001, windowId: "win-alpha")
        sess.bind(window: win)
        sess.registerObserver("AXFocusedUIElementChanged")
        sess.registerObserver("AXValueChanged")
        let secret = "S3cr3t!Pass"
        let first = [
            AXControlNode(role: "AXButton", label: "Home", parent: "Toolbar", value: "", enabled: true),
            AXControlNode(role: "AXSecureTextField", label: "Password", parent: "Form", value: secret, enabled: true),
        ]
        let (dto1, ser1) = sess.snapshot(window: win, epoch: 1, controls: first)
        let homeId1 = ser1.first?["node_id"] as? String ?? ""
        let secureVal = ser1.last?["value"] as? String ?? ""
        // Reorder controls — Home must retain identical stable node_id
        let reordered = [first[1], first[0]]
        let (_, ser2) = sess.snapshot(window: win, epoch: 1, controls: reordered)
        let homeId2 = ser2.last?["node_id"] as? String ?? ""
        let pidReuse = AXWindowIdentity(pid: 404, processStart: 99999, windowId: "win-alpha")
        let pidReuseRejected = !sess.validateBinding(current: pidReuse)
        let serializedStr = String(data: (try? JSONSerialization.data(withJSONObject: ser1)) ?? Data(), encoding: .utf8) ?? ""
        sess.close()
        let out: [String: Any] = [
            "window_id": dto1.windowId,
            "nodes": dto1.nodes,
            "masked": dto1.masked,
            "secure_value": secureVal,
            "secret_leaked": serializedStr.contains(secret),
            "stable_after_reorder": (!homeId1.isEmpty && homeId1 == homeId2),
            "pid_reuse_rejected": pidReuseRejected,
            "observers_after_close": sess.observerCount(),
        ]
        guard let data = try? JSONSerialization.data(withJSONObject: out, options: [.sortedKeys]),
              let text = String(data: data, encoding: .utf8) else {
            return "{}"
        }
        return text
    }
}
