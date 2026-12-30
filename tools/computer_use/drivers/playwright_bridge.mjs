// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
// Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
// Author: Thế Vị (@TeeVee98) | MIT License
/**
 * Lightweight Node.js stdio JSON-RPC 2.0 bridge for Visible Live Playwright sessions.
 * Uses locally installed Playwright packages (zero pip py_playwright dependency).
 * Pauses cleanly on login, 2FA, and CAPTCHA screens without bypassing bot checks.
 */

import { randomUUID } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import readline from "node:readline";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);

function isValidPlaywrightPackage(dir) {
  if (!dir || typeof dir !== "string") return false;
  try {
    if (!fs.existsSync(dir) || !fs.statSync(dir).isDirectory()) return false;
    return (
      fs.existsSync(path.join(dir, "package.json")) ||
      fs.existsSync(path.join(dir, "index.js"))
    );
  } catch {
    return false;
  }
}

function collectSitePackages(rootDir) {
  const results = [];
  if (!rootDir) return results;
  try {
    if (!fs.existsSync(rootDir)) return results;
    const directCandidates = [
      path.join(rootDir, "Lib", "site-packages"),
      path.join(rootDir, "site-packages"),
      path.join(rootDir, "lib", "python", "site-packages"),
    ];
    for (const candidate of directCandidates) {
      if (fs.existsSync(candidate)) results.push(candidate);
    }
    const libDir = path.join(rootDir, "lib");
    if (fs.existsSync(libDir) && fs.statSync(libDir).isDirectory()) {
      for (const entry of fs.readdirSync(libDir)) {
        if (!entry.toLowerCase().startsWith("python")) continue;
        for (const pkgDir of ["site-packages", "dist-packages"]) {
          const sp = path.join(libDir, entry, pkgDir);
          if (fs.existsSync(sp)) results.push(sp);
        }
      }
    }
  } catch {
    // Ignore inaccessible directories during fallback discovery.
  }
  return results;
}

function collectVersionedSubdirs(baseDir, prefix = "") {
  const dirs = [];
  if (!baseDir) return dirs;
  try {
    if (!fs.existsSync(baseDir) || !fs.statSync(baseDir).isDirectory()) return dirs;
    for (const entry of fs.readdirSync(baseDir)) {
      if (prefix && !entry.startsWith(prefix)) continue;
      const full = path.join(baseDir, entry);
      if (fs.statSync(full).isDirectory()) dirs.push(full);
    }
  } catch {
    // Ignore inaccessible user Python directories.
  }
  return dirs;
}

function discoverPythonPlaywrightCandidates() {
  const seen = new Set();
  const candidates = [];
  const addPkg = pkgDir => {
    if (!pkgDir) return;
    const resolved = path.resolve(pkgDir);
    if (!seen.has(resolved) && isValidPlaywrightPackage(resolved)) {
      seen.add(resolved);
      candidates.push(resolved);
    }
  };

  if (process.env.SYNAPSE_PYTHON_PLAYWRIGHT_PATH) {
    addPkg(process.env.SYNAPSE_PYTHON_PLAYWRIGHT_PATH);
  }

  const pyRoots = [];
  for (const envRoot of [process.env.VIRTUAL_ENV, process.env.CONDA_PREFIX]) {
    if (envRoot) pyRoots.push(envRoot);
  }
  for (const entry of (process.env.PATH || "").split(path.delimiter)) {
    if (!entry) continue;
    pyRoots.push(entry, path.dirname(entry));
  }

  const home = os.homedir();
  if (process.platform === "win32") {
    if (process.env.LOCALAPPDATA) {
      pyRoots.push(...collectVersionedSubdirs(path.join(process.env.LOCALAPPDATA, "Programs", "Python"), "Python"));
    }
    if (process.env.APPDATA) {
      pyRoots.push(...collectVersionedSubdirs(path.join(process.env.APPDATA, "Python"), "Python"));
    }
  } else if (process.platform === "darwin") {
    pyRoots.push(...collectVersionedSubdirs(path.join(home, "Library", "Python")));
  } else {
    pyRoots.push(path.join(home, ".local"));
  }

  const visitedRoots = new Set();
  for (const root of pyRoots) {
    const resolvedRoot = path.resolve(root);
    if (visitedRoots.has(resolvedRoot)) continue;
    visitedRoots.add(resolvedRoot);
    for (const sp of collectSitePackages(resolvedRoot)) {
      addPkg(path.join(sp, "playwright", "driver", "package"));
    }
  }
  return candidates;
}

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
  // Resolve npm global packages for Node distributions on Windows, Linux and macOS.
  const nodeDir = path.dirname(process.execPath);
  const roots = [path.resolve(nodeDir, "../lib/node_modules"), path.join(nodeDir, "node_modules")];
  if (process.platform === "win32" && process.env.APPDATA) {
    roots.push(path.join(process.env.APPDATA, "npm", "node_modules"));
  }
  for (const root of roots) {
    candidates.push(path.join(root, "playwright"), path.join(root, "@playwright", "test"));
  }
  candidates.push(...discoverPythonPlaywrightCandidates());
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
    "No local Playwright installation found. Install @playwright/test, Python playwright, or set SYNAPSE_PLAYWRIGHT_PATH.",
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

function validateStorageStatePath(raw) {
  if (raw === undefined || raw === null || raw === "") return null;
  requireInput(typeof raw === "string" && raw.trim() && !raw.includes("\0"), "Invalid storage_state path");
  const resolved = path.resolve(raw.trim());
  let stat;
  try {
    stat = fs.statSync(resolved);
  } catch {
    throw new InputError("storage_state file not found");
  }
  requireInput(stat.isFile(), "storage_state path must be a regular file");
  let parsed;
  try {
    parsed = JSON.parse(fs.readFileSync(resolved, "utf-8"));
  } catch {
    throw new InputError("Invalid storage_state JSON");
  }
  requireInput(parsed && typeof parsed === "object" && !Array.isArray(parsed), "storage_state JSON must be an object");
  requireInput(!Object.hasOwn(parsed, "cookies") || Array.isArray(parsed.cookies), "storage_state cookies must be an array");
  requireInput(!Object.hasOwn(parsed, "origins") || Array.isArray(parsed.origins), "storage_state origins must be an array");
  return resolved;
}

async function handleLaunch(params) {
  const pw = loadPlaywright();
  const headless = Boolean(params.headless ?? false);
  const profileDir = params.profile_dir ? String(params.profile_dir) : "";
  const storageStatePath = validateStorageStatePath(params.storage_state);
  requireInput(!(profileDir && storageStatePath), "Cannot combine profile_dir and storage_state");
  if (params.evidence_dir) fs.mkdirSync(params.evidence_dir, { recursive: true, mode: 0o700 });
  const defaultHelpersPath = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../browser_helpers.js");
  const helpersPath = params.helpers_path ? String(params.helpers_path) : defaultHelpersPath;

  const launchOpts = { headless };
  let hasBundledChromium = false;
  try {
    hasBundledChromium = fs.existsSync(pw.chromium.executablePath());
  } catch {
    hasBundledChromium = false;
  }
  if (params.executable_path) {
    launchOpts.executablePath = params.executable_path;
  } else if (params.channel) {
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
    const contextOpts = { viewport: { width: 1280, height: 800 } };
    if (storageStatePath) {
      contextOpts.storageState = storageStatePath;
    }
    state.context = await state.browser.newContext(contextOpts);
    state.page = await state.context.newPage();
  }

  setupContext(params);
  if (params.record_trace === true) {
    state.tracePath = params.trace_path || path.join(state.evidence, "trace.zip");
    await state.context.tracing.start({ snapshots: false, screenshots: false, sources: false });
  }

  if (helpersPath && fs.existsSync(helpersPath)) {
    const helperCode = fs.readFileSync(helpersPath, "utf-8");
    await state.context.addInitScript({ content: helperCode });
    state.helpersInjected = true;
  }

  if (params.start_url) {
    const targetUrl = webURL(params.start_url);
    try {
      await state.page.goto(targetUrl, {
        waitUntil: "domcontentloaded",
        timeout: 15000,
      });
    } catch (err) {
      const msg = String(err?.message || err || "");
      const isTimeout = err?.name === "TimeoutError" || /timeout/i.test(msg);
      throw new InputError(
        isTimeout
          ? "NAVIGATION_TIMEOUT: Navigation timed out"
          : "NAVIGATION_FAILED: Target URL could not be reached",
      );
    }
  }

  const { challenge } = await inspect(true);
  return {
    ok: true,
    status: challenge ? "needs_human" : "ready",
    challenge_detected: challenge,
    headless,
    storage_state_loaded: Boolean(storageStatePath),
    helpers_injected: state.helpersInjected,
    url: safeURL(state.page.url()),
  };
}

async function handleSaveStorageState(params) {
  requireInput(state.context, "Browser not launched");
  const rawPath = params?.path;
  requireInput(typeof rawPath === "string" && rawPath.trim() && !rawPath.includes("\0"), "Invalid storage_state path");
  const outPath = path.resolve(rawPath.trim());
  if (fs.existsSync(outPath) && fs.statSync(outPath).isDirectory()) {
    throw new InputError("storage_state path must not be a directory");
  }
  fs.mkdirSync(path.dirname(outPath), { recursive: true, mode: 0o700 });
  const saved = await state.context.storageState({ path: outPath });
  return {
    ok: true,
    cookies_count: Array.isArray(saved?.cookies) ? saved.cookies.length : 0,
    origins_count: Array.isArray(saved?.origins) ? saved.origins.length : 0,
  };
}

class InputError extends Error {}

function requireInput(valid, reason) {
  if (!valid) throw new InputError(reason);
}

function webURL(raw) {
  const u = new URL(raw);
  requireInput(["http:", "https:"].includes(u.protocol) && !u.username && !u.password, "Invalid web URL");
  return u.href;
}

function safeURL(raw) {
  const u = new URL(raw);
  if (u.protocol === "about:") return "about:blank";
  if (!["http:", "https:"].includes(u.protocol)) return "[REDACTED]";
  return u.origin + u.pathname + (/^#\/[\w/-]*$/.test(u.hash) ? u.hash : "");
}

function safeText(raw) {
  return /password|authorization|bearer\s|cookie|secret|token|api[-_ ]?key|otp\s*[:=]/i.test(raw)
    ? "[REDACTED]" : raw.slice(0, 400);
}

function remember(list, item) {
  list.push(item);
  if (list.length > 100) list.shift();
}

function tabs() {
  return state.context.pages().map((page, index) => ({
    index, active: page === state.page, url: safeURL(page.url()),
  }));
}

async function saveDownload(download) {
  requireInput(state.evidence, "Missing evidence directory");
  const folder = path.join(state.evidence, "downloads");
  fs.mkdirSync(folder, { recursive: true, mode: 0o700 });
  requireInput(fs.realpathSync(folder) === folder, "Unsafe download directory");
  const name = path.basename(download.suggestedFilename()).replace(/[^\w. -]/g, "_").slice(-120);
  const dest = path.join(folder, randomUUID() + "-" + name);
  await download.saveAs(dest);
  remember(state.downloads, { suggestedFilename: name, path: dest });
}

function watchPage(page) {
  page.on("console", msg => {
    if (msg.type() === "error") remember(state.consoleErrors, safeText(msg.text()));
  });
  page.on("dialog", async dialog => {
    const choice = state.dialogPlan.get(page);
    state.dialogPlan.delete(page);
    remember(state.dialogs, { type: dialog.type(), message: safeText(dialog.message()),
      action: choice?.action || "dismiss" });
    try {
      if (choice?.action === "accept") await dialog.accept(choice.text);
      else await dialog.dismiss();
    } catch {
      state.eventError = "Dialog handling failed";
    }
  });
  page.on("download", download => {
    const task = saveDownload(download).catch(() => {
      state.eventError = "Download failed";
    }).finally(() => state.pending.delete(task));
    state.pending.add(task);
  });
}

function setupContext(params) {
  state.evidence = params.evidence_dir ? fs.realpathSync(params.evidence_dir) : null;
  state.dialogPlan = new WeakMap();
  state.refs = new Map();
  state.pending = new Set();
  state.eventError = "";
  state.network = [];
  state.consoleErrors = [];
  state.networkErrors = [];
  state.downloads = [];
  state.dialogs = [];
  const requests = new WeakMap();
  state.context.on("request", request => {
    const row = { method: request.method(), url: safeURL(request.url()), status: null, duration_ms: null };
    requests.set(request, { row, start: performance.now() });
    remember(state.network, row);
  });
  state.context.on("response", response => {
    const item = requests.get(response.request());
    if (!item) return;
    item.row.status = response.status();
    item.row.duration_ms = Math.round(performance.now() - item.start);
    if (item.row.status >= 400) remember(state.networkErrors, item.row);
  });
  state.context.on("page", watchPage);
  for (const page of state.context.pages()) watchPage(page);
}

async function stopTrace() {
  requireInput(state.tracePath, "Tracing is disabled");
  await state.context.tracing.stop({ path: state.tracePath });
  state.tracePath = null;
  return { ok: true };
}

// Runs in the browser. Never read a password or authentication field's value.
function inspectFrame({ limit, prefix, probe }) {
  const text = document.body?.innerText.slice(0, 4000) || "";
  const elements = [];
  let auth = false;
  const selector = 'a[href],button,input,textarea,select,[role],[contenteditable=true],[draggable=true]';
  function walk(root) {
    for (const el of root.querySelectorAll("*")) {
      if (el.shadowRoot) walk(el.shadowRoot);
      if (!el.matches(selector)) continue;
      const tag = el.localName;
      const type = tag === "input" ? el.type : "";
      const sensitive = type === "password" || /password|one-time-code|otp|secret|token|api.key|cc-number/i
        .test([el.autocomplete, el.name, el.id, el.placeholder].join(" "));
      if (!probe) el.removeAttribute("data-synapse-ref");
      if (!sensitive && (probe || elements.length >= limit)) continue;
      const rect = el.getBoundingClientRect();
      if (!rect.width || !rect.height || getComputedStyle(el).visibility === "hidden") continue;
      if (sensitive) auth = true;
      if (probe || elements.length >= limit) continue;
      const ref = prefix + "e" + (elements.length + 1);
      el.setAttribute("data-synapse-ref", ref);
      const label = (el.getAttribute("aria-label") || el.labels?.[0]?.innerText || el.placeholder ||
        el.innerText || el.title || el.name || "").trim().replace(/\s+/g, " ").slice(0, 120);
      const role = el.getAttribute("role") || ({ a: "link", select: "combobox", textarea: "textbox",
        input: ["checkbox", "radio", "button"].includes(type) ? type : "textbox" })[tag] || tag;
      const candidates = [];
      for (const attr of ["data-testid", "id", "name", "aria-label", "placeholder", "title"]) {
        const v = el.getAttribute(attr);
        if (v) candidates.push(tag + "[" + attr + '="' + CSS.escape(v) + '"]');
      }
      if (el.innerText && tag !== "select" && el.innerText.length <= 200) candidates.push(tag + ":text-is(" + JSON.stringify(el.innerText.trim()) + ")");
      candidates.push(tag);
      elements.push({ ref: "@" + ref, tag, type, role, label, candidates,
        test_id: el.getAttribute("data-testid") || "", placeholder: el.placeholder || "",
        checked: ["checkbox", "radio"].includes(type) ? el.checked : null,
        value: sensitive ? "[REDACTED]" : String(el.value || "").slice(0, 60) });
    }
  }
  walk(document);
  return { elements, text, auth };
}

async function inspect(probe, limit = 0) {
  const elements = [];
  let challenge = null;
  let text = "";
  if (!probe) state.refs.clear();
  for (const [index, frame] of state.page.frames().entries()) {
    const data = await frame.evaluate(inspectFrame, {
      limit: limit - elements.length, prefix: index ? "f" + index + ":" : "", probe,
    });
    challenge ||= detectChallenge(frame.url(), data.text) || (data.auth ? "login" : null);
    if (!index) text = data.text;
    for (const { candidates, ...element } of data.elements) {
      state.refs.set(element.ref, { frame, candidates, element });
      elements.push(element);
    }
  }
  return { elements, challenge, text };
}

async function handleObserve(params) {
  requireInput(state.page, "Browser not launched");
  const limit = Math.min(120, Math.max(0, Number(params.max_nodes ?? 120)));
  const { elements, challenge, text } = await inspect(false, limit);
  const aria = challenge ? "" : await state.page.locator("body").ariaSnapshot({ timeout: 3000 });
  await Promise.all(state.pending);
  return { ok: !state.eventError, error: state.eventError || undefined,
    status: challenge ? "needs_human" : "ready", challenge_detected: challenge,
    url: safeURL(state.page.url()), title: await state.page.title(), elements,
    text: challenge ? "" : text, aria_snapshot: aria.slice(0, 8000),
    aom_nodes: aria.split("\n").map(s => s.trim()).filter(Boolean).slice(0, limit),
    console_errors: state.consoleErrors.slice(-50), network_errors: state.networkErrors.slice(-50),
    network: state.network, dialogs: state.dialogs, tabs: tabs(), downloads: state.downloads };
}

async function resolveRefTarget(raw, metadata, key = "locator") {
  const ref = /^@?(?:f\d+:)?e\d+$/i.test(raw) ? "@" + raw.replace(/^@/, "").toLowerCase() : "";
  if (!ref) {
    requireInput(raw && !raw.startsWith("@") && !raw.includes("data-synapse-ref"), "Invalid target");
    return state.page.locator(raw).first();
  }
  const item = state.refs.get(ref);
  requireInput(item && !item.frame.isDetached() && item.frame.page() === state.page, "Stale element reference");
  const loc = item.frame.locator('[data-synapse-ref="' + ref.slice(1) + '"]');
  requireInput(await loc.count() === 1, "Stale or ambiguous reference");
  const connected = await loc.evaluate(el => Boolean(el && el.isConnected));
  requireInput(connected, "Detached element reference");
  const visible = await loc.isVisible();
  requireInput(visible, "Hidden element reference");
  const enabled = await loc.isEnabled();
  requireInput(enabled, "Disabled element reference");
  const frames = [];
  for (let frame = item.frame; frame.parentFrame(); frame = frame.parentFrame()) {
    const owner = await frame.frameElement();
    const selector = await owner.evaluate(el => {
      for (const name of ["data-testid", "id", "name", "title", "src"]) {
        const v = el.getAttribute(name);
        if (v && !v.includes("?")) return el.localName + "[" + name + '="' + CSS.escape(v) + '"]';
      }
      return el.localName;
    });
    requireInput(await frame.parentFrame().locator(selector).count() === 1, "Ambiguous frame locator");
    frames.unshift(selector);
    await owner.dispose();
  }
  let selector = "";
  for (const candidate of item.candidates) {
    const fallback = item.frame.locator(candidate);
    if (await fallback.count() === 1 && await fallback.and(loc).count() === 1) {
      selector = candidate;
      break;
    }
  }
  const { test_id, role, label, placeholder } = item.element;
  metadata[key] = { selector, frames, test_id, role, label, placeholder };
  return loc;
}

function upload(raw) {
  const root = path.join(fs.realpathSync("."), "uploads");
  requireInput(raw && !path.isAbsolute(raw) && !raw.split(/[\\/]/).includes("..") &&
    !raw.includes("\\") && !raw.includes(":"), "Invalid upload path");
  const file = path.resolve(root, raw.replace(/^uploads\//, ""));
  requireInput(file.startsWith(root + path.sep) && fs.realpathSync(file) === file &&
    fs.statSync(file).isFile() && fs.statSync(file).nlink === 1, "Upload outside workspace/uploads");
  return file;
}

function pair(raw) {
  requireInput(/^-?\d+,\s*-?\d+$/.test(raw), "Expected numeric pair");
  const numbers = raw.split(",").map(Number);
  requireInput(numbers.every(n => Math.abs(n) <= 100000), "Pair out of bounds");
  return numbers;
}

async function checkNetwork(target, value) {
  const match = /^([A-Z]+) (\S+)$/.exec(target);
  requireInput(match && /^[1-5]\d\d$/.test(value), "Expected METHOD URL and status");
  const matches = row => row.method === match[1] && row.url.includes(match[2]) && row.status === Number(value);
  if (state.network.some(matches)) return true;
  const pending = state.context.waitForEvent("response", { timeout: 3000, predicate: r =>
    matches({ method: r.request().method(), url: safeURL(r.url()), status: r.status() }) });
  try {
    await pending;
    return true;
  } catch (err) {
    if (err.name === "TimeoutError") return false;
    throw err;
  }
}

async function handleAct(params) {
  requireInput(state.page, "Browser not launched");
  const action = String(params.action || "").trim().toLowerCase();
  const raw = String(params.target ?? "").trim();
  const value = String(params.value ?? "");
  const arg = value || raw;
  const metadata = {};
  const locator = (target = raw) => resolveRefTarget(target, metadata);
  const opts = { timeout: 8000 };
  const paused = { ok: false, status: "needs_human", error: "Human intervention required" };
  const before = await inspect(true);
  if (before.challenge) return { ...paused, challenge_detected: before.challenge, performed: false };
  let ok = true;
  switch (action) {
    case "goto":
      await state.page.goto(webURL(raw || value), { waitUntil: "domcontentloaded", timeout: 15000 });
      break;
    case "click": case "check": case "uncheck": case "hover":
      await (await locator())[action](opts);
      break;
    case "fill": case "type":
      await (await locator()).fill(value, opts);
      break;
    case "press":
      await (await locator()).press(value || "Enter", opts);
      break;
    case "select":
      await (await locator()).selectOption(value, opts);
      break;
    case "wait_for":
      await (await locator()).waitFor({ state: "visible", ...opts });
      break;
    case "upload_file":
      await (await locator()).setInputFiles(upload(value), opts);
      break;
    case "drag_drop":
      await (await locator()).dragTo(await resolveRefTarget(value, metadata, "destination"), opts);
      break;
    case "scroll":
      if (arg === "into_view") await (await locator()).scrollIntoViewIfNeeded(opts);
      else if (arg === "top" || arg === "bottom")
        await state.page.evaluate(bottom => window.scrollTo(0, bottom ? document.documentElement.scrollHeight : 0), arg === "bottom");
      else await state.page.mouse.wheel(...pair(arg));
      break;
    case "dialog":
      requireInput(["accept", "dismiss"].includes(raw), "Expected accept or dismiss");
      state.dialogPlan.set(state.page, { action: raw, text: value });
      break;
    case "tab_list": break;
    case "tab_new":
      if (arg) webURL(arg);
      state.page = await state.context.newPage();
      if (arg) await state.page.goto(arg, { waitUntil: "domcontentloaded", timeout: 15000 });
      break;
    case "tab_switch": case "tab_close": {
      const pages = state.context.pages();
      const page = arg === "" && action === "tab_close" ? state.page : /^\d+$/.test(arg) && pages[Number(arg)];
      requireInput(page && (action !== "tab_close" || pages.length > 1), "Invalid tab");
      if (action === "tab_switch") state.page = page;
      else {
        await page.close();
        if (page === state.page) state.page = state.context.pages()[0];
      }
      await state.page.bringToFront();
      break;
    }
    case "viewport": {
      const [width, height] = pair(arg);
      requireInput(width > 0 && height > 0 && Math.max(width, height) <= 8192, "Invalid viewport");
      await state.page.setViewportSize({ width, height });
      break;
    }
    case "emulate_media":
      requireInput(["light", "dark"].includes(arg), "Invalid color scheme");
      await state.page.emulateMedia({ colorScheme: arg });
      break;
    case "mock_route": {
      const mock = JSON.parse(value);
      requireInput(raw && Number.isInteger(mock?.status) && mock.status >= 200 && mock.status <= 599 &&
        Object.hasOwn(mock, "body"), "Invalid route mock");
      await state.context.route(raw, route => route.fulfill({ status: mock.status, json: mock.body }));
      break;
    }
    case "assert_network": ok = await checkNetwork(raw, value); break;
    case "assert_text": {
      requireInput(arg, "Empty text assertion");
      const loc = await locator(!value || !raw || raw === "page" ? "body" : raw);
      await loc.filter({ hasText: arg }).waitFor({ state: "attached", timeout: 5000 });
      ok = (await loc.innerText(opts)).toLowerCase().includes(arg.toLowerCase());
      break;
    }
    case "assert_url":
      requireInput(arg, "Empty URL assertion");
      ok = safeURL(state.page.url()).toLowerCase().includes(arg.toLowerCase());
      break;
    case "screenshot": break;
    default: throw new InputError("Unsupported action");
  }
  const after = await inspect(true);
  if (after.challenge) {
    return { ...paused, ...metadata, challenge_detected: after.challenge, performed: true, action_ok: ok };
  }
  let screenshotPath = "";
  if (params.screenshot_dir && (params.capture_screenshot !== false || !ok || action === "screenshot")) {
    fs.mkdirSync(params.screenshot_dir, { recursive: true });
    screenshotPath = path.join(params.screenshot_dir, "step-" + randomUUID() + ".png");
    await state.page.screenshot({ path: screenshotPath, fullPage: false });
  }
  await Promise.all(state.pending);
  requireInput(!state.eventError, state.eventError);
  if (action.startsWith("tab_")) metadata.tabs = tabs();
  return { ok, ...metadata, url: safeURL(state.page.url()), screenshot_path: screenshotPath,
    detail: action + (ok ? " passed" : " failed") };
}

const recording = {
  active: false,
  origin: "",
  steps: [],
  pausedReason: null,
  inputSeq: 0,
  maxSteps: 25,
  bound: false,
};

async function detachRecordingListeners() {
  if (!state.page) return;
  try {
    await state.page.evaluate(() => {
      if (window.__synapseCleanupRecorder) {
        window.__synapseCleanupRecorder();
        delete window.__synapseCleanupRecorder;
      }
    });
  } catch {
    // Page may already be closed or navigated away.
  }
}

async function handleRecordStart(params) {
  requireInput(state.page, "Browser not launched");
  requireInput(params && params.opt_in === true, "Recording requires explicit opt_in");
  const currentUrl = state.page.url();
  let origin = "";
  try {
    origin = new URL(currentUrl).origin;
  } catch {
    origin = "";
  }
  recording.active = true;
  recording.origin = origin;
  recording.steps = [];
  recording.pausedReason = null;
  recording.inputSeq = 0;

  if (!recording.bound) {
    await state.page.exposeBinding("__synapseRecordEvent", (_source, evt) => {
      if (!recording.active || !evt || evt.is_trusted !== true) return;
      if (recording.steps.length >= recording.maxSteps) {
        recording.active = false;
        recording.pausedReason = "step_limit";
        return;
      }
      if (recording.origin && evt.origin && evt.origin !== recording.origin) {
        recording.active = false;
        recording.pausedReason = "cross_origin";
        return;
      }
      if (evt.sensitive === true) {
        recording.active = false;
        recording.pausedReason = "sensitive_field";
        return;
      }
      const action = String(evt.action || "");
      if (!["click", "select", "fill"].includes(action)) return;
      const step = {
        action,
        target: String(evt.target || "").slice(0, 160),
        is_trusted: true,
        verified: false,
      };
      if (action === "fill" || action === "select") {
        recording.inputSeq += 1;
        step.value = "{{INPUT_" + recording.inputSeq + "}}";
      }
      recording.steps.push(step);
    });
    recording.bound = true;
  }

  await state.page.evaluate(() => {
    if (window.__synapseCleanupRecorder) window.__synapseCleanupRecorder();
    const selectorFor = el => {
      if (!el || !el.tagName) return "unknown";
      const tid = el.getAttribute && el.getAttribute("data-testid");
      if (tid) return `[data-testid="${tid}"]`;
      if (el.id) return "#" + el.id;
      const name = el.getAttribute && el.getAttribute("name");
      if (name) return `${el.tagName.toLowerCase()}[name="${name}"]`;
      return el.tagName.toLowerCase();
    };
    const isSensitive = el => {
      if (!el || !el.getAttribute) return false;
      const type = (el.getAttribute("type") || "").toLowerCase();
      const ac = (el.getAttribute("autocomplete") || "").toLowerCase();
      if (type === "password" || /password|one-time-code|cc-/.test(ac)) return true;
      return false;
    };
    const onClick = ev => {
      if (!ev.isTrusted) return;
      window.__synapseRecordEvent({ action: "click", target: selectorFor(ev.target), origin: location.origin, is_trusted: true, sensitive: isSensitive(ev.target) });
    };
    const onChange = ev => {
      if (!ev.isTrusted) return;
      const tag = (ev.target && ev.target.tagName || "").toLowerCase();
      const act = tag === "select" ? "select" : "fill";
      window.__synapseRecordEvent({ action: act, target: selectorFor(ev.target), origin: location.origin, is_trusted: true, sensitive: isSensitive(ev.target) });
    };
    document.addEventListener("click", onClick, true);
    document.addEventListener("change", onChange, true);
    window.__synapseCleanupRecorder = () => {
      document.removeEventListener("click", onClick, true);
      document.removeEventListener("change", onChange, true);
    };
  });
  return { ok: true, recording: true, verified: false, origin: recording.origin };
}

async function handleRecordStop() {
  recording.active = false;
  await detachRecordingListeners();
  return { ok: true, recording: false, verified: false, steps: recording.steps, paused_reason: recording.pausedReason };
}

async function handleRecordDiscard() {
  recording.active = false;
  recording.steps = [];
  recording.pausedReason = null;
  recording.inputSeq = 0;
  await detachRecordingListeners();
  return { ok: true, discarded: true };
}

async function handleClose({ discardTrace = false } = {}) {
  if (!discardTrace && state.tracePath) await stopTrace();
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
  const { id = null, method, params = {} } = msg || {};
  if (!msg || msg.jsonrpc !== "2.0" || id === null || typeof method !== "string") {
    process.stdout.write(JSON.stringify({ jsonrpc: "2.0", id, error: { code: -32600, message: "Invalid request" } }) + "\n");
    return;
  }
  try {
    let result;
    if (method === "launch") {
      result = await handleLaunch(params);
    } else if (method === "observe") {
      result = await handleObserve(params);
    } else if (method === "act") {
      result = await handleAct(params);
    } else if (method === "trace_stop") {
      result = await stopTrace();
    } else if (method === "save_storage_state") {
      result = await handleSaveStorageState(params);
    } else if (method === "record_start") {
      result = await handleRecordStart(params);
    } else if (method === "record_stop") {
      result = await handleRecordStop();
    } else if (method === "record_discard") {
      result = await handleRecordDiscard();
    } else if (method === "close") {
      result = await handleClose();
    } else if (method === "ping") {
      result = { ok: true, bridge: "synapse_playwright_bridge" };
    } else {
      process.stdout.write(JSON.stringify({ jsonrpc: "2.0", id, error: { code: -32601, message: "Unknown method" } }) + "\n");
      return;
    }
    process.stdout.write(`${JSON.stringify({ jsonrpc: "2.0", id, result })}\n`);
  } catch (err) {
    process.stdout.write(
      `${JSON.stringify({
        jsonrpc: "2.0",
        id,
        error: { code: -32000, message: err instanceof InputError ? err.message : "Playwright operation failed" },
      })}\n`,
    );
  }
}

const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
// Playwright closes its own browser on SIGTERM. Discard the interrupted trace.
let interrupted = false;
process.once("SIGTERM", () => {
  interrupted = true;
  rl.close();
  process.stdin.destroy();
});
for await (const line of rl) {
  if (interrupted) break;
  const trimmed = line.trim();
  if (!trimmed) {
    continue;
  }
  let parsed;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    process.stdout.write(JSON.stringify({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "Invalid JSON" } }) + "\n");
    continue;
  }
  await dispatch(parsed);
}
// EOF can arrive before SIGTERM. Only a clean RPC close may finalize a trace.
if (!interrupted && state.context) await handleClose({ discardTrace: true });
