# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Regression checks for explicit export and no-save intent."""
from tools.computer_use.drivers.windows_plan import office_or_calculator


def test_explicit_no_save_overrides_file_keyword():
    assert office_or_calculator("Mở LibreOffice, tạo file Excel mẫu, không lưu") == ("scalc.exe", "sample:Product")
    assert office_or_calculator("Open LibreOffice Calc and create a sample workbook") == ("scalc.exe", "sample:Product")
    assert office_or_calculator("Open LibreOffice Calc and create a sample Excel file") == ("scalc.exe", "sample-file:Product")


def test_windows_selection_commands_and_offline_shortcuts():
    from tools.computer_use.drivers.native_desktop_driver import try_compile_desktop_command

    for key in ("ctrl+home", "ctrl+end"):
        plan = try_compile_desktop_command(f"Open Notepad and type hi then press {key}", platform="win32")
        assert plan and plan.steps[-1].target == key
    assert try_compile_desktop_command("Open Notepad and type hi then press alt+f4", platform="win32") is None


def test_windows_bridge_does_not_pass_request_pipe_to_launched_apps():
    from pathlib import Path
    code = (Path(__file__).parents[2] / "desktop/WindowsAutomation.cs").read_text(encoding="utf-8")
    assert "UseShellExecute = true" in code
    assert "UseShellExecute = false" not in code
    assert code.index("SetHandleInformation(GetStdHandle") < code.index("Run(Json.Deserialize")


def test_calc_uses_late_bound_uno_and_verifies_cells():
    from pathlib import Path
    code = (Path(__file__).parents[2] / "desktop/WindowsAutomation.cs").read_text(encoding="utf-8")
    assert "BindingFlags.InvokeMethod" in code
    assert 'Call(cell, "getString")' in code and 'Call(cell, "getValue")' in code
    assert code.index('Call(cell, "getValue")') < code.index('Call(book, "storeAsURL"')


def test_export_location_is_a_local_profile_and_never_overwritten():
    from pathlib import Path
    code = (Path(__file__).parents[2] / "desktop/WindowsAutomation.cs").read_text(encoding="utf-8")
    assert 'GetEnvironmentVariable("LOCALAPPDATA")' in code
    assert 'Environment.SpecialFolder.MyDocuments' not in code
    assert 'Guid.NewGuid()' in code and 'Require(!File.Exists(path)' in code


def test_new_window_does_not_reuse_existing_work():
    from pathlib import Path
    code = (Path(__file__).parents[2] / "desktop/WindowsAutomation.cs").read_text(encoding="utf-8")
    assert "existing.Contains(w)" in code
    assert code.index("SnapshotWindows()") < code.index("Process.Start(")
    assert "FindApp(app, requiredPid, titlePart, existing)" in code
    assert 'FindApp(app, 0, "Calc", existing)' in code
