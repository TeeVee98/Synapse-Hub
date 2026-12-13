#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT
# -*- coding: utf-8 -*-

"""
tools/perf/mobile_resilience_sentinel.py — Mobile Resilience, OWASP MASVS v2.1 & Vitals/MetricKit Sentinel
----------------------------------------------------------------------------------------------------------
Enterprise Mobile QA Sentinel implementing:
  1. Hardware & Physical Interruption Simulation (ADB / iOS device interrupts).
  2. OWASP MASVS v2.1 Static Audits (structured XML/Plist parsing, XXE & comment safe):
     - AndroidManifest.xml (debuggable, allowBackup, usesCleartextTraffic, exported components, autoVerify).
     - Android res/xml/network_security_config.xml (cleartext traffic, non-debug user trust anchors).
     - iOS Info.plist (ATS NSAllowsArbitraryLoads, WebContent/domain exceptions, UIFileSharingEnabled).
  3. Mobile Performance Telemetry Audit (Android Vitals & iOS MetricKit):
     - Parses `adb shell dumpsys gfxinfo` or JSON startup/rendering/memory/binary reports
       against `synapse.config.json::performance.sla_profiles.mobile_app`.
  4. Apple HIG (44x44 pt) & Google Material Design (48x48 dp) Tap Target Compliance.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import plistlib
import re
import sys
from typing import Any, Dict, List, Optional
import xml.etree.ElementTree as ET

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tools
from tools.core.safe_xml import safe_fromstring

tools._configure_utf8()

ANDROID_NS = "http://schemas.android.com/apk/res/android"
_MAX_INPUT_BYTES = 2 * 1024 * 1024
_ENTITY_DECL_RE = re.compile(r"<!ENTITY\b", re.IGNORECASE)
_GFX_TOTAL_RE = re.compile(r"Total frames rendered:\s*(\d+)", re.IGNORECASE)
_GFX_JANKY_RE = re.compile(r"Janky frames:\s*\d+\s*\(([0-9]+(?:\.[0-9]+)?)%\)", re.IGNORECASE)
_GFX_FROZEN_RE = re.compile(r"Number Frozen frames:\s*(\d+)", re.IGNORECASE)


@dataclass(frozen=True)
class MobileSlaProfileDTO:
    """Canonical mobile performance thresholds loaded from synapse.config.json."""

    cold_start_ms: float = 2000.0
    warm_start_ms: float = 1000.0
    hot_start_ms: float = 500.0
    max_janky_frames_pct: float = 5.0
    max_frozen_frames_pct: float = 0.1
    max_anr_rate_pct: float = 0.47
    max_crash_rate_pct: float = 1.09
    max_pss_memory_mb: float = 250.0
    max_apk_size_mb: float = 100.0
    max_ipa_size_mb: float = 150.0


@dataclass(frozen=True)
class MobileAuditFindingDTO:
    """Single MASVS v2.1 or Android Vitals / MetricKit compliance finding."""

    rule: str
    category: str
    severity: str
    description: str
    passed: bool
    remediation: str = ""

    def to_legacy_dict(self) -> Dict[str, Any]:
        """Serializes finding preserving legacy `pass` key alongside typed metadata."""
        return {
            "rule": self.rule,
            "category": self.category,
            "severity": self.severity,
            "description": self.description,
            "pass": self.passed,
            "passed": self.passed,
            "remediation": self.remediation,
        }


@dataclass(frozen=True)
class MobilePerfMetricsDTO:
    """Observed mobile performance telemetry from Android gfxinfo / Macrobenchmark / iOS MetricKit."""

    platform: str
    cold_start_ms: Optional[float] = None
    warm_start_ms: Optional[float] = None
    hot_start_ms: Optional[float] = None
    janky_frames_pct: Optional[float] = None
    frozen_frames_pct: Optional[float] = None
    anr_rate_pct: Optional[float] = None
    crash_rate_pct: Optional[float] = None
    pss_memory_mb: Optional[float] = None
    binary_size_mb: Optional[float] = None


def _reject_unsafe_xml(raw_xml: str) -> Optional[str]:
    """Fail-closed guard against empty payloads, oversized XML, or XXE entity declarations."""
    if not raw_xml or not raw_xml.strip():
        return "Empty XML/Plist content cannot be audited."
    if len(raw_xml.encode("utf-8", errors="ignore")) > _MAX_INPUT_BYTES:
        return "XML/Plist input exceeds 2 MB safety limit."
    if _ENTITY_DECL_RE.search(raw_xml):
        return "XML entity declarations (<!ENTITY) are rejected for XXE protection."
    return None


def _parse_android_xml(xml_content: str) -> ET.Element:
    """Parses Android XML safely, injecting the standard android namespace if omitted in snippets."""
    text = xml_content.strip()
    if "android:" in text and "xmlns:android=" not in text:
        text = re.sub(
            r"<(\w+)\b",
            f'<\\1 xmlns:android="{ANDROID_NS}"',
            text,
            count=1,
        )
    return safe_fromstring(text)


def _android_attr(elem: ET.Element, name: str) -> Optional[str]:
    """Reads an Android-namespaced or bare XML attribute."""
    val = elem.attrib.get(f"{{{ANDROID_NS}}}{name}")
    if val is not None:
        return val.strip()
    val_plain = elem.attrib.get(name)
    return val_plain.strip() if val_plain is not None else None


def _is_launcher_activity(elem: ET.Element) -> bool:
    """Returns True when an <activity> declares MAIN action and LAUNCHER category."""
    for filt in elem.findall("intent-filter"):
        has_main = any(_android_attr(a, "name") == "android.intent.action.MAIN" for a in filt.findall("action"))
        has_launcher = any(
            _android_attr(c, "name") == "android.intent.category.LAUNCHER" for c in filt.findall("category")
        )
        if has_main and has_launcher:
            return True
    return False


def _build_audit_result(platform: str, findings: List[MobileAuditFindingDTO]) -> Dict[str, Any]:
    """Formats deterministic audit summary compatible with existing callers."""
    rows = [f.to_legacy_dict() for f in findings]
    failed_count = sum(1 for f in findings if not f.passed)
    return {
        "platform": platform,
        "findings": rows,
        "failed_count": failed_count,
        "status": "PASSED" if failed_count == 0 else "FAILED",
    }


def _fail_closed_result(platform: str, rule: str, category: str, reason: str) -> Dict[str, Any]:
    """Emits a fail-closed audit result for malformed or unsafe XML/Plist payloads."""
    finding = MobileAuditFindingDTO(
        rule=rule,
        category=category,
        severity="CRITICAL",
        description=reason,
        passed=False,
        remediation="Provide well-formed XML/Plist without custom <!ENTITY declarations.",
    )
    return _build_audit_result(platform, [finding])


class MobileInterruptSimulator:
    """Generates and executes ADB/iOS device interrupt commands."""

    @staticmethod
    def get_interrupt_commands(interrupt_type: str, **kwargs: Any) -> List[str]:
        """Returns CLI commands to trigger physical device interruptions."""
        phone = kwargs.get("phone", "0901234567")
        msg = kwargs.get("message", "Synapse QA Emergency Alert")
        level = kwargs.get("battery_level", 5)

        dispatch: Dict[str, List[str]] = {
            "incoming_call": [f"adb emu gsm call {phone}"],
            "sms": [f'adb emu sms send {phone} "{msg}"'],
            "battery_low": [
                "adb shell dumpsys battery unplug",
                f"adb shell dumpsys battery set level {level}",
            ],
            "battery_reset": ["adb shell dumpsys battery reset"],
            "network_drop": [
                "adb shell svc wifi disable",
                "adb shell svc data disable",
            ],
            "network_restore": [
                "adb shell svc wifi enable",
                "adb shell svc data enable",
            ],
            "background_app": ["adb shell input keyevent 3"],
        }
        return dispatch.get(interrupt_type, [])


def audit_android_network_security_config(xml_content: str) -> Dict[str, Any]:
    """Audits Android res/xml/network_security_config.xml against OWASP MASVS-NETWORK."""
    unsafe_reason = _reject_unsafe_xml(xml_content)
    if unsafe_reason:
        return _fail_closed_result("Android", "MASVS-NETWORK-0", "MASVS-NETWORK", unsafe_reason)
    try:
        root = safe_fromstring(xml_content.strip())
    except (ET.ParseError, ValueError, LookupError) as exc:
        return _fail_closed_result("Android", "MASVS-NETWORK-0", "MASVS-NETWORK", f"Malformed XML: {exc}")

    cleartext_bad = False
    user_cert_bad = False
    for section_tag in ("base-config", "domain-config"):
        for node in root.findall(f".//{section_tag}"):
            if str(node.attrib.get("cleartextTrafficPermitted", "")).strip().lower() == "true":
                cleartext_bad = True
            for cert in node.findall(".//trust-anchors/certificates"):
                if str(cert.attrib.get("src", "")).strip().lower() == "user":
                    user_cert_bad = True

    findings = [
        MobileAuditFindingDTO(
            rule="MASVS-NETWORK-1",
            category="MASVS-NETWORK",
            severity="HIGH",
            description=(
                "network_security_config permits cleartext HTTP traffic in base-config/domain-config."
                if cleartext_bad
                else "network_security_config disallows cleartext HTTP traffic."
            ),
            passed=not cleartext_bad,
            remediation='Set cleartextTrafficPermitted="false" across base-config and domain-config.',
        ),
        MobileAuditFindingDTO(
            rule="MASVS-NETWORK-2",
            category="MASVS-NETWORK",
            severity="CRITICAL",
            description=(
                'User-added CA certificates (<certificates src="user"/>) trusted outside <debug-overrides>.'
                if user_cert_bad
                else "Release trust-anchors restrict CA trust to system/pinned certificates."
            ),
            passed=not user_cert_bad,
            remediation='Move <certificates src="user"/> strictly inside <debug-overrides>.',
        ),
    ]
    return _build_audit_result("Android", findings)


class OWASPMASVSAuditor:
    """Audits Android & iOS Mobile Configs against OWASP MASVS v2.1 Standards."""

    @staticmethod
    def audit_android_manifest(manifest_content: str) -> Dict[str, Any]:
        """Evaluates AndroidManifest.xml using structured XML parsing against OWASP MASVS v2.1."""
        unsafe_reason = _reject_unsafe_xml(manifest_content)
        if unsafe_reason:
            return _fail_closed_result("Android", "MASVS-XML-0", "MASVS-RESILIENCE", unsafe_reason)
        try:
            root = _parse_android_xml(manifest_content)
        except (ET.ParseError, ValueError, LookupError) as exc:
            return _fail_closed_result("Android", "MASVS-XML-0", "MASVS-RESILIENCE", f"Malformed AndroidManifest XML: {exc}")

        app = root.find("application")
        if app is None:
            return _fail_closed_result(
                "Android",
                "MASVS-XML-0",
                "MASVS-RESILIENCE",
                "Missing <application> element in AndroidManifest.xml.",
            )

        debuggable = (_android_attr(app, "debuggable") or "false").lower() == "true"
        allow_backup_raw = _android_attr(app, "allowBackup")
        allow_backup_bad = allow_backup_raw is None or allow_backup_raw.lower() == "true"
        cleartext = (_android_attr(app, "usesCleartextTraffic") or "false").lower() == "true"

        unguarded_exported: List[str] = []
        unverified_app_links: List[str] = []
        for tag in ("activity", "service", "receiver", "provider"):
            for comp in app.findall(tag):
                comp_name = _android_attr(comp, "name") or tag
                is_exported = (_android_attr(comp, "exported") or "false").lower() == "true"
                has_perm = bool(_android_attr(comp, "permission"))
                if is_exported and not has_perm and not (tag == "activity" and _is_launcher_activity(comp)):
                    unguarded_exported.append(f"{tag}:{comp_name}")

                for filt in comp.findall("intent-filter"):
                    has_http = any(
                        (_android_attr(d, "scheme") or "").lower() in ("http", "https")
                        for d in filt.findall("data")
                    )
                    auto_verify = (_android_attr(filt, "autoVerify") or "false").lower() == "true"
                    if has_http and not auto_verify:
                        unverified_app_links.append(comp_name)

        findings = [
            MobileAuditFindingDTO(
                rule="MASVS-RESILIENCE-1",
                category="MASVS-RESILIENCE",
                severity="CRITICAL",
                description=(
                    "Application has android:debuggable='true'. Attackers can attach debugger in production."
                    if debuggable
                    else "Application debuggable flag disabled."
                ),
                passed=not debuggable,
                remediation='Set android:debuggable="false" in release builds.',
            ),
            MobileAuditFindingDTO(
                rule="MASVS-STORAGE-2",
                category="MASVS-STORAGE",
                severity="HIGH",
                description=(
                    "android:allowBackup is enabled or omitted (default true). App data can be extracted via ADB backup."
                    if allow_backup_bad
                    else "android:allowBackup='false' properly configured."
                ),
                passed=not allow_backup_bad,
                remediation='Set android:allowBackup="false" explicitly on <application>.',
            ),
            MobileAuditFindingDTO(
                rule="MASVS-NETWORK-1",
                category="MASVS-NETWORK",
                severity="HIGH",
                description=(
                    "android:usesCleartextTraffic='true' allows unencrypted HTTP transit."
                    if cleartext
                    else "Cleartext traffic disallowed (HTTPS enforced)."
                ),
                passed=not cleartext,
                remediation='Set android:usesCleartextTraffic="false" and configure network_security_config.xml.',
            ),
            MobileAuditFindingDTO(
                rule="MASVS-PLATFORM-1",
                category="MASVS-PLATFORM",
                severity="HIGH",
                description=(
                    f"Exported components lack android:permission guard: {', '.join(unguarded_exported)}."
                    if unguarded_exported
                    else "All non-launcher exported components enforce explicit permissions."
                ),
                passed=len(unguarded_exported) == 0,
                remediation='Set android:exported="false" or require an explicit android:permission.',
            ),
            MobileAuditFindingDTO(
                rule="MASVS-PLATFORM-2",
                category="MASVS-PLATFORM",
                severity="MEDIUM",
                description=(
                    f"HTTP/HTTPS intent-filters missing android:autoVerify='true': {', '.join(unverified_app_links)}."
                    if unverified_app_links
                    else "All HTTP/HTTPS App Link intent-filters enforce android:autoVerify='true'."
                ),
                passed=len(unverified_app_links) == 0,
                remediation='Add android:autoVerify="true" to HTTP/HTTPS deep-link intent-filters.',
            ),
        ]
        return _build_audit_result("Android", findings)

    @staticmethod
    def audit_ios_plist(plist_content: str) -> Dict[str, Any]:
        """Evaluates iOS Info.plist using plistlib against OWASP MASVS v2.1 controls."""
        unsafe_reason = _reject_unsafe_xml(plist_content)
        if unsafe_reason:
            return _fail_closed_result("iOS", "MASVS-PLIST-0", "MASVS-NETWORK", unsafe_reason)

        normalized = plist_content.strip()
        if "<plist" not in normalized:
            normalized = f'<?xml version="1.0" encoding="UTF-8"?><plist version="1.0">{normalized}</plist>'
        try:
            parsed = plistlib.loads(normalized.encode("utf-8"))
        except Exception as exc:
            return _fail_closed_result("iOS", "MASVS-PLIST-0", "MASVS-NETWORK", f"Malformed Info.plist: {exc}")

        if not isinstance(parsed, dict):
            return _fail_closed_result("iOS", "MASVS-PLIST-0", "MASVS-NETWORK", "Info.plist root must be a <dict>.")

        ats = parsed.get("NSAppTransportSecurity", {})
        ats_dict = ats if isinstance(ats, dict) else {}
        arbitrary_loads = bool(ats_dict.get("NSAllowsArbitraryLoads", False))
        web_loads = bool(ats_dict.get("NSAllowsArbitraryLoadsInWebContent", False))
        exc_domains = ats_dict.get("NSExceptionDomains", {})
        insecure_domain_exc = False
        if isinstance(exc_domains, dict):
            for dom_cfg in exc_domains.values():
                if isinstance(dom_cfg, dict) and bool(dom_cfg.get("NSExceptionAllowsInsecureHTTPLoads", False)):
                    insecure_domain_exc = True
        file_sharing = bool(parsed.get("UIFileSharingEnabled", False))

        findings = [
            MobileAuditFindingDTO(
                rule="MASVS-NETWORK-1",
                category="MASVS-NETWORK",
                severity="HIGH",
                description=(
                    "NSAllowsArbitraryLoads is set to true. App Transport Security (ATS) is disabled."
                    if arbitrary_loads
                    else "App Transport Security (ATS) enforced without arbitrary HTTP exemptions."
                ),
                passed=not arbitrary_loads,
                remediation="Set NSAllowsArbitraryLoads to false under NSAppTransportSecurity.",
            ),
            MobileAuditFindingDTO(
                rule="MASVS-NETWORK-3",
                category="MASVS-NETWORK",
                severity="HIGH",
                description=(
                    "ATS allows insecure HTTP loads in WebContent or NSExceptionDomains."
                    if (web_loads or insecure_domain_exc)
                    else "No insecure ATS WebContent or domain HTTP exceptions configured."
                ),
                passed=not (web_loads or insecure_domain_exc),
                remediation="Remove NSAllowsArbitraryLoadsInWebContent and NSExceptionAllowsInsecureHTTPLoads.",
            ),
            MobileAuditFindingDTO(
                rule="MASVS-STORAGE-3",
                category="MASVS-STORAGE",
                severity="MEDIUM",
                description=(
                    "UIFileSharingEnabled is true, exposing app Documents directory via Finder/iTunes."
                    if file_sharing
                    else "UIFileSharingEnabled is disabled."
                ),
                passed=not file_sharing,
                remediation="Set UIFileSharingEnabled to false unless document sharing is explicitly required.",
            ),
        ]
        return _build_audit_result("iOS", findings)


def load_mobile_sla_profile(config_path: Optional[str] = None) -> MobileSlaProfileDTO:
    """Loads performance.sla_profiles.mobile_app from synapse.config.json with safe defaults."""
    target = Path(config_path) if config_path else Path(_REPO_ROOT) / "synapse.config.json"
    if not target.is_file():
        return MobileSlaProfileDTO()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed synapse.config.json at {target}: {exc}") from exc

    perf = raw.get("performance", {}) if isinstance(raw, dict) else {}
    profiles = perf.get("sla_profiles", {}) if isinstance(perf, dict) else {}
    mobile = profiles.get("mobile_app", {}) if isinstance(profiles, dict) else {}
    if not isinstance(mobile, dict):
        return MobileSlaProfileDTO()

    defaults = asdict(MobileSlaProfileDTO())
    merged: Dict[str, float] = {}
    for key, default_val in defaults.items():
        val = float(mobile.get(key, default_val))
        if val < 0:
            raise ValueError(f"Negative mobile SLA threshold for '{key}': {val}")
        merged[key] = val
    return MobileSlaProfileDTO(**merged)


def parse_android_gfxinfo(raw_gfxinfo: str) -> MobilePerfMetricsDTO:
    """Parses `adb shell dumpsys gfxinfo <pkg>` text into MobilePerfMetricsDTO."""
    if not raw_gfxinfo or not raw_gfxinfo.strip():
        raise ValueError("Empty Android dumpsys gfxinfo output.")
    if len(raw_gfxinfo.encode("utf-8", errors="ignore")) > _MAX_INPUT_BYTES:
        raise ValueError("gfxinfo payload exceeds 2 MB safety limit.")

    total_m = _GFX_TOTAL_RE.search(raw_gfxinfo)
    janky_m = _GFX_JANKY_RE.search(raw_gfxinfo)
    frozen_m = _GFX_FROZEN_RE.search(raw_gfxinfo)
    if not janky_m and not total_m:
        raise ValueError("Unrecognized dumpsys gfxinfo format: missing frame metrics.")

    janky_pct = float(janky_m.group(1)) if janky_m else None
    frozen_pct: Optional[float] = None
    if total_m and frozen_m:
        total_frames = int(total_m.group(1))
        if total_frames > 0:
            frozen_pct = round((int(frozen_m.group(1)) / total_frames) * 100.0, 4)

    return MobilePerfMetricsDTO(
        platform="android",
        janky_frames_pct=janky_pct,
        frozen_frames_pct=frozen_pct,
    )


def evaluate_mobile_performance(
    metrics: MobilePerfMetricsDTO,
    profile: Optional[MobileSlaProfileDTO] = None,
) -> Dict[str, Any]:
    """Evaluates MobilePerfMetricsDTO against Android Vitals & iOS MetricKit SLA ceilings."""
    sla = profile or load_mobile_sla_profile()
    platform_norm = metrics.platform.strip().lower()
    binary_limit = sla.max_ipa_size_mb if "ios" in platform_norm else sla.max_apk_size_mb
    checks = [
        ("MOBILE-PERF-STARTUP", "Cold Start", metrics.cold_start_ms, sla.cold_start_ms, "ms", "HIGH"),
        ("MOBILE-PERF-WARM-START", "Warm Start", metrics.warm_start_ms, sla.warm_start_ms, "ms", "MEDIUM"),
        ("MOBILE-PERF-HOT-START", "Hot Start", metrics.hot_start_ms, sla.hot_start_ms, "ms", "MEDIUM"),
        ("MOBILE-PERF-JANK", "Janky Frames", metrics.janky_frames_pct, sla.max_janky_frames_pct, "%", "HIGH"),
        ("MOBILE-PERF-FROZEN", "Frozen Frames", metrics.frozen_frames_pct, sla.max_frozen_frames_pct, "%", "CRITICAL"),
        ("MOBILE-PERF-ANR", "ANR Rate", metrics.anr_rate_pct, sla.max_anr_rate_pct, "%", "CRITICAL"),
        ("MOBILE-PERF-CRASH", "Crash Rate", metrics.crash_rate_pct, sla.max_crash_rate_pct, "%", "CRITICAL"),
        ("MOBILE-PERF-MEMORY", "PSS Memory", metrics.pss_memory_mb, sla.max_pss_memory_mb, "MB", "HIGH"),
        ("MOBILE-PERF-BINARY", "Binary Size", metrics.binary_size_mb, binary_limit, "MB", "MEDIUM"),
    ]

    findings: List[MobileAuditFindingDTO] = []
    for rule_id, label, observed, ceiling, unit, sev in checks:
        if observed is None:
            continue
        passed = observed <= ceiling
        findings.append(
            MobileAuditFindingDTO(
                rule=rule_id,
                category="MOBILE-PERF",
                severity=sev,
                description=f"{label}: {observed}{unit} (SLA ceiling <= {ceiling}{unit}).",
                passed=passed,
                remediation="" if passed else f"Optimize {label} below {ceiling}{unit} per mobile_app SLA profile.",
            )
        )

    if not findings:
        return _fail_closed_result(
            metrics.platform,
            "MOBILE-PERF-EMPTY",
            "MOBILE-PERF",
            "No mobile performance metrics provided for evaluation.",
        )
    return _build_audit_result(metrics.platform, findings)


class MobilePerformanceAuditor:
    """Facade grouping Android Vitals & iOS MetricKit telemetry audits."""

    load_profile = staticmethod(load_mobile_sla_profile)
    parse_gfxinfo = staticmethod(parse_android_gfxinfo)
    evaluate = staticmethod(evaluate_mobile_performance)

    @staticmethod
    def audit_report_file(report_path: str, config_path: Optional[str] = None) -> Dict[str, Any]:
        """Loads a JSON telemetry report or Android dumpsys gfxinfo text file and evaluates SLA."""
        raw = Path(report_path).read_text(encoding="utf-8")
        sla = load_mobile_sla_profile(config_path)
        stripped = raw.strip()
        if stripped.startswith("{"):
            data = json.loads(stripped)
            metrics = MobilePerfMetricsDTO(
                platform=str(data.get("platform", "android")),
                cold_start_ms=data.get("cold_start_ms"),
                warm_start_ms=data.get("warm_start_ms"),
                hot_start_ms=data.get("hot_start_ms"),
                janky_frames_pct=data.get("janky_frames_pct"),
                frozen_frames_pct=data.get("frozen_frames_pct"),
                anr_rate_pct=data.get("anr_rate_pct"),
                crash_rate_pct=data.get("crash_rate_pct"),
                pss_memory_mb=data.get("pss_memory_mb"),
                binary_size_mb=data.get("binary_size_mb"),
            )
        else:
            metrics = parse_android_gfxinfo(raw)
        return evaluate_mobile_performance(metrics, sla)


class DesignGuidelinesAuditor:
    """Audits Mobile Tap Target Sizes against Apple HIG and Google Material Design."""

    APPLE_MIN_SIZE_PT = 44.0
    GOOGLE_MIN_SIZE_DP = 48.0

    @classmethod
    def evaluate_tap_target(cls, width: float, height: float, platform: str = "android") -> Dict[str, Any]:
        """Evaluates whether a mobile touch target complies with physical touch guidelines."""
        platform_lower = platform.lower()
        if "ios" in platform_lower:
            target_min = cls.APPLE_MIN_SIZE_PT
            standard_name = "Apple Human Interface Guidelines (HIG)"
            unit = "pt"
        else:
            target_min = cls.GOOGLE_MIN_SIZE_DP
            standard_name = "Google Material Design Guidelines"
            unit = "dp"

        passed = (width >= target_min) and (height >= target_min)
        return {
            "platform": platform,
            "standard": standard_name,
            "measured_dimensions": f"{width}x{height} {unit}",
            "required_minimum": f"{target_min}x{target_min} {unit}",
            "passed": passed,
            "recommendation": (
                "Compliant"
                if passed
                else f"Increase element hit area to at least {target_min}x{target_min} {unit} to prevent user tap misses."
            ),
        }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Mobile Resilience, OWASP MASVS v2.1 & Performance Sentinel")
    parser.add_argument("--sample", action="store_true", help="Run full self-verification sample")
    parser.add_argument("--audit-manifest", help="Path to AndroidManifest.xml")
    parser.add_argument("--audit-plist", help="Path to iOS Info.plist")
    parser.add_argument("--audit-network-config", help="Path to Android network_security_config.xml")
    parser.add_argument("--audit-perf-report", help="Path to Android dumpsys gfxinfo text or mobile telemetry JSON")
    parser.add_argument("--config", help="Path to synapse.config.json for mobile SLA profile")
    parser.add_argument("--json", action="store_true", dest="json_out", help="Emit deterministic JSON report")
    parser.add_argument("--gate", action="store_true", help="Exit 1 if any audited check fails")
    return parser


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    results: Dict[str, Any] = {}
    has_explicit_target = any(
        (args.audit_manifest, args.audit_plist, args.audit_network_config, args.audit_perf_report)
    )

    if args.audit_manifest:
        content = Path(args.audit_manifest).read_text(encoding="utf-8") if os.path.exists(args.audit_manifest) else ""
        results["android_manifest"] = OWASPMASVSAuditor.audit_android_manifest(content)

    if args.audit_plist:
        content = Path(args.audit_plist).read_text(encoding="utf-8") if os.path.exists(args.audit_plist) else ""
        results["ios_plist"] = OWASPMASVSAuditor.audit_ios_plist(content)

    if args.audit_network_config:
        content = (
            Path(args.audit_network_config).read_text(encoding="utf-8")
            if os.path.exists(args.audit_network_config)
            else ""
        )
        results["android_network_config"] = audit_android_network_security_config(content)

    if args.audit_perf_report:
        try:
            results["mobile_performance"] = MobilePerformanceAuditor.audit_report_file(
                args.audit_perf_report, config_path=args.config
            )
        except Exception as exc:
            results["mobile_performance"] = _fail_closed_result(
                "mobile", "MOBILE-PERF-PARSE", "MOBILE-PERF", str(exc)
            )

    if args.sample or not has_explicit_target:
        sample_manifest = (
            '<manifest xmlns:android="http://schemas.android.com/apk/res/android">'
            '<application android:debuggable="false" android:allowBackup="false" '
            'android:usesCleartextTraffic="false"/></manifest>'
        )
        results["android_manifest"] = OWASPMASVSAuditor.audit_android_manifest(sample_manifest)
        results["tap_targets"] = {
            "android": DesignGuidelinesAuditor.evaluate_tap_target(width=50.0, height=50.0, platform="android"),
            "ios": DesignGuidelinesAuditor.evaluate_tap_target(width=44.0, height=44.0, platform="ios"),
        }

    total_failed = sum(
        int(section.get("failed_count", 0))
        for section in results.values()
        if isinstance(section, dict) and "failed_count" in section
    )
    overall_status = "PASSED" if total_failed == 0 else "FAILED"
    payload: Dict[str, Any] = {
        "status": overall_status,
        "failed_count": total_failed,
        "audits": results,
    }

    if args.json_out:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print("======================================================================")
        print("  MOBILE RESILIENCE, OWASP MASVS v2.1 & PERFORMANCE SENTINEL")
        print("======================================================================")
        for name, section in results.items():
            if isinstance(section, dict) and "findings" in section:
                print(f"\n[{name}] Status: {section['status']} (failed={section['failed_count']})")
                for f in section["findings"]:
                    mark = "PASS" if f["pass"] else "FAIL"
                    print(f"  - [{f['rule']}] {mark}: {f['description']}")
        print(f"\nOVERALL STATUS: {overall_status} (failed={total_failed})")

    if args.gate and total_failed > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
