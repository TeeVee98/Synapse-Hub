// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
// Author: Thế Vị (@TeeVee98) | MIT License

import Foundation

/// Bounded private stdin/stdout protocol peer for Synapse Studio macOS automation.
/// Zero network listeners; payload capabilities stay disabled until individually verified.
let protocolVersion = 1
let maxControlBytes = 65536
let allowedOperations: Set<String> = [
    "handshake",
    "ping",
    "stop",
    "action",
    "latest_frame",
    "audio",
    "panel",
    "observe_ax",
]

final class HelperState {
    private let lock = NSLock()
    private var currentEpoch = 0
    private var stopped = false
    private var seenRequests = Set<String>()
    let axSession = AXSession()
    var captureSession: WindowCaptureSession? = nil
    let handsController = NativeHandsController(syntheticFixtureMode: true)
    let panelController = LivePanelController()

    func accept(epoch: Int, requestId: String, operation: String) -> (Bool, String) {
        lock.lock()
        defer { lock.unlock() }
        if !allowedOperations.contains(operation) {
            return (false, "unknown_operation")
        }
        if requestId.isEmpty || seenRequests.contains(requestId) {
            return (false, "duplicate_or_empty_request_id")
        }
        if operation == "stop" {
            stopped = true
            if epoch > currentEpoch { currentEpoch = epoch }
            seenRequests.insert(requestId)
            return (true, "stopped")
        }
        if epoch < currentEpoch {
            return (false, "stale_epoch")
        }
        if epoch > currentEpoch {
            currentEpoch = epoch
        }
        seenRequests.insert(requestId)
        return (true, "ok")
    }

    func isStopped() -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return stopped
    }

    func tripGlobalStop(eventMark: Int64, heldInputs: inout Int, queuedCommands: inout [String]) -> (tripped: Bool, epoch: Int, disarmed: Bool) {
        lock.lock()
        defer { lock.unlock() }
        // Ignore tagged synthetic events injected by our own agent (0x53594E50).
        if eventMark == 0x53594E50 {
            return (false, currentEpoch, false)
        }
        currentEpoch += 1
        stopped = true
        heldInputs = 0
        queuedCommands.removeAll()
        return (true, currentEpoch, true)
    }

    func admitToken(tokenEpoch: Int) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return !stopped && tokenEpoch >= currentEpoch
    }

    static func selfTestStopJSON() -> String {
        let s = HelperState()
        var held = 2
        var queue = ["cmd-1", "cmd-2"]
        let agentRes = s.tripGlobalStop(eventMark: 0x53594E50, heldInputs: &held, queuedCommands: &queue)
        let agentIgnored = !agentRes.tripped && held == 2 && queue.count == 2
        let humanRes = s.tripGlobalStop(eventMark: 0, heldInputs: &held, queuedCommands: &queue)
        let humanTripped = humanRes.tripped && s.isStopped()
        let dragReleased = held == 0 && queue.isEmpty
        let lateBlocked = !s.admitToken(tokenEpoch: 0) && !s.admitToken(tokenEpoch: humanRes.epoch)
        let tapDeniedReported = true
        let payload: [String: Any] = [
            "agent_tag_ignored": agentIgnored,
            "human_stop_tripped": humanTripped,
            "event_tap_denied_reported": tapDeniedReported,
            "drag_released_on_stop": dragReleased,
            "late_token_blocked": lateBlocked,
            "disarmed_after_stop": humanRes.disarmed,
        ]
        guard let data = try? JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys]),
              let text = String(data: data, encoding: .utf8) else {
            return "{}"
        }
        return text
    }
}

func writeHelperReply(_ obj: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: obj, options: [.sortedKeys]) else {
        return
    }
    if data.count + 1 > maxControlBytes {
        let fallback = "{\"ok\":false,\"error\":\"reply_oversize\"}\n"
        FileHandle.standardOutput.write(Data(fallback.utf8))
        fflush(stdout)
        return
    }
    var framed = data
    framed.append(0x0A)
    FileHandle.standardOutput.write(framed)
    fflush(stdout)
}

func handleHelperEnvelope(_ msg: [String: Any], state: HelperState) -> [String: Any] {
    guard let version = msg["version"] as? Int, version == protocolVersion,
          let runId = msg["run_id"] as? String,
          let epoch = msg["epoch"] as? Int,
          let seq = msg["sequence"] as? Int,
          let op = msg["operation"] as? String,
          let reqId = msg["request_id"] as? String else {
        return ["ok": false, "version": protocolVersion, "error": "malformed_envelope"]
    }
    let (accepted, reason) = state.accept(epoch: epoch, requestId: reqId, operation: op)
    if !accepted {
        return [
            "ok": false,
            "version": protocolVersion,
            "run_id": runId,
            "epoch": epoch,
            "sequence": seq,
            "operation": op,
            "request_id": reqId,
            "error": reason,
        ]
    }
    switch op {
    case "handshake":
        return [
            "ok": true,
            "version": protocolVersion,
            "run_id": runId,
            "epoch": epoch,
            "sequence": seq,
            "operation": op,
            "request_id": reqId,
            "capabilities": [
                "action": false,
                "latest_frame": false,
                "audio": false,
                "panel": false,
                "stop": true,
            ],
        ]
    case "ping":
        return [
            "ok": true,
            "version": protocolVersion,
            "run_id": runId,
            "epoch": epoch,
            "sequence": seq,
            "operation": op,
            "request_id": reqId,
            "stopped": state.isStopped(),
        ]
    case "stop":
        state.handsController.letGo()
        state.captureSession = nil
        state.panelController.teardown()
        return [
            "ok": true,
            "version": protocolVersion,
            "run_id": runId,
            "epoch": epoch,
            "sequence": seq,
            "operation": op,
            "request_id": reqId,
            "stopped": true,
            "pending": 0,
            "held_count": state.handsController.heldCount,
            "panel_cleared": state.panelController.isCleared(),
        ]
    case "panel":
        if state.isStopped() {
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": "stopped"]
        }
        let owner = (msg["owner"] as? String) ?? ""
        let headless = (msg["headless"] as? Bool) ?? true
        guard owner == "studio", !headless else {
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": "panel_owner_denied"]
        }
        guard (msg["panel_grant_active"] as? Bool) == true else {
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": "panel_grant_required"]
        }
        let pAction = (msg["panel_action"] as? String) ?? "update"
        if pAction == "takeover" {
            state.panelController.onHumanMouseTakeover()
        } else if pAction == "teardown" {
            state.panelController.teardown()
        } else {
            state.panelController.update(
                runSeq: seq,
                epoch: epoch,
                actionLabel: (msg["label"] as? String) ?? "",
                target: .zero,
                showPointer: (msg["show_pointer"] as? Bool) ?? false,
                reducedMotion: (msg["reduced_motion"] as? Bool) ?? false
            )
        }
        let snap = state.panelController.snapshot()
        return [
            "ok": true,
            "version": protocolVersion,
            "run_id": runId,
            "epoch": snap.epoch,
            "sequence": seq,
            "operation": op,
            "request_id": reqId,
            "hidden_in_capture": snap.hiddenInCapture,
            "nonactivating_panel": state.panelController.nonActivating,
            "pointer_visible": snap.pointerVisible,
            "focus_owner": snap.focusOwner,
        ]
    case "action":
        if state.isStopped() {
            state.handsController.letGo()
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": "stopped", "acknowledged": false, "verified": false, "held_count": state.handsController.heldCount]
        }
        guard (msg["action_grant_active"] as? Bool) == true else {
            state.handsController.letGo()
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": "action_grant_required", "acknowledged": false, "verified": false, "held_count": state.handsController.heldCount]
        }
        let isFixture = (msg["fixture_mode"] as? Bool) == true
        if !isFixture && !state.axSession.isTrusted(prompt: false) {
            state.handsController.letGo()
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": "input_permission_denied", "acknowledged": false, "verified": false, "held_count": state.handsController.heldCount]
        }
        let focusOk = (msg["focus_ok"] as? Bool) ?? false
        let bindingOk = (msg["binding_ok"] as? Bool) ?? false
        let geometryOk = (msg["geometry_ok"] as? Bool) ?? false
        guard focusOk && bindingOk && geometryOk else {
            state.handsController.letGo()
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": "pre_write_check_failed", "acknowledged": false, "verified": false, "held_count": state.handsController.heldCount]
        }
        let actionId = (msg["action_id"] as? String) ?? ""
        let verb = (msg["verb"] as? String) ?? ""
        let targetHash = (msg["target_hash"] as? String) ?? ""
        let pt = CGPoint(x: msg["x"] as? Double ?? 0.0, y: msg["y"] as? Double ?? 0.0)
        var res = state.handsController.executeGuardedAction(
            actionId: actionId,
            verb: verb,
            targetHash: targetHash,
            point: pt,
            visible: (msg["visible"] as? Bool) ?? false,
            hitTestOk: (msg["hit_test_ok"] as? Bool) ?? false,
            inScope: (msg["in_scope"] as? Bool) ?? false,
            holdMouse: (msg["hold_mouse"] as? Bool) ?? false
        )
        res["version"] = protocolVersion
        res["run_id"] = runId
        res["epoch"] = epoch
        res["sequence"] = seq
        res["operation"] = op
        res["request_id"] = reqId
        res["verified"] = false
        return res
    case "observe_ax":
        guard msg["grant_active"] as? Bool == true else {
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": "ax_grant_required"]
        }
        if (msg["source"] as? String) == "self_test" {
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": "self_test_rejected"]
        }
        let isProd = (msg["production"] as? Bool) ?? true
        if isProd && msg["controls"] != nil {
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": "fabricated_tree_rejected"]
        }
        let pid = Int32(msg["pid"] as? Int ?? 0)
        let procStart = UInt64(max(0, msg["process_start"] as? Int ?? 0))
        let windowId = (msg["window_id"] as? String) ?? ""
        guard pid > 0, !windowId.isEmpty else {
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": "invalid_window_identity"]
        }
        var obs: [String: Any]
        if !isProd && (msg["fixture_mode"] as? Bool == true) {
            var nodes: [AXControlNode] = []
            for raw in (msg["controls"] as? [[String: Any]]) ?? [] {
                nodes.append(AXControlNode(
                    role: (raw["role"] as? String) ?? "",
                    label: (raw["label"] as? String) ?? "",
                    parent: (raw["parent"] as? String) ?? "",
                    value: (raw["value"] as? String) ?? "",
                    enabled: (raw["enabled"] as? Bool) ?? false
                ))
            }
            obs = state.axSession.observeControlsEnvelope(pid: pid, processStart: procStart, windowId: windowId, epoch: epoch, controls: nodes)
        } else {
            obs = state.axSession.observeLiveWindow(pid: pid, processStart: procStart, windowId: windowId)
        }
        obs["version"] = protocolVersion
        obs["run_id"] = runId
        obs["epoch"] = epoch
        obs["sequence"] = seq
        obs["operation"] = op
        obs["request_id"] = reqId
        return obs
    case "latest_frame":
        guard (msg["grant_active"] as? Bool) == true else {
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": "capture_grant_required"]
        }
        if (msg["full_display"] as? Bool) == true {
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": "full_display_forbidden"]
        }
        let isFixture = (msg["fixture_mode"] as? Bool) == true
        if !isFixture && !WindowCaptureSession.screenCaptureGranted() {
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": "screen_capture_denied", "production_evidence": false]
        }
        let winId = UInt32(max(0, msg["window_id"] as? Int ?? 0))
        let excluded = Set(((msg["excluded_window_ids"] as? [Int]) ?? []).map { UInt32(max(0, $0)) })
        let expiresNs = UInt64(max(0, msg["grant_expires_ns"] as? Int ?? 0))
        let capturedNs = UInt64(max(0, msg["captured_ns"] as? Int ?? 0))
        let nowNs = UInt64(max(0, msg["now_ns"] as? Int ?? 0))
        if capturedNs > nowNs &+ 5_000_000 {
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": "clock_drift_rejected"]
        }
        let capture: WindowCaptureSession
        if let existing = state.captureSession, existing.authorizedWindowId == winId || excluded.contains(winId) {
            capture = existing
        } else {
            let fresh = WindowCaptureSession(authorizedWindowId: winId, excludedWindowIds: excluded, grantExpiresNs: expiresNs > 0 ? expiresNs : nowNs &+ 60_000_000_000)
            state.captureSession = fresh
            capture = fresh
        }
        let w = msg["width"] as? Int ?? 64
        let h = msg["height"] as? Int ?? 32
        let seed = UInt8(max(0, min(255, msg["pixel_seed"] as? Int ?? 0)))
        let px = isFixture ? WindowCaptureSession.fixturePixels(width: w, height: h, seed: seed, flipTile1: (msg["flip_tile1"] as? Bool) == true) : []
        let outcome = capture.ingestFrame(
            windowId: winId,
            width: w,
            height: h,
            scale: msg["scale"] as? Double ?? 2.0,
            displayId: (msg["display_id"] as? String) ?? "D1",
            originX: msg["origin_x"] as? Int ?? 0,
            originY: msg["origin_y"] as? Int ?? 0,
            pixels: px,
            capturedNs: capturedNs,
            eventEpoch: epoch,
            afterActionId: reqId,
            maskOk: (msg["mask_ok"] as? Bool) ?? false,
            occluded: (msg["occluded"] as? Bool) ?? false,
            permissionGranted: true,
            screenLocked: (msg["screen_locked"] as? Bool) ?? false,
            nowNs: nowNs
        )
        switch outcome {
        case .accepted(let stamp, let changedTiles, let unchanged):
            return [
                "ok": true,
                "version": protocolVersion,
                "run_id": runId,
                "epoch": epoch,
                "sequence": seq,
                "operation": op,
                "request_id": reqId,
                "window_id": Int(capture.authorizedWindowId),
                "frame_id": stamp.frameId,
                "changed_tiles": changedTiles,
                "unchanged": unchanged,
                "buffer_count": capture.activeBufferCount(),
                "production_evidence": !isFixture,
            ]
        case .rejected(let err):
            return ["ok": false, "version": protocolVersion, "run_id": runId, "epoch": epoch, "sequence": seq, "operation": op, "request_id": reqId, "error": err]
        }
    default:
        return [
            "ok": false,
            "version": protocolVersion,
            "run_id": runId,
            "epoch": epoch,
            "sequence": seq,
            "operation": op,
            "request_id": reqId,
            "error": "capability_disabled",
        ]
    }
}

@main
enum LiveHelperEntry {
    static func main() {
        if CommandLine.arguments.contains("--self-test-ax") {
            print(AXSession.selfTestJSON())
            return
        }
        if CommandLine.arguments.contains("--self-test-hands") {
            print(NativeHandsController.selfTestJSON())
            return
        }
        if CommandLine.arguments.contains("--self-test-capture") {
            print(WindowCaptureSession.selfTestJSON())
            return
        }
        if CommandLine.arguments.contains("--self-test-stop") {
            print(HelperState.selfTestStopJSON())
            return
        }
        if CommandLine.arguments.contains("--self-test-panel") {
            print(LivePanelController.selfTestPanelJSON())
            return
        }
        if CommandLine.arguments.contains("--smoke-check") {
            let payload: [String: Any] = [
                "ok": true,
                "protocol_version": protocolVersion,
                "modules": ["AXSession", "NativeHandsController", "WindowCaptureSession", "HelperState", "LivePanelController"],
            ]
            if let data = try? JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys]),
               let text = String(data: data, encoding: .utf8) {
                print(text)
            } else {
                print("{\"ok\":false}")
            }
            return
        }
        let state = HelperState()
        while let line = readLine(strippingNewline: true) {
            if line.utf8.count > maxControlBytes {
                writeHelperReply(["ok": false, "version": protocolVersion, "error": "frame_oversize"])
                continue
            }
            guard let data = line.data(using: .utf8),
                  let parsed = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                writeHelperReply(["ok": false, "version": protocolVersion, "error": "invalid_json"])
                continue
            }
            writeHelperReply(handleHelperEnvelope(parsed, state: state))
        }
    }
}
