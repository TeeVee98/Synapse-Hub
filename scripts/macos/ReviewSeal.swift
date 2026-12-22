// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
import CryptoKit
import Foundation

// The network-denied importer sends only bounded excerpts over a private pipe.
let keyFile = FileManager.default.homeDirectoryForCurrentUser
    .appendingPathComponent(".local/share/m23s-collector/private/review.key")
do {
    let material = try Data(contentsOf: keyFile)
    guard material.count == 32 else { exit(2) }
    let key = SymmetricKey(data: material)
    let data = FileHandle.standardInput.readDataToEndOfFile()
    let input = try JSONDecoder().decode([String: String].self, from: data)
    var output: [String: Data] = [:]
    for (id, message) in input {
        let sealed = try AES.GCM.seal(Data(message.utf8), using: key, authenticating: Data(id.utf8))
        guard let combined = sealed.combined else { exit(2) }
        output[id] = combined
    }
    try FileHandle.standardOutput.write(contentsOf: JSONEncoder().encode(output))
} catch {
    exit(2)
}
