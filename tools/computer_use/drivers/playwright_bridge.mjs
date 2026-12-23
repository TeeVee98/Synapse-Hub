// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
// Author: Thế Vị (@TeeVee98) | MIT License
/**
 * Lightweight Node.js stdio JSON-RPC 2.0 bridge for Visible Live Playwright sessions.
 * Uses locally installed Playwright packages (zero pip py_playwright dependency).
 * Pauses cleanly on login, 2FA, and CAPTCHA screens without bypassing bot checks.
 */

import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);

function loadPlaywright() {
  const candidates = [];
  if (process.env.SYNAPSE_PLAYWRIGHT_PATH) {
    candidates.push(process.env.SYNAPSE_PLAYWRIGHT_PATH);
  }
  candidates.push(
    "playwright",
    "playwright-core",
    "@playwright/test",
    "/opt/homebrew/lib/node_modules/@playwright/test/node_modules/playwright",
    "/opt/homebrew/lib/node_modules/@playwright/mcp/node_modules/playwright",
    "/usr/local/lib/node_modules/@playwright/test/node_modules/playwright",
  );
  for (const modName of candidates) {
    try {
      const mod = require(modName);
      if (mod && mod.chromium) {
        return mod;
      }
    } catch {
      // Try next local candidate
    }
  }
  throw new Error(
    "No local Playwright installation found. Install @playwright/test or set SYNAPSE_PLAYWRIGHT_PATH.",
  );
}

function detectChallenge(url, text) {
  const haystack = `${url || ""} ${text || ""}`.toLowerCase();
  if (
    haystack.includes("captcha") ||
    haystack.includes("recaptcha") ||
    haystack.includes("hcaptcha") ||
    haystack.includes("turnstile") ||
    haystack.includes("verify you are human")
  ) {
    return "captcha";
  }
  if (
    haystack.includes("2fa") ||
    haystack.includes("one-time password") ||
    haystack.includes("otp code") ||
    haystack.includes("two-factor") ||
    haystack.includes("authenticator app")
  ) {
    return "2fa";
  }
  if (
    haystack.includes("/login") ||
    haystack.includes("/signin") ||
    haystack.includes("sign in to continue")
  ) {
    return "login";
  }
  return null;
}

const state = {
  browser: null,
  context: null,
  page: null,
  consoleErrors: [],
  networkErrors: [],
  helpersInjected: false,
};

async function handleLaunch(params) {
  const pw = loadPlaywright();
  const headless = Boolean(params.headless ?? false);
  const profileDir = params.profile_dir ? String(params.profile_dir) : "";
  const defaultHelpersPath = path.resolve(path.dirname(new URL(import.meta.url).pathname), "../../browser_helpers.js");
  const helpersPath = params.helpers_path ? String(params.helpers_path) : defaultHelpersPath;

  const launchOpts = { headless };
  let hasBundledChromium = false;
  try {
    hasBundledChromium = fs.existsSync(pw.chromium.executablePath());
  } catch {
    hasBundledChromium = false;
  }
  if (params.channel) {
    launchOpts.channel = String(params.channel);
  } else if (!hasBundledChromium) {
    launchOpts.channel = "chrome";
  }

  if (profileDir) {
    fs.mkdirSync(profileDir, { recursive: true });
    state.context = await pw.chromium.launchPersistentContext(profileDir, {
      ...launchOpts,
      viewport: { width: 1280, height: 800 },
    });
    state.page = state.context.pages()[0] || (await state.context.newPage());
  } else {
    state.browser = await pw.chromium.launch(launchOpts);
    state.context = await state.browser.newContext({
      viewport: { width: 1280, height: 800 },
    });
    state.page = await state.context.newPage();
  }

  state.consoleErrors = [];
  state.networkErrors = [];
  state.page.on("console", (msg) => {
    if (msg.type() === "error") {
      state.consoleErrors.push(msg.text().slice(0, 400));
    }
  });
  state.page.on("response", (resp) => {
    if (resp.status() >= 400) {
      state.networkErrors.push({
        status: resp.status(),
        url: resp.url().slice(0, 300),
      });
    }
  });

  if (helpersPath && fs.existsSync(helpersPath)) {
    const helperCode = fs.readFileSync(helpersPath, "utf-8");
    await state.context.addInitScript({ content: helperCode });
    state.helpersInjected = true;
  }

  if (params.start_url) {
    await state.page.goto(String(params.start_url), {
      waitUntil: "domcontentloaded",
      timeout: 15000,
    });
  }

  return {
    ok: true,
    headless,
    helpers_injected: state.helpersInjected,
    url: state.page.url(),
  };
}

async function handleObserve(params) {
  if (!state.page) {
    return { ok: false, error: "Browser not launched" };
  }
  const url = state.page.url();
  const title = await state.page.title();
  const text = await state.page.evaluate(() =>
    document.body ? document.body.innerText.slice(0, 4000) : "",
  );
  const challenge = detectChallenge(url, text);
  let aomNodes = [];
  let ariaSnapshot = "";
  try {
    const maxNodes = Number(params.max_nodes || 500);
    const rawAria = await state.page.locator("body").ariaSnapshot({ timeout: 3000 });
    if (typeof rawAria === "string") {
      ariaSnapshot = rawAria.slice(0, 8000);
      aomNodes = rawAria
        .split("\n")
        .map((line) => line.trim())
        .filter((line) => line.length > 0)
        .slice(0, maxNodes);
    }
  } catch {
    aomNodes = [];
    ariaSnapshot = "";
  }

  const maxRefs = Math.min(Number(params.max_nodes || 120), 120);
  let elements = [];
  try {
    elements = await state.page.evaluate((limit) => {
      const selector = [
        "a[href]",
        "button",
        "input",
        "textarea",
        "select",
        '[role="button"]',
        '[role="textbox"]',
        '[role="checkbox"]',
        '[role="link"]',
        '[role="menuitem"]',
        '[role="tab"]',
        '[contenteditable="true"]',
      ].join(",");
      document.querySelectorAll("[data-synapse-ref]").forEach((el) => {
        el.removeAttribute("data-synapse-ref");
      });
      const out = [];
      let idx = 0;
      for (const el of document.querySelectorAll(selector)) {
        if (idx >= limit) {
          break;
        }
        const rect = el.getBoundingClientRect();
        const style = window.getComputedStyle(el);
        if (
          rect.width <= 0 ||
          rect.height <= 0 ||
          style.visibility === "hidden" ||
          style.display === "none"
        ) {
          continue;
        }
        idx += 1;
        const refId = `e${idx}`;
        el.setAttribute("data-synapse-ref", refId);
        const tag = el.tagName.toLowerCase();
        const inputType = tag === "input" ? String(el.getAttribute("type") || "text").toLowerCase() : "";
        const isPassword = inputType === "password";
        const label = (
          el.getAttribute("aria-label") ||
          el.getAttribute("placeholder") ||
          el.textContent ||
          el.getAttribute("title") ||
          el.getAttribute("name") ||
          ""
        )
          .replace(/\s+/g, " ")
          .trim()
          .slice(0, 80);
        const val = isPassword
          ? "[REDACTED]"
          : tag === "input" || tag === "textarea" || tag === "select"
            ? String(el.value || "").slice(0, 60)
            : "";
        out.push({
          ref: `@${refId}`,
          tag,
          role: el.getAttribute("role") || inputType || tag,
          label,
          type: inputType,
          checked: inputType === "checkbox" || inputType === "radio" ? Boolean(el.checked) : null,
          value: val,
        });
      }
      return out;
    }, maxRefs);
  } catch {
    elements = [];
  }

  return {
    ok: true,
    status: challenge ? "needs_human" : "ready",
    url,
    title,
    text,
    elements,
    aria_snapshot: ariaSnapshot,
    aom_nodes: aomNodes,
    console_errors: state.consoleErrors.slice(-50),
    network_errors: state.networkErrors.slice(-50),
    challenge_detected: challenge,
  };
}

function resolveRefTarget(rawTarget) {
  const trimmed = String(rawTarget || "").trim();
  const refMatch = /^@?(e\d+)$/i.exec(trimmed);
  if (refMatch) {
    return `[data-synapse-ref="${refMatch[1].toLowerCase()}"]`;
  }
  return trimmed;
}

async function handleAct(params) {
  if (!state.page) {
    return { ok: false, error: "Browser not launched" };
  }
  const action = String(params.action || "").trim().toLowerCase();
  const rawTarget = String(params.target || "");
  const target = resolveRefTarget(rawTarget);
  const value = String(params.value || "");
  const screenshotDir = params.screenshot_dir ? String(params.screenshot_dir) : "";
  const captureShot = params.capture_screenshot !== false;
  let actionOk = true;
  let detail = "";

  if (action === "goto") {
    await state.page.goto(rawTarget || value, { waitUntil: "domcontentloaded", timeout: 15000 });
  } else if (action === "click") {
    await state.page.locator(target).first().click({ timeout: 8000 });
  } else if (action === "fill" || action === "type") {
    await state.page.locator(target).first().fill(value, { timeout: 8000 });
  } else if (action === "press") {
    await state.page.locator(target).first().press(value || "Enter", { timeout: 8000 });
  } else if (action === "check") {
    await state.page.locator(target).first().check({ timeout: 8000 });
  } else if (action === "uncheck") {
    await state.page.locator(target).first().uncheck({ timeout: 8000 });
  } else if (action === "select") {
    await state.page.locator(target).first().selectOption(value, { timeout: 8000 });
  } else if (action === "hover") {
    await state.page.locator(target).first().hover({ timeout: 8000 });
  } else if (action === "wait_for") {
    await state.page.locator(target).first().waitFor({ state: "visible", timeout: 8000 });
  } else if (action === "assert_text") {
    const needle = value || rawTarget;
    let haystack = "";
    if (value && rawTarget && rawTarget.toLowerCase() !== "body" && rawTarget.toLowerCase() !== "page") {
      try {
        haystack = await state.page.locator(target).first().innerText({ timeout: 5000 });
      } catch {
        haystack = "";
      }
    } else {
      haystack = await state.page.evaluate(() => (document.body ? document.body.innerText : ""));
    }
    actionOk = haystack.toLowerCase().includes(needle.toLowerCase());
    detail = actionOk ? `assert_text passed: '${needle}'` : `assert_text failed: '${needle}' not found`;
  } else if (action === "assert_url") {
    const needle = value || rawTarget;
    const currentUrl = state.page.url();
    actionOk = currentUrl.toLowerCase().includes(needle.toLowerCase());
    detail = actionOk ? `assert_url passed: '${needle}'` : `assert_url failed: '${needle}' not in '${currentUrl}'`;
  } else if (action !== "screenshot") {
    return { ok: false, error: `Unsupported action: ${action}` };
  }

  let screenshotPath = "";
  if (screenshotDir && (captureShot || !actionOk)) {
    fs.mkdirSync(screenshotDir, { recursive: true });
    screenshotPath = path.join(screenshotDir, `step-${Date.now()}.png`);
    await state.page.screenshot({ path: screenshotPath, fullPage: false });
  }
  return {
    ok: actionOk,
    url: state.page.url(),
    detail,
    screenshot_path: screenshotPath,
  };
}

async function handleClose() {
  if (state.context) {
    await state.context.close();
  }
  if (state.browser) {
    await state.browser.close();
  }
  state.context = null;
  state.browser = null;
  state.page = null;
  return { ok: true };
}

async function dispatch(msg) {
  const { id, method, params = {} } = msg;
  try {
    let result;
    if (method === "launch") {
      result = await handleLaunch(params);
    } else if (method === "observe") {
      result = await handleObserve(params);
    } else if (method === "act") {
      result = await handleAct(params);
    } else if (method === "close") {
      result = await handleClose();
    } else if (method === "ping") {
      result = { ok: true, bridge: "synapse_playwright_bridge" };
    } else {
      throw new Error(`Unknown method: ${method}`);
    }
    process.stdout.write(`${JSON.stringify({ jsonrpc: "2.0", id, result })}\n`);
  } catch (err) {
    process.stdout.write(
      `${JSON.stringify({
        jsonrpc: "2.0",
        id,
        error: { code: -32000, message: String(err && err.message ? err.message : err) },
      })}\n`,
    );
  }
}

const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
rl.on("line", (line) => {
  const trimmed = line.trim();
  if (!trimmed) {
    return;
  }
  let parsed;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return;
  }
  void dispatch(parsed);
});
