// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
import AppKit
import SwiftUI

private func tr(_ key: String) -> String {
    Bundle.main.localizedString(forKey: key, value: key, table: nil)
}

struct Source: Decodable, Identifiable {
    let id, name, kind: String
    let issue: Bool
    let at: Int
}

struct Sample: Decodable {
    let token, outcome, tier, origin: String
    let source, day, duration, attempt: Int
}

struct ScopePreview: Decodable {
    let decision: String
    let folders, hints, formats: [String]
}

struct ReportRow: Decodable {
    let framework, format, origin: String
    let source, day: Int
    let requests, failures: Int?
    let avg, p95: Double?
}

struct Snapshot: Decodable {
    let reports: [ReportRow]?
    let enabled: Bool
    let used, limit, observations, unreviewed_failures, archives: Int
    let level: String
    let entries: [Source]
    let recent: [Sample]
}

final class Dashboard: ObservableObject {
    @Published var preview: ScopePreview?
    @Published var data: Snapshot?
    @Published var error = ""
    @Published var busy = false
    @Published var selected = "0"

    func send(_ request: [String: Any]? = nil, source: String = "0") {
        guard !busy else { return }
        busy = true
        error = ""
        let proc = Process()
        let file = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent(".local/share/m23s-collector/m23s_control.py")
        proc.executableURL = URL(fileURLWithPath: "/opt/homebrew/bin/python3")
        let inspecting = request?["op"] as? String == "preview"
        let operation = inspecting ? "preview" : "edit"
        proc.arguments = ["-IB", file.path] + (request == nil ? ["view", source] : [operation])
        proc.environment = ["HOME": NSHomeDirectory(), "PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"]
        let result = Pipe()
        proc.standardOutput = result
        proc.standardError = FileHandle.nullDevice
        let input = Pipe()
        proc.standardInput = input
        do {
            try proc.run()
            if let request {
                try input.fileHandleForWriting.write(contentsOf: JSONSerialization.data(withJSONObject: request))
            }
            try input.fileHandleForWriting.close()
        } catch {
            self.error = tr("Could not start the private service.")
            busy = false
            return
        }
        DispatchQueue.global(qos: .userInitiated).async {
            let bytes = result.fileHandleForReading.readDataToEndOfFile()
            proc.waitUntilExit()
            let snapshot = try? JSONDecoder().decode(Snapshot.self, from: bytes)
            let suggestion = try? JSONDecoder().decode(ScopePreview.self, from: bytes)
            DispatchQueue.main.async {
                if inspecting, let suggestion, proc.terminationStatus == 0 {
                    self.preview = suggestion
                } else if let snapshot, proc.terminationStatus == 0 {
                    self.data = snapshot
                    self.selected = source
                } else {
                    self.error = tr(proc.terminationStatus == 3 ? "Busy. Try again shortly." :
                        "Check permissions, duplicates, source type and disk limit.")
                }
                self.busy = false
            }
        }
    }
}

enum Panel: String, Identifiable {
    case project, local, github, limit
    var id: String { rawValue }
}

struct SettingsForm: View {
    @ObservedObject var model: Dashboard
    let panel: Panel
    @Environment(\.dismiss) var dismiss
    @State private var folder = ""
    @State private var kind = "junit"
    @State private var repo = ""
    @State private var artifact = ""
    @State private var limit = ""
    var valid: Bool {
        switch panel {
        case .limit: return (64...4096).contains(Int(limit) ?? 0)
        case .project: return false
        case .local: return !folder.isEmpty
        case .github: return (Int(repo) ?? 0) > 0 && !artifact.isEmpty
        }
    }
    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text(tr(panel == .limit ? "Storage limit" : panel == .local ? "Add report folder" : "Add GitHub source"))
                .font(.title2.bold())
            if panel == .limit {
                Text(tr("Warn at 80%. At capacity, new imports stop. No old data is deleted."))
                TextField("64–4096 MiB", text: $limit)
                    .onAppear { limit = String((model.data?.limit ?? 0) / 1048576) }
            } else {
                Picker(tr("Format"), selection: $kind) {
                    if panel == .github { Text(tr("Detect automatically")).tag("auto") }
                    Text("JUnit XML").tag("junit")
                    Text("Playwright HTML").tag("playwright")
                    if panel == .local { Text("Allure").tag("allure") }
                }
                if panel == .local {
                    Text(tr("Select only the folder containing reports. New files only, no subfolders."))
                    Button(tr("Choose folder…")) {
                        let picker = NSOpenPanel()
                        picker.canChooseDirectories = true
                        picker.canChooseFiles = false
                        picker.allowsMultipleSelection = false
                        if picker.runModal() == .OK { folder = picker.url?.path ?? "" }
                    }
                    Text(folder).font(.caption).lineLimit(2).truncationMode(.middle)
                } else {
                    Text(tr("Use the numeric repository ID and exact artifact name. Read only, once daily at 10 AM."))
                    TextField(tr("Repository ID"), text: $repo)
                    TextField(tr("Artifact name"), text: $artifact)
                }
                Text(tr("Register only projects you are authorized to use.")).foregroundStyle(.secondary)
            }
            HStack {
                Spacer()
                Button(tr("Cancel")) { dismiss() }.keyboardShortcut(.cancelAction)
                Button(tr(panel == .github ? "Allow this artifact" : "Save")) {
                    switch panel {
                    case .project: return
                    case .local: model.send(["op": "add", "kind": kind, "folder": folder])
                    case .github: model.send(["op": "github", "allow": true, "repo": Int(repo) ?? 0, "artifact": artifact, "kind": kind])
                    case .limit: model.send(["op": "limit", "mib": Int(limit) ?? 0])
                    }
                    dismiss()
                }.keyboardShortcut(.defaultAction).disabled(!valid)
            }
        }.padding(26).frame(width: 425)
    }
}

struct ProjectGrant: View {
    @ObservedObject var model: Dashboard
    @Environment(\.dismiss) var dismiss
    @State private var root = ""
    @State private var selected: Set<String> = []

    func decide(_ allow: Bool) {
        model.send(["op": "project", "folder": root, "folders": Array(selected), "allow": allow])
        dismiss()
    }

    func choose() {
        let picker = NSOpenPanel()
        picker.canChooseDirectories = true
        picker.canChooseFiles = false
        picker.allowsMultipleSelection = false
        guard picker.runModal() == .OK, let url = picker.url else { return }
        model.preview = nil
        selected.removeAll()
        root = url.path
        model.send(["op": "preview", "folder": root])
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Label(tr("Detect project"), systemImage: "folder.badge.gearshape").font(.title2.bold())
            Text(tr("Preview uses names only. Choose a project or a report directory."))
            HStack {
                Button(tr("Choose folder…"), action: choose)
                if model.busy { ProgressView().controlSize(.small) }
                Text(root).truncationMode(.middle).lineLimit(1).help(root)
            }
            if !model.error.isEmpty { Text(model.error).foregroundStyle(.red) }
            if let item = model.preview, !root.isEmpty {
                Text(item.hints.isEmpty ? tr("Framework unknown") : item.hints.joined(separator: " • ")).bold()
                Text(item.formats.isEmpty ? tr("Format checked on next report") : item.formats.joined(separator: " • "))
                    .foregroundStyle(.secondary)
                if item.decision == "allowed" {
                    Text(tr("Already allowed. Remove the source to change access."))
                } else if item.folders.isEmpty {
                    Text(tr("No new report directories found. Choose the directory containing exported reports."))
                } else {
                    if item.decision == "denied" { Text(tr("Previously denied. Nothing is being collected.")) }
                    Text(tr("Choose exactly which folders to allow.")).font(.headline)
                    ScrollView {
                        VStack(alignment: .leading, spacing: 10) {
                            ForEach(item.folders, id: \.self) { path in
                                Toggle(isOn: Binding(get: { selected.contains(path) }, set: { on in
                                    if on { selected.insert(path) } else { selected.remove(path) }
                                })) {
                                    Text(path).lineLimit(2).truncationMode(.middle).help(path)
                                }
                            }
                        }.frame(maxWidth: .infinity, alignment: .leading)
                    }.frame(height: 116)
                }
            }
            Text(tr("Only new or changed exports. Local processing only. Remove a source to revoke permission."))
                .font(.callout).foregroundStyle(.secondary)
            Text(tr("Register only projects you are authorized to use.")).font(.caption)
            HStack {
                Button(tr("Cancel")) { dismiss() }.keyboardShortcut(.cancelAction)
                Spacer()
                if let item = model.preview, !root.isEmpty, item.decision != "allowed" {
                    Button(tr("Do not allow")) { decide(false) }
                    Button(tr("Allow selected folders")) { decide(true) }
                        .buttonStyle(.borderedProminent).disabled(selected.isEmpty)
                }
            }
        }.padding(26).frame(width: 570).disabled(model.busy)
    }
}

struct Home: View {
    @StateObject var model = Dashboard()
    @State private var sheet: Panel?
    @State private var pending: Source?
    private func metric(_ name: String, _ value: Int) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(tr(name)).foregroundStyle(.secondary)
            Text(value.formatted()).font(.title2.monospacedDigit().bold())
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
    private func sourceList(_ data: Snapshot) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                ForEach(data.entries) { entry in
                    HStack {
                        Image(systemName: entry.name.hasPrefix("/") ? "folder" : "cloud")
                        VStack(alignment: .leading) {
                            Text(entry.name).lineLimit(1).truncationMode(.middle).help(entry.name)
                            HStack {
                                Text(entry.kind.uppercased())
                                if entry.issue { Text(tr("Check source")).foregroundStyle(.orange) }
                                if entry.at > 0 {
                                    Text(Date(timeIntervalSince1970: Double(entry.at)), format: .dateTime.day().month().hour().minute())
                                }
                            }.font(.caption).foregroundStyle(.secondary)
                        }
                        Spacer()
                        Button(tr("View")) { page = 1; model.send(source: entry.id) }
                        Button(tr("Remove")) { pending = entry }
                    }
                    Divider()
                }
                if data.entries.isEmpty { Text(tr("No registered sources.")) }
            }.padding(12)
        }
    }
    private func samples(_ data: Snapshot) -> some View {
        VStack(alignment: .leading) {
            HStack {
                Text(tr("Latest 100 anonymized results")).font(.headline)
                Spacer()
                Button(tr("All sources")) { model.send() }
            }
            if let source = data.entries.first(where: { $0.id == model.selected }) {
                Text(source.name).lineLimit(1).truncationMode(.middle)
            }
            ScrollView {
                LazyVStack {
                    ForEach(Array(data.recent.enumerated()), id: \.offset) { _, row in
                        HStack {
                            Text(row.token).font(.body.monospaced())
                            Text(row.origin.uppercased()).foregroundStyle(.secondary)
                            Text(row.outcome.uppercased()).bold()
                                .foregroundStyle(row.outcome == "pass" ? Color.green : Color.orange)
                            Spacer()
                            Text("\(row.duration) ms")
                            Text(row.attempt == 0 ? "—" : "#\(row.attempt)").frame(width: 45)
                        }.padding(.vertical, 3)
                        Divider()
                    }
                    if data.recent.isEmpty { Text(tr("No results yet.")) }
                }
            }
        }.padding(12)
    }
    private func reports(_ data: Snapshot) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text(tr("Latest detected exports")).font(.headline)
                Spacer()
                Button(tr("All sources")) { model.send() }
            }
            if let source = data.entries.first(where: { $0.id == model.selected }) {
                Text(source.name).lineLimit(1).truncationMode(.middle)
            }
            ScrollView {
                LazyVStack(alignment: .leading) {
                    if data.reports?.isEmpty != false { Text(tr("No auto-detected exports yet.")) }
                    ForEach(Array((data.reports ?? []).enumerated()), id: \.offset) { _, row in
                        HStack {
                            Text(row.framework == "Unknown" ? tr("Framework unknown") : row.framework).bold()
                            Text(row.format).foregroundStyle(.secondary)
                            Spacer()
                            Text("#\(row.source) · \(row.origin.uppercased())").font(.caption)
                            Text(Date(timeIntervalSince1970: Double(row.day) * 86400 + 43200), format: .dateTime.day().month().year())
                        }
                        if let count = row.requests, let failures = row.failures, let mean = row.avg {
                            HStack {
                                Text("\(tr("Requests")) \(count)  ·  \(tr("Failures")) \(failures)")
                                Spacer()
                                Text("\(tr("Average")) \(mean.formatted()) ms")
                                if let p95 = row.p95 { Text("P95 \(p95.formatted()) ms") }
                            }.monospacedDigit().foregroundStyle(.teal)
                        }
                        Divider()
                    }
                }
            }
            Text(tr("Load measurements are separate from functional failures.")).font(.caption)
        }.padding(12)
    }

    @State private var page = 0
    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Image(systemName: "checkmark.shield.fill").font(.largeTitle).foregroundStyle(.teal)
                Text("Synapse QA").font(.title.bold())
                Spacer()
                if model.busy { ProgressView().controlSize(.small) }
                Button { model.send() } label: { Image(systemName: "arrow.clockwise") }.help(tr("Refresh"))
                if let d = model.data {
                    Button(tr(d.enabled ? "Pause collection" : "Resume collection")) {
                        model.send(["op": d.enabled ? "pause" : "resume"])
                    }.buttonStyle(.borderedProminent)
                }
            }
            if !model.error.isEmpty { Text(model.error).foregroundStyle(.red) }
            if let d = model.data {
                Label(tr(d.enabled ? "On • New local reports • GitHub daily at 10 AM" : "Paused • History retained"),
                      systemImage: d.enabled ? "bolt.fill" : "pause.circle")
                    .foregroundStyle(d.enabled ? Color.teal : Color.secondary)
                HStack { metric("Results", d.observations); metric("CI archives", d.archives); metric("Awaiting review", d.unreviewed_failures) }
                HStack {
                    ProgressView(value: min(1, Double(d.used)/Double(d.limit))).tint(d.level == "ok" ? .teal : .orange)
                    Text(String(format: "%.1f / %.0f MiB", Double(d.used)/1048576, Double(d.limit)/1048576)).monospacedDigit()
                    Button(tr("Storage limit")) { sheet = .limit }
                }
                if d.level != "ok" {
                    Text(tr(d.level == "full" ? "At capacity. Raise the limit to resume." : "Storage is at least 80% full."))
                        .foregroundStyle(.orange)
                }
                HStack {
                    Button(tr("Detect project")) { model.preview = nil; sheet = .project }
                        .buttonStyle(.borderedProminent)
                    Button(tr("Add report folder")) { sheet = .local }
                    Button(tr("Add GitHub source")) { sheet = .github }
                    Spacer()
                    Picker("", selection: $page) {
                        Text(tr("Sources")).tag(0)
                        Text(tr("Results")).tag(1)
                        Text(tr("Reports")).tag(2)
                    }.pickerStyle(.segmented).frame(width: 252)
                }
                Group {
                    if page == 0 { sourceList(d) } else if page == 1 { samples(d) } else { reports(d) }
                }.background(.background, in: RoundedRectangle(cornerRadius: 12))
                Text(tr("Local processing • No automatic approvals • Close this window at any time."))
                    .font(.caption).foregroundStyle(.secondary)
            } else { Spacer() }
        }.padding(24).frame(minWidth: 850, idealWidth: 930, minHeight: 510, idealHeight: 630)
            .disabled(model.busy)
            .onAppear { model.send() }
            .onChange(of: model.selected) { _, id in if id != "0" { page = 1 } }
            .sheet(item: $sheet) { panel in
                if panel == .project { ProjectGrant(model: model) }
                else { SettingsForm(model: model, panel: panel) }
            }
            .alert(tr("Stop collecting this source?"), isPresented: Binding(get: { pending != nil }, set: { if !$0 { pending = nil } }), presenting: pending) { entry in
                Button(tr("Remove"), role: .destructive) { model.send(["op": "remove", "id": entry.id]) }
                Button(tr("Cancel"), role: .cancel) {}
            } message: { _ in Text(tr("Existing results and project files will be kept.")) }
    }
}

final class Delegate: NSObject, NSApplicationDelegate {
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

@main struct SynapseQA: App {
    @NSApplicationDelegateAdaptor(Delegate.self) var delegate
    var body: some Scene {
        Window("Synapse QA", id: "dashboard") { Home() }.defaultSize(width: 780, height: 630)
    }
}
