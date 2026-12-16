---
name: web-vitals-and-performance-profiler
description: "Measure Core Web Vitals (LCP, CLS, INP) and network waterfalls via CDP. Use when the user asks why a page is slow or needs CWV budgets enforced in CI."
category: architecture_and_analysis
version: "2.0.0"
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "Grafana k6 / Core Web Vitals INP-LCP-CLS (2026)"
last_verified: "2026-12-16"
freshness_ttl_days: 90
upstream_refs:
  - "https://web.dev/articles/vitals"
---
# Web Vitals & Performance Profiler Skill

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Measure Core Web Vitals (LCP, CLS, INP) and network waterfalls via CDP. Use when the user asks why a page is slow or needs CWV budgets enforced in CI.
- **Activation Scope:** Domain workflows for `04-performance-and-load` involving `web-vitals-and-performance-profiler`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT measure performance with browser DevTools open or under unconstrained CPU/network conditions.
- Do NOT report Web Vitals metrics from a single test execution; collect median values over multiple runs.
- Do NOT focus exclusively on page load; track runtime responsiveness and visual stability.
- **Sibling Skill Boundaries:**
  - backend-load-and-stress-patterns tests server saturation; web-vitals-and-performance-profiler measures client browser Core Web Vitals (LCP, FID/INP, CLS).

---

## 3. Ordered Execution Workflow

> **Target:** Detect user-experience bottlenecks, layout shifts, sluggish API responses, and render-blocking assets automatically during headless test execution.

---

### Core Principles

1. **Performance as an Assertion:**
   - Functional tests must double as non-functional guardrails. If a critical workflow takes > 10 seconds to load, it should fail performance budgets.
2. **Google Core Web Vitals & W3C Metrics:**
   - **LCP (Largest Contentful Paint):** Target $\le 2.5\text{s}$ (Good), $> 4.0\text{s}$ (Poor).
   - **CLS (Cumulative Layout Shift):** Target $\le 0.1$ (Good), $> 0.25$ (Poor).
   - **INP (Interaction to Next Paint):** Target $\le 200\text{ms}$ (Good), $> 500\text{ms}$ (Poor) — Official W3C/Google replacement for legacy FID.
   - **TTFB (Time to First Byte):** Target $\le 800\text{ms}$ (Good) via W3C Navigation Timing Level 2.
3. **Observation-Masked Telemetry:**
   - Never dump thousands of CDP trace lines into context. Only output calculated metric scores and flagged slow endpoints (> 1500ms).

---

### Standard Playwright Performance Measurement

### Pattern A: W3C Navigation Timing Level 2 (Modern Performance Audit)
<!-- classification: illustrative -->
```typescript
import { test, expect } from '@playwright/test';

test('audit navigation timing level 2 and ttfb on dashboard', async ({ page }) => {
  await page.goto('/dashboard');
  await page.waitForLoadState('domcontentloaded');

  // W3C Navigation Timing Level 2 Standard
  const navTiming = await page.evaluate(() => {
    const navEntries = performance.getEntriesByType('navigation') as PerformanceNavigationTiming[];
    if (!navEntries || navEntries.length === 0) return null;
    const nav = navEntries[0];
    return {
      ttfb: Math.round(nav.responseStart - nav.requestStart),
      domContentLoaded: Math.round(nav.domContentLoadedEventEnd - nav.startTime),
      loadComplete: Math.round(nav.loadEventEnd - nav.startTime),
      transferSize: nav.transferSize,
    };
  });

  expect(navTiming).not.toBeNull();
  console.log(`[W3C NAV2] TTFB: ${navTiming?.ttfb}ms | DOM Loaded: ${navTiming?.domContentLoaded}ms`);
  expect(navTiming!.ttfb).toBeLessThan(800); // W3C Good TTFB threshold
});
```

### Pattern B: Measuring Lab Interaction Latency (INP Proxy) via PerformanceObserver
<!-- classification: illustrative -->
```typescript
test('audit lab interaction latency (INP proxy) on button click', async ({ page, checkoutPage }) => {
  await checkoutPage.open();
  await page.waitForLoadState('domcontentloaded');

  // Inject W3C PerformanceObserver tracking observed event counts, interaction IDs, and max duration (null initially)
  await page.evaluate(() => {
    (window as any).__labInpState = {
      observedCount: 0,
      interactionIds: [] as number[],
      maxDuration: null as number | null,
    };
    const observer = new PerformanceObserver((list) => {
      const state = (window as any).__labInpState;
      for (const entry of list.getEntries() as any[]) {
        if (typeof entry.duration === 'number') {
          state.observedCount += 1;
          if (entry.interactionId) {
            state.interactionIds.push(entry.interactionId);
          }
          if (state.maxDuration === null || entry.duration > state.maxDuration) {
            state.maxDuration = entry.duration;
          }
        }
      }
    });
    observer.observe({ type: 'event', buffered: true, durationThreshold: 16 } as any);
  });

  // Perform realistic user interaction via Clean POM and wait boundedly for at least one observed event entry
  await checkoutPage.submitOrder();
  await page.waitForFunction(
    () => ((window as any).__labInpState?.observedCount ?? 0) > 0,
    { timeout: 3000 }
  ).catch(() => {});

  const inp = await page.evaluate(() => (window as any).__labInpState as {
    observedCount: number;
    interactionIds: number[];
    maxDuration: number | null;
  });

  // Fail closed: zero observed entries MUST NOT default to 0ms and pass
  if (!inp || inp.observedCount === 0 || inp.maxDuration === null) {
    throw new Error('UNMEASURED_INP: PerformanceObserver captured 0 interaction entries (fail-closed)');
  }

  expect(inp.observedCount).toBeGreaterThan(0);
  console.log(
    `[LAB INTERACTION LATENCY] maxDuration=${inp.maxDuration}ms | samples=${inp.observedCount} | interactions=${inp.interactionIds.length} | method=PerformanceObserver(event)`
  );
  expect(inp.maxDuration).toBeLessThan(200); // Lab interaction latency budget <= 200ms
});
```

### Pattern C: CDP Network Throttling & Fast 3G Simulation
<!-- classification: illustrative -->
```typescript
test('simulate fast 3g conditions and 4x cpu slowdown', async ({ page }) => {
  const client = await page.context().newCDPSession(page);

  // Emulate mobile network conditions (Fast 3G: 1.6 Mbps download, 750 kbps upload, 150ms latency)
  await client.send('Network.emulateNetworkConditions', {
    offline: false,
    latency: 150,
    downloadThroughput: (1.6 * 1024 * 1024) / 8,
    uploadThroughput: (750 * 1024) / 8,
  });

  // Emulate 4x CPU slowdown (budget mobile CPU emulation)
  await client.send('Emulation.setCPUThrottlingRate', { rate: 4 });

  await page.goto('/catalog');
  await page.waitForLoadState('domcontentloaded');
});
```

### Pattern D: Tracking Slow Network Endpoints
<!-- classification: illustrative -->
```typescript
test('detect slow backend microservices', async ({ page }) => {
  const slowRequests: { url: string; duration: number }[] = [];

  page.on('response', (response) => {
    const timing = response.timing();
    const duration = timing.responseEnd;
    if (duration > 2000) {
      slowRequests.push({ url: response.url(), duration });
    }
  });

  const apiLoaded = page.waitForResponse((resp) => resp.url().includes('/api/reports'));
  await page.goto('/reports');
  await apiLoaded;

  expect(slowRequests).toHaveLength(0); // Fail if any endpoint took > 2s
});
```

### 7-Question Empirical Benchmark Vetting Gate

Before reporting or acting on any performance delta (PR before/after, regression claim, or CWV improvement), verify all 7 checks with run evidence:
1. **Why not double (Limiter)?** Identify the bottleneck via profiler/trace (not a guessed cause) in an unmeasured profiling run.
2. **Was it tuned?** Compare production-equivalent builds, flags, caches, and throttling profiles on both sides.
3. **Did it break limits?** Sanity-check math against physical bandwidth/CPU limits; a result past physical limits measured a cache or no-op.
4. **Did it error?** Count non-2xx/failed assertions and verify output correctness (fast rejections skew latency).
5. **Does it reproduce?** Run at least 5 interleaved A/B iterations (`A, B, A, B...`) and report median + range.
6. **Does it matter?** Pair micro-timings with the end-to-end user path under realistic data size/concurrency.
7. **Did it even happen?** Confirm the measured work actually executed inside the timed region (no unawaited promises or discarded lazy results).

*Paired with [`backend-load-and-stress-patterns`](../backend-load-and-stress-patterns/SKILL.md) for backend load empirical vetting.*

### Attribution

7-Question Empirical Benchmark Vetting Gate adapted from Lauren Tan (`@poteto`) (`benchmark-checklist`, MIT License), rescoped for Core Web Vitals and CDP profiling in Synapse Hub.

---

Capture baseline and post-interaction heap snapshots after repeating the same navigation. Compare them with `tools/perf/heap_leak_analyzer.py` using `--t0` and `--t1`. Report retained growth and detached nodes alongside the Web Vitals measurements.

## 4. Verification Points & DoD

1. Performance measurements capture LCP, CLS, and lab interaction latency (INP proxy with `observedCount > 0`; fails closed with `UNMEASURED_INP` on zero entries).
2. Network and CPU throttling profiles simulate realistic target user conditions and report measurement method + sample count.
3. Performance telemetry logs specific DOM element culprits for LCP and CLS.

---

## 5. Handoff Protocol

- **Deliverables:** Core Web Vitals telemetry reports, CDP trace profiles, and performance remediation recommendations.
- **Next Subagent:** perf-engineer
- **Output Format:** CDP Core Web Vitals JSON (`LCP`, `CLS`, `INP`), slow-4G trace waterfalls, and JS heap leak deltas.
