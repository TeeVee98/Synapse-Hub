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
    draftVerdict: "pending",
    draftReason: "",
    regRoot: "",
    regPlan: null,
    regPaths: "",
    regBusy: false,
    regResult: null,
    regChoice: "full",
    regApprovedBuild: "",
    regApprovedProjectId: "",
    regPage: 0,
    regPageSize: 10,
    seq: 1,
  };
  window.qcRunsUI = runUI;

  function currentRun() {
    return runUI.runs.find((r) => r.run_id === runUI.selectedRunId) || runUI.runs[0] || null;
  }

  function currentAttempt(run) {
    if (!run) return null;
    return run.attempts.find((a) => a.attempt_id === runUI.selectedAttemptId) || run.attempts[0] || null;
  }

  function syncDraftFromStep(att) {
    if (!att) return;
    runUI.dirty = false;
    const step = (att.steps || []).find((s) => s.ordinal === runUI.selectedOrdinal) || (att.steps || [])[0];
    if (!step) return;
    runUI.selectedOrdinal = step.ordinal;
    runUI.draftActual = step.actual || "";
    runUI.draftVerdict = step.verdict || "pending";
    runUI.draftReason = step.reason || "";
  }

  let runSequence = 0;
  window.qcRunDirty = () => !!runUI.dirty;
  function leaveStep() {
    if (runUI.dirty && !confirm(t("discardEdits"))) return false;
    runUI.dirty = false;
    return true;
  }
  function qcRunProjectLabel(p) {
    const matches = runUI.projects.filter((x) => x.name === p.name);
    return matches.length > 1 ? `${p.name} #${p.project_id.slice(-4)}` : p.name;
  }
  function confirmLeaveManualDraft(onProceed, onCancel) {
    if (!runUI.dirty) {
      onProceed();
      return;
    }
    const modal = $("modal");
    window.__qcLastModalTrigger = document.activeElement;
    const form = el("form");
    const heading = el("h2", "", t("discardEditsTitle"));
    heading.id = "modalTitle";
    const close = button("", () => {
      modal.close();
      window.qcAnnounceStatus?.(t("keepEditing"));
      if (onCancel) onCancel();
    }, "icon", "close");
    close.setAttribute("aria-label", t("close"));
    const keepBtn = button("keepEditing", () => {
      modal.close();
      window.qcAnnounceStatus?.(t("keepEditing"));
      if (onCancel) onCancel();
    }, "quiet");
    const discardBtn = button("discardChanges", () => {
      runUI.dirty = false;
      modal.close();
      window.qcAnnounceStatus?.(t("discardChanges"));
      onProceed();
    }, "primary");
    form.append(
      el("div", "between", heading, close),
      hint(t("discardEdits")),
      el("div", "controls", keepBtn, discardBtn)
    );
    form.onsubmit = (e) => e.preventDefault();
    modal.replaceChildren(form);
    modal.classList.remove("wide");
    if (!modal.open) modal.showModal();
  }

  async function refreshRunsData(preferredProjectId) {
    const ticket = ++runSequence;
    const before = qcScope.epoch;
    if (runUI.projectId !== qcScope.projectId) $("runs").replaceChildren();
    const pRes = await invoke({ op: "qc_project_list" });
    if (ticket !== runSequence || before !== qcScope.epoch) return;
    runUI.projects = pRes.projects || [];
    const preferred = preferredProjectId || qcScope.projectId;
    const pid = runUI.projects.some(p => p.project_id === preferred)
      ? preferred : runUI.projects[0]?.project_id || "";
    if (!selectQCProject(pid)) return renderRunsView();
    const epoch = qcScope.epoch;
    if (pid !== runUI.projectId) {
      Object.assign(runUI, {
        projectId: pid,
        runs: [],
        selectedRunId: "",
        selectedAttemptId: "",
        selectedOrdinal: 1,
        regPlan: null,
        regResult: null,
        regChoice: "full",
        regApprovedBuild: "",
        regApprovedProjectId: "",
        regPage: 0,
      });
      $("runs").replaceChildren();
    } else if (runUI.regApprovedBuild && qcScope.build && runUI.regApprovedBuild !== qcScope.build) {
      Object.assign(runUI, {
        regPlan: null,
        regResult: null,
        regChoice: "full",
        regApprovedBuild: "",
        regApprovedProjectId: "",
        regPage: 0,
      });
    }
    if (!runUI.projectId) {
      runUI.approvedCases = [];
      runUI.runs = [];
      renderRunsView();
      return;
    }
    const [cRes, rRes, suites] = await Promise.all([
      invoke({ op: "qc_case_list", project_id: runUI.projectId }),
      invoke({ op: "qc_run_list", project_id: runUI.projectId }),
      invoke({ op: "qc_suite_list", project_id: runUI.projectId }),
    ]);
    if (ticket !== runSequence || epoch !== qcScope.epoch) return;
    runUI.suites = suites.suites || [];
    runUI.approvedCases = (cRes.cases || []).filter((c) => c.status === "approved");
    runUI.runs = rRes.runs || [];
    if (!runUI.dirty && qcScope.build && currentAttempt(currentRun())?.build_id !== qcScope.build) {
      const match = runUI.runs.find(r => r.attempts.some(a => a.build_id === qcScope.build));
      if (match) {
        runUI.selectedRunId = match.run_id;
        runUI.selectedAttemptId = match.attempts.find(a => a.build_id === qcScope.build).attempt_id;
        runUI.selectedOrdinal = 1;
      }
    }
    const r = currentRun();
    if (r) {
      runUI.selectedRunId = r.run_id;
      qcScope.env = r.environment || "";
      const a = currentAttempt(r);
      if (a) {
        runUI.selectedAttemptId = a.attempt_id;
        if (!runUI.dirty) syncDraftFromStep(a);
      }
    } else {
      qcScope.env = "";
    }
    window.qcUpdateContextStrip?.();
    renderRunsView();
  }
  window.qcRefreshRuns = refreshRunsData;

  function openStartRunModal() {
    if (!runUI.projectId) {
      toast(t("prereqProject"), true);
      return;
    }
    if (!runUI.approvedCases.length) {
      toast(t("prereqApproved"), true);
      return;
    }
    confirmLeaveManualDraft(() => _showStartRunDialog());
  }

  function _showStartRunDialog() {
    const buildField = input("text", { value: qcScope.build || "B1", maxLength: 40 });
    const envField = input("text", { value: "staging", maxLength: 40 });
    const target = el("select");
    target.id = "qcRunTarget";
    const approved = runUI.approvedCases;
    const available = runUI.suites.filter(s => s.cases?.length && s.cases.every(m =>
      approved.some(c => c.case_id === m.case_id && c.revision === m.case_revision)));
    options(target, [
      ["",t("chooseRunCases")],
      ...available.map(s => ["suite:"+s.suite_id,s.name+" ("+s.cases.length+")"]),
      ...approved.map((c,i) => ["case:"+i,c.case_id+" · v"+c.revision+" · "+c.title]),
      ["all",t("allApproved")+" ("+approved.length+")"],
    ],"");
    const confirmRun = dialog(
      t("manualTesting"),
      [
        label("chooseRunCases", target),
        label("activeBuild", buildField),
        label("environment", envField),
        hint(`${t("testRunCount")}: ${format(runUI.approvedCases.length)}`),
      ],
      "actionRun",
      async () => {
        try {
          if (!target.value || runUI.projectId !== qcScope.projectId) return;
          const selection = target.value.startsWith("suite:")
            ? {suite_id:target.value.slice(6)}
            : {cases:(target.value === "all" ? approved : [approved[Number(target.value.slice(5))]])
                .map(c => [c.case_id,c.revision])};
          const created = await invoke({
            op: "qc_run_start",
            project_id: runUI.projectId,
            ...selection,
            build_id: buildField.value.trim(),
            environment: envField.value.trim() || "staging",
            request_id: `rstart_${Date.now()}_${runUI.seq++}`,
          });
          $("modal").close();
          selectQCBuild(created.build_id);
          runUI.selectedRunId = created.run_id;
          runUI.selectedAttemptId = created.attempts?.[0]?.attempt_id || "";
          runUI.selectedOrdinal = 1;
          runUI.dirty = false;
          await refreshRunsData(runUI.projectId);
          toast(t("saved"));
        } catch (err) {
          const errBox = $("formError");
          if (errBox) errBox.textContent = t("invalid");
        }
      }
    );
    confirmRun.disabled = true;
    target.onchange = () => { confirmRun.disabled = !target.value; };
  }

  function openRetestModal(run, att) {
    const buildField = input("text", { value: "B2", maxLength: 40 });
    dialog(t("retestCase"), [label("activeBuild", buildField)], "retestCase", async () => {
      try {
        const res = await invoke({
          op: "qc_run_retest",
          run_id: run.run_id,
          failed_attempt_id: att.attempt_id,
          build_id: buildField.value.trim(),
          request_id: `retest_${Date.now()}_${runUI.seq++}`,
        });
        $("modal").close();
        selectQCBuild(buildField.value.trim());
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
    const pid = runUI.projectId;
    const epoch = qcScope.epoch;
    const buildId = currentAttempt(run)?.build_id || run.build_id || "";
    try {
      const res = await invoke({
        op: "qc_run_summary",
        project_id: pid,
        build_id: buildId || null,
        run_id: run.run_id,
      });
      if (pid !== runUI.projectId || epoch !== qcScope.epoch) return;
      const text = res.markdown || JSON.stringify(res, null, 2);
      const ratioText = res.pass_ratio === "unknown" ? t("zeroDenominator") : res.pass_ratio;
      const evChip = res.verified_evidence === true
        ? chip(t("evidenceVerified"))
        : chip(t("evidenceUnconfirmed"), "badgeMuted");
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
          el("div", "scopeNote", chip(`${t("buildLabel")} ${buildId || "?"}`, "badgeMuted"), evChip),
          hint(`${t("pass")}: ${res.passed ?? 0} · ${t("fail")}: ${res.failed ?? 0} · ${t("markBlocked")}: ${res.blocked ?? 0} · ${t("markSkipped")}: ${res.skipped ?? 0} · ${t("pendingRun")}: ${res.pending ?? 0} · ${t("runInProgress")}: ${res.running ?? 0} · ${ratioText}`),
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
    if (v === "running") return t("runInProgress");
    return t(v === "pending" ? "pendingRun" : "unknown");
  }

  function renderRegressionSubview() {
    const bindBtn = button("choose", async () => {
      try {
        const picked = await window.__TAURI__.core.invoke("pick_project_root");
        if (picked) {
          runUI.regRoot = picked;
          runUI.regPlan = null;
          runUI.regResult = null;
          runUI.regApprovedBuild = "";
          runUI.regApprovedProjectId = "";
          runUI.regChoice = "full";
          runUI.regPage = 0;
          renderRunsView();
        }
      } catch (err) {
        toast(t(typeof VI !== "undefined" && VI[err] ? err : "denied"), true);
      }
    }, "", "projects");
    bindBtn.id = "qcBindProjectBtn";
    bindBtn.disabled = runUI.regBusy;
    const pathsInput = Object.assign(el("textarea"), {
      id: "qcRegressionPaths", rows: 4, value: runUI.regPaths, maxLength: 8000,
      disabled: runUI.regBusy, placeholder: t("regressionPaths"),
    });
    const selection = () => pathsInput.value.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
    pathsInput.oninput = () => {
      runUI.regPaths = pathsInput.value;
      runUI.regPlan = runUI.regResult = null;
      runUI.regApprovedBuild = "";
      runUI.regApprovedProjectId = "";
      runUI.regPage = 0;
      execBtn.disabled = true;
      previewBtn.disabled = !runUI.regRoot || !selection().length;
      $("qcRegressionPreview")?.remove();
    };

    const floor = runUI.regPlan?.risk_floor || {};
    const blockReasons = Array.isArray(floor.block_reasons) ? floor.block_reasons : [];
    const reductionBlocked = Boolean(floor.reduction_blocked || blockReasons.length > 0);
    if (reductionBlocked) runUI.regChoice = "full";

    const scopeChoices = [
      ["full", "qcRegChoiceFull", t("regFullSuite")],
      ["mandatory", "qcRegChoiceMandatory", t("regMandatoryFloor")],
      ["shadow", "qcRegChoiceShadow", t("regShadowOnly")],
    ];
    const scopeGroup = el("div", "line");
    scopeGroup.id = "qcRegScopeChoices";
    scopeGroup.setAttribute("role", "radiogroup");
    scopeGroup.setAttribute("aria-label", t("regressionRetest"));
    const pickChoice = (mode, focusNext) => {
      if (reductionBlocked && mode !== "full") return;
      runUI.regChoice = mode;
      renderRunsView();
      if (focusNext) {
        const hit = scopeChoices.find((x) => x[0] === mode);
        if (hit) $(hit[1])?.focus();
      }
    };
    const choiceButtons = scopeChoices.map(([mode, id, labelText], idx) => {
      const b = button("", () => pickChoice(mode, true), "scopeChoiceBtn");
      b.id = id;
      b.textContent = labelText;
      b.setAttribute("role", "radio");
      b.setAttribute("aria-checked", String(runUI.regChoice === mode));
      b.disabled = runUI.regBusy || (reductionBlocked && mode !== "full");
      b.onkeydown = (e) => {
        if (e.isComposing || e.keyCode === 229) return;
        if (e.key === "ArrowRight" || e.key === "ArrowDown") {
          e.preventDefault();
          const next = scopeChoices[(idx + 1) % scopeChoices.length][0];
          if (!reductionBlocked || next === "full") pickChoice(next, true);
        } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
          e.preventDefault();
          const prev = scopeChoices[(idx - 1 + scopeChoices.length) % scopeChoices.length][0];
          if (!reductionBlocked || prev === "full") pickChoice(prev, true);
        } else if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          pickChoice(mode, true);
        }
      };
      return b;
    });
    for (const cb of choiceButtons) scopeGroup.append(cb);

    const previewBtn = button("runPreview", async () => {
      if (!runUI.regRoot) return toast(t("permissionRequired"), true);
      runUI.regBusy = true;
      renderRunsView();
      try {
        const list = selection();
        if (!list.length) return;
        runUI.regPlan = runUI.regResult = null;
        runUI.regPage = 0;
        const plan = await window.__TAURI__.core.invoke("project_run", {
          input: {
            op: "project-plan",
            project_root: runUI.regRoot,
            paths: list,
            changed: [],
            selection_mode: runUI.regChoice,
            candidate_sha: qcScope.build || "",
          },
        });
        runUI.regPlan = plan;
        runUI.regApprovedBuild = plan?.source_revisions?.candidate_sha || qcScope.build || "";
        runUI.regApprovedProjectId = runUI.projectId;
        if (plan?.risk_floor?.reduction_blocked || (Array.isArray(plan?.risk_floor?.block_reasons) && plan.risk_floor.block_reasons.length > 0)) {
          runUI.regChoice = "full";
        }
      } catch (err) {
        toast(t(typeof VI !== "undefined" && VI[err] ? err : "unavailable"), true);
      } finally {
        runUI.regBusy = false;
        renderRunsView();
      }
    }, "primary", "search");
    previewBtn.id = "qcPreviewRegBtn";
    previewBtn.disabled = !runUI.regRoot || runUI.regBusy || !selection().length;

    const execBtn = button("actionRun", () => {
      if (!runUI.regPlan?.runtime_ready || runUI.regBusy) return;
      const planSnap = runUI.regPlan;
      const filesSnap = Array.isArray(planSnap.paths) ? planSnap.paths : [];
      dialog(
        t("regConfirmTitle"),
        [
          hint(t("regConfirmHint")),
          el("div", "scopeNote",
            chip(`${t("activeProject")}: ${runUI.regRoot}`, "badgeMuted"),
            chip(`${t("regFilesCount").replace("{count}", format(filesSnap.length))}`, "badgeMuted"),
            chip(`${t("regDigest")}: ${String(planSnap.selection_digest || "").slice(0, 12)}`, "badgeMuted")
          ),
          el("pre", "", filesSnap.join("\n"))
        ],
        "actionRun",
        async () => {
          $("modal").close();
          runUI.regBusy = true;
          renderRunsView();
          try {
            const execPayload = {
              op: "project-execute",
              project_root: runUI.regRoot,
              selection_digest: planSnap.selection_digest,
              selection_mode: runUI.regChoice,
              confirmed: true,
            };
            if (planSnap.policy_digest) execPayload.policy_digest = planSnap.policy_digest;
            if (planSnap.source_revisions) execPayload.source_revisions = planSnap.source_revisions;
            runUI.regResult = await window.__TAURI__.core.invoke("project_run", { input: execPayload });
          } catch (err) {
            toast(t(typeof VI !== "undefined" && VI[err] ? err : "unavailable"), true);
          } finally {
            runUI.regBusy = false;
            runUI.regPlan = null;
            runUI.regApprovedBuild = "";
            runUI.regApprovedProjectId = "";
            renderRunsView();
          }
        },
        true
      );
    }, "", "runs");
    execBtn.id = "qcExecRegBtn";
    execBtn.disabled = !runUI.regPlan || !runUI.regPlan.runtime_ready || runUI.regBusy;

    const stopBtn = button("stop", async () => {
      try {
        const status = await window.__TAURI__.core.invoke("project_run", {input:{op:"project-stop"}});
        toast(t(status.stopped ? "stopped" : "stateEmpty"));
      } catch (error) { toast(t("unavailable"),true); }
    }, "quiet", "stop");

    stopBtn.disabled = !runUI.regBusy;
    const card = el(
      "div",
      "card panel",
      el("div", "stateBanner warning", icon("shield"), el("span", "", t("projectGrantHint"))),
      el("div", "line", chip(runUI.regRoot || t("noProjectFolder"), "badgeMuted"), bindBtn),
      scopeGroup,
      el("label", "blockField", el("span", "", t("regFile")), pathsInput),
      el("div", "line", previewBtn, execBtn, stopBtn)
    );
    card.style.overflowY = "auto";
    card.style.minHeight = "0";
    card.style.flex = "1";
    const preview = el("div","");
    preview.id = "qcRegressionPreview";
    card.append(preview);
    if (runUI.regPlan) {
      const files = Array.isArray(runUI.regPlan.paths) ? runUI.regPlan.paths : [];
      const pageSize = runUI.regPageSize || 10;
      const totalPages = files.length === 0 ? 0 : Math.ceil(files.length / pageSize);
      if (totalPages === 0) runUI.regPage = 0;
      else if (runUI.regPage >= totalPages) runUI.regPage = totalPages - 1;
      const startIdx = runUI.regPage * pageSize;
      const pageFiles = files.slice(startIdx, startIdx + pageSize);
      const reasonsMap = runUI.regPlan.file_reasons || {};
      const exclCount = Array.isArray(runUI.regPlan.excluded_inventory) ? runUI.regPlan.excluded_inventory.length : 0;
      const estMs = Number.isFinite(runUI.regPlan.runtime_estimate_ms) ? runUI.regPlan.runtime_estimate_ms : 0;
      const buildTag = runUI.regPlan.source_revisions?.candidate_sha || runUI.regApprovedBuild || qcScope.build || "—";

      if (!runUI.regPlan.runtime_ready) {
        preview.append(hint(t(runUI.regPlan.error ? "invalid" : "missingRuntime")));
      }
      if (blockReasons.length > 0) {
        preview.append(el("div", "stateBanner warning", icon("shield"), el("span", "", `${t("regFullEnforced")}: ${blockReasons.join(", ")}`)));
      }
      const reasonMap = {
        smoke: "reasonSmoke",
        impacted: "reasonImpacted",
        selected: "reasonSelected",
        full_suite_default: "reasonFullDefault",
      };
      const fmtReason = (r) => (reasonMap[r] ? t(reasonMap[r]) : r);
      preview.append(
        el("div", "scopeNote",
          chip(runUI.regPlan.runtime_ready ? t("regReady") : t("regUnavailable")),
          chip(`${t("digestLabel")}: ${String(runUI.regPlan.selection_digest || "").slice(0, 12)}`, "badgeMuted"),
          chip(`${t("buildLabel")}: ${buildTag}`, "badgeMuted"),
          chip(t("regFilesCount").replace("{count}", format(files.length)), "badgeMuted"),
          chip(t("regExcludedCount").replace("{count}", format(exclCount)), "badgeMuted"),
          chip(t("regEstimate").replace("{ms}", format(estMs)), "badgeMuted")
        ),
        table(
          ["regFile", "stepReason"],
          pageFiles.map((f) => [
            el("code", "", f),
            el("span", "muted", Array.isArray(reasonsMap[f]) && reasonsMap[f].length ? reasonsMap[f].map(fmtReason).join(", ") : "—"),
          ]),
          "stateEmpty"
        )
      );

      const pagePrev = button("", () => {
        if (runUI.regPage > 0) {
          runUI.regPage -= 1;
          renderRunsView();
        }
      }, "quiet");
      pagePrev.id = "qcRegPagePrev";
      pagePrev.textContent = t("prev");
      pagePrev.disabled = totalPages <= 1 || runUI.regPage <= 0;
      const pageNext = button("", () => {
        if (runUI.regPage + 1 < totalPages) {
          runUI.regPage += 1;
          renderRunsView();
        }
      }, "quiet");
      pageNext.id = "qcRegPageNext";
      pageNext.textContent = t("next");
      pageNext.disabled = totalPages <= 1 || runUI.regPage + 1 >= totalPages;
      const pageInfo = el("span", "muted", totalPages === 0 ? "0 / 0" : `${runUI.regPage + 1} / ${totalPages}`);
      pageInfo.id = "qcRegPageInfo";
      preview.append(el("div", "line", pagePrev, pageInfo, pageNext));

      const shadow = runUI.regPlan.shadow_result;
      if (shadow && typeof shadow === "object") {
        const shadowBox = el("div", "scopeNote");
        shadowBox.id = "qcRegShadowPreview";
        const shadowOrder = Array.isArray(shadow.shadow_order) && shadow.shadow_order.length
          ? shadow.shadow_order.join(", ")
          : "—";
        shadowBox.append(
          chip(`${t("shadowLabel")}: ${shadow.mode || "deterministic_fallback"}`, "badgeMuted"),
          el("span", "muted", shadowOrder)
        );
        preview.append(shadowBox);
      }
    }
    if (runUI.regResult) {
      const outcome = runUI.regResult;
      preview.append(chip(outcome.ok ? t("pass") : outcome.error || t("fail"), outcome.ok ? "" : "fail"));
      if (Number.isInteger(outcome.exit_code)) preview.append(chip(t("exitLabel")+" " + outcome.exit_code));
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
      runUI.projects.length ? runUI.projects.map((p) => [p.project_id, qcRunProjectLabel(p)]) : [["", t("stateEmpty")]],
      runUI.projectId
    );
    projSelect.onchange = () => {
      const next = projSelect.value;
      projSelect.value = runUI.projectId;
      confirmLeaveManualDraft(() => {
        if (selectQCProject(next)) refreshRunsData(next);
      }, () => {
        projSelect.value = runUI.projectId;
      });
    };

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

    projSelect.hidden = !runUI.projects.length;
    const startBtn = button("actionRun", openStartRunModal, "primary", "add");
    startBtn.id = "qcStartRun";
    const toolbar = el(
      "div",
      "title",
      el("div", "line", el("h1", "", runUI.subview === "regression" ? t("regressionRetest") : t("manualTesting")), projSelect),
      el("div", "line", runUI.subview === "manual" ? startBtn : null)
    );

    const cycleBar = el("div", "scopeNote");
    cycleBar.id = "qcCycleBar";
    cycleBar.hidden = !runUI.projectId;
    const evTotal = runUI.runs.reduce(
      (sum, r) => sum + (r.attempts || []).reduce((a, it) => a + (it.evidence?.length || 0), 0),
      0
    );
    const activeProj = runUI.projects.find((p) => p.project_id === runUI.projectId);
    let cycStage = "plan";
    let cycStatus = "offline_ready";
    if (runUI.projectId) {
      try {
        const rawDraft = localStorage.getItem(`synapse.guidedCycle.${runUI.projectId}`);
        const parsed = rawDraft ? JSON.parse(rawDraft) : null;
        if (parsed && typeof parsed === "object") {
          if (parsed.stage) cycStage = String(parsed.stage);
          if (parsed.status) cycStatus = String(parsed.status);
        }
      } catch (_) {
        // Ignore unavailable localStorage in restricted contexts
      }
    }
    const stageLabels = {
      plan: "cycleStagePlan",
      execute: "cycleStageExecute",
      review: "cycleStageReview",
      evaluate_gate: "cycleStageGate",
    };
    const statusLabels = {
      offline_ready: "cycleStatusOfflineReady",
      manual_ready: "cycleStatusOfflineReady",
      running: "cycleStatusRunning",
      paused: "cycleStatusPaused",
      interrupted: "cycleStatusInterrupted",
      uncertain_effect: "cycleStatusUncertain",
      escalated_to_human: "cycleStatusEscalated",
    };
    const stageText = stageLabels[cycStage] ? t(stageLabels[cycStage]) : cycStage;
    const statusText = statusLabels[cycStatus] ? t(statusLabels[cycStatus]) : t("cycleStatusOfflineReady");
    cycleBar.append(
      chip(
        `${activeProj ? qcRunProjectLabel(activeProj) : t("activeProject")} · ${stageText} · ${statusText}`,
        "badgeMuted"
      ),
      chip(`${t("retainedEvidence")}: ${evTotal}`, "badgeMuted")
    );

    if (runUI.subview === "regression") {
      host.replaceChildren(toolbar, subnav, cycleBar, renderRegressionSubview());
      host.style.overflowY = "auto";
      host.style.minHeight = "0";
      return;
    }

    const run = currentRun();
    if (!run) {
      const prereqs = el("div", "card firstLaunch");
      prereqs.id = "qcManualPrereqs";
      const hasProj = Boolean(runUI.projectId);
      const hasApproved = hasProj && runUI.approvedCases.length > 0;
      startBtn.remove();
      const mkItem = (done, key) => el("div", "line", chip(done ? "✓" : "○", done ? "" : "badgeMuted"), el("span", "", t(key)));
      prereqs.append(
        el("h2", "", t("prereqTitle")),
        mkItem(hasProj, "prereqProject"),
        mkItem(hasApproved, "prereqApproved"),
        mkItem(false, "prereqStart"),
        el("div", "actionsRow",
          hasApproved ? startBtn : null,
          button("openTestManagement", () => switchTab("cases"), hasApproved ? "quiet" : "primary", "cases")
        )
      );
      host.replaceChildren(toolbar, subnav, cycleBar, prereqs);
      return;
    }

    const att = currentAttempt(run);
    const leftList = el("div", "scroll");
    for (const item of run.attempts) {
      const b = button("", () => {
        confirmLeaveManualDraft(() => {
          selectQCBuild(item.build_id || undefined);
          runUI.selectedAttemptId = item.attempt_id;
          runUI.selectedOrdinal = item.steps?.[0]?.ordinal || 1;
          syncDraftFromStep(item);
          renderRunsView();
        });
      }, "item");
      b.setAttribute("aria-current", String(att && item.attempt_id === att.attempt_id));
      b.replaceChildren(
        el("b", "", `${item.case_id} · v${item.case_revision} · ${item.title}`),
        el(
          "span",
          "line",
          chip(verdictLabel(item.result), item.result === "failed" ? "fail" : item.result === "passed" ? "" : "badgeMuted"),
          chip(item.parent_id ? t("retestLabel").replace("{build}",()=>item.build_id || "?") : item.build_id || run.build_id, "badgeMuted"),
          item.reason ? el("span", "muted", item.reason) : null
        )
      );
      leftList.append(b);
    }

    const runSelect = el("select");
    runSelect.id = "qcRunSelect";
    runSelect.setAttribute("aria-label", t("manualTesting"));
    options(runSelect, runUI.runs.map(r => [r.run_id, [r.build_id,r.environment,r.run_id.slice(-5)].join(" · ")]), run.run_id);
    runSelect.onchange = () => {
      const nextId = runSelect.value;
      runSelect.value = run.run_id;
      confirmLeaveManualDraft(() => {
        runUI.selectedRunId = nextId;
        const next = currentRun().attempts[0];
        runUI.selectedAttemptId = next.attempt_id;
        runUI.selectedOrdinal = next.steps[0]?.ordinal || 1;
        selectQCBuild(next.build_id || currentRun().build_id);
        syncDraftFromStep(next);
        renderRunsView();
      }, () => { runSelect.value = run.run_id; });
    };
    const left = el(
      "aside",
      "card",
      el("div", "line listhead", runSelect, chip(t(({active:"runActive",paused:"paused",finished:"runFinished"})[run.status]||"unavailable"), "badgeMuted")),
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
          confirmLeaveManualDraft(() => {
            runUI.selectedOrdinal = s.ordinal;
            syncDraftFromStep(att);
            renderRunsView();
          });
        });
        sb.append(`${t("stepOrdinal")} ${s.ordinal} · ${s.verdict==="pending"?t("pendingStep"):verdictLabel(s.verdict)}`);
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
      actualInput.oninput = () => { runUI.draftActual = actualInput.value; updateActions(); };

      const reasonInput = input("text", {
        value: runUI.draftReason,
        maxLength: 300,
        required: false,
        placeholder: t("stepReason"),
      });
      reasonInput.classList.add("qcReason");
      reasonInput.oninput = () => { runUI.draftReason = reasonInput.value; updateActions(); };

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
      const saveStepBtn = button("saveStepResult", async () => {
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
          runUI.dirty = false;
          await refreshRunsData(runUI.projectId);
          toast(t("saved"));
        } catch (err) {
          toast(t(typeof VI !== "undefined" && VI[err] ? err : "unavailable"), true);
        }
      }, "primary", "save");
      saveStepBtn.id = "qcSaveStepBtn";

      const hasPending = steps.some((s) => s.verdict === "pending");
      const finishBtn = button("finishAttempt", async () => {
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
      const locked = finalized || run.status !== "active" || !activeStep;
      const actionHint = hint("");
      actionHint.id = "qcStepActionHint";
      actualInput.disabled = reasonInput.disabled = locked;
      for (const choice of verdictRow.children) choice.disabled = locked;
      function updateActions() {
        const observed = !!runUI.draftActual.trim();
        const selected = runUI.draftVerdict !== "pending";
        const valid = observed || (runUI.draftVerdict !== "passed" && !!runUI.draftReason.trim());
        saveStepBtn.disabled = locked || !selected || !valid;
        runUI.dirty = !locked && (
          activeStep.verdict !== runUI.draftVerdict ||
          (activeStep.actual || "") !== runUI.draftActual ||
          (activeStep.reason || "") !== runUI.draftReason);
        finishBtn.disabled = locked || hasPending || !valid || runUI.dirty;
        if (locked) actionHint.textContent = t("hintRunLocked");
        else if (!selected) actionHint.textContent = t("hintSelectVerdict");
        else if (!valid) actionHint.textContent = t("hintNeedObservation");
        else if (runUI.dirty) actionHint.textContent = t("hintSaveStepFirst");
        else if (hasPending) actionHint.textContent = t("hintPendingSteps");
        else actionHint.textContent = t("hintReadyToFinish");
      }
      updateActions();

      const pauseBtn = button(run.status === "paused" ? "resumeRun" : "pause", () => {
        confirmLeaveManualDraft(async () => {
          await invoke({ op: run.status === "paused" ? "qc_run_resume" : "qc_run_pause", run_id: run.run_id });
          await refreshRunsData(runUI.projectId);
        });
      }, "quiet");
      pauseBtn.id = run.status === "paused" ? "qcResumeRunBtn" : "qcPauseRunBtn";

      pauseBtn.disabled = run.status === "finished";
      const summaryBtn = button("exportSummary", () => openSummaryModal(run), "quiet");
      summaryBtn.id = "qcRunSummaryBtn";

      const secondary = el("div", "controlsSecondary", pauseBtn, summaryBtn);
      const primary = el("div", "controlsPrimary", saveStepBtn, finishBtn);
      const controls = el("div", "controls controlsSplit", secondary, primary);
      const files = el("div","scopeNote");
      for (const item of att.evidence || []) {
        files.append(chip(item.origin + " · " + item.digest.slice(0,12), "badgeMuted"));
      }
      if (runUI.ops.includes("qc_run_attach")) {
        const attach = button("manualEvidence", async () => {
          const pid = run.project_id;
          if (pid !== qcScope.projectId || currentAttempt(currentRun())?.attempt_id !== att.attempt_id) return;
          attach.disabled = true;
          try {
            const picked = await window.__TAURI__.core.invoke("pick_qc_file", {
              projectId:pid, purpose:"attachment:" + att.attempt_id,
            });
            if (!picked) return;
            const ref = await invoke({op:"qc_run_attach", project_id:pid, attempt_id:att.attempt_id,
              source_handle:picked.source_handle, expected_digest:picked.grant.digest, grant:picked.grant});
            if (ref.digest !== picked.grant.digest) throw Error("digest");
            if (pid === qcScope.projectId) await refreshRunsData(pid);
          } catch (error) { toast(t("unavailable"),true); }
          finally { attach.disabled = false; }
        },"quiet");
        attach.id = "qcAttachEvidence";
        files.append(attach);
      }
      if (runUI.ops.includes("qc_finding_list")) {
        const list = button("savedBugDrafts", async () => {
          try {
            const {findings} = await invoke({op:"qc_finding_list",project_id:run.project_id});
            if (qcScope.projectId !== run.project_id) return;
            const items = findings.map(f => el("details","",el("summary","",f.case_id+" · "+f.title),
              el("pre","",f.preview_markdown)));
            dialog(t("bugReports"),[hint(t("noAutoPublish")),...(items.length?items:[hint(t("stateEmpty"))])],null,null,true);
          } catch (error) { toast(t("unavailable"),true); }
        }, "quiet");
        list.id = "qcFindings";
        secondary.append(list);
      }
      if (att.result === "failed" || att.result === "blocked") {
        const bugBtn = button("createBugDraft", async () => {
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
              t("createBugDraft"),
              [
                el("div", "scopeNote", chip(t("localDraftOnly"), "badgeMuted"), chip(`${att.case_id} · ${att.build_id || run.build_id}`, "badgeMuted"), chip(t("manualOrigin"), "badgeMuted")),
                hint(t("noAutoPublish")),
                el("pre", "", draft.preview_markdown),
                el("div", "controls", copyBtn, button("close", () => $("modal").close(), "quiet")),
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
        secondary.append(bugBtn);
        const retestBtn = button("retestCase", () => openRetestModal(run, att), "");
        retestBtn.id = "qcRetestBtn";
        retestBtn.disabled = run.status === "paused";
        secondary.append(retestBtn);
      }
      if (window.qcCasesState?.enabled) {
        secondary.append(
          button("testCases", () => {
            window.qcCasesState.selectedCaseId = att.case_id;
            switchTab("cases");
          }, "quiet")
        );
      }

      const caseAttempts = run.attempts.filter((x) => x.case_id === att.case_id);
      const trailText = caseAttempts.map((x) => `${x.build_id || run.build_id}: ${verdictLabel(x.result)}`).join(" → ");
      const lineage = el("div", "scopeNote");
      lineage.id = "qcAttemptLineage";
      if (caseAttempts.length > 1) {
        lineage.append(
          chip(`${t("buildTrail")}: ${trailText}`, "badgeMuted"),
          chip(`${t("firstAttempt")}: ${verdictLabel(caseAttempts[0].result)}`, "badgeMuted"),
          chip(`${t("latestOutcome")}: ${verdictLabel(caseAttempts[caseAttempts.length - 1].result)}`),
        );
      }
      lineage.append(
        chip(t("evidenceCount").replace("{count}", format((att.evidence || []).length)), "badgeMuted"),
        chip(t("manualTesting"), "badgeMuted")
      );

      right.append(
        el("div", "between", el("h2", "", `${att.case_id} · ${att.title}`), chip(verdictLabel(att.result), att.result === "failed" ? "fail" : "")),
        lineage,
        files,
        stepTabs,
        activeStep
          ? el("div", "info", el("p", "", activeStep.action), hint(`${t("expectedResult")}: ${activeStep.expected}`))
          : null,
        hint(t("resultGuidance")),
        label("actualResult", actualInput),
        verdictRow,
        label("stepReason", reasonInput),
        actionHint,
        controls
      );
    }

    host.replaceChildren(toolbar, subnav, cycleBar, el("div", "split", left, right));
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
      refreshRunsData().catch(() => toast(t("unavailable"), true));
    }
  };

  async function probeRuns() {
    try {
      const caps = window.qcCasesState?.caps || (await invoke({ op: "qc_capabilities" }));
      if (caps && caps.offline_only === true && Array.isArray(caps.enabled_ops) && caps.enabled_ops.includes("qc_run_start")) {
        runUI.ops = caps.enabled_ops;
        runUI.enabled = true;
        window.qcReportSummaryEnabled = caps.enabled_ops.includes("qc_report_summary");
        if (!tabs.includes("runs")) {
          const idx = tabs.indexOf("results");
          tabs.splice(idx >= 0 ? idx : 2, 0, "runs");
          navGroups.runs = "navExecution";
          delete navGroups.results;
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
