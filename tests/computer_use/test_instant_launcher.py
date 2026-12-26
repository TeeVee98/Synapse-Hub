# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License
"""Unit, security, latency, and ChatState integration tests for instant_launcher."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import sys
import time

import pytest

from tools.computer_use import instant_launcher as il


def test_positive_sites_search_and_apps():
    # Warm the 60s TTL app-discovery cache so CI measures steady-state resolver latency, not cold /Applications I/O.
    il.discover_installed_apps("darwin")
    t0 = time.perf_counter()
    yt = il.resolve_instant_command("mở youtube", platform="darwin")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert yt is not None
    assert yt.kind == "open_url_system"
    assert yt.target == "https://www.youtube.com"
    assert yt.display_name == "YouTube"
    assert elapsed_ms < 25.0

    yt_polite = il.resolve_instant_command("Mở YouTube trên trình duyệt của máy giúp tôi nhé", platform="darwin")
    assert yt_polite is not None and yt_polite.target == "https://www.youtube.com"

    yt_search = il.resolve_instant_command("mở youtube tìm nhạc lofi", platform="darwin")
    assert yt_search is not None
    assert yt_search.target == "https://www.youtube.com/results?search_query=nh%E1%BA%A1c+lofi"
    assert yt_search.query == "nhạc lofi"

    yt_search2 = il.resolve_instant_command("tìm review phim trên youtube", platform="darwin")
    assert yt_search2 is not None and "youtube.com/results?search_query=" in yt_search2.target

    g_search = il.resolve_instant_command("tìm thời tiết hôm nay trên google", platform="darwin")
    assert g_search is not None and "google.com/search?q=" in g_search.target

    gh = il.resolve_instant_command("open github.com/TeeVee98/Synapse-Hub", platform="darwin")
    assert gh is not None and gh.target == "https://github.com/TeeVee98/Synapse-Hub"

    local = il.resolve_instant_command("mở localhost:3000", platform="darwin")
    assert local is not None and local.target == "http://localhost:3000"

    excel = il.resolve_instant_command("mở excel", platform="darwin")
    assert excel is not None
    assert excel.kind == "open_app"
    assert excel.target == "Microsoft Excel"

    excel_win = il.resolve_instant_command("mở excel", platform="win32")
    assert excel_win is not None and excel_win.target == "excel.exe"

    excel_linux = il.resolve_instant_command("mở excel", platform="linux")
    assert excel_linux is not None and excel_linux.target == "libreoffice"

    calc = il.resolve_instant_command("open calculator", platform="darwin")
    assert calc is not None and calc.kind == "open_app" and calc.display_name == "Calculator"
    assert calc.target == "Calculator" or calc.target.endswith("/Calculator.app")

    bare = il.resolve_instant_command("youtube", platform="darwin")
    assert bare is not None and bare.target == "https://www.youtube.com"

    bare_app = il.resolve_instant_command("excel", platform="darwin")
    assert bare_app is not None and bare_app.target == "Microsoft Excel"

    # Frozen contract
    with pytest.raises(FrozenInstanceError):
        yt.target = "https://evil.test"  # type: ignore[misc]


def test_negative_injection_unknown_and_unsafe_urls():
    for bad in (
        "mở ; rm -rf /",
        "mở youtube && whoami",
        "mở $(cat /etc/passwd)",
        "mở `id`",
        "mở file:///etc/passwd",
        "mở javascript:alert(1)",
        "mở unknown_binary_xyz",
        "open https://user:pass@example.com",
        "",
        '[{"action": "click", "target": "@e1"}]',
    ):
        assert il.resolve_instant_command(bad, platform="darwin") is None, f"Should reject: {bad}"

    # Direct execute blocks non-allowlisted apps and unsafe URLs.
    calls = []
    def spy(argv):
        calls.append(argv)
        return 0, ""

    evil_app = il.InstantCommand("open_app", "/bin/sh", "Evil", "Evil")
    res_app = il.execute_instant_command(evil_app, mode="drive", platform="darwin", runner=spy)
    assert res_app["ok"] is False
    assert "allowlist" in str(res_app["error"]).lower()
    assert calls == []

    evil_url = il.InstantCommand("open_url_system", "javascript:alert(1)", "Evil", "Evil")
    res_url = il.execute_instant_command(evil_url, mode="drive", platform="darwin", runner=spy)
    assert res_url["ok"] is False
    assert calls == []

    # Missing app reports honest failure (never fake pass).
    def missing_runner(argv):
        calls.append(argv)
        return 1, "Unable to find application named 'Microsoft Excel'"

    excel = il.InstantCommand("open_app", "Microsoft Excel", "Microsoft Excel", "Open Microsoft Excel")
    res_missing = il.execute_instant_command(excel, mode="drive", platform="darwin", runner=missing_runner)
    assert res_missing["ok"] is False
    assert "Microsoft Excel" in str(res_missing["error"])


def test_boundary_dry_run_multi_step_and_implied_url():
    calls = []
    def spy(argv):
        calls.append(argv)
        return 0, ""

    yt = il.resolve_instant_command("mở youtube", platform="darwin")
    assert yt is not None
    sim = il.execute_instant_command(yt, mode="dry-run", platform="darwin", runner=spy)
    assert sim["ok"] is True and sim["simulated"] is True and calls == []

    ro = il.execute_instant_command(yt, mode="read-only", platform="darwin", runner=spy)
    assert ro["ok"] is True and ro["simulated"] is True and calls == []

    live = il.execute_instant_command(yt, mode="drive", platform="darwin", runner=spy)
    assert live["ok"] is True and live["simulated"] is False
    assert calls == [["/usr/bin/open", "https://www.youtube.com"]]

    # Explicit testcase or url or multi-step QA commands skip instant launcher.
    assert il.resolve_instant_command("mở youtube", has_testcase=True) is None
    assert il.resolve_instant_command("mở youtube", has_url=True) is None
    assert il.resolve_instant_command("vào youtube rồi bấm video đầu tiên") is None
    assert il.resolve_instant_command("open github.com and verify header") is None
    assert il.resolve_instant_command("mở google chrome") is not None
    assert il.resolve_instant_command("mở google chrome").kind == "open_app"  # type: ignore[union-attr]

    # Implied URL extraction lets Playwright skip about:blank on multi-step commands.
    assert il.extract_implied_url("vào youtube rồi bấm video đầu tiên") == "https://www.youtube.com"
    assert il.extract_implied_url("open https://example.org/login and check title") == "https://example.org/login"
    assert il.extract_implied_url("vào github.com tìm repo synapse") == "https://github.com"
    assert il.extract_implied_url("mở localhost:5173 kiểm tra form") == "http://localhost:5173"
    assert il.extract_implied_url('[{"action": "click"}]') == ""
    assert il.extract_implied_url("chụp màn hình desktop") == ""
    assert il.extract_implied_url("check x button on form") == ""

    # Additional resolve & execute branch coverage for cross-platform and error paths.
    assert il.resolve_instant_command("mở google docs") is not None
    assert il.resolve_instant_command("mở google docs").kind == "open_url_system"  # type: ignore[union-attr]
    assert il.resolve_instant_command("search python docs") is not None
    assert il.resolve_instant_command("search python docs").target.startswith("https://www.google.com/search?q=")  # type: ignore[union-attr]
    assert il.resolve_instant_command("https://example.com/path.") is not None
    assert il.resolve_instant_command("https://example.com/path.").target == "https://example.com/path"  # type: ignore[union-attr]
    assert il.resolve_instant_command("github.com") is not None
    assert il.resolve_instant_command("mở https://example.com:0") is None
    assert il.resolve_instant_command("mở https://bad host") is None
    chrome = il.resolve_instant_command("mở google chrome", platform="darwin")
    chrome_win = il.resolve_instant_command("open chrome", platform="win32")
    assert chrome_win is not None and chrome_win.target == "chrome.exe"
    assert chrome is not None and chrome.kind == "open_app"
    assert chrome.display_name == "Google Chrome"
    assert chrome.target == "Google Chrome" or chrome.target.endswith("/Google Chrome.app")
    assert il.resolve_instant_command("mở excel", platform="win32") is not None
    assert il.execute_instant_command(yt, mode="drive", platform="win32", runner=spy)["ok"] is True
    assert calls[-1] == ["cmd", "/c", "start", "", "https://www.youtube.com"]
    assert il.execute_instant_command(il.InstantCommand("open_app", "excel.exe", "Microsoft Excel", "Open"), mode="drive", platform="win32", runner=spy)["ok"] is True
    assert calls[-1] == ["excel.exe"]
    assert il.execute_instant_command(il.InstantCommand("open_app", "libreoffice", "Microsoft Excel", "Open"), mode="drive", platform="linux", runner=spy)["ok"] is True
    assert calls[-1] == ["libreoffice"]

    def failing_url_runner(argv):
        return 1, "boom"
    assert il.execute_instant_command(yt, mode="drive", platform="darwin", runner=failing_url_runner)["ok"] is False

    def raising_runner(argv):
        raise OSError("missing")
    assert il.execute_instant_command(yt, mode="drive", platform="darwin", runner=raising_runner)["ok"] is False
    assert il.execute_instant_command(il.InstantCommand("open_app", "Microsoft Excel", "Microsoft Excel", "Open"), mode="drive", platform="darwin", runner=raising_runner)["ok"] is False

    # Search fallback preserves ASCII query cleanly when diacritic word align fails.
    assert il.resolve_instant_command("search youtube cats") is not None
    assert il.resolve_instant_command("mở youtube tìm") is None
    assert il._extract_raw_query("open youtube search cats", il._YT_SEARCH_PATTERNS[0], "cats") == "cats"
    assert il._extract_raw_query("mở youtube tìm nhạc lofi", il._YT_SEARCH_PATTERNS[0], "nhac lofi") == "nhạc lofi"
    assert il._extract_raw_query("unrelated", il._YT_SEARCH_PATTERNS[0], "") == ""
    assert il._validate_http_url("http://example.com") == "http://example.com"
    assert il._validate_http_url("http://localhost:8080") == "http://localhost:8080"
    assert il._validate_http_url("http://intranet") is None
    assert il._validate_http_url("http://example.com:0") is None
    assert il._validate_http_url("ftp://example.com") is None
    assert il._validate_http_url("http://user@example.com") is None
    assert il._validate_http_url("http://bad host.com") is None
    assert il._validate_http_url("") is None
    assert il._clean_text("  Mở   YouTube  ") == "mo youtube"
    with pytest.raises(FrozenInstanceError):
        il._APPS["excel"].display_name = "Other"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        il.SITE_ALIASES["youtube"].url = "https://other.test"  # type: ignore[misc]


def test_dynamic_app_discovery_priority_and_unresolved_open(tmp_path, filesystem_alias):
    apps_root = tmp_path / "Applications"
    apps_root.mkdir()
    (apps_root / "Discord.app").mkdir()
    (apps_root / "Notion.app").mkdir()
    utils = apps_root / "Utilities"
    utils.mkdir()
    (utils / "CustomTool.app").mkdir()
    outside = tmp_path / "outside.app"
    outside.mkdir()
    filesystem_alias(apps_root / "Escape.app", outside)

    found = il.discover_installed_apps(platform="darwin", roots=(apps_root,), force=True)
    assert found["discord"] == ("Discord", str((apps_root / "Discord.app").resolve()))
    assert found["notion"] == ("Notion", str((apps_root / "Notion.app").resolve()))
    assert found["customtool"] == ("CustomTool", str((utils / "CustomTool.app").resolve()))
    assert "escape" not in found

    # Installed desktop app (Notion) takes priority over web alias (notion.so)
    cmd = il.resolve_instant_command("mở notion", platform="darwin", installed_apps=found)
    assert cmd is not None and cmd.kind == "open_app" and cmd.display_name == "Notion"

    # Trusted root allowlist accepts real bundle, blocks symlink escape and outside bundle
    assert il.is_allowed_app_target(((apps_root / "Discord.app").resolve()).as_posix(), platform="darwin", roots=(apps_root,)) is True
    assert il.is_allowed_app_target((apps_root / "Escape.app").as_posix(), platform="darwin", roots=(apps_root,)) is False
    assert il.is_allowed_app_target((outside).as_posix(), platform="darwin", roots=(apps_root,)) is False

    # Unresolved explicit open request reports target name instead of falling through
    assert il.is_unresolved_open_request("mở app_chua_cai_99", platform="darwin", installed_apps=found) == "app_chua_cai_99"
    assert il.is_unresolved_open_request("mở discord", platform="darwin", installed_apps=found) is None
    assert il.is_unresolved_open_request("mở discord", has_url=True, platform="darwin", installed_apps=found) is None
    assert il.is_unresolved_open_request("mở discord rồi bấm gửi", platform="darwin", installed_apps=found) is None

    # Desktop-app multi-step detection skips browser URL tasks
    assert il.detect_desktop_app_intent("mở discord rồi bấm gửi", platform="darwin", installed_apps=found) is not None
    assert il.detect_desktop_app_intent("chụp màn hình", platform="darwin", installed_apps=found) == ("Desktop", "")
    assert il.detect_desktop_app_intent("open https://discord.com/app", platform="darwin", installed_apps=found) is None
    assert il.detect_desktop_app_intent("mở chrome kiểm tra form", platform="darwin", installed_apps=found) is None

    # Verify _register_bundle_aliases edge cases and prefix stripping (Microsoft / Google).
    alias_map: dict[str, tuple[str, str]] = {}
    il._register_bundle_aliases(alias_map, "", "/empty.app")
    assert alias_map == {}
    il._register_bundle_aliases(alias_map, "Microsoft AB", "/Applications/Microsoft AB.app")
    assert "ab" not in alias_map
    assert "microsoft ab" in alias_map
    il._register_bundle_aliases(alias_map, "Microsoft Excel", "/Applications/Microsoft Excel.app")
    assert alias_map["microsoft excel"][0] == "Microsoft Excel"
    assert alias_map["microsoftexcel"][0] == "Microsoft Excel"
    assert alias_map["excel"][0] == "Microsoft Excel"
    il._register_bundle_aliases(alias_map, "Notes", "/System/Applications/Notes.app")
    assert "notes" in alias_map and list(alias_map.keys()).count("notes") == 1
    assert "notes" == "notes".replace(" ", "")

    # Verify non-darwin discovery branches and cache/symlink boundaries.
    win_apps = il.discover_installed_apps(platform="win32")
    assert "excel" in win_apps and win_apps["excel"][1] == "excel.exe"
    orig_which = il.shutil.which
    try:
        il.shutil.which = lambda name: "/usr/bin/libreoffice" if name == "libreoffice" else None
        linux_apps = il.discover_installed_apps(platform="linux", roots=(), force=True)
        assert linux_apps["excel"][1] == "libreoffice"
        il.shutil.which = lambda name: None
        assert il.discover_installed_apps(platform="linux", roots=(), force=True) == {}
    finally:
        il.shutil.which = orig_which
    il._APP_CACHE = None
    first_scan = il.discover_installed_apps(platform="darwin")
    cached_scan = il.discover_installed_apps(platform="darwin")
    assert cached_scan is first_scan
    empty_file = tmp_path / "not_a_dir.app"
    empty_file.write_text("x", encoding="utf-8")
    (apps_root / "Sub").mkdir()
    filesystem_alias((apps_root / "Sub" / "SubLink.app"), outside)
    (apps_root / "Sub" / "Plain.txt").write_text("hi", encoding="utf-8")
    found2 = il.discover_installed_apps(platform="darwin", roots=(apps_root, tmp_path / "missing_root"), force=True)
    assert "discord" in found2 and "sublink" not in found2 and "plain" not in found2
    assert len(il._macos_app_roots()) == 4
    assert il.is_allowed_app_target("", platform="darwin", roots=(apps_root,)) is False
    assert il.is_allowed_app_target("bad;target", platform="darwin", roots=(apps_root,)) is False
    assert il.is_allowed_app_target("/Applications/NotAnApp.txt", platform="darwin", roots=(apps_root,)) is False


def test_resilience_chat_state_instant_bypasses_playwright_and_infers_url(tmp_path, monkeypatch):
    from tools.computer_use import chat_ui

    spawned = []
    def fail_driver(profile, headless, shots):
        spawned.append((profile, headless, shots))
        raise AssertionError("Playwright must not launch for instant commands")

    launched = []
    def fake_exec(cmd, *, mode="drive", platform=None, runner=None):
        launched.append((cmd.kind, cmd.target, mode))
        return {"ok": True, "simulated": mode != "drive", "action": cmd.kind, "target": cmd.target, "summary": cmd.summary, "latency_ms": 1.2}

    monkeypatch.setattr(il, "execute_instant_command", fake_exec)
    state = chat_ui.ChatState(tmp_path, driver_factory=fail_driver, planner_runner=None)
    state.start_run({"goal": "mở youtube", "backend": "deterministic_only", "mode": "drive"})
    assert state.worker is not None
    state.worker.join(timeout=5)
    assert spawned == []
    assert launched == [("open_url_system", "https://www.youtube.com", "drive")]
    events = [e for _, e in state.events]
    assert any(e["event"] == "step_done" and e["ok"] is True for e in events)
    assert events[-1]["event"] == "done" and events[-1]["passed_steps"] == 1
    assert events[-1]["exportable"] is False

    # Also works for "mở excel" without Playwright or AI.
    launched.clear()
    state.start_run({"goal": "mở excel", "backend": "deterministic_only", "mode": "drive"})
    assert state.worker is not None
    state.worker.join(timeout=5)
    assert spawned == []
    target = {"win32": "excel.exe", "darwin": "Microsoft Excel"}.get(sys.platform, "libreoffice")
    assert launched == [("open_app", target, "drive")]
    state.close_workspace()


def test_m9_positive_app_choice_exact_unicode_localized_and_running_pid():
    """Positive: resolve_app_choice prefers exact Unicode before folded aliases, resolves localized/bundle/spaces/running PID."""
    from tools.computer_use.grounding import ax_matcher

    catalog = [
        {"display_name": "My Space App", "localized_name": "Ứng dụng Mẫu", "bundle_id": "com.example.myspace", "path": "~/Applications/My Space App.app"},
        {"display_name": "Ghi chu", "localized_name": "Ghi chu", "bundle_id": "com.example.ascii", "path": "/Applications/Ghi chu.app"},
        {"display_name": "Ghi chú", "localized_name": "Ghi chú", "bundle_id": "com.apple.Notes", "path": "/System/Applications/Notes.app"},
    ]
    running = [{"bundle_id": "com.example.myspace", "pid": 4321, "name": "My Space App"}]

    choice = il.resolve_app_choice("Ứng dụng Mẫu", catalog=catalog, running=running)
    assert isinstance(choice, il.AppChoice)
    assert choice.bundle_id == "com.example.myspace"
    assert choice.pid == 4321
    assert choice.ambiguity_count == 1
    assert choice.match_kind == "exact_unicode"
    assert len(choice.location_hash) == 64
    with pytest.raises(FrozenInstanceError):
        choice.bundle_id = "mutated"  # type: ignore[misc]

    # Exact display_name when localized_name is missing
    disp_only = il.resolve_app_choice(
        "My Space App",
        catalog=[{"display_name": "My Space App", "bundle_id": "com.example.myspace", "path": "/Applications/My Space App.app"}],
        running=[{"bundle_id": "com.example.myspace", "pid": "bad"}, {"bundle_id": "", "pid": 99}],
    )
    assert disp_only is not None and disp_only.bundle_id == "com.example.myspace" and disp_only.pid is None
    assert disp_only.match_kind == "exact_unicode"

    # Folded alias on both display_name and localized_name
    folded_loc = il.resolve_app_choice("ung dung mau", catalog=catalog, running=running)
    assert folded_loc is not None and folded_loc.bundle_id == "com.example.myspace" and folded_loc.match_kind == "folded_alias"
    folded_disp = il.resolve_app_choice(
        "ban do",
        catalog=[{"display_name": "Bản Đồ", "bundle_id": "com.example.map", "path": "/Applications/Map.app"}],
        running=[],
    )
    assert folded_disp is not None and folded_disp.bundle_id == "com.example.map" and folded_disp.match_kind == "folded_alias"

    exact_vi = il.resolve_app_choice("Ghi chú", catalog=catalog, running=running)
    assert exact_vi is not None
    assert exact_vi.bundle_id == "com.apple.Notes"
    assert exact_vi.ambiguity_count == 1

    # By bundle_id
    by_bid = il.resolve_app_choice("com.example.myspace", catalog=catalog, running=running)
    assert by_bid is not None and by_bid.bundle_id == "com.example.myspace" and by_bid.match_kind == "bundle_id"

    # ax_matcher returns all tied candidates
    cands = ax_matcher.match_ax_unicode_candidates(
        "Delete",
        [{"label": "Delete", "locator": "a"}, {"label": "Delete", "locator": "b"}],
    )
    assert len(cands) == 2


def test_m9_negative_collision_two_versions_and_never_web_search_unknown():
    """Negative: two versions return ambiguity_count=2 with no guessed bundle_id; unknown app never becomes web search."""
    two_versions = [
        {"display_name": "Studio", "localized_name": "Studio", "bundle_id": "com.example.studio.v1", "path": "/Applications/Studio v1.app"},
        {"display_name": "Studio", "localized_name": "Studio", "bundle_id": "com.example.studio.v2", "path": "/Applications/Studio v2.app"},
    ]
    coll = il.resolve_app_choice("Studio", catalog=two_versions, running=())
    assert coll is not None
    assert coll.ambiguity_count == 2
    assert coll.bundle_id == ""
    assert coll.match_kind == "ambiguous"
    assert coll.candidates == ("com.example.studio.v1", "com.example.studio.v2")
    no_bid_coll = il.resolve_app_choice(
        "Dup",
        catalog=[{"display_name": "Dup", "bundle_id": ""}, {"display_name": "Dup", "bundle_id": ""}],
        running=[],
    )
    assert no_bid_coll is not None and no_bid_coll.candidates == ("Dup", "Dup")

    # Unknown app never turns into a web search
    unknown = il.resolve_instant_command("mở totally_missing_app_xyz_99", platform="darwin", installed_apps={})
    assert unknown is None
    assert il.resolve_app_choice("totally_missing_app_xyz_99", catalog=two_versions, running=()) is None


def test_m9_boundary_stale_catalog_refresh_on_miss_and_empty_query():
    """Boundary: refreshes stale catalog once on miss; blank query returns None without refresh."""
    refreshes = {"count": 0}
    initial = [{"display_name": "OldApp", "localized_name": "OldApp", "bundle_id": "com.old", "path": "/Applications/OldApp.app"}]
    fresh = initial + [{"display_name": "NewTool", "localized_name": "NewTool", "bundle_id": "com.new", "path": "/Applications/NewTool.app"}]

    def refresh_fn():
        refreshes["count"] += 1
        return fresh

    assert il.resolve_app_choice("   ", catalog=initial, running=(), refresh_fn=refresh_fn) is None
    assert refreshes["count"] == 0

    found = il.resolve_app_choice("NewTool", catalog=initial, running=(), refresh_fn=refresh_fn)
    assert refreshes["count"] == 1
    assert found is not None and found.bundle_id == "com.new"


def test_m9_resilience_fuzzy_match_does_not_auto_launch_wrong_app():
    """Resilience: near-name fuzzy match never silently executes a wrong app when ambiguity or distance exists."""
    catalog = [
        {"display_name": "AlphaMail", "localized_name": "AlphaMail", "bundle_id": "com.alpha.mail", "path": "/Applications/AlphaMail.app"},
        {"display_name": "AlphaMap", "localized_name": "AlphaMap", "bundle_id": "com.alpha.map", "path": "/Applications/AlphaMap.app"},
    ]
    res = il.resolve_app_choice("AlphaM", catalog=catalog, running=())
    assert res is None or (res.ambiguity_count >= 2 and res.bundle_id == "")
