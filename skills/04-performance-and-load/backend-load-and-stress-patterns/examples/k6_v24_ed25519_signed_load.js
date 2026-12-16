// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
// Grafana k6 v2.4.0 example: WebCrypto Ed25519 request signing with SLA thresholds.

import http from 'k6/http';
import { check } from 'k6';
import encoding from 'k6/encoding';
import { crypto } from 'k6/experimental/webcrypto';

export const options = {
  vus: 10,
  duration: '30s',
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<500', 'p(99)<1000'],
  },
};

export default async function () {
  const keyPair = await crypto.subtle.generateKey(
    { name: 'Ed25519' },
    true,
    ['sign', 'verify']
  );

  const payload = JSON.stringify({ orderId: `ORD_${__VU}_${__ITER}`, amount: 100 });
  const encoded = new TextEncoder().encode(payload);

  const signatureBuf = await crypto.subtle.sign({ name: 'Ed25519' }, keyPair.privateKey, encoded);
  const isLocallyValid = await crypto.subtle.verify(
    { name: 'Ed25519' },
    keyPair.publicKey,
    signatureBuf,
    encoded
  );
  check(isLocallyValid, { 'ed25519 local signature verified': (ok) => ok === true });

  const targetUrl = __ENV.TARGET_URL || 'http://127.0.0.1:8080/api/webhooks/signed';
  const res = http.post(targetUrl, payload, {
    headers: {
      'Content-Type': 'application/json',
      'X-Signature-Ed25519': encoding.b64encode(signatureBuf),
    },
  });
  check(res, { 'signed webhook accepted (2xx)': (r) => r.status >= 200 && r.status < 300 });
}
