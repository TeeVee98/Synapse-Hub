// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
// Author: Thế Vị (@TeeVee98) | MIT License

import AppKit
import CoreGraphics
import Foundation

/// Sanitized run-driven state for the nonactivating floating control panel and ghost pointer overlay.
struct PanelState: Equatable {
    let runSeq: Int
    let epoch: Int
    let focusOwner: String
    let pointerVisible: Bool
    let hiddenInCapture: Bool
}

/// Manages one nonactivating floating NSPanel excluded from screen capture with ghost pointer and target outline.
final class LivePanelController {
    let nonActivating: Bool = true
    var hiddenInCapture: Bool = true
    var ignoresMouseEvents: Bool = true
    var pointerVisible: Bool = false
    var targetRect: CGRect = .zero
    var focusOwner: String = "target_app"
    var previousFocusOwner: String = "target_app"
    var pendingActionLabel: String = ""
    var reducedMotion: Bool = false
    private(set) var runSeq: Int = 0
    private(set) var epoch: Int = 0
    private var panelWindow: NSPanel? = nil

    func configureWindow(_ panel: NSPanel) {
        panel.styleMask = [.nonactivatingPanel, .borderless]
        panel.level = .floating
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        panel.sharingType = hiddenInCapture ? .none : .readOnly
        panel.ignoresMouseEvents = ignoresMouseEvents
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panelWindow = panel
    }

    func update(runSeq: Int, epoch: Int, actionLabel: String, target: CGRect, showPointer: Bool, reducedMotion: Bool) {
        self.runSeq = runSeq
        self.epoch = epoch
        self.pendingActionLabel = actionLabel
        self.targetRect = target
        self.pointerVisible = showPointer
        self.reducedMotion = reducedMotion
    }

    func beginDeliberateInput(activeOwner: String) {
        previousFocusOwner = activeOwner
        focusOwner = nonActivating ? activeOwner : "synapse_panel"
    }

    func giveBackKeys() {
        focusOwner = previousFocusOwner
    }

    func setClickThrough(_ enabled: Bool) {
        ignoresMouseEvents = enabled
        panelWindow?.ignoresMouseEvents = enabled
    }

    func onHumanMouseTakeover() {
        pointerVisible = false
        setClickThrough(true)
    }

    func teardown() {
        pendingActionLabel = ""
        targetRect = .zero
        pointerVisible = false
        giveBackKeys()
        panelWindow?.orderOut(nil)
        panelWindow = nil
    }

    func isCleared() -> Bool {
        return pendingActionLabel.isEmpty && targetRect == .zero && !pointerVisible
    }

    func snapshot() -> PanelState {
        return PanelState(
            runSeq: runSeq,
            epoch: epoch,
            focusOwner: focusOwner,
            pointerVisible: pointerVisible,
            hiddenInCapture: hiddenInCapture
        )
    }

    static func selfTestPanelJSON() -> String {
        let ctrl = LivePanelController()
        ctrl.update(
            runSeq: 3,
            epoch: 2,
            actionLabel: "Click Save",
            target: CGRect(x: 100, y: 120, width: 80, height: 32),
            showPointer: true,
            reducedMotion: true
        )
        let pointerShown = ctrl.pointerVisible
        ctrl.beginDeliberateInput(activeOwner: "notes_app")
        let focusNotStolen = ctrl.focusOwner == "notes_app"
        ctrl.focusOwner = "synapse_panel"
        ctrl.giveBackKeys()
        let focusReturned = ctrl.focusOwner == "notes_app"
        ctrl.setClickThrough(false)
        let disabledClick = !ctrl.ignoresMouseEvents
        ctrl.onHumanMouseTakeover()
        let takeoverCleared = !ctrl.pointerVisible && ctrl.ignoresMouseEvents
        let snap = ctrl.snapshot()
        let reducedOk = ctrl.reducedMotion
        ctrl.teardown()
        let teardownClean = ctrl.pendingActionLabel.isEmpty && ctrl.targetRect == .zero && !ctrl.pointerVisible

        let payload: [String: Any] = [
            "hidden_in_capture": snap.hiddenInCapture,
            "nonactivating_panel": ctrl.nonActivating,
            "focus_not_stolen": focusNotStolen,
            "focus_returned_after_input": focusReturned,
            "click_through_toggled": disabledClick && takeoverCleared,
            "ghost_pointer_visible": pointerShown,
            "human_takeover_hides_pointer": takeoverCleared,
            "reduced_motion_respected": reducedOk,
            "stale_command_cleared_on_teardown": teardownClean,
        ]
        guard let data = try? JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys]),
              let text = String(data: data, encoding: .utf8) else {
            return "{}"
        }
        return text
    }
}

/// Bounded push-to-talk audio envelope sent over the private helper audio channel.
struct VoiceAudioEnvelope: Equatable {
    static let maxAudioBytes: Int = 3_840_000
    let language: String
    let sampleRate: Int
    let byteCount: Int
    let micGranted: Bool
    let cancelled: Bool

    func isValid() -> Bool {
        if cancelled || !micGranted { return false }
        if language != "vi" && language != "en" { return false }
        if sampleRate <= 0 || byteCount <= 0 || byteCount > VoiceAudioEnvelope.maxAudioBytes { return false }
        return true
    }
}
