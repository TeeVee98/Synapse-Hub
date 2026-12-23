// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
"use strict";

(function () {
  const runUI = {
    enabled: false,
    subview: "manual",
    projects: [],
    projectId: "",
    approvedCases: [],
    runs: [],
    selectedRunId: "",
    selectedAttemptId: "",
    selectedOrdinal: 1,
    draftActual: "",
    draftVerdict: "passed",
    draftReason: "",
    regRoot: "",
    regPlan: null,
    regPaths: "test_checkout.py",
    regBusy: false,
    regResult: null,
    seq: 1,
  };
  window.qcRunsUI = runUI;

  if (typeof icons === "object" && icons) {
    icons.runs = "M6 4l14 8-14 8z";
  }

  function currentRun() {
    return runUI.runs.find((r) => r.run_id === runUI.selectedRunId) || runUI.runs[0] || null;
  }

  function currentAttempt(run) {
    if (!run) return null;
    return run.attempts.find((a) => a.attempt_id === runUI.selectedAttemptId) || run.attempts[0] || null;
  }

  function syncDraftFromStep(att) {
    if (!att) return;
    const step = (att.steps || []).find((s) => s.ordinal === runUI.selectedOrdinal) || (att.steps || [])[0];
    if (!step) return;
    runUI.selectedOrdinal = step.ordinal;
    runUI.draftActual = step.actual || "";
    runUI.draftVerdict = step.verdict && step.verdict !== "pending" ? step.verdict : "passed";
    runUI.draftReason = step.reason || "";
  }

  async function refreshRunsData(preferredProjectId) {
    const pRes = await invoke({ op: "qc_project_list" });
    runUI.projects = pRes.projects || [];
    const fallback = window.qcCasesState?.projectId || runUI.projects[0]?.project_id || "";
    runUI.projectId = preferredProjectId && runUI.projects.some((p) => p.project_id === preferredProjectId)
      ? preferredProjectId
      : runUI.projects.some((p) => p.project_id === runUI.projectId)
      ? runUI.projectId
      : fallback;
    if (!runUI.projectId) {
      runUI.approvedCases = [];
      runUI.runs = [];
      renderRunsView();
      return;
    }
    const [cRes, rRes] = await Promise.all([
      invoke({ op: "qc_case_list", project_id: runUI.projectId }),
      invoke({ op: "qc_run_list", project_id: runUI.projectId }),
    ]);
    runUI.approvedCases = (cRes.cases || []).filter((c) => c.status === "approved");
    runUI.runs = rRes.runs || [];
    const r = currentRun();
    if (r) {
      runUI.selectedRunId = r.run_id;
      const a = currentAttempt(r);
      if (a) {
        runUI.selectedAttemptId = a.attempt_id;
        syncDraftFromStep(a);
      }
    }
    renderRunsView();
  }
  window.qcRefreshRuns = refreshRunsData;

  function openStartRunModal() {
    if (!runUI.projectId || !runUI.approvedCases.length) {
      toast(t("stateEmpty"), true);
      return;
    }
    const buildField = input("text", { value: "B1", maxLength: 40 });
    const envField = input("text", { value: "staging", maxLength: 40 });
    dialog(
      t("manualTesting"),
      [
        label("activeBuild", buildField),
        label("environment", envField),
        hint(`${format(runUI.approvedCases.length)} ${t("caseApproved").toLowerCase()}`),
      ],
      "actionRun",
      async () => {
        try {
          const pairs = runUI.approvedCases.map((c) => [c.case_id, c.revision]);
          const created = await invoke({
            op: "qc_run_start",
            project_id: runUI.projectId,
            cases: pairs,
            build_id: buildField.value.trim() || "B1",
            environment: envField.value.trim() || "staging",
            request_id: `rstart_${Date.now()}_${runUI.seq++}`,
          });
          $("modal").close();
          runUI.selectedRunId = created.run_id;
          runUI.selectedAttemptId = created.attempts?.[0]?.attempt_id || "";
          runUI.selectedOrdinal = 1;
          await refreshRunsData(runUI.projectId);
          toast(t("saved"));
        } catch (err) {
          const errBox = $("formError");
          if (errBox) errBox.textContent = t("invalid");
        }
      }
    );
  }

  function openRetestModal(run, att) {
    const buildField = input("text", { value: "B2", maxLength: 40 });
    dialog(t("retestCase"), [label("activeBuild", buildField)], "retestCase", async () => {
      try {
        const res = await invoke({
          op: "qc_run_retest",
          run_id: run.run_id,
          failed_attempt_id: att.attempt_id,
          build_id: buildField.value.trim() || "B2",
          request_id: `retest_${Date.now()}_${runUI.seq++}`,
        });
        $("modal").close();
        runUI.selectedAttemptId = res.attempt_id;
        runUI.selectedOrdinal = 1;
        await refreshRunsData(runUI.projectId);
        toast(t("saved"));
      } catch (err) {
        const errBox = $("formError");
        if (errBox) errBox.textContent = t("invalid");
      }
    });
  }

  async function openSummaryModal(run) {
    try {
      const res = await invoke({
        op: "qc_run_summary",
        project_id: runUI.projectId,
        build_id: run.build_id,
        run_id: run.run_id,
      });
      const text = res.markdown || JSON.stringify(res, null, 2);
      const copyBtn = button("copy", async () => {
        try {
          await navigator.clipboard.writeText(text);
          copyBtn.textContent = t("copied");
        } catch (_) {
          toast(t("unavailable"), true);
        }
      }, "quiet");
      dialog(
        t("exportSummary"),
        [
          hint(`${t("pass")}: ${res.passed} · ${t("fail")}: ${res.failed} · ${t("markBlocked")}: ${res.blocked} · Ratio: ${res.pass_ratio}`),
          el("pre", "", text),
          copyBtn,
        ],
        null,
        null,
        true
      );
    } catch (_) {
      toast(t("unavailable"), true);
    }
  }

  function verdictLabel(v) {
    if (v === "passed") return t("markPassed");
    if (v === "failed") return t("markFailed");
    if (v === "blocked") return t("markBlocked");
    if (v === "skipped") return t("markSkipped");
    return t("pending");
  }

  function renderRegressionSubview() {
    const bindBtn = button("choose", async () => {
      try {
        const picked = await window.__TAURI__.core.invoke("pick_project_root");
        if (picked) {
          runUI.regRoot = picked;
          runUI.regPlan = null;
          runUI.regResult = null;
          renderRunsView();
        }
      } catch (err) {
        toast(t(typeof VI !== "undefined" && VI[err] ? err : "denied"), true);
      }
    }, "", "projects");
    bindBtn.id = "qcBindProjectBtn";
    const pathsInput = input("text", {
      value: runUI.regPaths,
      maxLength: 500,
      required: false,
      placeholder: "test_checkout.py",
    });
    pathsInput.oninput = () => (runUI.regPaths = pathsInput.value);

    const previewBtn = button("runPreview", async () => {
      if (!runUI.regRoot) return toast(t("permissionRequired"), true);
      runUI.regBusy = true;
      renderRunsView();
      try {
        const list = runUI.regPaths
          .split(/[,\s]+/)
          .map((s) => s.trim())
          .filter(Boolean);
        runUI.regPlan = await window.__TAURI__.core.invoke("project_run", {
          input: {
            op: "project-plan",
            project_root: runUI.regRoot,
            paths: list.length ? list : ["test_checkout.py"],
            changed: [],
          },
        });
      } catch (err) {
        toast(t(typeof VI !== "undefined" && VI[err] ? err : "unavailable"), true);
      } finally {
        runUI.regBusy = false;
        renderRunsView();
      }
    }, "primary", "search");
    previewBtn.id = "qcPreviewRegBtn";
    previewBtn.disabled = !runUI.regRoot || runUI.regBusy;

    const execBtn = button("actionRun", async () => {
      if (!runUI.regPlan || !runUI.regPlan.runtime_ready) return;
      runUI.regBusy = true;
      renderRunsView();
      try {
        runUI.regResult = await window.__TAURI__.core.invoke("project_run", {
          input: {
            op: "project-execute",
            project_root: runUI.regRoot,
            selection_digest: runUI.regPlan.selection_digest,
            confirmed: true,
          },
        });
      } catch (err) {
        toast(t(typeof VI !== "undefined" && VI[err] ? err : "unavailable"), true);
      } finally {
        runUI.regBusy = false;
        renderRunsView();
      }
    }, "", "runs");
    execBtn.id = "qcExecRegBtn";
    execBtn.disabled = !runUI.regPlan || !runUI.regPlan.runtime_ready || runUI.regBusy;

    const stopBtn = button("stop", async () => {
      await window.__TAURI__.core.invoke("project_run", { input: { op: "project-stop" } });
      toast(t("stopped"));
    }, "quiet", "stop");

    const card = el(
      "div",
      "card panel",
      el("div", "stateBanner warning", icon("shield"), el("span", "", t("projectGrantHint"))),
      el("div", "line", chip(runUI.regRoot || t("permissionRequired"), "badgeMuted"), bindBtn),
      label("testCases", pathsInput),
      el("div", "line", previewBtn, execBtn, stopBtn)
    );
    if (runUI.regPlan) {
      const files = runUI.regPlan.paths || [];
      card.append(
        el("div", "scopeNote",
          chip(runUI.regPlan.runtime_ready ? t("offlineReady") : t("stateError")),
          chip(`digest: ${String(runUI.regPlan.selection_digest || "").slice(0, 12)}`, "badgeMuted"),
          chip(`${format(files.length)} files`, "badgeMuted")
        ),
        table(["code"], files.map((f) => [el("code", "", f)]), "stateEmpty")
      );
    }
    if (runUI.regResult) {
      card.append(chip(runUI.regResult.ok ? t("pass") : t("fail"), runUI.regResult.ok ? "" : "fail"));
    }
    return card;
  }

  function renderRunsView() {
    const host = $("runs");
    if (!host || !runUI.enabled) return;

    const projSelect = el("select");
    projSelect.id = "qcRunProjectSelect";
    projSelect.setAttribute("aria-label", t("activeProject"));
    options(
      projSelect,
      runUI.projects.length ? runUI.projects.map((p) => [p.project_id, p.name]) : [["", t("stateEmpty")]],
      runUI.projectId
    );
    projSelect.onchange = () => refreshRunsData(projSelect.value);

    const subnav = el("div", "subnav");
    const manualSub = button("manualTesting", () => {
      runUI.subview = "manual";
      renderRunsView();
    });
    manualSub.id = "qcSubManual";
    if (runUI.subview === "manual") manualSub.setAttribute("aria-current", "page");
    const regSub = button("regressionRetest", () => {
      runUI.subview = "regression";
      renderRunsView();
    });
    regSub.id = "qcSubRegression";
    if (runUI.subview === "regression") regSub.setAttribute("aria-current", "page");
    subnav.append(manualSub, regSub);

    const startBtn = button("actionRun", openStartRunModal, "primary", "add");
    startBtn.id = "qcStartRun";
    const toolbar = el(
      "div",
      "title",
      el("div", "line", el("h1", "", runUI.subview === "regression" ? t("regressionRetest") : t("manualTesting")), projSelect),
      el("div", "line", runUI.subview === "manual" ? startBtn : null)
    );

    if (runUI.subview === "regression") {
      host.replaceChildren(toolbar, subnav, renderRegressionSubview());
      return;
    }

    const run = currentRun();
    if (!run) {
      host.replaceChildren(
        toolbar,
        subnav,
        el("div", "card empty", icon("runs"), hint(t("stateEmpty")))
      );
      return;
    }

    const att = currentAttempt(run);
    const leftList = el("div", "scroll");
    for (const item of run.attempts) {
      const b = button("", () => {
        runUI.selectedAttemptId = item.attempt_id;
        runUI.selectedOrdinal = item.steps?.[0]?.ordinal || 1;
        syncDraftFromStep(item);
        renderRunsView();
      }, "item");
      b.setAttribute("aria-current", String(att && item.attempt_id === att.attempt_id));
      b.replaceChildren(
        el("b", "", `${item.case_id} · v${item.case_revision} · ${item.title}`),
        el(
          "span",
          "line",
          chip(verdictLabel(item.result), item.result === "failed" ? "fail" : item.result === "passed" ? "" : "badgeMuted"),
          item.reason ? el("span", "muted", item.reason) : null
        )
      );
      leftList.append(b);
    }

    const left = el(
      "aside",
      "card",
      el("div", "line listhead", el("b", "", `${run.build_id} · ${run.environment}`), chip(run.status, "badgeMuted")),
      leftList
    );

    const right = el("article", "card");
    if (!att) {
      right.append(el("div", "empty", hint(t("stateEmpty"))));
    } else {
      const steps = att.steps || [];
      const activeStep = steps.find((s) => s.ordinal === runUI.selectedOrdinal) || steps[0];
      const stepTabs = el("div", "subnav");
      for (const s of steps) {
        const sb = button("", () => {
          runUI.selectedOrdinal = s.ordinal;
          syncDraftFromStep(att);
          renderRunsView();
        });
        sb.append(`${t("stepOrdinal")} ${s.ordinal} · ${verdictLabel(s.verdict)}`);
        if (activeStep && s.ordinal === activeStep.ordinal) sb.setAttribute("aria-current", "page");
        stepTabs.append(sb);
      }

      const actualInput = Object.assign(el("textarea"), {
        value: runUI.draftActual,
        rows: 3,
        maxLength: 4000,
        placeholder: t("actualResult"),
      });
      actualInput.id = "qcActualInput";
      actualInput.oninput = () => (runUI.draftActual = actualInput.value);

      const reasonInput = input("text", {
        value: runUI.draftReason,
        maxLength: 300,
        required: false,
        placeholder: t("question"),
      });
      reasonInput.oninput = () => (runUI.draftReason = reasonInput.value);

      const verdictRow = el("div", "line");
      for (const [v, key, elId] of [
        ["passed", "markPassed", "qcVerdictPassed"],
        ["failed", "markFailed", "qcVerdictFailed"],
        ["blocked", "markBlocked", "qcVerdictBlocked"],
        ["skipped", "markSkipped", "qcVerdictSkipped"],
      ]) {
        const vb = button(key, () => {
          runUI.draftVerdict = v;
          renderRunsView();
        }, runUI.draftVerdict === v ? "primary" : "");
        vb.id = elId;
        vb.setAttribute("aria-pressed", String(runUI.draftVerdict === v));
        verdictRow.append(vb);
      }

      const finalized = ["passed", "failed", "blocked", "skipped"].includes(att.result);
      const saveStepBtn = button("saveChanges", async () => {
        if (!activeStep) return;
        try {
          await invoke({
            op: "qc_run_step",
            run_id: run.run_id,
            attempt_id: att.attempt_id,
            ordinal: activeStep.ordinal,
            actual: runUI.draftActual,
            verdict: runUI.draftVerdict,
            expected_revision: att.row_version,
            request_id: `step_${Date.now()}_${runUI.seq++}`,
            reason: runUI.draftReason,
          });
          await refreshRunsData(runUI.projectId);
          toast(t("saved"));
        } catch (err) {
          toast(t(typeof VI !== "undefined" && VI[err] ? err : "unavailable"), true);
        }
      }, "primary", "save");
      saveStepBtn.id = "qcSaveStepBtn";
      saveStepBtn.disabled = finalized;

      const hasPending = steps.some((s) => s.verdict === "pending");
      const finishBtn = button("apply", async () => {
        try {
          await invoke({
            op: "qc_run_finish",
            run_id: run.run_id,
            attempt_id: att.attempt_id,
            expected_revision: att.row_version,
            request_id: `fin_${Date.now()}_${runUI.seq++}`,
            reason: runUI.draftReason,
          });
          await refreshRunsData(runUI.projectId);
          toast(t("stateSuccess"));
        } catch (err) {
          toast(t(typeof VI !== "undefined" && VI[err] ? err : "unavailable"), true);
        }
      }, "", "save");
      finishBtn.id = "qcFinishAttemptBtn";
      finishBtn.disabled = finalized || hasPending;

      const pauseBtn = button(run.status === "paused" ? "resume" : "pause", async () => {
        await invoke({ op: run.status === "paused" ? "qc_run_resume" : "qc_run_pause", run_id: run.run_id });
        await refreshRunsData(runUI.projectId);
      }, "quiet");
      pauseBtn.id = run.status === "paused" ? "qcResumeRunBtn" : "qcPauseRunBtn";

      const summaryBtn = button("exportSummary", () => openSummaryModal(run), "quiet");
      summaryBtn.id = "qcRunSummaryBtn";

      const controls = el("div", "controls", pauseBtn, summaryBtn);
      if (att.result === "failed" || att.result === "blocked") {
        const bugBtn = button("bugDraft", async () => {
          try {
            const draft = await invoke({
              op: "qc_finding_save",
              project_id: runUI.projectId,
              run_id: run.run_id,
              attempt_id: att.attempt_id,
              request_id: `bug_${Date.now()}_${runUI.seq++}`,
              include_private_title: false,
            });
            const copyBtn = button("copy", async () => {
              try {
                await navigator.clipboard.writeText(draft.preview_markdown);
                copyBtn.textContent = t("copied");
              } catch (_) {
                toast(t("unavailable"), true);
              }
            }, "quiet");
            dialog(
              t("bugReports"),
              [
                hint(t("noAutoPublish")),
                chip(`origin=${draft.origin}`, "badgeMuted"),
                el("pre", "", draft.preview_markdown),
                copyBtn,
              ],
              null,
              null,
              true
            );
          } catch (_) {
            toast(t("unavailable"), true);
          }
        }, "quiet");
        bugBtn.id = "qcBugDraftBtn";
        controls.append(bugBtn);
        const retestBtn = button("retestCase", () => openRetestModal(run, att), "");
        retestBtn.id = "qcRetestBtn";
        controls.append(retestBtn);
      }
      if (window.qcCasesState?.enabled) {
        controls.append(
          button("testCases", () => {
            window.qcCasesState.selectedCaseId = att.case_id;
            switchTab("cases");
          }, "quiet")
        );
      }
      controls.append(el("span", "spacer"), saveStepBtn, finishBtn);

      const caseAttempts = run.attempts.filter((x) => x.case_id === att.case_id);
      const lineage = caseAttempts.length > 1
        ? el(
            "div",
            "scopeNote",
            chip(`${t("firstAttempt")}: ${verdictLabel(caseAttempts[0].result)}`, "badgeMuted"),
            chip(`${t("latestOutcome")}: ${verdictLabel(caseAttempts[caseAttempts.length - 1].result)}`),
            chip("origin=manual", "badgeMuted")
          )
        : el("div", "scopeNote", chip("origin=manual", "badgeMuted"));

      right.append(
        el("div", "between", el("h2", "", `${att.case_id} · ${att.title}`), chip(verdictLabel(att.result), att.result === "failed" ? "fail" : "")),
        lineage,
        stepTabs,
        activeStep
          ? el("div", "info", el("p", "", activeStep.action), hint(`${t("expectedResult")}: ${activeStep.expected}`))
          : null,
        label("actualResult", actualInput),
        verdictRow,
        label("question", reasonInput),
        controls
      );
    }

    host.replaceChildren(toolbar, subnav, el("div", "split", left, right));
  }

  const origTranslate = translate;
  translate = function () {
    origTranslate();
    const tabBtn = $("tab-runs");
    if (tabBtn) {
      const span = tabBtn.querySelector("span");
      if (span) span.textContent = t("manualTesting");
      tabBtn.title = t("manualTesting");
      tabBtn.setAttribute("aria-label", t("manualTesting"));
    }
    if (active === "runs") {
      $("heading").textContent = t("manualTesting");
      if (runUI.enabled) renderRunsView();
    }
  };

  const origSwitchTab = switchTab;
  switchTab = function (tab) {
    origSwitchTab(tab);
    if (tab === "runs" && runUI.enabled) {
      $("heading").textContent = t("manualTesting");
      refreshRunsData();
    }
  };

  async function probeRuns() {
    try {
      const caps = window.qcCasesState?.caps || (await invoke({ op: "qc_capabilities" }));
      if (caps && caps.offline_only === true && Array.isArray(caps.enabled_ops) && caps.enabled_ops.includes("qc_run_start")) {
        runUI.enabled = true;
        window.qcReportSummaryEnabled = caps.enabled_ops.includes("qc_report_summary");
        if (!tabs.includes("runs")) {
          const idx = tabs.indexOf("results");
          tabs.splice(idx >= 0 ? idx + 1 : 2, 0, "runs");
        }
        translate();
        if (active) switchTab(active);
      }
    } catch (_) {
      // Run verbs disabled; keep tab unmounted.
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", probeRuns);
  } else {
    probeRuns();
  }
})();
