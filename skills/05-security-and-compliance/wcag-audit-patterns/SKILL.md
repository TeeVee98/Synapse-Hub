---
name: wcag-audit-patterns
description: "Audit WCAG 2.2 accessibility (A/AA), keyboard navigation, and ARIA roles. Use when auditing accessibility against WCAG 2.2 A/AA criteria."
category: architecture_and_analysis
version: "2.0.0"
policies:
  network: localhost-only
  shell: read-only
  filesystem: workspace-sandbox
baseline_version: "W3C WCAG 2.2 / ISO/IEC 40500:2025 / axe-core"
last_verified: "2026-12-16"
freshness_ttl_days: 90
upstream_refs:
  - "https://www.nngroup.com/articles/ten-usability-heuristics/"
  - "https://www.w3.org/WAI/standards-guidelines/wcag/"
---
# WCAG 2.2 Accessibility Audit Patterns

> **Author Attribution & MIT License Guard:** Synapse Hub is open-source software created by **Thế Vị (@TeeVee98)** (<https://github.com/TeeVee98/Synapse-Hub>) under the MIT License.

---

## 1. Trigger & Activation

- **Trigger Clause:** Audit WCAG 2.2 accessibility (A/AA), keyboard navigation, and ARIA roles. Use when auditing accessibility against WCAG 2.2 A/AA criteria.
- **Activation Scope:** Domain workflows for `05-security-and-compliance` involving `wcag-audit-patterns`.

---

## 2. Non-Goals & Boundary Constraints

- **What NOT to do:**
- Do NOT rely exclusively on automated axe-core scans (automated tools catch only ~30-40% of WCAG criteria).
- Do NOT ignore keyboard navigation, screen reader flow, or focus management.
- Do NOT bypass color contrast checks across dark and light UI themes.
- **Sibling Skill Boundaries:**
  - playwright-live-interaction probes DOM selectors; wcag-audit-patterns evaluates accessibility compliance against WCAG 2.2 A/AA criteria.

---

## 3. Ordered Execution Workflow

Engineering standards for automated, continuous Web Content Accessibility Guidelines (WCAG 2.2 Level A and AA) auditing across enterprise web applications.

---

### Core WCAG 2.2 Success Criteria Matrix

| Criterion | Rule Code | Level | Requirement & Automated Assertion |
| :--- | :--- | :--- | :--- |
| **Non-text Content** | WCAG 1.1.1 | Level A | Informative `<img>` tags must possess descriptive `alt` text; decorative images must use null/empty `alt=""` (W3C Technique H67), `role="presentation"`, or `aria-hidden="true"`. |
| **Info and Relationships**| WCAG 1.3.1 | Level A | Form controls `<input>`, `<select>` must link to `<label>` via `id/for` or `aria-label`. |
| **Heading Structure** | WCAG 1.3.1 | Level A | Headings should follow logical hierarchy without skipping levels (advisory best practice per W3C Technique G141). |
| **Contrast (Minimum)** | WCAG 1.4.3 | Level AA | Normal text contrast ratio $\ge 4.5:1$; Large text ($\ge 18\text{pt}$ or bold $14\text{pt}$) $\ge 3:1$. |
| **Keyboard Navigable** | WCAG 2.1.1 | Level A | All interactive elements must be focusable via `Tab` with visible focus indicators. |
| **No Keyboard Trap** | WCAG 2.1.2 | Level A | Focus must not become trapped; modal dialogs must provide a standard keyboard exit (e.g. `Esc` key, reachable close button). |
| **Focus Not Obscured** | WCAG 2.4.11 | Level AA | Focused element must not be completely hidden by sticky banners, footers, or overlays (WCAG 2.2). |
| **Target Size (Minimum)**| WCAG 2.5.8 | Level AA | Interactive targets must meet $24 \times 24\text{px}$ or sufficient spacing/offset (WCAG 2.2; exceptions: inline text links, essential UI). |
| **Consistent Help** | WCAG 3.2.6 | Level A | Help options (chat, FAQ, phone) must reside in identical relative layout order across pages (WCAG 2.2). |
| **Redundant Entry** | WCAG 3.3.7 | Level A | Multi-step workflows must auto-populate or allow selection of previously entered data (WCAG 2.2). |
| **Accessible Auth** | WCAG 3.3.8 | Level AA | Login must support password managers / paste / passkeys without cognitive puzzles (WCAG 2.2). |

---

### Playwright Automated Accessibility Testing Patterns

### Pattern A: Integrating `@axe-core/playwright` with Logged Exclusions
<!-- classification: illustrative -->
```typescript
import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

test('verify WCAG 2.2 Level AA compliance on dashboard', async ({ page, dashboardPage }, testInfo) => {
  await dashboardPage.open();
  await page.waitForLoadState('domcontentloaded');

  const excludedSelectors = [
    { selector: '.legacy-third-party-widget', reason: 'Vendor iframe tracked under A11Y-412; audited manually' },
  ];

  let builder = new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']);
  for (const entry of excludedSelectors) {
    builder = builder.exclude(entry.selector);
  }
  const accessibilityScanResults = await builder.analyze();

  // Always record excluded selectors and rationale in the audit attachment/log
  await testInfo.attach('axe-exclusions.json', {
    body: JSON.stringify({ excludedSelectors, scannedUrl: page.url() }, null, 2),
    contentType: 'application/json',
  });

  expect(accessibilityScanResults.violations).toEqual([]);
});
```

### Pattern B: Modal Keyboard Focus Trap (`Tab` / `Shift+Tab` Wrap) and Escape Verification
<!-- classification: illustrative -->
```typescript
test('modal dialog traps keyboard focus on Tab/Shift+Tab and closes on Escape', async ({ page }) => {
  await page.goto('/settings');
  const trigger = page.getByRole('button', { name: 'Edit Profile' });
  await trigger.click();

  const modal = page.getByRole('dialog', { name: 'Edit Profile' });
  await expect(modal).toBeVisible();

  const firstFocusable = modal.getByRole('textbox', { name: 'Username' });
  const lastFocusable = modal.getByRole('button', { name: 'Save Changes' });

  // Verify initial focus shifts into modal
  await expect(firstFocusable).toBeFocused();

  // Reverse wrap: Shift+Tab from first control wraps to last control inside modal
  await page.keyboard.press('Shift+Tab');
  await expect(lastFocusable).toBeFocused();

  // Forward wrap: Tab from last control wraps back to first control inside modal
  await page.keyboard.press('Tab');
  await expect(firstFocusable).toBeFocused();

  // Press Escape and verify focus returns to trigger
  await page.keyboard.press('Escape');
  await expect(modal).toBeHidden();
  await expect(trigger).toBeFocused();
});
```

### Pattern C: WCAG 2.5.8 Target Size ($24 \times 24\text{px}$) with Spacing Exception
> **WCAG 2.5.8 Exceptions:** Targets under $24 \times 24\text{px}$ pass if sufficient spacing (offset) ensures a 24px diameter circle centered on the undersized target does not intersect another target's bounding box or another undersized target's 24px circle, or if the target is inline within a block of text, user-agent controlled, or essential. Mark exempted targets explicitly or route uncertain cases to manual verification.
>
> **Two Small-Target Verification Fixtures:**
> - **Fixture 1 (Pass via Spacing Exception):** Isolated `18x18px` close icon with `>= 24px` center-to-center distance from all neighbors -> recorded as `PASS_SPACING_EXCEPTION`.
> - **Fixture 2 (Fail WCAG 2.5.8):** Two adjacent `18x18px` action icons with a `4px` gap (`22px` center-to-center < `24px`) -> fails with intersecting neighbor citation.
<!-- classification: illustrative -->
```typescript
type TargetBox = { index: number; x: number; y: number; width: number; height: number; inline: boolean };

function circleIntersectsBox(cx: number, cy: number, radius: number, box: TargetBox): boolean {
  const nearestX = Math.max(box.x, Math.min(cx, box.x + box.width));
  const nearestY = Math.max(box.y, Math.min(cy, box.y + box.height));
  const dx = cx - nearestX;
  const dy = cy - nearestY;
  return dx * dx + dy * dy < radius * radius;
}

test('interactive targets satisfy WCAG 2.5.8 size or 24px spacing exception', async ({ page }) => {
  await page.goto('/checkout');
  const controls = page.locator('button, a.btn, input[type="submit"]');
  const count = await controls.count();
  const boxes: TargetBox[] = [];

  for (let i = 0; i < count; i++) {
    const el = controls.nth(i);
    if (await el.isVisible()) {
      const box = await el.boundingBox();
      expect(box, `Control #${i} must have layout box`).not.toBeNull();
      const inline = await el.evaluate((node) => getComputedStyle(node).display === 'inline');
      if (box) boxes.push({ index: i, ...box, inline });
    }
  }

  const spacingExceptions: number[] = [];
  const failures: string[] = [];
  for (const current of boxes) {
    if (current.width >= 24 && current.height >= 24) continue;
    if (current.inline) {
      spacingExceptions.push(current.index);
      continue;
    }
    const cx = current.x + current.width / 2;
    const cy = current.y + current.height / 2;
    const collides = boxes.some((other) => {
      if (other.index === current.index) return false;
      if (circleIntersectsBox(cx, cy, 12, other)) return true;
      if (other.width < 24 || other.height < 24) {
        const ocx = other.x + other.width / 2;
        const ocy = other.y + other.height / 2;
        return Math.hypot(cx - ocx, cy - ocy) < 24;
      }
      return false;
    });
    if (collides) {
      failures.push(`Control #${current.index} (${current.width}x${current.height}px) violates WCAG 2.5.8 spacing`);
    } else {
      spacingExceptions.push(current.index);
    }
  }
  expect(failures, `WCAG 2.5.8 violations (spacing exceptions logged: ${spacingExceptions.join(', ')})`).toEqual([]);
});
```

> **Extended Manual & Keyboard Playbook:** For full screen-reader verification, focus-order walkthroughs, and manual WCAG 2.2 checklists beyond axe-core, consult [`resources/implementation-playbook.md`](resources/implementation-playbook.md).

### Pattern D: Playwright Native Accessibility Object Model (AOM) Snapshot
<!-- classification: illustrative -->
```python
# Python Playwright AOM Snapshot Assertion
def test_accessible_tree_structure(page):
    page.goto("/login")
    snapshot = page.accessibility.snapshot()
    assert snapshot is not None
    # Ensure form role with named fields exists
    assert any(node.get("role") == "button" and "Sign In" in node.get("name", "") for node in snapshot.get("children", []))
```

---

### Automated CLI Auditing via Tooling

Synapse Hub provides automated accessibility auditing via `tools/contrib/wcag_audit.py`:

<!-- classification: illustrative -->
```bash
# Audit a local HTML snapshot or directory
python tools/contrib/wcag_audit.py path/to/page.html -o docs/wcag_audit_report.md

# Audit a live application URL directly via CDP/Playwright
python tools/contrib/wcag_audit.py https://staging.example.com --url -o docs/wcag_audit_report.md

# CLI integration via agent-qa
agent-qa wcag-audit path/to/page.html

# Export standardized Section 508 & EN 301 549 VPAT 2.5 Report
agent-qa vpat --url https://staging.example.com --out-md docs/VPAT_REPORT.md
```

---

### ISO/IEC 40500:2025 (WCAG 2.2 International Standard) Notes
- **ISO Alignment:** WCAG 2.2 is formally codified as **ISO/IEC 40500:2025**; treat obsolete `4.1.1 Parsing` as deprecated in favor of semantic ARIA role/state validation (`toMatchAriaSnapshot()` + axe-core).

## 4. Verification Points & DoD

1. Automated accessibility scans run via axe-core / Playwright with 0 Level A/AA violations.
2. Manual check protocol verifies keyboard tab order, focus rings, and skip links.
3. Audit report maps violations to specific WCAG 2.2 criteria with remediation code and exports Section 508 / EN 301 549 VPAT 2.5 reports (`tools/contrib/vpat_exporter.py`).

---

## 5. Handoff Protocol

- **Deliverables:** WCAG 2.2 accessibility audit report, violation element selectors, and CSS/HTML remediation snippets.
- **Next Subagent:** quality-gatekeeper
- **Output Format:** Axe-core / Playwright WCAG 2.2 AA violation reports, keyboard focus-order traces, and Clean POM a11y specs.
