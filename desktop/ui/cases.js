// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
"use strict";

(function () {
  const qcState = {
    enabled: false,
    caps: null,
    projects: [],
    projectId: "",
    subview: "cases",
    requirements: [],
    cases: [],
    suites: [],
    coverage: null,
    selectedCaseId: "",
    editor: null,
    dirty: false,
    buildId: "B1",
    reqCounter: 1,
    splitWidth: 320,
    narrowDetail: false,
    lastFocus: null,
  };
  window.qcCasesState = qcState;

  function isNarrowSplit() {
    return window.innerWidth <= 640;
  }

  function syncSplitMode() {
    const split = document.querySelector("#cases .split.resizable");
    if (!split) return;
    const resizer = split.querySelector(".splitResizer");
    const narrow = isNarrowSplit();
    split.classList.toggle("narrowSplit", narrow);
    split.classList.toggle("showDetail", narrow && qcState.narrowDetail);
    if (resizer) {
      resizer.tabIndex = narrow ? -1 : 0;
      resizer.setAttribute("aria-hidden", narrow ? "true" : "false");
      const maxW = Math.max(220, Math.min(540, (split.clientWidth || window.innerWidth || 1000) - 336));
      resizer.setAttribute("aria-valuemax", String(maxW));
      resizer.setAttribute("aria-valuenow", String(Math.max(220, Math.min(maxW, qcState.splitWidth))));
    }
  }
  if (!window.__qcSplitResizeBound) {
    window.__qcSplitResizeBound = true;
    window.addEventListener("resize", syncSplitMode);
  }

  function newEmptyEditor() {
    return {
      case_id: null,
      revision: 0,
      row_version: 0,
      status: "draft",
      title: "",
      priority: "P1",
      preconditions: "",
      test_data: "",
      requirement_refs: "",
      steps: [{ ordinal: 1, action: "", expected: "", input_ref: null }],
    };
  }

  function editorFromCase(c) {
    return {
      case_id: c.case_id,
      revision: c.revision,
      row_version: c.row_version,
      status: c.status,
      title: c.title || "",
      priority: c.priority || "P1",
      preconditions: c.preconditions || "",
      test_data: c.test_data || "",
      requirement_refs: (c.requirement_refs || []).join(", "),
      steps: (c.steps || []).length
        ? c.steps.map((s, i) => ({
            ordinal: i + 1,
            action: s.action || "",
            expected: s.expected || "",
            input_ref: s.input_ref || null,
          }))
        : [{ ordinal: 1, action: "", expected: "", input_ref: null }],
    };
  }

  function qcProjectLabel(p) {
    const matches = qcState.projects.filter((x) => x.name === p.name);
    return matches.length > 1 ? `${p.name} #${p.project_id.slice(-4)}` : p.name;
  }

  let caseSequence = 0;
  async function loadProjectData(projectId) {
    if (!selectQCProject(projectId || "")) return;
    const ticket = ++caseSequence;
    const epoch = qcScope.epoch;
    if (qcState.projectId !== projectId) {
      qcState.selectedCaseId = "";
      qcState.editor = null;
      $("cases").replaceChildren();
    }
    qcState.projectId = projectId || "";
    if (qcScope.build) qcState.buildId = qcScope.build;
    if (!qcState.projectId) {
      qcState.requirements = [];
      qcState.cases = [];
      qcState.suites = [];
      qcState.coverage = null;
      qcState.editor = null;
      qcState.selectedCaseId = "";
      qcState.dirty = false;
    window.qcUpdateContextStrip?.();
      renderCasesView();
      return;
    }
    const [reqRes, caseRes, suiteRes, covRes] = await Promise.all([
      invoke({ op: "qc_requirement_list", project_id: qcState.projectId }),
      invoke({ op: "qc_case_list", project_id: qcState.projectId, include_archived: true }),
      invoke({ op: "qc_suite_list", project_id: qcState.projectId }),
      invoke({ op: "qc_coverage_view", project_id: qcState.projectId, candidate_build: qcState.buildId }),
    ]);
    if (ticket !== caseSequence || epoch !== qcScope.epoch) return;
    qcState.requirements = reqRes.requirements || [];
    qcState.cases = caseRes.cases || [];
    qcState.suites = suiteRes.suites || [];
    qcState.coverage = covRes || null;
    qcState.dirty = false;
    window.qcUpdateContextStrip?.();
    const found = qcState.cases.find((c) => c.case_id === qcState.selectedCaseId) || qcState.cases[0];
    if (found) {
      qcState.selectedCaseId = found.case_id;
      qcState.editor = editorFromCase(found);
    } else {
      qcState.selectedCaseId = "";
      qcState.editor = null;
    }
    renderCasesView();
  }

  async function refreshRelatedData(projectId, opts = {}) {
    if (!projectId || projectId !== qcState.projectId) return;
    const epoch = qcScope.epoch;
    const tasks = [];
    if (opts.requirements) tasks.push(["requirements", invoke({ op: "qc_requirement_list", project_id: projectId })]);
    if (opts.suites) tasks.push(["suites", invoke({ op: "qc_suite_list", project_id: projectId })]);
    if (opts.coverage) tasks.push(["coverage", invoke({ op: "qc_coverage_view", project_id: projectId, candidate_build: qcState.buildId })]);
    if (opts.cases) tasks.push(["cases", invoke({ op: "qc_case_list", project_id: projectId, include_archived: true })]);
    if (!tasks.length) return;
    const results = await Promise.all(tasks.map(([, p]) => p));
    if (epoch !== qcScope.epoch || projectId !== qcState.projectId) return;
    tasks.forEach(([key], idx) => {
      const res = results[idx];
      if (key === "requirements") qcState.requirements = res.requirements || [];
      if (key === "suites") qcState.suites = res.suites || [];
      if (key === "coverage") qcState.coverage = res || null;
      if (key === "cases") qcState.cases = res.cases || [];
    });
    renderCasesView();
  }

  async function loadProjects(preferredId) {
    const epoch = qcScope.epoch;
    const res = await invoke({ op: "qc_project_list" });
    if (epoch !== qcScope.epoch) return;
    qcState.projects = res.projects || [];
    const target = preferredId && qcState.projects.some((p) => p.project_id === preferredId)
      ? preferredId
      : qcState.projects[0]?.project_id || "";
    await loadProjectData(target);
    window.qcUpdateContextStrip?.();
  }
  window.qcRefreshProjects = loadProjects;

  function confirmLeaveDirty(onProceed, onCancel) {
    if (!qcState.dirty) {
      onProceed();
      return;
    }
    const modal = $("modal");
    const form = el("form");
    const heading = el("h2", "", t("dirtyTitle"));
    heading.id = "modalTitle";
    const close = button("", () => {
      modal.close();
      if (onCancel) onCancel();
    }, "icon", "close");
    close.setAttribute("aria-label", t("close"));
    const keepBtn = button("keepEditing", () => {
      modal.close();
      if (onCancel) onCancel();
    }, "quiet");
    const discardBtn = button("discardChanges", () => {
      qcState.dirty = false;
      modal.close();
      onProceed();
    }, "");
    const saveBtn = button("saveChanges", async () => {
      const ok = await saveEditor();
      if (ok) {
        modal.close();
        onProceed();
      }
    }, "primary");
    form.append(
      el("div", "between", heading, close),
      hint(t("dirtyPrompt")),
      el("div", "controls", keepBtn, discardBtn, saveBtn)
    );
    form.onsubmit = (e) => e.preventDefault();
    modal.replaceChildren(form);
    modal.classList.remove("wide");
    if (!modal.open) modal.showModal();
  }

  async function saveEditor() {
    if (!qcState.projectId || !qcState.editor) return false;
    const ed = qcState.editor;
    const titleErr = $("qcTitleError");
    const stepsErr = $("qcStepsError");
    if (titleErr) titleErr.textContent = "";
    if (stepsErr) stepsErr.textContent = "";
    const titleEl = $("qcCaseTitle");
    if (titleEl) titleEl.removeAttribute("aria-invalid");
    ed.steps.forEach((_, idx) => $("qcStepAction" + idx)?.removeAttribute("aria-invalid"));
    if (!ed.title.trim()) {
      if (titleErr) titleErr.textContent = t("caseTitleRequired");
      if (titleEl) {
        titleEl.setAttribute("aria-invalid", "true");
        titleEl.focus();
      }
      toast(t("caseTitleRequired"), true);
      return false;
    }
    const badStepIdx = ed.steps.findIndex((s) => !(s.action || "").trim() && !(s.expected || "").trim());
    if (!ed.steps.length || badStepIdx !== -1) {
      if (stepsErr) stepsErr.textContent = t("caseStepRequired");
      const badEl = $("qcStepAction" + (badStepIdx >= 0 ? badStepIdx : 0));
      badEl?.setAttribute("aria-invalid", "true");
      badEl?.focus();
      toast(t("caseStepRequired"), true);
      return false;
    }
    const refs = ed.requirement_refs
      .split(/[,;\s]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    try {
      const saved = await invoke({
        op: "qc_case_save",
        project_id: qcState.projectId,
        case_id: ed.case_id || null,
        title: ed.title.trim(),
        priority: ed.priority || "P1",
        preconditions: ed.preconditions || "",
        test_data: ed.test_data || "",
        requirement_refs: refs,
        steps: ed.steps.map((s, i) => ({
          ordinal: i + 1,
          action: s.action || "",
          expected: s.expected || "",
          input_ref: s.input_ref || null,
        })),
      });
      qcState.selectedCaseId = saved.case_id;
      qcState.dirty = false;
      await loadProjectData(qcState.projectId);
      toast(t("saved"));
      return true;
    } catch (err) {
      toast(t(typeof VI !== "undefined" && VI[err] ? err : "unavailable"), true);
      return false;
    }
  }

  window.qcStartDesign = (importing) => confirmLeaveDirty(async () => {
    switchTab("cases");
    if (!importing) return openNewProjectModal();
    await loadProjects(qcScope.projectId);
    qcState.subview = "cases";
    if (qcState.projectId) return openImportFlow();
    openNewProjectModal(true);
  });

  function openNewProjectModal(importAfter = false) {
    const field = input("text", { maxLength: 80, placeholder: t("project") });
    const fields = [label("projectName", field)];
    if (importAfter === true) fields.unshift(hint(t("importProjectHint")));
    const action = importAfter === true ? "createImportAction" : "createProjectAction";
    dialog(t("createLocalProject"), fields, action, async () => {
      const name = field.value.trim();
      if (!name) return;
      try {
        const created = await invoke({ op: "qc_project_save", name });
        $("modal").close();
        await loadProjects(created.project_id);
        if (importAfter === true) await openImportFlow();
        toast(t("saved"));
      } catch (err) {
        const errBox = $("formError");
        if (errBox) errBox.textContent = t("invalid");
      }
    });
  }

  function openNewRequirementModal() {
    if (!qcState.projectId) return openNewProjectModal();
    const extId = input("text", { maxLength: 40, placeholder: "AC-01" });
    const titleField = input("text", { maxLength: 120, placeholder: t("requirements") });
    const bodyField = Object.assign(el("textarea"), { rows: 3, maxLength: 4000, required: true });
    dialog(
      t("newRequirement"),
      [label("requirementId", extId), label("requirementTitle", titleField), label("requirementBody", bodyField)],
      "saveRequirement",
      async () => {
        try {
          const savedExtId = extId.value.trim();
          await invoke({
            op: "qc_requirement_save",
            project_id: qcState.projectId,
            external_id: savedExtId,
            doc_id: "local-spec",
            doc_version: "1.0",
            source_anchor: "manual:" + qcState.reqCounter++,
            title: titleField.value.trim() || savedExtId,
            body: bodyField.value.trim(),
          });
          $("modal").close();
          await refreshRelatedData(qcState.projectId, { requirements: true, coverage: true });
          toast(t("requirementSaved").replace("{id}", savedExtId));
        } catch (err) {
          const errBox = $("formError");
          if (errBox) errBox.textContent = t("invalid");
        }
      }
    );
  }

  async function openImportFlow(retry = null) {
    if (!qcState.projectId) return openNewProjectModal();
    if (!retry && qcState.dirty) {
      return confirmLeaveDirty(() => openImportFlow(null));
    }
    try {
      const pid = qcState.projectId;
      const picked = retry?.picked || await window.__TAURI__.core.invoke("pick_qc_file", {
        projectId: pid, purpose: "import",
      });
      if (!picked || pid !== qcScope.projectId) return;
      const selection = {
        project_id: pid, source_handle: picked.source_handle, grant: picked.grant,
        kind: qcState.subview === "requirements" ? "requirements" : "cases",
        sheet_name: retry?.sheet || null, column_mapping: retry?.mapping || null,
      };
      const preview = await invoke({op:"qc_import_preview", ...selection});
      if (pid !== qcScope.projectId) return;
      const body = [
        el("div", "scopeNote",
          chip(t("importRowsCount").replace("{count}", format(preview.row_count || 0)), "badgeMuted"),
          chip(t("importConflicts").replace("{count}", format((preview.conflicts || []).length)), (preview.conflicts || []).length ? "fail" : "badgeMuted"),
          chip(t("importErrors").replace("{count}", format((preview.errors || []).length)), (preview.errors || []).length ? "fail" : "badgeMuted")
        ),
        hint([preview.filename, preview.sheet].filter(Boolean).join(" · "))
      ];
      if ((preview.conflicts || []).length) {
        body.push(el("div", "stateBanner warning", el("span", "", preview.conflicts.join(" | "))));
      }
      if ((preview.errors || []).length) {
        body.push(el("div", "stateBanner warning", el("span", "", preview.errors.join(" | "))));
      }
      const mapLabelKeys = {
        case_id: "mapCaseId",
        action: "mapAction",
        expected: "mapExpected",
        title: "mapTitle",
        preconditions: "preconditions",
        test_data: "mapTestData",
        priority: "mapPriority",
        requirement_refs: "mapRequirementRefs",
      };
      const sheet = input("text", {required:false, value:preview.sheet || ""});
      const fields = new Map();
      if (preview.sheet) body.push(label("sheetName", sheet));
      if (preview.kind === "cases") {
        const mapGrid = el("div", "mapGrid");
        for (const key of new Set(["case_id","action","expected","title","test_data","priority","requirement_refs",
                                   ...Object.keys(preview.column_mapping || {})])) {
          const column = input("text", {required:false, value:preview.column_mapping?.[key] || ""});
          column.id = "qcMap-" + key;
          fields.set(key, column);
          const lbl = mapLabelKeys[key] ? t(mapLabelKeys[key]) : key;
          mapGrid.append(el("label", "blockField", el("span", "", lbl), column));
        }
        body.push(mapGrid);
      }
      const recheck = button("runPreview", () => {
        const mapping = Object.fromEntries(Array.from(fields, ([key, field])=>[key,field.value.trim()]).filter(([,v])=>v));
        openImportFlow({picked, sheet:sheet.value.trim(), mapping: Object.keys(mapping).length ? mapping : null});
      });
      body.push(recheck);
      const blocked = Boolean(preview.truncated || (preview.errors || []).length || (preview.conflicts || []).length);
      if (blocked) {
        const cancelBtn = button("cancel", () => $("modal").close(), "quiet");
        cancelBtn.id = "qcImportCancelBtn";
        body.push(el("div", "controls", cancelBtn));
      }
      const confirmBtn = dialog(
        t("importPreview"),
        body,
        blocked ? null : "confirmImport",
        blocked
          ? null
          : async () => {
              if (pid !== qcScope.projectId || confirmBtn.disabled) return;
              confirmBtn.disabled = true;
              try {
                await invoke({
                  ...selection,
                  op: "qc_import_commit",
                  confirmed: true,
                  request_id: "imp_" + Date.now(),
                });
              } catch (error) {
                $("formError").textContent = t("invalid");
                return;
              }
              $("modal").close();
              await loadProjectData(qcState.projectId);
              toast(t("saved"));
            },
        true
      );
      for (const field of [sheet,...fields.values()]) {
        field.oninput = () => { if (confirmBtn) confirmBtn.disabled = true; };
      }
    } catch (err) {
      toast(t(typeof VI !== "undefined" && VI[err] ? err : "unavailable"), true);
    }
  }

  function statusBadgeKey(status) {
    if (status === "approved") return "caseApproved";
    if (status === "archived") return "caseArchived";
    return "caseDraft";
  }

  let caseSearch = "";
  let caseStatusFilter = "all";
  function renderCasesSubview() {
    const searchInput = input("search", { value: caseSearch, placeholder: t("searchCasesPlaceholder"), required: false });
    searchInput.id = "qcCaseSearch";
    searchInput.setAttribute("aria-label", t("searchCasesPlaceholder"));
    const statusSel = el("select");
    statusSel.id = "qcCaseStatusFilter";
    statusSel.setAttribute("aria-label", t("status"));
    options(statusSel, [["all", t("filterAllStatuses")], ["draft", t("caseDraft")], ["approved", t("caseApproved")], ["archived", t("caseArchived")]], caseStatusFilter);
    const listWrap = el("div", "scroll");
    const populateCaseList = () => {
      const kw = caseSearch.trim().toLowerCase();
      const filtered = qcState.cases.filter((c) => {
        if (caseStatusFilter !== "all" && c.status !== caseStatusFilter) return false;
        if (!kw) return true;
        return [c.case_id, c.title, c.priority].join(" ").toLowerCase().includes(kw);
      });
      const nodes = [];
      for (const c of filtered) {
        const btn = button(
          "",
          () => {
            confirmLeaveDirty(() => {
              qcState.selectedCaseId = c.case_id;
              qcState.editor = editorFromCase(c);
              qcState.dirty = false;
              if (isNarrowSplit()) qcState.narrowDetail = true;
              renderCasesView();
            });
          },
          "item"
        );
        btn.dataset.caseId = c.case_id;
        btn.setAttribute("aria-current", String(c.case_id === qcState.selectedCaseId));
        btn.replaceChildren(
          el("b", "", `${c.case_id} · ${c.title}`),
          el("span", "line", chip(t(statusBadgeKey(c.status)), c.status === "approved" ? "" : "badgeMuted"), chip(c.priority || "P1", "badgeMuted"), "v" + c.revision)
        );
        nodes.push(btn);
      }
      if (!nodes.length) nodes.push(el("div", "empty", icon("cases"), hint(t("stateEmpty"))));
      listWrap.replaceChildren(...nodes);
    };
    searchInput.oninput = () => { caseSearch = searchInput.value; populateCaseList(); };
    statusSel.onchange = () => { caseStatusFilter = statusSel.value; populateCaseList(); };
    populateCaseList();
    listWrap.dataset.filterBarReady = "1";
    const filterBar = el("div", "caseFilterBar", searchInput, statusSel);
    window.__qcPendingCaseFilterBar = filterBar;
    if (!qcState.cases.length) {
      listWrap.replaceChildren(el("div", "empty", icon("cases"), hint(t("stateEmpty"))));
    }
    const left = el(
      "aside",
      "card",
      el("div", "line listhead", el("b", "", t("testCases")), chip(format(qcState.cases.length))),
      window.__qcPendingCaseFilterBar,
      listWrap
    );

    const right = el("article", "card");
    if (!qcState.editor) {
      right.append(
        el(
          "div",
          "empty",
          icon("cases"),
          el("h3", "", t("stateEmpty")),
          button("newCase", () => {
            qcState.editor = newEmptyEditor();
            qcState.dirty = false;
            if (isNarrowSplit()) qcState.narrowDetail = true;
            renderCasesView();
            $("qcCaseTitle")?.focus();
          }, "primary", "add")
        )
      );
    } else {
      const ed = qcState.editor;
      const rememberFocus = (node) => {
        if (!node || !node.id) return;
        qcState.lastFocus = { id: node.id, start: node.selectionStart, end: node.selectionEnd };
      };
      const titleInput = input("text", { value: ed.title, maxLength: 160, required: false });
      titleInput.id = "qcCaseTitle";
      titleInput.onfocus = () => rememberFocus(titleInput);
      titleInput.oninput = () => {
        ed.title = titleInput.value;
        qcState.dirty = true;
        rememberFocus(titleInput);
      };
      const prioSelect = el("select");
      options(prioSelect, [["P0", t("priorityP0")], ["P1", t("priorityP1")], ["P2", t("priorityP2")]], ed.priority);
      prioSelect.onchange = () => {
        ed.priority = prioSelect.value;
        qcState.dirty = true;
      };
      const preInput = input("text", { value: ed.preconditions, maxLength: 400, required: false });
      preInput.oninput = () => {
        ed.preconditions = preInput.value;
        qcState.dirty = true;
      };
      const dataInput = input("text", { value: ed.test_data, maxLength: 400, required: false });
      dataInput.oninput = () => {
        ed.test_data = dataInput.value;
        qcState.dirty = true;
      };
      const refInput = input("text", { value: ed.requirement_refs, maxLength: 200, required: false, placeholder: "AC-01, AC-02" });
      refInput.oninput = () => {
        ed.requirement_refs = refInput.value;
        qcState.dirty = true;
      };

      const stepsBox = el("div", "info");
      ed.steps.forEach((step, idx) => {
        const act = input("text", { value: step.action, maxLength: 600, required: false, placeholder: t("stepOrdinal") + " " + (idx + 1) });
        act.id = "qcStepAction" + idx;
        act.onfocus = () => rememberFocus(act);
        act.oninput = () => {
          step.action = act.value;
          qcState.dirty = true;
          rememberFocus(act);
        };
        const exp = input("text", { value: step.expected, maxLength: 600, required: false, placeholder: t("expectedResult") });
        exp.id = "qcStepExpected" + idx;
        exp.onfocus = () => rememberFocus(exp);
        exp.oninput = () => {
          step.expected = exp.value;
          qcState.dirty = true;
          rememberFocus(exp);
        };
        const up = button("", () => {
          if (idx === 0) return;
          const [moved] = ed.steps.splice(idx, 1);
          ed.steps.splice(idx - 1, 0, moved);
          qcState.dirty = true;
          renderCasesView();
          $("qcStepAction" + (idx - 1))?.focus();
        }, "icon", "up");
        up.disabled = idx === 0;
        up.title = t("moveStepUp");
        up.setAttribute("aria-label", t("moveStepUp"));
        const down = button("", () => {
          if (idx >= ed.steps.length - 1) return;
          const [moved] = ed.steps.splice(idx, 1);
          ed.steps.splice(idx + 1, 0, moved);
          qcState.dirty = true;
          renderCasesView();
          $("qcStepAction" + (idx + 1))?.focus();
        }, "icon", "down");
        down.disabled = idx >= ed.steps.length - 1;
        down.title = t("moveStepDown");
        down.setAttribute("aria-label", t("moveStepDown"));
        const del = button("", () => {
          if (ed.steps.length <= 1) return;
          ed.steps.splice(idx, 1);
          qcState.dirty = true;
          renderCasesView();
          $("qcStepAction" + Math.min(idx, ed.steps.length - 1))?.focus();
        }, "icon", "close");
        del.disabled = ed.steps.length <= 1;
        del.title = t("removeStep");
        del.setAttribute("aria-label", t("removeStep"));
        stepsBox.append(el("div", "line stepRow", chip(String(idx + 1)), act, exp, el("span", "stepActions", up, down, del)));
      });
      const stepsErrNode = el("div", "fieldError");
      stepsErrNode.id = "qcStepsError";
      stepsErrNode.setAttribute("role", "alert");
      stepsBox.append(
        stepsErrNode,
        button("addStep", () => {
          ed.steps.push({ ordinal: ed.steps.length + 1, action: "", expected: "", input_ref: null });
          qcState.dirty = true;
          renderCasesView();
        }, "quiet", "add")
      );

      const saveBtn = button("saveChanges", saveEditor, "primary", "save");
      saveBtn.id = "qcSaveCase";
      const controls = el("div", "controls", chip(t(statusBadgeKey(ed.status)), ed.status === "approved" ? "" : "badgeMuted"));
      if (ed.case_id) {
        const dupBtn = button("duplicateCase", () => {
          ed.case_id = null;
          ed.revision = 0;
          ed.status = "draft";
          ed.title = ed.title + " " + t("copySuffix").trim();
          qcState.dirty = true;
          renderCasesView();
        }, "quiet");
        const lintBtn = button("details", async () => {
        const res = await invoke({ op: "qc_case_lint", project_id: qcState.projectId });
        dialog(t("testCases"), [
          el("pre", "", JSON.stringify({ missing_fields: res.missing_fields, missing_oracles: res.missing_oracles, passed: res.lint_result?.passed }, null, 2)),
        ]);
      }, "quiet");
      controls.append(dupBtn, lintBtn);
      }
      if (ed.case_id && ed.status === "draft") {
        const appBtn = button("approveCase", async () => {
          try {
            await invoke({
              op: "qc_case_approve",
              project_id: qcState.projectId,
              case_id: ed.case_id,
              revision: ed.revision,
              expected_revision: ed.row_version,
              request_id: `app_${ed.case_id}_${ed.revision}_${Date.now()}`,
            });
            await loadProjectData(qcState.projectId);
            toast(t("stateSuccess"));
          } catch (err) {
            toast(t(typeof VI !== "undefined" && VI[err] ? err : "unavailable"), true);
          }
        }, "", "save");
        appBtn.id = "qcApproveCase";
        controls.append(appBtn);
      }
      if (ed.case_id && ed.status !== "archived") {
        const archBtn = button("archiveCase", () => {
          confirmLeaveDirty(async () => {
            await invoke({
              op: "qc_case_archive",
              project_id: qcState.projectId,
              case_id: ed.case_id,
              revision: ed.revision,
              expected_row_version: ed.row_version,
              request_id: `arch_${ed.case_id}_${ed.revision}_${Date.now()}`,
            });
            await loadProjectData(qcState.projectId);
          });
        }, "quiet");
        controls.append(archBtn);
      }
      controls.append(el("span", "spacer"), saveBtn);

      const backBtn = button("backToList", () => {
        qcState.narrowDetail = false;
        const splitEl = document.querySelector("#cases .split.resizable");
        if (splitEl) splitEl.classList.remove("showDetail");
        const focusBtn = [...left.querySelectorAll("button.item")].find((node) => node.dataset.caseId === qcState.selectedCaseId)
          || left.querySelector("button.item");
        focusBtn?.focus();
      }, "quiet", "left");
      backBtn.id = "qcBackToList";
      const titleErrNode = el("div", "fieldError");
      titleErrNode.id = "qcTitleError";
      titleErrNode.setAttribute("role", "alert");
      right.append(
        el("div", "between", el("div", "line", backBtn, el("h2", "", ed.case_id ? `${ed.case_id} · v${ed.revision}` : t("newCase")))),
        el("div", "line", label("caseName", titleInput), label("priorityLabel", prioSelect)),
        titleErrNode,
        el("div", "line", label("preconditions", preInput), label("testData", dataInput)),
        label("caseReference", refInput),
        el("h3", "", t("steps")),
        stepsBox,
        controls
      );
    }

    const narrow = isNarrowSplit();
    const resizer = el("div", "splitResizer");
    resizer.tabIndex = narrow ? -1 : 0;
    resizer.setAttribute("role", "separator");
    resizer.setAttribute("aria-orientation", "vertical");
    resizer.setAttribute("aria-valuemin", "220");
    resizer.setAttribute("aria-valuemax", "540");
    resizer.setAttribute("aria-valuenow", String(qcState.splitWidth));
    resizer.setAttribute("aria-hidden", narrow ? "true" : "false");
    resizer.setAttribute("aria-label", t("resizePane"));
    const split = el("div", "split resizable", left, resizer, right);
    split.classList.toggle("narrowSplit", narrow);
    split.classList.toggle("showDetail", narrow && qcState.narrowDetail);
    split.style.setProperty("--split-left", qcState.splitWidth + "px");
    const getMaxSplit = () => Math.max(220, Math.min(540, (split.clientWidth || window.innerWidth || 1000) - 336));
    const applySplitWidth = (px) => {
      const maxW = getMaxSplit();
      const w = Math.round(Math.max(220, Math.min(maxW, px)));
      qcState.splitWidth = w;
      split.style.setProperty("--split-left", w + "px");
      resizer.setAttribute("aria-valuenow", String(w));
      resizer.setAttribute("aria-valuemax", String(maxW));
    };
    resizer.onpointerdown = (ev) => {
      if (isNarrowSplit() || ev.button !== 0) return;
      ev.preventDefault();
      const startX = ev.clientX;
      const startWidth = qcState.splitWidth;
      try { resizer.setPointerCapture(ev.pointerId); } catch (_) { /* Synthetic mouse events omit pointer capture. */ }
      const cleanup = () => {
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onEnd);
        window.removeEventListener("pointercancel", onEnd);
        window.removeEventListener("keydown", onKey, true);
      };
      const onMove = (moveEv) => applySplitWidth(startWidth + (moveEv.clientX - startX));
      const onEnd = () => cleanup();
      const onKey = (keyEv) => {
        if (keyEv.key === "Escape") {
          keyEv.preventDefault();
          applySplitWidth(startWidth);
          cleanup();
        }
      };
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onEnd);
      window.addEventListener("pointercancel", onEnd);
      window.addEventListener("keydown", onKey, true);
    };
    resizer.onkeydown = (ev) => {
      if (isNarrowSplit() || ev.isComposing || ev.keyCode === 229) return;
      const step = ev.shiftKey ? 48 : 16;
      if (ev.key === "ArrowRight") { ev.preventDefault(); applySplitWidth(qcState.splitWidth + step); }
      else if (ev.key === "ArrowLeft") { ev.preventDefault(); applySplitWidth(qcState.splitWidth - step); }
      else if (ev.key === "Home") { ev.preventDefault(); applySplitWidth(220); }
      else if (ev.key === "End") { ev.preventDefault(); applySplitWidth(getMaxSplit()); }
      else if (ev.key === "Enter") { ev.preventDefault(); applySplitWidth(320); toast(t("splitReset")); }
    };
    return split;
  }

  function renderRequirementsSubview() {
    const rows = qcState.requirements.map((r) => [
      el("code", "", r.external_id),
      truncate(r.title || r.external_id),
      r.doc_version,
      r.conflict_flag ? chip(t("gapRequirementConflict"), "fail") : chip(t("requirementClear")),
      r.source_anchor,
    ]);
    return el(
      "div",
      "info",
      el("div", "between", el("h3", "", t("requirements")), button("newRequirement", openNewRequirementModal, "primary", "add")),
      table(["requirementId", "requirementTitle", "version", "status", "sourceAnchor"], rows, "stateEmpty")
    );
  }

  function openSuiteEditorModal(existing = null) {
    if (!qcState.projectId) return openNewProjectModal();
    const sid = input("text", { maxLength: 40, placeholder: "smoke", value: existing?.suite_id || "", readOnly: Boolean(existing) });
    const sname = input("text", { maxLength: 80, placeholder: t("suiteNamePlaceholder"), value: existing?.name || "" });
    const preselected = new Set(
      existing
        ? (existing.cases || []).map((m) => `${m.case_id}::${m.case_revision}`)
        : qcState.cases.filter((c) => c.status === "approved").map((c) => `${c.case_id}::${c.revision}`)
    );
    const countChip = chip("", "badgeMuted");
    countChip.id = "qcSuiteSelectedCount";
    const checks = qcState.cases.map((c) => {
      const box = input("checkbox", { required: false, checked: preselected.has(`${c.case_id}::${c.revision}`) });
      box.dataset.caseId = c.case_id;
      box.dataset.revision = String(c.revision);
      const row = el(
        "label",
        "switch",
        box,
        el("span", "", `${c.case_id} · v${c.revision} · ${t(statusBadgeKey(c.status))} · ${c.title}`)
      );
      return { box, row };
    });
    const updateCount = () => {
      const n = checks.filter((x) => x.box.checked).length;
      countChip.textContent = t("suiteSelectedCount").replace("{count}", format(n));
    };
    checks.forEach((x) => { x.box.onchange = updateCount; });
    updateCount();
    const picker = el("div", "suitePicker", ...(checks.length ? checks.map((x) => x.row) : [hint(t("stateEmpty"))]));
    dialog(
      existing ? t("editSuiteMembers") : t("newSuite"),
      [label("suiteId", sid), label("suiteName", sname), el("div", "between", el("strong", "", t("suiteMembers")), countChip), picker],
      "saveSuite",
      async () => {
        const savedName = sname.value.trim();
        const members = checks
          .filter((x) => x.box.checked)
          .map((x) => [x.box.dataset.caseId, Number(x.box.dataset.revision)]);
        await invoke({
          op: "qc_suite_save",
          project_id: qcState.projectId,
          suite_id: sid.value.trim(),
          name: savedName,
          cases: members,
        });
        $("modal").close();
        await refreshRelatedData(qcState.projectId, { suites: true, coverage: true });
        toast(t("suiteSaved").replace("{name}", savedName));
      },
      true
    );
  }

  function renderSuitesSubview() {
    const addSuite = button("newSuite", () => openSuiteEditorModal(null), "primary", "add");
    const caseStatus = new Map(qcState.cases.map((c) => [c.case_id, c.status]));
    const rows = qcState.suites.map((s) => {
      const members = s.cases || [];
      const approvedCnt = members.filter((m) => caseStatus.get(m.case_id) === "approved").length;
      const draftCnt = members.length - approvedCnt;
      const editBtn = button("editSuiteMembers", () => openSuiteEditorModal(s), "quiet");
      return [
        el("code", "", s.suite_id),
        el("span", "line", s.name, chip(`v${s.revision || 1}`, "badgeMuted")),
        format(members.length),
        t("suiteDraftCount").replace("{approved}", format(approvedCnt)).replace("{draft}", format(draftCnt)),
        editBtn,
      ];
    });
    return el("div", "info", el("div", "between", el("h3", "", t("testSuites")), addSuite), table(["suiteId", "suiteName", "suiteSize", "status", ""], rows, "stateEmpty"));
  }

  function coverageStateChip(r) {
    if (r.state === "stale") return chip(t("coverageStale"), "fail");
    if (r.state === "failed") return chip(t("markFailed"), "fail");
    if (r.state === "proposed") return chip(t("coverageProposed"), "badgeMuted");
    if (r.state === "reviewed") return chip(t("coverageReviewed"), "badgeMuted");
    if (r.state === "covered") {
      return r.verified_evidence_ref || r.evidence_verified === true
        ? chip(t("evidenceVerified"))
        : chip(t("coveragePassedUnconfirmed"), "badgeMuted");
    }
    return chip(t("coverageUntested"), "badgeMuted");
  }

  function renderCoverageSubview() {
    const cov = qcState.coverage;
    const summary = cov
      ? el(
          "div",
          "queueGrid",
          el("div", "queueCard", el("div", "queueHead", el("span", "", t("coverage"))), el("strong", "", cov.design_ratio === "unknown" ? t("zeroDenominator") : cov.design_ratio), el("p", "", t("caseApproved"))),
          el("div", "queueCard", el("div", "queueHead", el("span", "", t("buildLabel") + " " + cov.candidate_build)), el("strong", "", cov.verified_ratio === "unknown" ? t("zeroDenominator") : cov.verified_ratio), el("p", "", cov.verified_passed > 0 ? t("evidenceVerified") : t("coverageUntested")))
        )
      : hint(t("stateEmpty"));
    const rows = (cov?.rows || []).map((r) => {
      const linked = r.linked_cases || [];
      const hasVerified = Boolean(r.verified_evidence_ref || r.evidence_verified === true);
      const oracleCell = r.missing_oracle
        ? chip(t("missingExpected"), "fail")
        : linked.length
          ? chip(t("oraclePresent"), "badgeMuted")
          : chip(t("noLinkedCases"), "badgeMuted");
      const evidenceCell = hasVerified
        ? chip(t("evidenceVerified"))
        : linked.length
          ? chip(t("evidenceUnconfirmed"), "badgeMuted")
          : chip(t("noLinkedCases"), "badgeMuted");
      return [
        el("code", "", r.requirement_id),
        coverageStateChip(r),
        linked.join(", ") || "—",
        oracleCell,
        evidenceCell,
      ];
    });
    return el("div", "info", summary, table(["requirementId", "status", "testCases", "expectedResult", "evidenceSource"], rows, "stateEmpty"));
  }

  function renderCasesView() {
    const host = $("cases");
    if (!host || !qcState.enabled) return;

    if (!qcState.projects.length) {
      const ops = qcState.caps?.enabled_ops || [];
      const create = button("createLocalProject", () => openNewProjectModal(), "primary", "add");
      create.id = "qcNewProject";
      create.disabled = !ops.includes("qc_project_save");
      const upload = button("importCases", () => openNewProjectModal(true), "quiet", "sources");
      upload.id = "qcImportCases";
      upload.disabled = create.disabled || !ops.includes("qc_import_preview");
      host.replaceChildren(
        el("div", "title", el("h1", "", t("testManagement"))),
        el("div", "card firstLaunch", el("h2", "", t("firstLaunchTitle")),
          startSteps(0), hint(t(create.disabled ? "phaseNotReady" : "firstTask")),
          el("div", "actionsRow", create, upload))
      );
      return;
    }
    const projSelect = el("select");
    projSelect.id = "qcProjectSelect";
    projSelect.setAttribute("aria-label", t("activeProject"));
    options(
      projSelect,
      qcState.projects.length ? qcState.projects.map((p) => [p.project_id, qcProjectLabel(p)]) : [["", t("stateEmpty")]],
      qcState.projectId
    );
    projSelect.onchange = () => {
      const next = projSelect.value;
      projSelect.value = qcState.projectId;
      confirmLeaveDirty(
        () => loadProjectData(next),
        () => {
          projSelect.value = qcState.projectId;
        }
      );
    };

    const newProjBtn = button("createLocalProject", openNewProjectModal, "", "projects");
    newProjBtn.id = "qcNewProject";
    const newCaseBtn = button("newCase", () => {
      if (!qcState.projectId) return openNewProjectModal();
      confirmLeaveDirty(() => {
        qcState.subview = "cases";
        qcState.editor = newEmptyEditor();
        qcState.dirty = false;
        if (isNarrowSplit()) qcState.narrowDetail = true;
        renderCasesView();
        $("qcCaseTitle")?.focus();
      });
    }, "primary", "add");
    newCaseBtn.id = "qcNewCase";
    const importBtn = button("importCases", openImportFlow, "", "sources");
    importBtn.id = "qcImportCases";
    const checklistBtn = button("checklist", async () => {
      try {
        const context = JSON.stringify(qcState.editor || {}).toLowerCase();
        const fields = ["email","password","number","date","phone","url"].filter(key => context.includes(key));
        const res = await invoke({ op: "qc_checklist_query", fields: fields.length ? fields : ["text"] });
        const rawFields = res.result?.fields;
        const nodes = [el("div", "badgeRow", chip(t("assistantDeterministic"), "badgeMuted"), chip(t("offlineReady")))];
        if (rawFields && typeof rawFields === "object" && Object.keys(rawFields).length) {
          const grid = el("div", "checklistGrid");
          for (const [fname, checks] of Object.entries(rawFields)) {
            const ul = el("ul");
            for (const item of (Array.isArray(checks) ? checks : [String(checks)])) {
              ul.append(el("li", "", String(item)));
            }
            grid.append(el("div", "checklistCard", el("strong", "", fname), ul));
          }
          nodes.push(grid);
        } else {
          nodes.push(el("pre", "", JSON.stringify(res.result || {}, null, 2)));
        }
        const copyBtn = button("copy", async () => {
          try { await navigator.clipboard.writeText(JSON.stringify(res.result || {}, null, 2)); copyBtn.textContent = t("copied"); }
          catch (_) { toast(t("unavailable"), true); }
        }, "quiet");
        nodes.push(el("div", "controls", copyBtn, button("close", () => $("modal").close(), "quiet")));
        dialog(t("checklistModalTitle"), nodes, null, null, true);
      } catch (_) {
        toast(t("unavailable"), true);
      }
    }, "quiet", "review");
    checklistBtn.id = "qcChecklistBtn";
    const aiDraftBtn = button("askAI", () => {
      if (typeof window.openContextualProposal === "function") {
        window.openContextualProposal("draft_cases", {
          project_id: qcState.projectId,
          case_id: qcState.editor?.case_id || null,
          title: qcState.editor?.title || "",
          requirements: qcState.requirements.map((r) => r.external_id),
        });
      }
    }, "quiet", "chat");
    aiDraftBtn.id = "qcAiDraftBtn";

    const subnav = el("div", "subnav designSubbar");
    const subTabs = el("div", "line");
    for (const [id, key, elId] of [
      ["requirements", "requirements", "qcSubReqs"],
      ["cases", "testCases", "qcSubCases"],
      ["suites", "testSuites", "qcSubSuites"],
      ["coverage", "coverageRtm", "qcSubCoverage"],
    ]) {
      const b = button(key, () => {
        qcState.subview = id;
        renderCasesView();
      });
      b.id = elId;
      if (qcState.subview === id) b.setAttribute("aria-current", "page");
      subTabs.append(b);
    }
    const utils = el("div", "designUtilities", importBtn, newProjBtn, checklistBtn, aiDraftBtn);
    subnav.append(subTabs, utils);

    const toolbar = el("div", "title", el("div", "line", el("h1", "", t("testManagement")), projSelect), newCaseBtn);
    let content;
    if (qcState.subview === "requirements") {
      content = renderRequirementsSubview();
    } else if (qcState.subview === "suites") {
      content = renderSuitesSubview();
    } else if (qcState.subview === "coverage") {
      content = renderCoverageSubview();
    } else {
      content = renderCasesSubview();
    }
    host.replaceChildren(toolbar, subnav, content);
    if (qcState.subview === "cases") syncSplitMode();
    if (qcState.subview === "cases" && qcState.lastFocus?.id) {
      const target = $(qcState.lastFocus.id);
      if (target && typeof target.focus === "function") {
        target.focus();
        try {
          if (Number.isInteger(qcState.lastFocus.start) && Number.isInteger(qcState.lastFocus.end)) {
            target.setSelectionRange(qcState.lastFocus.start, qcState.lastFocus.end);
          }
        } catch (_) {
          // Non-text inputs ignore selection ranges.
        }
      }
    }
  }

  const origTranslate = translate;
  translate = function () {
    origTranslate();
    const tabBtn = $("tab-cases");
    if (tabBtn) {
      const labelSpan = tabBtn.querySelector("span");
      if (labelSpan) labelSpan.textContent = t("testCases");
      tabBtn.title = t("testManagement");
      tabBtn.setAttribute("aria-label", t("testManagement"));
    }
    if (active === "cases") {
      $("heading").textContent = t("testManagement");
      if (qcState.enabled) renderCasesView();
    }
  };

  const origSwitchTab = switchTab;
  switchTab = function (tab) {
    origSwitchTab(tab);
    if (tab === "cases" && qcState.enabled) {
      $("heading").textContent = t("testManagement");
      if (!qcState.projects.length || qcState.projectId !== qcScope.projectId || (!qcState.dirty && qcScope.build && qcScope.build !== qcState.buildId)) loadProjects(qcScope.projectId).catch(() => toast(t("unavailable"), true));
      else renderCasesView();
    }
  };

  async function probeCapabilities() {
    try {
      const caps = await invoke({ op: "qc_capabilities" });
      if (caps && caps.offline_only === true && Array.isArray(caps.enabled_ops) && caps.enabled_ops.includes("qc_case_save")) {
        qcState.enabled = true;
        qcState.caps = caps;
        if (!tabs.includes("cases")) {
          tabs.splice(1, 0, "cases");
          navGroups.cases = "navManagement";
        }
        translate();
        if (active) switchTab(active);
      }
    } catch (_) {
      // Backend does not advertise QC workbench ops; keep tab unmounted.
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", probeCapabilities);
  } else {
    probeCapabilities();
  }
})();
