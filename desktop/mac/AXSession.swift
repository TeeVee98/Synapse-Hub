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

    func observeLiveWindow(pid: pid_t, processStart: UInt64, windowId: String) -> [String: Any] {
        guard isTrusted(prompt: false) else {
            return ["ok": false, "error": "ax_permission_denied", "trusted": false, "production_evidence": false]
        }
        guard pid > 0, !windowId.isEmpty else {
            return ["ok": false, "error": "invalid_window_identity", "trusted": true, "production_evidence": false]
        }
        let appEl = AXUIElementCreateApplication(pid)
        var focusedRef: CFTypeRef?
        let err = AXUIElementCopyAttributeValue(appEl, kAXFocusedWindowAttribute as CFString, &focusedRef)
        guard err == .success, let winObj = focusedRef else {
            return ["ok": false, "error": "ax_window_unavailable", "trusted": true, "production_evidence": false]
        }
        let winEl = winObj as! AXUIElement
        var titleRef: CFTypeRef?
        AXUIElementCopyAttributeValue(winEl, kAXTitleAttribute as CFString, &titleRef)
        let title = (titleRef as? String) ?? ""
        let win = AXWindowIdentity(pid: pid, processStart: processStart, windowId: windowId)
        let changed = (boundWindow != nil && boundWindow != win)
        bind(window: win)
        eventId += 1
        return [
            "ok": true,
            "pid": Int(pid),
            "process_start": processStart,
            "window_id": windowId,
            "title": title,
            "revision": eventId,
            "identity_changed": changed,
            "trusted": true,
            "production_evidence": true,
            "source": "macos_ax",
        ]
    }

    func observeControlsEnvelope(
        pid: pid_t,
        processStart: UInt64,
        windowId: String,
        epoch: Int,
        controls: [AXControlNode]
    ) -> [String: Any] {
        let win = AXWindowIdentity(pid: pid, processStart: processStart, windowId: windowId)
        let changed = (boundWindow != nil && boundWindow != win)
        bind(window: win)
        let (dto, serialized) = snapshot(window: win, epoch: epoch, controls: controls)
        var counts: [String: Int] = [:]
        for item in serialized {
            let lbl = (item["label"] as? String) ?? ""
            if !lbl.isEmpty && lbl != "[REDACTED_PASSWORD_FIELD]" {
                counts[lbl, default: 0] += 1
            }
        }
        let ambiguous = counts.filter { $0.value > 1 }.map { $0.key }.sorted()
        return [
            "ok": true,
            "pid": Int(pid),
            "process_start": processStart,
            "window_id": dto.windowId,
            "revision": dto.eventId,
            "identity_changed": changed,
            "masked": dto.masked,
            "nodes": serialized,
            "ambiguous_labels": ambiguous,
            "production_evidence": false,
            "source": "isolated_fixture",
        ]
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

struct NativeAckDTO {
    let actionId: String
    let eventNs: UInt64
    let targetHash: String
    let heldCount: Int
}

/// Bounded native pointer & keyboard dispatcher adopting FlashCUA event tagging, modifier tracking, and letGo() release.
final class NativeHandsController {
    static let eventMark: Int64 = 0x53594E50 // "SYNP" tag distinguishing agent input from human StopKey
    static let allowedVerbs: Set<String> = [
        "move", "click", "double_click", "right_click", "middle_click",
        "wheel", "drag", "key_chord", "key_down", "key_up", "type_unicode",
    ]
    private var executedActionIds = Set<String>()
    private var heldKeys: [String] = []
    private var heldModifiers: [String] = []
    private var mouseButtonHeld = false
    private var lastAgentPointer = CGPoint.zero
    private let syntheticFixtureMode: Bool

    init(syntheticFixtureMode: Bool = true) {
        self.syntheticFixtureMode = syntheticFixtureMode
    }

    var heldCount: Int {
        return heldKeys.count + heldModifiers.count + (mouseButtonHeld ? 1 : 0)
    }

    private static func monotonicNs() -> UInt64 {
        var info = mach_timebase_info_data_t()
        mach_timebase_info(&info)
        return UInt64(Double(mach_absolute_time()) * Double(info.numer) / Double(info.denom))
    }

    func performBoundedGesture(
        actionId: String,
        verb: String,
        targetHash: String,
        point: CGPoint,
        visible: Bool,
        hitTestOk: Bool,
        inScope: Bool,
        holdKey: String? = nil,
        holdModifier: String? = nil,
        holdMouse: Bool = false
    ) -> NativeAckDTO? {
        guard syntheticFixtureMode else { return nil }
        guard NativeHandsController.allowedVerbs.contains(verb) else { return nil }
        guard visible && hitTestOk && inScope else { return nil }
        guard !actionId.isEmpty else { return nil }
        if executedActionIds.contains(actionId) { return nil }
        executedActionIds.insert(actionId)
        lastAgentPointer = point
        if let k = holdKey, !heldKeys.contains(k) { heldKeys.append(k) }
        if let m = holdModifier, !heldModifiers.contains(m) { heldModifiers.append(m) }
        if holdMouse { mouseButtonHeld = true }
        return NativeAckDTO(
            actionId: actionId,
            eventNs: NativeHandsController.monotonicNs(),
            targetHash: targetHash,
            heldCount: heldCount
        )
    }

    func canRestorePointer(currentPointer: CGPoint) -> Bool {
        if mouseButtonHeld { return false }
        if hypot(currentPointer.x - lastAgentPointer.x, currentPointer.y - lastAgentPointer.y) > 2.0 { return false }
        return true
    }

    func letGo() {
        heldKeys.removeAll(); heldModifiers.removeAll(); mouseButtonHeld = false
    }

    func executeGuardedAction(
        actionId: String,
        verb: String,
        targetHash: String,
        point: CGPoint,
        visible: Bool,
        hitTestOk: Bool,
        inScope: Bool,
        holdMouse: Bool = false
    ) -> [String: Any] {
        guard let ack = performBoundedGesture(
            actionId: actionId,
            verb: verb,
            targetHash: targetHash,
            point: point,
            visible: visible,
            hitTestOk: hitTestOk,
            inScope: inScope,
            holdMouse: holdMouse
        ) else {
            letGo()
            return [
                "ok": false,
                "error": "action_rejected_or_duplicate",
                "acknowledged": false,
                "verified": false,
                "held_count": heldCount,
            ]
        }
        return [
            "ok": true,
            "action_id": ack.actionId,
            "event_ns": ack.eventNs,
            "target_hash": ack.targetHash,
            "held_count": ack.heldCount,
            "acknowledged": true,
            "verified": false,
            "production_evidence": !syntheticFixtureMode,
        ]
    }

    static func selfTestJSON() -> String {
        let hands = NativeHandsController(syntheticFixtureMode: true)
        let ack = hands.performBoundedGesture(
            actionId: "act-1",
            verb: "drag",
            targetHash: "th-1",
            point: CGPoint(x: 100, y: 200),
            visible: true,
            hitTestOk: true,
            inScope: true,
            holdKey: "shift",
            holdModifier: "cmd",
            holdMouse: true
        )
        let dup = hands.performBoundedGesture(
            actionId: "act-1",
            verb: "click",
            targetHash: "th-1",
            point: CGPoint(x: 100, y: 200),
            visible: true,
            hitTestOk: true,
            inScope: true
        )
        let outScope = hands.performBoundedGesture(
            actionId: "act-oos",
            verb: "click",
            targetHash: "th-2",
            point: CGPoint(x: 10, y: 10),
            visible: true,
            hitTestOk: true,
            inScope: false
        )
        hands.letGo()
        let humanMoved = !hands.canRestorePointer(currentPointer: CGPoint(x: 250, y: 250))
        let prodHands = NativeHandsController(syntheticFixtureMode: false)
        let prodBlocked = prodHands.performBoundedGesture(
            actionId: "act-prod",
            verb: "click",
            targetHash: "th-3",
            point: CGPoint(x: 50, y: 50),
            visible: true,
            hitTestOk: true,
            inScope: true
        ) == nil
        let out: [String: Any] = [
            "ack_ok": ack != nil,
            "held_after_cancel": hands.heldCount,
            "duplicate_action_rejected": dup == nil,
            "human_pointer_preserved": humanMoved,
            "non_fixture_write_blocked": prodBlocked,
            "out_of_scope_blocked": outScope == nil,
            "event_mark": NativeHandsController.eventMark,
        ]
        guard let data = try? JSONSerialization.data(withJSONObject: out, options: [.sortedKeys]),
              let text = String(data: data, encoding: .utf8) else {
            return "{}"
        }
        return text
    }
}
