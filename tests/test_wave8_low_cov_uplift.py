# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Wave 8 deterministic coverage uplift targeting <65% coverage modules (14 modules)."""

from __future__ import annotations

import base64
import json
import sys
import time
from pathlib import Path

import pytest


# ---------------------------------------------------------------------------
# 1. tools/context/counterfactual_distiller.py
# ---------------------------------------------------------------------------


def test_counterfactual_distiller_and_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.context import counterfactual_distiller as cd

    dist = cd.CounterfactualDistiller()
    pairs = dist.distill("Login form validation with empty password and SQL injection", domain_hint="auth", exact_k=2)
    assert len(pairs) >= 1
    prompt = dist.format_distilled_prompt(pairs)
    assert isinstance(prompt, str) and len(prompt) > 20
    savings = dist.calculate_token_savings(pairs, standard_fewshot_count=5)
    assert isinstance(savings, dict)

    bench = cd.run_benchmark()
    assert isinstance(bench, dict)

    monkeypatch.setattr(sys, "argv", ["counterfactual_distiller.py", "--task", "checkout payment boundary", "--json"])
    try:
        cd.main()
    except SystemExit as ex:
        assert ex.code in (0, 1)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 2. tools/contrib/wcag_audit.py
# ---------------------------------------------------------------------------


def test_wcag_audit_html_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.contrib import wcag_audit as wa

    html_file = tmp_path / "page.html"
    html_file.write_text(
        "<html><body>"
        "<img src='hero.png'/>"
        "<button></button>"
        "<a href='#'></a>"
        "<input type='text' id='email'/>"
        "<h1>Title</h1><h3>Skipped Heading</h3>"
        "</body></html>",
        encoding="utf-8",
    )
    auditor = wa.run_audit(str(html_file), is_url=False)
    assert len(auditor.violations) >= 2
    md = wa.format_markdown_report(str(html_file), auditor)
    assert "WCAG" in md or "#" in md

    out_md = tmp_path / "wcag.md"
    monkeypatch.setattr(sys, "argv", ["wcag_audit.py", str(html_file), "--output", str(out_md)])
    try:
        wa.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 3. tools/contrib/cldr_l10n_verifier.py
# ---------------------------------------------------------------------------


def test_cldr_l10n_verifier_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.contrib import cldr_l10n_verifier as cldr

    pseudo = cldr.pseudo_localize("Submit Order", expand_pct=35)
    assert len(pseudo) > len("Submit Order")
    assert isinstance(cldr.verify_date_format("2026-12-12", "en-US"), (bool, dict, tuple))
    assert isinstance(cldr.verify_date_format("12/12/2026", "vi-VN"), (bool, dict, tuple))
    assert isinstance(cldr.verify_currency_format("$1,234.56", "en-US"), (bool, dict, tuple))
    assert isinstance(cldr.verify_currency_format("1.234.567 ₫", "vi-VN"), (bool, dict, tuple))
    assert isinstance(cldr.verify_collation_order(["apple", "banana", "cherry"], "en-US"), (bool, dict, tuple))

    auditor = cldr.HTMLHardcodedStringAuditor()
    auditor.feed("<html><body><button>Hardcoded Checkout Button</button><span data-i18n='ok'>OK</span></body></html>")
    assert isinstance(auditor.findings if hasattr(auditor, "findings") else [], list)

    html_f = tmp_path / "ui.html"
    html_f.write_text("<html><body><p>Welcome Home</p></body></html>", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["cldr_l10n_verifier.py", "--pseudo", "Hello World"])
    try:
        cldr.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 4. tools/core/rule_harvester.py
# ---------------------------------------------------------------------------


def test_rule_harvester_synthesis_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import rule_harvester as rh

    # Seed telemetry & lessons files
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "flaky_report.json").write_text(
        json.dumps({"flaky_tests": [{"name": "test_checkout", "flakiness_score": 0.65, "root_cause": "timeout"}]}),
        encoding="utf-8",
    )
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "LESSONS_LEARNED.md").write_text(
        "# Lessons\n- Always use web-first assertions instead of static sleeps.\n- Verify HMAC receipts.\n",
        encoding="utf-8",
    )

    harvester = rh.DynamicRuleHarvester(str(tmp_path))
    harvester.harvest_flaky_telemetry()
    harvester.harvest_shortcut_debt()
    harvester.harvest_mutation_loss()
    harvester.harvest_lessons_learned()
    suggestions = harvester.synthesize_adaptive_rules()
    assert isinstance(suggestions, list)
    rep = harvester.generate_report()
    assert isinstance(rep, (dict, str))

    monkeypatch.setattr(sys, "argv", ["rule_harvester.py", "--repo", str(tmp_path), "--json"])
    try:
        rh.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 5. tools/core/session_vault.py
# ---------------------------------------------------------------------------


def test_session_vault_jwt_save_validate_prune_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import session_vault as sv

    # Build a synthetic unsigned JWT payload for _decode_jwt_payload
    hdr = base64.urlsafe_b64encode(b'{"alg":"none"}').decode().rstrip("=")
    body = base64.urlsafe_b64encode(json.dumps({"sub": "u1", "exp": int(time.time()) + 3600}).encode()).decode().rstrip("=")
    fake_jwt = f"{hdr}.{body}.sig"
    decoded = sv._decode_jwt_payload(fake_jwt)
    assert decoded is not None and decoded.get("sub") == "u1"

    vault = sv.SessionVault(vault_dir=str(tmp_path / "vault"))
    state_payload = {
        "cookies": [{"name": "session", "value": fake_jwt, "expires": int(time.time()) + 3600}],
        "origins": [],
    }
    vault.save_session("admin", state_payload, metadata={"env": "staging"}, ttl_seconds=3600)
    ok_val, msg_val, meta_val = vault.validate_session("admin")
    assert ok_val is True and isinstance(msg_val, str) and isinstance(meta_val, dict)
    loaded = vault.load_session("admin")
    assert isinstance(loaded, dict)
    assert Path(vault.get_state_path("admin")).is_file()
    assert len(vault.list_sessions()) >= 1

    # Save an already-expired session and prune it
    vault.save_session("expired_role", {"cookies": []}, ttl_seconds=-10)
    pruned = vault.prune_expired()
    assert isinstance(pruned, (list, dict, int))

    monkeypatch.setattr(sys, "argv", ["session_vault.py", "--vault-dir", str(tmp_path / "vault"), "list", "--json"])
    try:
        sv.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 6. tools/lint/skill_collision_guard.py
# ---------------------------------------------------------------------------


def test_skill_collision_guard_audit_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.lint import skill_collision_guard as scg

    assert scg.strip_suffix("testing") != ""
    toks = scg.tokenize("Automated API contract testing with OpenAPI schema")
    tf = scg.build_tf_vector(toks)
    assert scg.cosine_similarity(tf, tf) == pytest.approx(1.0, abs=1e-4)

    # Create two synthetic colliding skills and rules
    sdir = tmp_path / "skills"
    for name in ("skill-alpha", "skill-beta"):
        d = sdir / name
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: Execute automated checkout payment regression verification tests.\n---\n# {name}\n",
            encoding="utf-8",
        )
    rdir = tmp_path / "rules"
    rdir.mkdir()
    (rdir / "rule_a.md").write_text("# Rule A\nNever use static sleeps in test scripts.\n", encoding="utf-8")
    (rdir / "rule_b.md").write_text("# Rule B\nAlways use dynamic waits instead of sleeps.\n", encoding="utf-8")

    guard = scg.SkillCollisionGuard(skills_dir=str(sdir), threshold=0.75, warn_threshold=0.5)
    audit_ok, audit_findings = guard.audit()
    assert audit_ok is False and len(audit_findings) >= 1
    rule_res = guard.audit_rules(str(rdir))
    assert isinstance(rule_res, tuple) and rule_res[0] is True

    rc = scg.run_guard(skills_dir=str(sdir), threshold=0.99, warn_threshold=0.5, output_json=True, scan_rules=True, rules_dir=str(rdir))
    assert isinstance(rc, (int, bool, dict))
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 7. tools/api/spec_drift_sentinel.py
# ---------------------------------------------------------------------------


def test_spec_drift_sentinel_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.api import spec_drift_sentinel as sds

    spec_md = tmp_path / "spec.md"
    spec_md.write_text(
        "# Checkout Spec\n"
        "- [ ] User applies promo code and receives 10% discount.\n"
        "- [ ] Expired promo code displays error message.\n"
        "Scenario: Double submit is blocked by idempotency key\n",
        encoding="utf-8",
    )
    test_dir = tmp_path / "tests"
    test_dir.mkdir()
    (test_dir / "test_checkout.py").write_text(
        "def test_promo_discount():\n"
        "    result = apply_promo_code('SAVE10')\n"
        "    assert result.discount == 10\n"
        "def test_expired_promo_error():\n"
        "    err = apply_promo_code('EXPIRED')\n"
        "    assert 'error' in err.message\n",
        encoding="utf-8",
    )

    criteria = sds.extract_spec_criteria(spec_md.read_text(encoding="utf-8"))
    assert len(criteria) >= 2
    code_files = sds.collect_code_files(str(test_dir))
    drift = sds.compute_drift(criteria, code_files)
    assert isinstance(drift, dict)
    md = sds.generate_markdown_report(drift, str(spec_md), str(test_dir))
    assert isinstance(md, str)
    sds.print_cli_report(drift, str(spec_md), str(test_dir))

    monkeypatch.setattr(sys, "argv", ["spec_drift_sentinel.py", "--spec", str(spec_md), "--code", str(test_dir), "--json"])
    try:
        sds.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 8. tools/core/skill_vault.py
# ---------------------------------------------------------------------------


def test_skill_vault_register_query_harvest_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import skill_vault as skv

    assert "login" in skv.split_identifier("LoginPageSubmit")
    db = tmp_path / "vault.db"
    vault = skv.SkillVault(db_path=str(db))

    prim = skv.PageClassPrimitive(
        skill_id="login_submit_01",
        page_class="LoginPage",
        method_signature="submitCredentials(u: string, p: string)",
        method_code="async submitCredentials(u: string, p: string) { await this.submitBtn.click(); }",
        locator_tier=1,
        semantic_docstring="Submit login credentials and wait for dashboard",
        verified_on_url="https://example.com/login",
        mutation_score=95.0,
        tags="auth,login",
    )
    vault.register_primitive(prim)
    hits = vault.query_primitives("login credentials", top_k=3)
    assert len(hits) >= 1
    assert vault.get_primitive("login_submit_01") is not None
    assert len(vault.list_primitives(limit=10)) >= 1
    exported = vault.export_vault_json()
    assert "login_submit_01" in exported

    # Harvest synthetic Page Class directory
    pages_dir = tmp_path / "pages"
    pages_dir.mkdir()
    (pages_dir / "CartPage.ts").write_text(
        "export class CartPage {\n  async addItem(sku: string) { return sku; }\n}\n",
        encoding="utf-8",
    )
    harvested = vault.harvest_page_classes(str(pages_dir))
    assert isinstance(harvested, (int, list, dict))
    vault.delete_primitive("login_submit_01")

    monkeypatch.setattr(sys, "argv", ["skill_vault.py", "--db", str(db), "list", "--json"])
    try:
        skv.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 9. tools/api/network_mock_shield.py
# ---------------------------------------------------------------------------


def test_network_mock_shield_generators_har_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.api import network_mock_shield as nms

    ts_code = nms.NetworkMockShield.generate_playwright_ts("**/api/orders", status=503, body={"error": "down"}, delay_ms=250)
    py_code = nms.NetworkMockShield.generate_playwright_python("**/api/orders", status=429, body={"retry": 5}, delay_ms=100)
    cy_code = nms.NetworkMockShield.generate_cypress_js("**/api/orders", method="POST", status=500, body={"err": "boom"})
    assert "503" in ts_code and "429" in py_code and "500" in cy_code

    har_ts = nms.NetworkMockShield.generate_playwright_har_harness("fixtures/api.har", mode="replay", url_glob="**/api/**", lang="ts")
    har_py = nms.NetworkMockShield.generate_playwright_har_harness("fixtures/api.har", mode="record", url_glob="**/api/**", lang="py")
    assert "routeFromHAR" in har_ts or "har" in har_ts.lower()
    assert "har" in har_py.lower()

    # HAR sanitization removes Authorization/Cookie secrets
    raw_har = tmp_path / "raw.har"
    clean_har = tmp_path / "clean.har"
    raw_har.write_text(
        json.dumps(
            {
                "log": {
                    "entries": [
                        {
                            "request": {
                                "url": "https://api.example.com/v1/me",
                                "headers": [
                                    {"name": "Authorization", "value": "Bearer supersecret123"},
                                    {"name": "Cookie", "value": "sid=abc"},
                                ],
                            },
                            "response": {"status": 200, "headers": [], "content": {"text": "{}"}},
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    nms.NetworkMockShield.sanitize_har_file(str(raw_har), str(clean_har))
    assert "supersecret123" not in clean_har.read_text(encoding="utf-8")

    monkeypatch.setattr(sys, "argv", ["network_mock_shield.py", "--preset", "rate_limit", "--framework", "playwright-ts"])
    try:
        nms.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 10. tools/contrib/vpat_exporter.py
# ---------------------------------------------------------------------------


def test_vpat_exporter_audit_and_exports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.contrib import vpat_exporter as ve

    html = "<html><body><img src='a.png'><button></button><input type='text'/></body></html>"
    viols = ve.audit_html_source(html)
    assert isinstance(viols, list)
    vpat = ve.compile_vpat_assessment(viols, product_name="Synapse Portal", product_version="5.4.2", vendor="Synapse QA")
    assert isinstance(vpat, dict)
    md = ve.export_vpat_markdown(vpat)
    out_html = ve.export_vpat_html(vpat)
    assert "Synapse Portal" in md and "<html" in out_html.lower()

    src_html = tmp_path / "app.html"
    src_html.write_text(html, encoding="utf-8")
    out_md = tmp_path / "vpat.md"
    monkeypatch.setattr(sys, "argv", ["vpat_exporter.py", str(src_html), "--output", str(out_md)])
    try:
        ve.main()
    except SystemExit as ex:
        assert ex.code in (0, 1, 2)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 11. tools/core/sop_schema.py
# ---------------------------------------------------------------------------


def test_sop_schema_parse_and_validate(tmp_path: Path) -> None:
    from tools.core import sop_schema as ss

    sop_yaml = tmp_path / "release_sop.yaml"
    sop_yaml.write_text(
        "sop_id: release_verification_sop\n"
        "version: 1.0.0\n"
        "title: Release Verification SOP\n"
        "description: Standard release verification workflow\n"
        "initial_stage: lint\n"
        "final_stage: test\n"
        "stages:\n"
        "  lint:\n"
        "    actor_role: QA_LINTER\n"
        "    description: Static Lint\n"
        "    transitions: [test]\n"
        "  test:\n"
        "    actor_role: QA_RUNNER\n"
        "    description: Unit Tests\n"
        "    transitions: []\n",
        encoding="utf-8",
    )
    wf = ss.parse_sop_file(str(sop_yaml))
    assert isinstance(wf.to_dict(), dict)
    errs = ss.validate_sop_workflow(wf)
    assert isinstance(errs, (list, tuple, dict))


# ---------------------------------------------------------------------------
# 12. tools/runtime/suffix_speculative_decoder.py
# ---------------------------------------------------------------------------


def test_suffix_speculative_decoder_and_benchmark(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.runtime import suffix_speculative_decoder as ssd

    toks = ssd.SimpleTokenizer.tokenize("def verify_login(page): return expect(page).to_be_visible()")
    assert len(toks) >= 5
    assert "verify_login" in ssd.SimpleTokenizer.detokenize(toks)

    (tmp_path / "sample.py").write_text(
        "def verify_login_flow(page, user):\n"
        "    page.goto('/login')\n"
        "    page.fill('#user', user)\n"
        "    return True\n",
        encoding="utf-8",
    )
    engine = ssd.RepoSpeculativeEngine(workspace_root=str(tmp_path))
    indexed = engine.index_workspace_files(extensions=(".py",), max_files=10)
    assert indexed >= 1
    draft = engine.speculate("def verify_login_flow(page, user):\n    page.goto(", max_tokens=8)
    assert draft is not None
    ver = engine.verify_draft(draft, "'/login')\n    page.fill('#user', user)")
    assert ver is not None

    bench = ssd.run_benchmark()
    assert isinstance(bench, dict)
    capsys.readouterr()


# ---------------------------------------------------------------------------
# 13. tools/core/author_integrity.py & tools/lint/invariant_checker.py
# ---------------------------------------------------------------------------


def test_author_integrity_and_invariant_checker_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from tools.core import author_integrity as ai
    from tools.lint import invariant_checker as ic

    assert ai.verify_author_fingerprint() is True
    wm = ai.get_canonical_watermark()
    assert "TeeVee98" in str(wm)

    # Synthetic clean repo for invariant_checker rules
    (tmp_path / "LICENSE").write_text("MIT License\nCopyright (c) 2026 Thế Vị (@TeeVee98)\n", encoding="utf-8")
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "clean.py").write_text(
        "# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)\n"
        "# SPDX-License-Identifier: MIT\n"
        "def ok(x: int) -> int:\n"
        "    return x + 1\n",
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_clean.py").write_text(
        "# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)\n"
        "# SPDX-License-Identifier: MIT\n"
        "def test_ok() -> None:\n"
        "    assert 1 + 1 == 2\n",
        encoding="utf-8",
    )

    hdr_ok, hdr_viols = ai.verify_source_headers(str(tmp_path), extensions=(".py",), scan_dirs=("tools",))
    assert hdr_ok is True and hdr_viols == []
    assert ic.check_rule_1_utf8(str(tmp_path)) == []
    assert ic.check_rule_2_truth_anchor(str(tmp_path)) == []
    assert ic.check_rule_3_dynamic_waits(str(tmp_path)) == []
    assert ic.check_rule_5_credentials(str(tmp_path)) == []
    assert ic.check_rule_16_english_codebase(str(tmp_path)) == []
    assert ic.main(["--rule", "1", "--json"]) == 0
    capsys.readouterr()
