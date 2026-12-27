// Synapse Hub by Thế Vị (@TeeVee98) | MIT
// Test the renderer's local status transitions without a browser or a remote service.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const ui = new URL("../../desktop/ui/studio.js", import.meta.url);
const nodes = new Map();
const alerts = [];
function el(tag, cls, ...children) {
  return {
    tag, cls, children, style: {}, dataset: {}, isConnected: true,
    set id(value) { nodes.set(value, this); },
    append(...items) { children.push(...items); },
    replaceChildren(...items) { this.children = items; },
    setAttribute(key, value) { this[key] = value; },
    querySelectorAll() { return []; },
  };
}
let response = null;
const scope = {
  window: { __TAURI__: { core: { invoke: async () => response } } },
  document: { addEventListener() {} },
  $: key => nodes.get(key), el, icon: key => key, t: key => key,
  hint: message => el("small", "", message),
  chip: message => el("span", "", message),
  input: (type, props) => Object.assign(el("input"), {type, required: true}, props),
  button: (key, action) => Object.assign(el("button", "", key), { onclick: action }),
  locale: () => "vi-VN", format: String, toast: (...args) => alerts.push(args),
};
runInNewContext(readFileSync(ui, "utf8"), scope);
scope.governanceRow = card => assert.ok(card.children.length);
const host = el("div");
const current = () => true;
scope.renderBusinessReviewPanel(host, "", "");
assert.equal(nodes.get("qcResolveReqInput").required, false);
scope.renderBusinessReviewData({gaps: [10, 2, 1].map(n => ({
  kind: "missing_case", requirement_id: "REQ-" + n, detail: "No linked case",
}))});
const gaps = nodes.get("qcBusinessGaps").children;
assert.equal(gaps.length, 1);
assert.deepEqual(gaps[0].children.slice(1).map(c => c.children[0]), ["REQ-1", "REQ-2", "REQ-10"]);
assert.equal(nodes.get("qcGapCount").textContent, "pendingReview · 3");
scope.renderBusinessReviewData({gaps: null, contradictions: null});
assert.equal(nodes.get("qcGapCount").hidden, true);
scope.renderSyncControlCard(host, null, current);
scope.renderNetworkDecisionCard(host, null, current);
scope.renderGuidedCycleCard(host, null, [], current);
for (const [id, status, error] of [
  ["qcSyncPreviewBtn", "qcSyncStatusChip", "previewUnavailable"],
  ["qcNetworkPreviewBtn", "qcNetworkStatusChip", "previewUnavailable"],
  ["qcCycleApproveBtn", "qcCycleStatusChip", "cycleUnavailable"],
]) {
  const initial = nodes.get(status).textContent;
  for (response of [null, {ok:false}]) {
    await nodes.get(id).onclick();
    assert.deepEqual(alerts.pop(), [error, true]);
    assert.equal(nodes.get(status).textContent, initial);
  }
}
assert.equal(alerts.length, 0);
