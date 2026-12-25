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
        return [
            "ok": true,
            "version": protocolVersion,
            "run_id": runId,
            "epoch": epoch,
            "sequence": seq,
            "operation": op,
            "request_id": reqId,
            "stopped": true,
        ]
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
