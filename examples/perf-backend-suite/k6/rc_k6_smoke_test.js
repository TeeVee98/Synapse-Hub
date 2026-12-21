// SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
// SPDX-License-Identifier: MIT

import crypto from 'k6/crypto';
import { check } from 'k6';
import http from 'k6/http';
import { options as smokeOptions } from './k6_smoke_test.js';

if (!__ENV.BASE_URL || !__ENV.GITHUB_SHA || !__ENV.GITHUB_RUN_ID || !__ENV.GITHUB_RUN_ATTEMPT) {
  throw new Error('Missing release context or performance target');
}

const target = __ENV.BASE_URL.trim().replace(/\/+$/, '');
if (!/^https?:\/\/[^\s/?#@]+(?:\/[^?#\s]*)?$/.test(target)) {
  throw new Error('Invalid staging API base URL');
}

export const options = {
  thresholds: { ...smokeOptions.thresholds, dropped_iterations: ['count==0'] },
  scenarios: {
    smoke: {
      executor: 'constant-arrival-rate', rate: 5, timeUnit: '1s',
      duration: smokeOptions.duration, preAllocatedVUs: smokeOptions.vus, maxVUs: smokeOptions.vus,
    },
  },
  maxRedirects: 0,
  summaryTrendStats: ['p(95)', 'p(99)'],
};

export default function () {
  const response = http.get(`${target}/api/v1/Books`, {
    headers: { Accept: 'application/json' },
    tags: { name: 'GET /api/v1/Books (RC)' },
  });
  check(response, {
    'staging endpoint returned HTTP 200 without redirection': (res) => res.status === 200,
    'books response contains a JSON payload': (res) => Boolean(res.body) && res.json() !== null,
  });
}

function assertLiveSamples(report) {
  if (!Number.isInteger(report.requests) || report.requests <= 0 || report.checks !== 2 * report.requests) {
    throw new Error('Every HTTP request needs both status and response-body checks');
  }
}

export function handleSummary(data) {
  const source = [__ENV.GITHUB_SHA, __ENV.GITHUB_RUN_ID, __ENV.GITHUB_RUN_ATTEMPT,
    'perf-sla-sentinel', 'staging', target].join('|');
  const metrics = data.metrics;
  const checks = metrics.checks.values;
  const duration = metrics.http_req_duration.values;
  const report = {
    binding: crypto.sha256(source, 'hex'),
    requests: metrics.http_reqs.values.count,
    checks: checks.passes + checks.fails,
    failures: metrics.http_req_failed.values.passes + checks.fails,
    p95: duration['p(95)'],
    p99: duration['p(99)'],
  };
  assertLiveSamples(report);
  return { 'reports/rc_k6.json': JSON.stringify(report) };
}
