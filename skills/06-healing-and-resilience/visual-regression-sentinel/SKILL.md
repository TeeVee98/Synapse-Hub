---
name: visual-regression-sentinel
description: "Run pixel and layout shift visual regression checks with anti-flake masking. Use when comparing screenshots for visual regressions with anti-flake masking."
category: verification_and_resilience
version: "2.0.0"
policies:
  network: localhost-only
  shell: workspace-sandbox
  filesystem: workspace-sandbox
baseline_version: "Pytest 9.x / Playwright 1.6x Deferred Retry & Clock API (2026)"
last_verified: "2026-12-16"
freshness_ttl_days: 90
upstream_refs:
  - "https://docs.pytest.org/en/stable/"
---
# Visual Regression Sentinel Skill

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Run pixel and layout shift visual regression checks with anti-flake masking. Use when comparing screenshots for visual regressions with anti-flake masking.
- **Activation Scope:** Domain workflows for `06-healing-and-resilience` involving `visual-regression-sentinel`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT capture visual baselines with dynamic animated content unpaused or dynamic timestamps visible.
- Do NOT use arbitrary pixel threshold tolerances without masking expected variable regions.
- Do NOT overwrite visual golden baselines without explicit human review and approval.
- **Sibling Skill Boundaries:**
  - wcag-audit-patterns tests accessibility; visual-regression-sentinel detects unexpected pixel drift and visual layout regressions.

---

## 3. Ordered Execution Workflow

> **Target:** Catch unintended UI rendering defects, CSS breakages, alignment shifts, and missing visual assets across viewports without manual visual inspection.

---

### Core Principles

1. **Anti-Flakiness Masking:**
   - Always mask dynamic elements (timers, timestamps, random avatars, ads, blinking carets) before capturing baselines.
2. **Perceptual Diffing over Strict Pixel Match:**
   - Use SSIM (Structural Similarity Index) or perceptual threshold (`threshold: 0.2`) to tolerate minor antialiasing discrepancies between GPU rendering pipelines.
3. **Deterministic Viewports:**
   - Standardize viewport dimensions (`1920x1080` for Desktop, `390x844` for Mobile) and disable animations (`animations: 'disabled'`).

---

### Visual Tolerance Units & Baseline Policy

Never conflate **per-pixel color sensitivity (`threshold`)** with **whole-image changed-pixel ratio (`maxDiffPixelRatio`)**:

| Parameter | Unit & Range | Meaning | Strict Component Baseline (Default DoD) | Masked Full-Page Baseline |
| :--- | :--- | :--- | :--- | :--- |
| `threshold` | Per-pixel YIQ color delta (`0.0` to `1.0`) | Maximum color difference before a single pixel is counted as changed (absorbs GPU antialiasing) | `0.1` | `0.2` |
| `maxDiffPixelRatio` | Fraction of total image pixels (`0.0` to `1.0`; `0.001` = `0.1%`, `0.02` = `2.0%`) | Maximum proportion of changed pixels allowed across the snapshot | `0.001` (`<= 0.1%`) | `0.005` (`<= 0.5%`; override up to `0.02` = `2.0%` ONLY with documented cross-OS font rationale) |
| `maxDiffPixels` | Integer pixel count (`>= 0`) | Absolute changed-pixel ceiling (preferred for small fixed widgets) | `<= 25` pixels | N/A (use `maxDiffPixelRatio`) |

#### Worked 1% Diff Image Verdict Example (`diffRatio = 0.01`, i.e., `1.0%` pixels changed)

- **Under Strict Component (`maxDiffPixelRatio: 0.001` / `0.1%`) or Standard Masked Full-Page (`0.005` / `0.5%`):** **FAIL** (`1.0% > 0.1%` and `1.0% > 0.5%`) — triggers Visual Failure Autopsy to inspect the `*-diff.png` bounding box.
- **Under Overly Permissive `maxDiffPixelRatio: 0.02` (`2.0%`):** **PASS** (`1.0% <= 2.0%`) — demonstrates why an uncalibrated `0.02` silently masks a 1% layout regression and must never be used as the default DoD threshold.

---

### Standard Playwright Visual Assertion Patterns

### Pattern A: Full-Page Screenshot with Dynamic Masking (Standard Full-Page Policy)
<!-- classification: illustrative -->
```typescript
await expect(page).toHaveScreenshot('landing-page.png', {
  fullPage: true,
  animations: 'disabled',
  mask: [
    page.locator('.dynamic-timestamp'),
    page.locator('.live-ticker-banner'),
    page.locator('[data-testid="unique-id-badge"]')
  ],
  threshold: 0.2,          // Per-pixel color antialiasing tolerance
  maxDiffPixelRatio: 0.005 // Standard full-page ceiling: 0.5% (1.0% diff fails)
});
```

### Pattern B: Component-Level Snapshot (Strict Default DoD Policy)
<!-- classification: illustrative -->
```typescript
// Isolate critical component to catch alignment/typography regressions <= 0.1%
const dataTable = page.locator('.custom-data-table');
await expect(dataTable).toHaveScreenshot('table-component-default.png', {
  animations: 'disabled',
  threshold: 0.1,          // Strict per-pixel color delta
  maxDiffPixelRatio: 0.001 // Strict 0.1% whole-component pixel ratio ceiling
});
```

### Pattern C: Color Mode / Responsive Variations
<!-- classification: illustrative -->
```typescript
// Test Dark Mode
await page.emulateMedia({ colorScheme: 'dark' });
await expect(page).toHaveScreenshot('dashboard-dark.png');
```

---

### Visual Failure Autopsy Protocol
When visual regression fails:
1. Review generated diff image: `*-diff.png`.
2. Determine if it is a **Real Regression** (CSS bug, broken layout) or **Intentional Redesign**.
3. If intentional redesign: update baseline snapshots via `npx playwright test --update-snapshots`.
4. If bug: file bug report with side-by-side artifact comparison.

---

### Assert on Extracted Data, Not on the Model's Claim

> *Borrowed and adapted from the Midscene.js prompting model (MIT license, web-infra-dev/midscene).*

When an AI/vision agent reports a step as "done", that claim is **not evidence**:

1. **Extract the visible state first** — pull structured data from what is
   actually rendered (accessibility tree text, OCR'd region, or `aiQuery`-style
   structured extraction), never the model's self-report.
2. **Assert on the extracted values** — pair every extraction with a real
   assertion (`expect(...)`/`verify...`) against the expected value; a vision
   model can read a screen, but only an assertion can *prove* it.
3. **Vision sees pixels, not DOM internals** — assertions on tab counts,
   network state, or hidden attributes are invisible to the model; assert on
   what is rendered.
4. **Only then run the visual diff** — feed the §3 autopsy protocol; a green
   extraction plus a clean diff is proven, everything else is owed.

---

Generate consistent masks for dynamic regions with `tools/design/smart_visual_masker.py` before capturing both images. Compare baseline and current canvas renders with `tools/design/visual_diff_canvas.py`. Check rendered layout and contrast separately with `tools/design/mechanical_ui_gate.py` so a mask cannot hide a layout regression.

## 4. Verification Points & DoD

1. Dynamic elements (spinners, timestamps, animations) masked before screenshot capture.
2. Visual diff score stays within the declared baseline policy (`maxDiffPixelRatio <= 0.001` [`0.1%`] for strict component snapshots, `<= 0.005` [`0.5%`] for masked full-page snapshots, with any higher override explicitly justified against cross-OS rendering drift).
3. Visual failure autopsy highlights exact pixel drift bounding box.

---

## 5. Handoff Protocol

- **Deliverables:** Visual snapshot baselines, diff highlight images, and visual regression autopsy report.
- **Next Subagent:** quality-gatekeeper
- **Output Format:** Playwright `toHaveScreenshot` diffs, anti-flake dynamic region masks, and pixel delta metrics.
