#!/usr/bin/env node
// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
"use strict";

const crypto = require("node:crypto");

function readStdin() {
  return new Promise((resolve, reject) => {
    const chunks = [];
    process.stdin.on("data", (chunk) => chunks.push(chunk));
    process.stdin.on("end", () => resolve(Buffer.concat(chunks).toString("utf8")));
    process.stdin.on("error", reject);
  });
}

async function main() {
  const mode = process.argv[2] || "";
  if (mode === "keygen") {
    const { publicKey, privateKey } = crypto.generateKeyPairSync("ed25519", {
      publicKeyEncoding: { type: "spki", format: "pem" },
      privateKeyEncoding: { type: "pkcs8", format: "pem" },
    });
    process.stdout.write(JSON.stringify({ public_key_pem: publicKey, private_key_pem: privateKey }));
    return;
  }
  if (mode !== "sign" && mode !== "verify") {
    process.stderr.write(`Unsupported mode: ${mode}\n`);
    process.exitCode = 2;
    return;
  }
  const raw = await readStdin();
  const payload = JSON.parse(raw || "{}");
  if (mode === "sign") {
    const data = Buffer.from(String(payload.data_b64 || ""), "base64");
    const privPem = String(payload.private_key_pem || "");
    const sig = crypto.sign(null, data, privPem);
    process.stdout.write(JSON.stringify({ signature_b64: sig.toString("base64") }));
    return;
  }
  const data = Buffer.from(String(payload.data_b64 || ""), "base64");
  const pubPem = String(payload.public_key_pem || "");
  const sig = Buffer.from(String(payload.signature_b64 || ""), "base64");
  const valid = crypto.verify(null, data, pubPem, sig);
  process.stdout.write(JSON.stringify({ valid: Boolean(valid) }));
}

main().catch((err) => {
  process.stderr.write(`${err && err.message ? err.message : String(err)}\n`);
  process.exitCode = 2;
});
