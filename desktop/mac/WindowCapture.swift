// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
// Author: Thế Vị (@TeeVee98) | MIT License

import CoreGraphics
import Foundation
import ScreenCaptureKit

/// Window-only frame stamp carrying monotonic presentation time and geometry digest.
struct FrameStamp: Equatable {
    let frameId: Int
    let capturedNs: UInt64
    let eventEpoch: Int
    let afterActionId: String
    let geometryHash: String
    let maskOk: Bool
}

enum CaptureOutcome {
    case accepted(stamp: FrameStamp, changedTiles: [Int], unchanged: Bool)
    case rejected(String)
}

struct StoredFrame {
    let stamp: FrameStamp
    let tileHashes: [UInt64]
}

/// Pure, bounded ScreenCaptureKit window capture state machine.
/// Keeps at most two frames (1 base + 1 latest), computes 32x32 tile diffs, and rejects stale/excluded frames.
final class WindowCaptureSession {
    static let tileSize: Int = 32
    static let maxBuffers: Int = 2

    let authorizedWindowId: CGWindowID
    let excludedWindowIds: Set<CGWindowID>
    var grantExpiresNs: UInt64
    var minEventEpoch: Int = 0
    var lastActionCompletedNs: UInt64 = 0
    private(set) var captureActive: Bool = true
    private(set) var baseFrame: StoredFrame? = nil
    private(set) var latestFrame: StoredFrame? = nil
    private var nextFrameId: Int = 1

    init(
        authorizedWindowId: CGWindowID,
        excludedWindowIds: Set<CGWindowID>,
        grantExpiresNs: UInt64
    ) {
        self.authorizedWindowId = authorizedWindowId
        self.excludedWindowIds = excludedWindowIds
        self.grantExpiresNs = grantExpiresNs
    }

    @available(macOS 12.3, *)
    static func buildWindowFilter(target: SCWindow, excluding: [SCWindow]) -> SCContentFilter {
        let excludedIds = Set(excluding.map { $0.windowID })
        _ = excludedIds
        return SCContentFilter(desktopIndependentWindow: target)
    }

    static func geometryHash(
        displayId: String,
        originX: Int,
        originY: Int,
        width: Int,
        height: Int,
        scale: Double
    ) -> String {
        let scaleStr = String(format: "%.3f", scale)
        return "\(displayId):\(originX):\(originY):\(width)x\(height)@\(scaleStr)"
    }

    static func mapLiveNorm999ToPixel(
        x: Double,
        y: Double,
        width: Int,
        height: Int
    ) -> (Double, Double)? {
        guard width > 0, height > 0,
              x.isFinite, y.isFinite,
              x >= 0.0, x <= 999.0,
              y >= 0.0, y <= 999.0 else {
            return nil
        }
        let px = (x / 999.0) * Double(width - 1)
        let py = (y / 999.0) * Double(height - 1)
        return (px, py)
    }

    static func computeTileHashes(pixels: [UInt8], width: Int, height: Int) -> [UInt64] {
        let cols = (width + tileSize - 1) / tileSize
        let rows = (height + tileSize - 1) / tileSize
        var hashes: [UInt64] = []
        hashes.reserveCapacity(cols * rows)
        for ty in 0..<rows {
            let yStart = ty * tileSize
            let yEnd = min(height, yStart + tileSize)
            for tx in 0..<cols {
                let xStart = tx * tileSize
                let xEnd = min(width, xStart + tileSize)
                var h: UInt64 = 14695981039346656037
                for y in yStart..<yEnd {
                    let rowOffset = y * width * 4
                    for x in xStart..<xEnd {
                        let idx = rowOffset + x * 4
                        h ^= UInt64(pixels[idx])
                        h = h &* 1099511628211
                        h ^= UInt64(pixels[idx + 1])
                        h = h &* 1099511628211
                        h ^= UInt64(pixels[idx + 2])
                        h = h &* 1099511628211
                    }
                }
                hashes.append(h)
            }
        }
        return hashes
    }

    private func isBlackFrame(_ pixels: [UInt8]) -> Bool {
        var idx = 0
        while idx + 2 < pixels.count {
            if pixels[idx] != 0 || pixels[idx + 1] != 0 || pixels[idx + 2] != 0 {
                return false
            }
            idx += 4
        }
        return true
    }

    private func checkAuthorization(
        windowId: CGWindowID,
        nowNs: UInt64,
        screenLocked: Bool,
        permissionGranted: Bool
    ) -> String? {
        if nowNs >= grantExpiresNs { captureActive = false; baseFrame = nil; latestFrame = nil; return "grant_expired" }
        if windowId != authorizedWindowId || excludedWindowIds.contains(windowId) { return "excluded_window" }
        if !permissionGranted { return "permission_denied" }
        if screenLocked { return "screen_locked" }
        return nil
    }

    func markActionCompleted(epoch: Int, completedNs: UInt64) {
        if epoch > minEventEpoch { minEventEpoch = epoch }
        if completedNs > lastActionCompletedNs { lastActionCompletedNs = completedNs }
    }

    func invalidateBase() {
        baseFrame = nil
    }

    func activeBufferCount() -> Int {
        var count = 0
        if baseFrame != nil { count += 1 }
        if latestFrame != nil { count += 1 }
        return count
    }

    static func screenCaptureGranted() -> Bool {
        return CGPreflightScreenCaptureAccess()
    }

    static func fixturePixels(width: Int, height: Int, seed: UInt8, flipTile1: Bool) -> [UInt8] {
        guard width > 0, height > 0 else { return [] }
        var px = [UInt8](repeating: seed, count: width * height * 4)
        if flipTile1 && width > 40 && height > 10 {
            let idx = (10 * width + 40) * 4
            px[idx] = 220
            px[idx + 1] = 10
            px[idx + 2] = 10
        }
        return px
    }

    func ingestFrame(
        windowId: CGWindowID,
        width: Int,
        height: Int,
        scale: Double,
        displayId: String,
        originX: Int,
        originY: Int,
        pixels: [UInt8],
        capturedNs: UInt64,
        eventEpoch: Int,
        afterActionId: String,
        maskOk: Bool,
        occluded: Bool,
        permissionGranted: Bool,
        screenLocked: Bool,
        nowNs: UInt64
    ) -> CaptureOutcome {
        if let err = checkAuthorization(
            windowId: windowId,
            nowNs: nowNs,
            screenLocked: screenLocked,
            permissionGranted: permissionGranted
        ) {
            return .rejected(err)
        }
        guard maskOk else { return .rejected("mask_failed") }
        if occluded || width <= 0 || height <= 0 || pixels.isEmpty || pixels.count != width * height * 4 {
            return .rejected("occluded_or_empty")
        }
        if isBlackFrame(pixels) { return .rejected("black_frame") }
        if eventEpoch < minEventEpoch || (lastActionCompletedNs > 0 && capturedNs <= lastActionCompletedNs) { return .rejected("stale_frame") }

        let geomHash = WindowCaptureSession.geometryHash(
            displayId: displayId,
            originX: originX,
            originY: originY,
            width: width,
            height: height,
            scale: scale
        )
        let tileHashes = WindowCaptureSession.computeTileHashes(pixels: pixels, width: width, height: height)
        let fid = nextFrameId
        nextFrameId += 1
        let stamp = FrameStamp(
            frameId: fid,
            capturedNs: capturedNs,
            eventEpoch: eventEpoch,
            afterActionId: afterActionId,
            geometryHash: geomHash,
            maskOk: true
        )
        let frame = StoredFrame(stamp: stamp, tileHashes: tileHashes)

        guard let prevBase = baseFrame, prevBase.stamp.geometryHash == geomHash, prevBase.tileHashes.count == tileHashes.count else {
            // New base (initial, lost base resync, or resize/display/scale change)
            baseFrame = frame
            latestFrame = frame
            return .accepted(stamp: stamp, changedTiles: Array(0..<tileHashes.count), unchanged: false)
        }

        var changed: [Int] = []
        for idx in 0..<tileHashes.count {
            if tileHashes[idx] != prevBase.tileHashes[idx] {
                changed.append(idx)
            }
        }
        latestFrame = frame
        return .accepted(stamp: stamp, changedTiles: changed, unchanged: changed.isEmpty)
    }

    func requestDelta(knownBaseFrameId: Int?) -> (ok: Bool, reason: String, changedTiles: [Int], resyncRequired: Bool) {
        guard let base = baseFrame, let known = knownBaseFrameId, known == base.stamp.frameId else {
            return (false, "lost_base_resync_required", [], true)
        }
        guard let latest = latestFrame else {
            return (false, "no_latest_frame", [], true)
        }
        if latest.stamp.geometryHash != base.stamp.geometryHash || latest.tileHashes.count != base.tileHashes.count {
            return (false, "geometry_changed_resync_required", [], true)
        }
        var changed: [Int] = []
        for idx in 0..<latest.tileHashes.count {
            if latest.tileHashes[idx] != base.tileHashes[idx] {
                changed.append(idx)
            }
        }
        if changed.isEmpty {
            return (true, "unchanged", [], false)
        }
        return (true, "delta", changed, false)
    }

    static func selfTestJSON() -> String {
        let width = 64
        let height = 32
        var basePixels = [UInt8](repeating: 40, count: width * height * 4)
        var changedPixels = basePixels
        // Flip a pixel inside tile 1 (x=40, y=10)
        let flipIdx = (10 * width + 40) * 4
        changedPixels[flipIdx] = 220
        changedPixels[flipIdx + 1] = 10
        changedPixels[flipIdx + 2] = 10
        let blackPixels = [UInt8](repeating: 0, count: width * height * 4)

        let session = WindowCaptureSession(
            authorizedWindowId: 101,
            excludedWindowIds: [202, 303],
            grantExpiresNs: 10_000
        )

        func send(
            win: CGWindowID = 101,
            w: Int = 64,
            h: Int = 32,
            scale: Double = 2.0,
            disp: String = "D1",
            px: [UInt8]? = nil,
            capNs: UInt64 = 1_000,
            epoch: Int = 1,
            maskOk: Bool = true,
            occluded: Bool = false,
            perm: Bool = true,
            locked: Bool = false,
            nowNs: UInt64 = 1_000
        ) -> CaptureOutcome {
            return session.ingestFrame(
                windowId: win,
                width: w,
                height: h,
                scale: scale,
                displayId: disp,
                originX: 0,
                originY: 0,
                pixels: px ?? basePixels,
                capturedNs: capNs,
                eventEpoch: epoch,
                afterActionId: "act-1",
                maskOk: maskOk,
                occluded: occluded,
                permissionGranted: perm,
                screenLocked: locked,
                nowNs: nowNs
            )
        }

        let excludedBlocked: Bool = {
            if case .rejected("excluded_window") = send(win: 202) { return true }
            return false
        }()
        let permBlocked: Bool = {
            if case .rejected("permission_denied") = send(perm: false) { return true }
            return false
        }()
        let lockedBlocked: Bool = {
            if case .rejected("screen_locked") = send(locked: true) { return true }
            return false
        }()
        let occludedBlocked: Bool = {
            if case .rejected("occluded_or_empty") = send(occluded: true) { return true }
            return false
        }()
        let emptyBlocked: Bool = {
            if case .rejected("occluded_or_empty") = send(px: []) { return true }
            return false
        }()
        let blackBlocked: Bool = {
            if case .rejected("black_frame") = send(px: blackPixels) { return true }
            return false
        }()
        let maskBlocked: Bool = {
            if case .rejected("mask_failed") = send(maskOk: false) { return true }
            return false
        }()

        // Base accepted
        let baseId: Int = {
            if case .accepted(let stamp, _, _) = send(capNs: 1_000, epoch: 1, nowNs: 1_000) {
                return stamp.frameId
            }
            return -1
        }()

        // Unchanged frame is distinct from lost base
        let unchangedRes = send(capNs: 1_100, epoch: 1, nowNs: 1_100)
        let unchangedDistinct: Bool = {
            if case .accepted(_, let changed, let unchanged) = unchangedRes {
                let d = session.requestDelta(knownBaseFrameId: baseId)
                return changed.isEmpty && unchanged && d.ok && d.reason == "unchanged" && !d.resyncRequired
            }
            return false
        }()

        // Tile 1 delta detected accurately
        let deltaDetected: Bool = {
            if case .accepted(_, let changed, let unchanged) = send(px: changedPixels, capNs: 1_200, epoch: 1, nowNs: 1_200) {
                return changed == [1] && !unchanged
            }
            return false
        }()

        // Mark action completed at epoch 2, ts 2000 -> stale frame rejected
        session.markActionCompleted(epoch: 2, completedNs: 2_000)
        let staleEpochBlocked: Bool = {
            if case .rejected("stale_frame") = send(capNs: 2_500, epoch: 1, nowNs: 2_500) { return true }
            return false
        }()
        let staleTimeBlocked: Bool = {
            if case .rejected("stale_frame") = send(capNs: 1_900, epoch: 2, nowNs: 2_500) { return true }
            return false
        }()

        // Lost base forces resync_required, then next full frame restores lossless base
        session.invalidateBase()
        let lostBaseDetected = session.requestDelta(knownBaseFrameId: baseId).resyncRequired
        let resyncOk: Bool = {
            if case .accepted(let stamp, let changed, let unchanged) = send(px: changedPixels, capNs: 2_600, epoch: 2, nowNs: 2_600) {
                let d = session.requestDelta(knownBaseFrameId: stamp.frameId)
                return changed.count == 2 && !unchanged && d.ok && !d.resyncRequired
            }
            return false
        }()

        // Resize / scale change resets geometryHash and base
        let prevGeom = session.baseFrame?.stamp.geometryHash ?? ""
        let geomResetOk: Bool = {
            let big = [UInt8](repeating: 55, count: 64 * 64 * 4)
            if case .accepted(let stamp, let changed, _) = send(w: 64, h: 64, scale: 1.5, disp: "D2", px: big, capNs: 2_700, epoch: 2, nowNs: 2_700) {
                return stamp.geometryHash != prevGeom && changed.count == 4
            }
            return false
        }()

        let bufferCapOk = session.activeBufferCount() <= WindowCaptureSession.maxBuffers

        // Grant expiry stops capture and clears buffers
        let expiredStopped: Bool = {
            if case .rejected("grant_expired") = send(capNs: 10_500, epoch: 2, nowNs: 10_500) {
                return !session.captureActive && session.activeBufferCount() == 0
            }
            return false
        }()

        let payload: [String: Any] = [
            "excluded_window_blocked": excludedBlocked,
            "grant_expired_stopped": expiredStopped,
            "permission_denied_blocked": permBlocked,
            "screen_locked_blocked": lockedBlocked,
            "occluded_or_empty_blocked": occludedBlocked && emptyBlocked,
            "black_frame_blocked": blackBlocked,
            "mask_fail_blocked": maskBlocked,
            "stale_frame_rejected": staleEpochBlocked && staleTimeBlocked,
            "tile_delta_detected": deltaDetected,
            "unchanged_distinct_from_lost_base": unchangedDistinct,
            "lost_base_resync_required": lostBaseDetected,
            "lossless_resync_ok": resyncOk,
            "geometry_reset_ok": geomResetOk,
            "buffer_cap_ok": bufferCapOk,
        ]
        guard let data = try? JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys]),
              let text = String(data: data, encoding: .utf8) else {
            return "{}"
        }
        return text
    }
}
