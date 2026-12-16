#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
# -*- coding: utf-8 -*-

"""
4-Scenario Verification Suite for tools/perf/mobile_resilience_sentinel.py.
Covers Positive, Negative, Boundary, and CLI/Resilience contracts across:
  - Hardware interrupt ADB command generation
  - OWASP MASVS v2.1 AndroidManifest.xml, network_security_config.xml, and iOS Info.plist audits
  - Android Vitals & iOS MetricKit mobile performance telemetry audits (dumpsys gfxinfo & JSON)
  - Apple HIG (44x44pt) & Google Material Design (48x48dp) tap targets
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
from pathlib import Path
from tests.helpers.cli_harness import run_cli_inprocess
import sys
import tempfile
import unittest

import tools.perf.mobile_resilience_sentinel as sentinel_mod
from tools.perf.mobile_resilience_sentinel import (
    DesignGuidelinesAuditor,
    MobileInterruptSimulator,
    OWASPMASVSAuditor,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

SAMPLE_GFXINFO_PASS = """\
Applications Graphics Acceleration Info:
Uptime: 1234567 Realtime: 2345678
** Graphics info for pid 12345 [com.synapse.shop] **
Total frames rendered: 1000
Janky frames: 21 (2.10%)
50th percentile: 6ms
90th percentile: 11ms
95th percentile: 14ms
99th percentile: 19ms
Number High input latency: 0
Number Slow UI thread: 4
Number Frozen frames: 0
"""

SAMPLE_GFXINFO_FAIL = """\
** Graphics info for pid 12345 [com.synapse.shop] **
Total frames rendered: 1000
Janky frames: 124 (12.40%)
95th percentile: 29ms
99th percentile: 58ms
Number Frozen frames: 5
"""


class TestMobileResilienceSentinel(unittest.TestCase):
    # -----------------------------------------------------------------------
    # 1. POSITIVE SCENARIOS
    # -----------------------------------------------------------------------

    def test_hardware_interrupt_commands(self) -> None:
        """Positive: Verifies ADB commands for call, SMS, battery, and network interruption."""
        call_cmds = MobileInterruptSimulator.get_interrupt_commands("incoming_call", phone="0988776655")
        self.assertEqual(call_cmds, ["adb emu gsm call 0988776655"])

        sms_cmds = MobileInterruptSimulator.get_interrupt_commands("sms", phone="0988776655", message="Hello")
        self.assertEqual(sms_cmds, ['adb emu sms send 0988776655 "Hello"'])

        bat_cmds = MobileInterruptSimulator.get_interrupt_commands("battery_low", battery_level=5)
        self.assertIn("adb shell dumpsys battery set level 5", bat_cmds)

        net_cmds = MobileInterruptSimulator.get_interrupt_commands("network_drop")
        self.assertEqual(len(net_cmds), 2)
        self.assertIn("adb shell svc wifi disable", net_cmds)

    def test_owasp_masvs_android_pass(self) -> None:
        """Positive: Hardened AndroidManifest with launcher activity passes MASVS v2.1 audit."""
        manifest = """\
        <manifest xmlns:android="http://schemas.android.com/apk/res/android">
            <application
                android:debuggable="false"
                android:allowBackup="false"
                android:usesCleartextTraffic="false">
                <activity android:name=".MainActivity" android:exported="true">
                    <intent-filter>
                        <action android:name="android.intent.action.MAIN" />
                        <category android:name="android.intent.category.LAUNCHER" />
                    </intent-filter>
                </activity>
                <service android:name=".SyncService" android:exported="false" />
                <activity android:name=".DeepLinkActivity" android:exported="true" android:permission="com.example.PERM">
                    <intent-filter android:autoVerify="true">
                        <action android:name="android.intent.action.VIEW" />
                        <data android:scheme="https" android:host="shop.example.com" />
                    </intent-filter>
                </activity>
            </application>
        </manifest>
        """
        res = OWASPMASVSAuditor.audit_android_manifest(manifest)
        self.assertEqual(res["status"], "PASSED")
        self.assertEqual(res["failed_count"], 0)
        rule_ids = {f["rule"] for f in res["findings"]}
        self.assertIn("MASVS-PLATFORM-1", rule_ids)

    def test_mobile_perf_and_network_config_positive(self) -> None:
        """Positive: Hardened network_security_config.xml and passing gfxinfo/SLA metrics pass cleanly."""
        audit_nsc = getattr(sentinel_mod, "audit_android_network_security_config", None)
        parse_gfx = getattr(sentinel_mod, "parse_android_gfxinfo", None)
        eval_perf = getattr(sentinel_mod, "evaluate_mobile_performance", None)
        load_sla = getattr(sentinel_mod, "load_mobile_sla_profile", None)
        self.assertTrue(callable(audit_nsc), "audit_android_network_security_config must exist")
        self.assertTrue(callable(parse_gfx), "parse_android_gfxinfo must exist")
        self.assertTrue(callable(eval_perf), "evaluate_mobile_performance must exist")
        self.assertTrue(callable(load_sla), "load_mobile_sla_profile must exist")

        nsc_xml = """\
        <network-security-config>
            <base-config cleartextTrafficPermitted="false">
                <trust-anchors>
                    <certificates src="system" />
                </trust-anchors>
            </base-config>
            <debug-overrides>
                <trust-anchors>
                    <certificates src="user" />
                </trust-anchors>
            </debug-overrides>
        </network-security-config>
        """
        nsc_res = audit_nsc(nsc_xml)
        self.assertEqual(nsc_res["status"], "PASSED")
        self.assertEqual(nsc_res["failed_count"], 0)

        profile = load_sla(str(REPO_ROOT / "synapse.config.json"))
        self.assertEqual(profile.cold_start_ms, 2000.0)
        self.assertEqual(profile.max_janky_frames_pct, 5.0)

        metrics = parse_gfx(SAMPLE_GFXINFO_PASS)
        self.assertAlmostEqual(metrics.janky_frames_pct, 2.1, places=2)
        self.assertAlmostEqual(metrics.frozen_frames_pct, 0.0, places=2)
        perf_res = eval_perf(metrics, profile)
        self.assertEqual(perf_res["status"], "PASSED")
        self.assertEqual(perf_res["failed_count"], 0)

    # -----------------------------------------------------------------------
    # 2. NEGATIVE SCENARIOS
    # -----------------------------------------------------------------------

    def test_owasp_masvs_android_fail_debuggable_and_exported_component(self) -> None:
        """Negative: debuggable=true, unguarded exported service, and unverified https deep link fail MASVS."""
        manifest = """\
        <manifest xmlns:android="http://schemas.android.com/apk/res/android">
            <application android:debuggable="true" android:allowBackup="false" android:usesCleartextTraffic="false">
                <service android:name=".LeakService" android:exported="true" />
                <activity android:name=".OpenLink" android:exported="true" android:permission="com.app.P">
                    <intent-filter>
                        <action android:name="android.intent.action.VIEW" />
                        <data android:scheme="https" android:host="app.example.com" />
                    </intent-filter>
                </activity>
            </application>
        </manifest>
        """
        res = OWASPMASVSAuditor.audit_android_manifest(manifest)
        self.assertEqual(res["status"], "FAILED")
        failed_rules = {f["rule"] for f in res["findings"] if not f["pass"]}
        self.assertIn("MASVS-RESILIENCE-1", failed_rules)
        self.assertIn("MASVS-PLATFORM-1", failed_rules)
        self.assertIn("MASVS-PLATFORM-2", failed_rules)

    def test_owasp_masvs_ios_arbitrary_loads_and_file_sharing_negative(self) -> None:
        """Negative: ATS arbitrary loads, web content bypass, and UIFileSharingEnabled fail iOS MASVS."""
        insecure_plist = """\
        <?xml version="1.0" encoding="UTF-8"?>
        <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
        <plist version="1.0">
        <dict>
            <key>NSAppTransportSecurity</key>
            <dict>
                <key>NSAllowsArbitraryLoads</key>
                <true/>
                <key>NSAllowsArbitraryLoadsInWebContent</key>
                <true/>
            </dict>
            <key>UIFileSharingEnabled</key>
            <true/>
        </dict>
        </plist>
        """
        res_fail = OWASPMASVSAuditor.audit_ios_plist(insecure_plist)
        self.assertEqual(res_fail["status"], "FAILED")
        failed_rules = {f["rule"] for f in res_fail["findings"] if not f["pass"]}
        self.assertIn("MASVS-NETWORK-1", failed_rules)
        self.assertIn("MASVS-NETWORK-3", failed_rules)
        self.assertIn("MASVS-STORAGE-3", failed_rules)

        secure_plist = """\
        <dict>
            <key>NSAppTransportSecurity</key>
            <dict>
                <key>NSAllowsArbitraryLoads</key>
                <false/>
            </dict>
        </dict>
        """
        res_pass = OWASPMASVSAuditor.audit_ios_plist(secure_plist)
        self.assertEqual(res_pass["status"], "PASSED")

    def test_negative_network_config_and_mobile_perf_violations(self) -> None:
        """Negative: User cert outside debug-overrides and janky/slow startup metrics fail SLA gates."""
        audit_nsc = getattr(sentinel_mod, "audit_android_network_security_config", None)
        parse_gfx = getattr(sentinel_mod, "parse_android_gfxinfo", None)
        eval_perf = getattr(sentinel_mod, "evaluate_mobile_performance", None)
        dto_cls = getattr(sentinel_mod, "MobilePerfMetricsDTO", None)
        self.assertTrue(callable(audit_nsc) and callable(parse_gfx) and callable(eval_perf) and dto_cls is not None)

        bad_nsc = """\
        <network-security-config>
            <base-config cleartextTrafficPermitted="true">
                <trust-anchors>
                    <certificates src="user" />
                </trust-anchors>
            </base-config>
        </network-security-config>
        """
        nsc_res = audit_nsc(bad_nsc)
        self.assertEqual(nsc_res["status"], "FAILED")
        nsc_failed = {f["rule"] for f in nsc_res["findings"] if not f["pass"]}
        self.assertIn("MASVS-NETWORK-1", nsc_failed)
        self.assertIn("MASVS-NETWORK-2", nsc_failed)

        bad_gfx = parse_gfx(SAMPLE_GFXINFO_FAIL)
        gfx_res = eval_perf(bad_gfx)
        self.assertEqual(gfx_res["status"], "FAILED")
        gfx_failed = {f["rule"] for f in gfx_res["findings"] if not f["pass"]}
        self.assertIn("MOBILE-PERF-JANK", gfx_failed)
        self.assertIn("MOBILE-PERF-FROZEN", gfx_failed)

        bad_telemetry = dto_cls(
            platform="android",
            cold_start_ms=3400.0,
            anr_rate_pct=0.95,
            pss_memory_mb=320.0,
            binary_size_mb=135.0,
        )
        tel_res = eval_perf(bad_telemetry)
        self.assertEqual(tel_res["status"], "FAILED")
        tel_failed = {f["rule"] for f in tel_res["findings"] if not f["pass"]}
        self.assertIn("MOBILE-PERF-STARTUP", tel_failed)
        self.assertIn("MOBILE-PERF-ANR", tel_failed)
        self.assertIn("MOBILE-PERF-MEMORY", tel_failed)
        self.assertIn("MOBILE-PERF-BINARY", tel_failed)

    # -----------------------------------------------------------------------
    # 3. BOUNDARY SCENARIOS
    # -----------------------------------------------------------------------

    def test_android_xml_rejects_doctype_and_unknown_encoding(self) -> None:
        """Both Android audits must return structured errors for unsupported XML."""
        for audit, root, document, rule in (
            (OWASPMASVSAuditor.audit_android_manifest, "manifest",
             '<manifest><application android:allowBackup="false"/></manifest>', "MASVS-XML-0"),
            (sentinel_mod.audit_android_network_security_config, "network-security-config",
             "<network-security-config/>", "MASVS-NETWORK-0"),
        ):
            with self.subTest(root=root):
                self.assertEqual(audit(document)["status"], "PASSED")
            for declaration in (f"<!DOCTYPE {root}>", '<?xml version="1.0" encoding="unknown-charset"?>'):
                with self.subTest(root=root, declaration=declaration):
                    result = audit(declaration + document)
                    self.assertEqual(result["status"], "FAILED")
                    self.assertEqual(result["failed_count"], 1)
                    self.assertEqual(result["findings"][0]["rule"], rule)
                    self.assertEqual(result["findings"][0]["severity"], "CRITICAL")

    def test_boundary_comment_immunity_xxe_malformed_xml_and_exact_thresholds(self) -> None:
        """Boundary: XML comments must not false-positive; XXE/malformed XML fail closed; exact thresholds pass."""
        commented_manifest = """\
        <manifest xmlns:android="http://schemas.android.com/apk/res/android">
            <!-- android:debuggable="true" android:usesCleartextTraffic="true" -->
            <application android:debuggable="false" android:allowBackup="false" android:usesCleartextTraffic="false" />
        </manifest>
        """
        res_comment = OWASPMASVSAuditor.audit_android_manifest(commented_manifest)
        self.assertEqual(res_comment["status"], "PASSED")

        xxe_manifest = '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><manifest/>'
        res_xxe = OWASPMASVSAuditor.audit_android_manifest(xxe_manifest)
        self.assertEqual(res_xxe["status"], "FAILED")

        res_bad_xml = OWASPMASVSAuditor.audit_android_manifest("<manifest><unclosed>")
        self.assertEqual(res_bad_xml["status"], "FAILED")

        # Whitespace-only XML fails closed (kills `or -> and` mutant)
        res_blank_xml = OWASPMASVSAuditor.audit_android_manifest("   \n\t  ")
        self.assertEqual(res_blank_xml["status"], "FAILED")

        # Exported non-launcher activity (no intent-filter, or MAIN without LAUNCHER) MUST fail MASVS-PLATFORM-1
        exported_non_launcher = """\
        <manifest xmlns:android="http://schemas.android.com/apk/res/android">
            <application android:debuggable="false" android:allowBackup="false" android:usesCleartextTraffic="false">
                <activity android:name=".AdminActivity" android:exported="true" />
                <activity android:name=".MainOnlyActivity" android:exported="true">
                    <intent-filter>
                        <action android:name="android.intent.action.MAIN" />
                    </intent-filter>
                </activity>
            </application>
        </manifest>
        """
        res_non_launcher = OWASPMASVSAuditor.audit_android_manifest(exported_non_launcher)
        self.assertEqual(res_non_launcher["status"], "FAILED")
        failed_nl = {f["rule"] for f in res_non_launcher["findings"] if not f["pass"]}
        self.assertIn("MASVS-PLATFORM-1", failed_nl)

        # Frozen DTO immutability contracts
        sla_cls = getattr(sentinel_mod, "MobileSlaProfileDTO")
        finding_cls = getattr(sentinel_mod, "MobileAuditFindingDTO")
        dto_cls = getattr(sentinel_mod, "MobilePerfMetricsDTO")
        with self.assertRaises(FrozenInstanceError):
            sla_cls().cold_start_ms = 0.0  # type: ignore[misc]
        with self.assertRaises(FrozenInstanceError):
            finding_cls("R1", "MOBILE-PERF", "LOW", "d", True).passed = False  # type: ignore[misc]
        with self.assertRaises(FrozenInstanceError):
            dto_cls(platform="android").platform = "ios"  # type: ignore[misc]

        parse_gfx = getattr(sentinel_mod, "parse_android_gfxinfo", None)
        eval_perf = getattr(sentinel_mod, "evaluate_mobile_performance", None)
        dto_cls = getattr(sentinel_mod, "MobilePerfMetricsDTO", None)
        self.assertTrue(callable(parse_gfx) and callable(eval_perf) and dto_cls is not None)

        with self.assertRaises(ValueError):
            parse_gfx("")

        # Exact SLA boundaries pass; +0.1 fails
        exact_pass = eval_perf(
            dto_cls(platform="android", cold_start_ms=2000.0, janky_frames_pct=5.0, frozen_frames_pct=0.1)
        )
        self.assertEqual(exact_pass["status"], "PASSED")

        over_limit = eval_perf(
            dto_cls(platform="android", cold_start_ms=2000.1, janky_frames_pct=5.1, frozen_frames_pct=0.2)
        )
        self.assertEqual(over_limit["status"], "FAILED")

    def test_tap_target_sizes(self) -> None:
        """Boundary: Apple HIG (44x44pt) and Material Design (48x48dp) minimum boundaries."""
        ios_pass = DesignGuidelinesAuditor.evaluate_tap_target(44.0, 48.0, platform="ios")
        self.assertTrue(ios_pass["passed"])

        ios_fail = DesignGuidelinesAuditor.evaluate_tap_target(43.9, 44.0, platform="ios")
        self.assertFalse(ios_fail["passed"])

        android_pass = DesignGuidelinesAuditor.evaluate_tap_target(48.0, 52.0, platform="android")
        self.assertTrue(android_pass["passed"])

        android_fail = DesignGuidelinesAuditor.evaluate_tap_target(47.9, 50.0, platform="android")
        self.assertFalse(android_fail["passed"])

    # -----------------------------------------------------------------------
    # 4. RESILIENCE & CLI CONTRACT SCENARIOS
    # -----------------------------------------------------------------------

    def test_resilience_cli_json_and_gate_exit_codes_and_router_parity(self) -> None:
        """CLI Contract: --json outputs valid JSON, --gate exits 1 on failure, mobile router points to real rules."""
        from tools.core.rules_router import STACK_RULE_MAPPINGS

        for rule_name in STACK_RULE_MAPPINGS["mobile"]:
            matches = (
                list(REPO_ROOT.glob(f"playbooks/testing/**/{rule_name}"))
                + list(REPO_ROOT.glob(f"playbooks/standards/**/{rule_name}"))
                + list(REPO_ROOT.glob(f"testing/**/{rule_name}"))
                + list(REPO_ROOT.glob(f"standards/**/{rule_name}"))
            )
            self.assertTrue(matches, f"Routed mobile rule does not exist on disk: {rule_name}")

        proc_sample = run_cli_inprocess(
            [sys.executable, "tools/perf/mobile_resilience_sentinel.py", "--sample", "--json"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_sample.returncode, 0, proc_sample.stderr)
        sample_payload = json.loads(proc_sample.stdout)
        self.assertEqual(sample_payload["status"], "PASSED")

        with tempfile.TemporaryDirectory() as tmpdir:
            bad_manifest = Path(tmpdir) / "AndroidManifest.xml"
            bad_manifest.write_text(
                '<manifest xmlns:android="http://schemas.android.com/apk/res/android">'
                '<application android:debuggable="true" android:allowBackup="true" />'
                "</manifest>",
                encoding="utf-8",
            )
            bad_gfx = Path(tmpdir) / "gfxinfo.txt"
            bad_gfx.write_text(SAMPLE_GFXINFO_FAIL, encoding="utf-8")

            proc_fail = run_cli_inprocess(
                [
                    sys.executable,
                    "tools/perf/mobile_resilience_sentinel.py",
                    "--audit-manifest",
                    str(bad_manifest),
                    "--audit-perf-report",
                    str(bad_gfx),
                    "--gate",
                    "--json",
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_fail.returncode, 1)
            fail_payload = json.loads(proc_fail.stdout)
            self.assertEqual(fail_payload["status"], "FAILED")
            self.assertGreater(fail_payload["failed_count"], 0)


if __name__ == "__main__":
    unittest.main()
