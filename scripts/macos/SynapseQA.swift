// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
import AppKit
import CryptoKit
import SwiftUI

private func tr(_ key: String) -> String {
    Bundle.main.localizedString(forKey: key, value: key, table: nil)
}

struct Source: Decodable, Identifiable {
    let id, name, kind: String
    let scope: Int?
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
    var used, unreviewed_failures: Int
    let limit, observations, archives: Int
    let level: String
    let entries: [Source]
    let recent: [Sample]
    let projects: [String: String]?

    func project(_ source: Int) -> String {
        projects?[String(source)] ?? "\(tr("Source")) #\(source)"
    }

    func title(_ entry: Source) -> String {
        if let scope = entry.scope, let name = projects?[String(scope)] { return name }
        return entry.name
    }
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
    @StateObject private var queue = ReviewQueue()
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
                            Text(data.title(entry)).bold().lineLimit(1).truncationMode(.middle).help(entry.name)
                            if data.title(entry) != entry.name {
                                Text(entry.name).font(.caption).foregroundStyle(.secondary)
                                    .lineLimit(1).truncationMode(.middle).help(entry.name)
                            }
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
                Text(data.title(source)).lineLimit(1).truncationMode(.middle).help(source.name)
            }
            ScrollView {
                LazyVStack {
                    ForEach(Array(data.recent.enumerated()), id: \.offset) { _, row in
                        HStack {
                            Text(row.token).font(.body.monospaced())
                            Text(data.project(row.source)).lineLimit(1).truncationMode(.middle).help(data.project(row.source))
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
                Text(data.title(source)).lineLimit(1).truncationMode(.middle).help(source.name)
            }
            ScrollView {
                LazyVStack(alignment: .leading) {
                    if data.reports?.isEmpty != false { Text(tr("No auto-detected exports yet.")) }
                    ForEach(Array((data.reports ?? []).enumerated()), id: \.offset) { _, row in
                        HStack {
                            Text(row.framework == "Unknown" ? tr("Framework unknown") : row.framework).bold()
                            Text(row.format).foregroundStyle(.secondary)
                            Spacer()
                            Text("\(data.project(row.source)) · \(row.origin.uppercased())")
                                .font(.caption).lineLimit(1).truncationMode(.middle).help(data.project(row.source))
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
                if model.busy || queue.busy { ProgressView().controlSize(.small) }
                Button {
                    if page == 3 { queue.load(queue.result?.page ?? 0) }
                    else { model.send() }
                } label: { Image(systemName: "arrow.clockwise") }.help(tr("Refresh"))
                if let d = model.data {
                    Button(tr(d.enabled ? "Pause collection" : "Resume collection")) {
                        model.send(["op": d.enabled ? "pause" : "resume"])
                    }.buttonStyle(.borderedProminent)
                }
            }
            if !model.error.isEmpty { Text(model.error).foregroundStyle(.red) }
            if let d = model.data {
                if page != 3 {
                    Label(tr(d.enabled ? "On • New local reports • GitHub daily at 10 AM" : "Paused • History retained"),
                          systemImage: d.enabled ? "bolt.fill" : "pause.circle")
                        .foregroundStyle(d.enabled ? Color.teal : Color.secondary)
                    HStack { metric("Results", d.observations); metric("CI archives", d.archives); Button { page = 3 } label: { metric("Awaiting review", d.unreviewed_failures) }.buttonStyle(.plain).help(tr("Review")) }
                    HStack {
                        ProgressView(value: min(1, Double(d.used)/Double(d.limit))).tint(d.level == "ok" ? .teal : .orange)
                        Text(String(format: "%.1f / %.0f MiB", Double(d.used)/1048576, Double(d.limit)/1048576)).monospacedDigit()
                        Button(tr("Storage limit")) { sheet = .limit }
                    }
                }
                if d.level != "ok" {
                    Text(tr(d.level == "full" ? "At capacity. Raise the limit to resume." : "Storage is at least 80% full."))
                        .foregroundStyle(.orange)
                }
                HStack {
                    if page == 3 {
                        Label("\(tr("Awaiting review"))  \(d.unreviewed_failures)", systemImage: "tray.full")
                            .font(.headline).foregroundStyle(.teal)
                    } else {
                        Button(tr("Detect project")) { model.preview = nil; sheet = .project }
                            .buttonStyle(.borderedProminent)
                        Menu(tr("More sources")) {
                            Button(tr("Add report folder")) { sheet = .local }
                            Button(tr("Add GitHub source")) { sheet = .github }
                        }.fixedSize()
                    }
                    Spacer()
                    Picker("", selection: $page) {
                        Text(tr("Sources")).tag(0)
                        Text(tr("Results")).tag(1)
                        Text(tr("Reports")).tag(2)
                        Text(tr("Review")).tag(3)
                    }.pickerStyle(.segmented).frame(width: 374)
                }
                Group {
                    if page == 3 { ReviewPane(queue: queue, dashboard: d).onDisappear {
                        queue.result = nil
                        queue.select(nil)
                    } }
                    else if page == 2 { reports(d) }
                    else if page == 0 { sourceList(d) } else { samples(d) }
                }.background(.background, in: RoundedRectangle(cornerRadius: 12))
                Text(tr("Local processing • No automatic approvals • Close this window at any time."))
                    .font(.caption).foregroundStyle(.secondary)
            } else { Spacer() }
        }.padding(24).frame(minWidth: 900, idealWidth: 980, minHeight: 692, idealHeight: 742)
            .disabled(model.busy || queue.busy)
            .onReceive(queue.$result) { data in
                if let data {
                    model.data?.unreviewed_failures = data.pending
                    model.data?.used = data.used
                }
            }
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
        Window("Synapse QA", id: "dashboard") { Home() }.defaultSize(width: 980, height: 742)
    }
}

private struct LocalDetail: Decodable {
    let title, message: String

    static func open(_ box: String?, id: String, using key: SymmetricKey) -> LocalDetail? {
        guard let box, let bytes = Data(base64Encoded: box),
              let sealed = try? AES.GCM.SealedBox(combined: bytes),
              let plain = try? AES.GCM.open(sealed, using: key, authenticating: Data(id.utf8)) else { return nil }
        return try? JSONDecoder().decode(LocalDetail.self, from: plain)
    }
}

private struct Failure: Decodable, Identifiable {
    let box: String?
    var detail: LocalDetail?
    var displayTitle: String {
        guard let title = detail?.title, !title.isEmpty else { return tr("Test name unavailable") }
        return title
    }
    let id, token, origin, label, outcome: String
    let version, source, day, duration, occurrences, position: Int
    let retry: String?

    var date: String {
        guard day > 0 else { return "—" }
        var style = Date.FormatStyle.dateTime.day().month().year()
        style.timeZone = .gmt
        return Date(timeIntervalSince1970: Double(day) * 86400).formatted(style)
    }
    var reference: String { "#\(source) · \(origin.uppercased()) · \(date) · \(id.prefix(5))/\(position + 1)" }
}

private struct ReviewPage: Decodable {
    var rows: [Failure]

    static func read(_ bytes: Data) -> ReviewPage? {
        guard var page = try? JSONDecoder().decode(ReviewPage.self, from: bytes) else { return nil }
        let file = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent(".local/share/m23s-collector/private/review.key")
        if let material = try? Data(contentsOf: file), material.count == 32 {
            let key = SymmetricKey(data: material)
            for i in page.rows.indices {
                let row = page.rows[i]
                page.rows[i].detail = LocalDetail.open(row.box, id: row.id, using: key)
            }
        }
        return page
    }
    let sources: [Int]
    let pending, classified, total, page, page_size, matches, used: Int
    var more: Bool { (page + 1) * page_size < matches }
}

private final class ReviewQueue: ObservableObject {
    @Published var result: ReviewPage?
    @Published var current: String?
    @Published var draft: String?
    @Published var busy = false
    @Published var error = ""
    @Published var filter = "pending"
    @Published var source = 0
    @Published var notice = ""

    var selected: Failure? { result?.rows.first { $0.id == current } }
    func select(_ id: String?) {
        current = id
        draft = nil
        notice = ""
    }
    func skip() {
        guard let page = result, let index = page.rows.firstIndex(where: { $0.id == current }) else { return }
        if index + 1 < page.rows.count { select(page.rows[index + 1].id) }
        else if page.more || page.page > 0 { load(page.more ? page.page + 1 : 0) }
        else { select(page.rows.first?.id) }
    }

    func load(_ page: Int = 0, saving label: String? = nil) {
        guard !busy else { return }
        var request: [String: Any] = ["op": "list", "filter": filter, "source": source, "page": page]
        var next: String?
        if let label {
            guard let row = selected, let rows = result?.rows, let index = rows.firstIndex(where: { $0.id == row.id }),
                  label != row.label, error.isEmpty else { return }
            request["op"] = "set"
            request["id"] = row.id
            request["version"] = row.version
            request["label"] = label
            next = rows[(index + 1) % rows.count].id
        }
        let nextID = next
        busy = true
        error = ""
        notice = ""
        draft = nil
        let worker = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent(".local/share/m23s-collector/m23s_review.py")
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/sandbox-exec")
        proc.arguments = ["-p", "(version 1)(allow default)(deny network*)", "/opt/homebrew/bin/python3", "-IB", worker.path]
        proc.environment = ["HOME": NSHomeDirectory(), "PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"]
        let input = Pipe(), output = Pipe()
        proc.standardInput = input
        proc.standardOutput = output
        proc.standardError = FileHandle.nullDevice
        do {
            let bytes = try JSONSerialization.data(withJSONObject: request)
            try proc.run()
            defer { try? input.fileHandleForWriting.close() }
            try input.fileHandleForWriting.write(contentsOf: bytes)
        } catch {
            fail(2)
            return
        }
        DispatchQueue.global(qos: .userInitiated).async {
            let bytes = output.fileHandleForReading.readDataToEndOfFile()
            proc.waitUntilExit()
            let data = ReviewPage.read(bytes)
            DispatchQueue.main.async {
                guard proc.terminationStatus == 0, let data else { self.fail(proc.terminationStatus); return }
                self.result = data
                self.select(data.rows.first { $0.id == nextID }?.id ?? data.rows.first?.id)
                if let label { self.notice = tr(label == "pending" ? "Returned to queue" : "Saved locally") }
                self.busy = false
            }
        }
    }
    private func fail(_ status: Int32) {
        result = nil
        select(nil)
        busy = false
        switch status {
        case 3: error = tr("Busy. Try again shortly.")
        case 4: error = tr("This review has changed. Reload before editing.")
        case 5: error = tr("Insufficient space to save this review.")
        default: error = tr("Review unavailable. Reload to check the saved status.")
        }
    }
}

private struct ReviewPane: View {
    @ObservedObject var queue: ReviewQueue
    let dashboard: Snapshot
    @State private var expanded = false
    private let kinds = ["product", "automation", "environment", "data"]
    private let names = ["product": "Product", "automation": "Automation", "environment": "Environment",
                         "data": "Data", "pending": "Awaiting review", "reviewed": "Reviewed", "all": "All failures"]
    private let hints = ["product": "The app behaves incorrectly.", "automation": "Test script or selector problem.",
                         "environment": "Service, device or network issue.", "data": "Missing or incorrect test data."]
    private func name(_ key: String) -> String { tr(names[key] ?? key) }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let page = queue.result {
                filters(page)
                Divider()
                if page.rows.isEmpty {
                    ContentUnavailableView(tr("No failures in this view."), systemImage: "tray",
                        description: Text(tr("Change the filters to see other reviews.")))
                } else {
                    HStack(spacing: 16) {
                        rows(page).frame(minWidth: 255, idealWidth: 280, maxWidth: 310)
                        Divider()
                        if let row = queue.selected { details(row, page) }
                    }
                }
            } else if !queue.error.isEmpty {
                Label(queue.error, systemImage: "exclamationmark.triangle").foregroundStyle(.orange)
                Button(tr("Reload")) { queue.load() }
            } else { ProgressView() }
        }.padding(14).frame(maxWidth: .infinity, maxHeight: .infinity)
            .onAppear { queue.load() }
    }

    private func filters(_ page: ReviewPage) -> some View {
        HStack {
            Picker(tr("Status"), selection: Binding(get: { queue.filter }, set: { queue.filter = $0; queue.load() })) {
                ForEach(["pending", "reviewed", "all"] + kinds, id: \.self) { key in Text(name(key)).tag(key) }
            }.labelsHidden().frame(width: 160)
            Picker(tr("Project"), selection: Binding(get: { queue.source }, set: { queue.source = $0; queue.load() })) {
                Text(tr("All projects")).tag(0)
                ForEach(page.sources, id: \.self) { n in Text(dashboard.project(n)).tag(n) }
            }.labelsHidden().frame(width: 218)
            Spacer()
            if !queue.notice.isEmpty {
                Label(queue.notice, systemImage: "checkmark.circle.fill").foregroundStyle(.teal)
            }
            Text("\(tr("Reviewed"))  \(page.classified)/\(page.total)").monospacedDigit().bold()
        }
    }

    private func rows(_ page: ReviewPage) -> some View {
        VStack(spacing: 6) {
            ScrollViewReader { reader in
                ScrollView {
                    LazyVStack(spacing: 4) {
                        ForEach(page.rows) { row in
                            Button { queue.select(row.id) } label: {
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(verbatim: row.displayTitle).font(.body.weight(.medium))
                                        .lineLimit(2).multilineTextAlignment(.leading)
                                        .frame(maxWidth: .infinity, alignment: .leading).privacySensitive()
                                    HStack {
                                        Text(dashboard.project(row.source)).lineLimit(1).truncationMode(.middle)
                                        Spacer()
                                        Text(name(row.label)).foregroundStyle(.secondary)
                                    }.font(.caption)
                                    Text(row.reference).font(.caption).foregroundStyle(.secondary)
                                }.padding(9).contentShape(Rectangle())
                                    .background(queue.current == row.id ? Color.accentColor.opacity(0.16) : .clear,
                                                in: RoundedRectangle(cornerRadius: 8))
                            }.buttonStyle(.plain).id(row.id)
                        }
                    }
                }.onChange(of: queue.current) { _, id in if let id { reader.scrollTo(id) } }
            }
            HStack {
                Button { queue.load(page.page - 1) } label: { Image(systemName: "chevron.left") }
                    .disabled(page.page == 0).help(tr("Previous page"))
                Spacer()
                Text("\(page.page * page.page_size + 1)–\(page.page * page.page_size + page.rows.count) / \(page.matches)")
                    .font(.caption.monospacedDigit())
                Spacer()
                Button { queue.load(page.page + 1) } label: { Image(systemName: "chevron.right") }
                    .disabled(!page.more).help(tr("Next page"))
            }
        }
    }

    private func evidence(_ row: Failure) -> some View {
        let text = row.detail?.message ?? ""
        return VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(verbatim: row.displayTitle).font(.headline).lineLimit(2)
                Spacer()
                Button(tr("View details")) { expanded = true }.disabled(row.detail == nil)
            }
            ScrollView {
                Text(verbatim: text.isEmpty ? tr("No error message in the available report.") : text)
                    .font(.system(.callout, design: .monospaced))
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }.id(row.id).padding(9).frame(minHeight: 70, maxHeight: .infinity)
                .background(Color.orange.opacity(0.08), in: RoundedRectangle(cornerRadius: 8))
        }.privacySensitive()
            .sheet(isPresented: $expanded) {
                VStack(alignment: .leading, spacing: 14) {
                    HStack {
                        Text(dashboard.project(row.source)).font(.headline)
                        Spacer()
                        Button(tr("Close")) { expanded = false }.keyboardShortcut(.cancelAction)
                    }
                    Text(row.reference).foregroundStyle(.secondary)
                    ScrollView {
                        VStack(alignment: .leading, spacing: 14) {
                            Text(verbatim: row.displayTitle).font(.title3.bold())
                            Divider()
                            Text(verbatim: text.isEmpty ? tr("No error message in the available report.") : text)
                                .font(.system(.body, design: .monospaced))
                        }.frame(maxWidth: .infinity, alignment: .leading)
                    }
                    Text(tr("Limited to 2,400 characters. Sensitive values may be masked."))
                        .font(.caption).foregroundStyle(.secondary)
                }.padding(22).frame(width: 660, height: 480).privacySensitive()
            }
    }

    private func details(_ row: Failure, _ page: ReviewPage) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(dashboard.project(row.source)).font(.title3.bold()).lineLimit(1)
                    .truncationMode(.middle).help(dashboard.project(row.source))
                Text(row.token).font(.callout.monospaced()).textSelection(.enabled).foregroundStyle(.secondary)
                Spacer()
                Text(name(row.label)).font(.headline).foregroundStyle(.teal)
            }
            Text("\(row.reference)   ·   \(row.outcome.uppercased())   ·   \(row.duration) ms")
            HStack {
                Text("\(tr("Failures for this test"))  \(row.occurrences)")
                Spacer()
                Text(row.retry == "pass" ? tr("Passed on retry") :
                    row.retry.map { "\(tr("Retry")) · \($0.uppercased())" } ?? tr("No retry recorded"))
                    .foregroundStyle(row.retry == "pass" ? Color.teal : Color.secondary)
            }.font(.callout)
            Divider()
            evidence(row)
            Text(tr("What caused this failure?")).font(.headline)
            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 8) {
                ForEach(kinds, id: \.self) { key in
                    Button { queue.draft = key } label: {
                        HStack {
                            Image(systemName: queue.draft == key ? "checkmark.circle.fill" : "circle")
                                .foregroundStyle(queue.draft == key ? Color.accentColor : .secondary)
                            VStack(alignment: .leading, spacing: 3) {
                                Text(name(key)).bold()
                                Text(tr(hints[key] ?? "")).font(.caption).foregroundStyle(.secondary).lineLimit(2)
                            }.frame(maxWidth: .infinity, alignment: .leading)
                        }.padding(10).frame(minHeight: 60).contentShape(Rectangle())
                            .background(queue.draft == key ? Color.accentColor.opacity(0.15) : Color.secondary.opacity(0.08),
                                        in: RoundedRectangle(cornerRadius: 8))
                    }.buttonStyle(.plain).accessibilityAddTraits(queue.draft == key ? .isSelected : [])
                }
            }
            Text(tr("Private excerpt on this Mac. Skip if unsure.")).font(.caption).foregroundStyle(.secondary)
            HStack {
                if row.label != "pending" {
                    Button(tr("Return to queue")) { queue.load(page.page, saving: "pending") }
                }
                Spacer()
                Button(tr("Skip")) { queue.skip() }.disabled(page.matches < 2)
                Button(tr("Save and next")) { if let choice = queue.draft { queue.load(page.page, saving: choice) } }
                    .buttonStyle(.borderedProminent).disabled(queue.draft == nil || queue.draft == row.label)
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}
