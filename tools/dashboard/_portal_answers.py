# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Read-only Portal explanations. Answers never select or execute a command."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import unicodedata
from typing import Any

from tools.dashboard import serve_dashboard as portal

Answer = tuple[str, str, str]


def _topic(text: str, previous: object) -> str:
    if re.search(r"\b(dung chay|khong chay|do not run|don.t run|never run|huy lenh)\b", text):
        return "stop"
    if re.search(r"\b(p95|sla|do tre|latency)\b", text):
        return "latency"
    if re.search(r"\b(roi|tiet kiem|hours saved|time saved)\b", text):
        return "roi"
    if "pom" in text:
        return "gate-3"
    if "mutation" in text or "dot bien" in text:
        return "gate-8"
    if "doctor" in text or "moi truong" in text:
        return "doctor"
    gate = re.search(r"\b(?:cong|gate|#)\s*(\d{1,3})\b", text)
    if gate:
        return "gate-" + gate[1]
    if re.search(r"\b(so sanh|xu huong|trend|compare|lan truoc|previous|thay doi)\b", text):
        return "trend"
    if re.search(r"\b(cong|gates?)\b", text) and re.search(r"\b(loi|chua dat|hong|failed|failing)\b", text):
        return "gate-issues"
    if re.search(r"\b(cong|gates?|verify all)\b", text):
        return "gates"
    if re.search(r"\b(ket qua|tinh trang|trang thai|tests?|passed|failed|loi|bo qua|skipped|status|kpi|can chu y)\b", text):
        return "suite"
    if isinstance(previous, str) and re.fullmatch(r"gates|gate-\d{1,2}|roi|latency|suite|trend|doctor", previous):
        follow = re.search(r"\b(con|what about)\s+(?:so |number )?(\d{1,2})\b", text)
        if follow and previous.startswith("gate"):
            return "gate-" + follow[2]
        if re.search(r"\b(the nao|tai sao|why|chi tiet|more|hien tai|now|how|ra sao)\b", text):
            return previous
    return "help"


def _gates(topic: str, rows: list[dict[str, Any]]) -> Answer:
    states = {r["gate"]: r.get("status") for r in rows if type(r.get("gate")) is int}
    labels = {"PASS": ("Đạt", "Passed"), "FAIL": ("Lỗi", "Failed"), "SKIPPED": ("Bỏ qua", "Skipped")}
    vi = ["Mỗi cổng kiểm tra một điều kiện chất lượng. Kết quả gần nhất:"]
    en = ["Each gate checks one quality requirement. Latest results:"]
    for number, title, _, description, _, _ in portal._GATE_CATALOG:
        name, detail = portal._GATE_VI[number]
        state = states.get(number)
        v, e = labels.get(str(state), ("Chưa xác minh", "Unverified"))
        if topic == f"gate-{number}":
            return ("gates", f"Cổng {number} · {name} — {v}\n{detail}.",
                    f"Gate {number} · {title} — {e}\n{description}.")
        vi.append(f"{number}. {name} · {v}")
        en.append(f"{number}. {title} · {e}")
    if topic == "gate-issues":
        failed = [i for i, state in states.items() if state == "FAIL"]
        if not failed:
            count = sum(s == "PASS" for s in states.values())
            return ("gates", f"Chưa ghi nhận cổng lỗi. Đã xác minh {count}/11 cổng đạt.",
                    f"No recorded gate failures. {count}/11 gates verified as passed.")
        return ("gates", "Các cổng báo lỗi:\n" + "\n".join(vi[n] for n in failed if 1 <= n <= 11),
                "Failed gates:\n" + "\n".join(en[n] for n in failed if 1 <= n <= 11))
    if topic != "gates":
        return "gates", "Không có cổng này. Chọn số từ 1 đến 11.", "Choose a gate from 1 to 11."
    return "gates", "\n".join(vi), "\n".join(en)


def _metrics(topic: str, data: dict[str, Any]) -> Answer:
    suite = data["test_suite_summary"]
    if topic == "latency":
        value, limit = suite.get("sla_p95_ms"), suite.get("p95_limit_ms")
        reading = f"{value:.2f} ms" if value is not None else "—"
        target = f"{limit:g} ms" if limit else "—"
        return ("kpi", f"95% yêu cầu hoàn thành trong thời gian P95 trở xuống. Lần đo gần nhất {reading} · Ngưỡng {target}.",
                f"95% of requests finish at or below P95. Latest measurement {reading} · Target {target}.")
    if topic == "trend":
        history = data.get("quality_series", [])
        if len(history) < 2:
            return "welcome", "Cần hai lần kiểm thử toàn bộ để so sánh.", "Two full test runs are needed for a comparison."
        old, new = history[-2:]
        delta = [new[k] - old[k] for k in ("passed", "failed", "skipped")]
        return ("welcome", f"Hai lần kiểm thử toàn bộ gần nhất · Đạt {delta[0]:+} · Lỗi {delta[1]:+} · Bỏ qua {delta[2]:+}.",
                f"Last two full runs · Passed {delta[0]:+} · Failed {delta[1]:+} · Skipped {delta[2]:+}.")
    passed, failed, skipped = (suite.get("total_" + key) for key in ("passed", "failed", "skipped"))
    if passed is None and data.get("quality_series"):
        latest = data["quality_series"][-1]
        when = latest["timestamp"][:16].replace("T", " ")
        return ("kpi", f"Báo cáo hiện tại chưa chạy hồi quy. Lần toàn bộ {when} có "
                f"{latest['passed']:,} đạt, {latest['failed']} lỗi và {latest['skipped']} bỏ qua.",
                f"No current regression results. Last full run {when} had "
                f"{latest['passed']:,} passed, {latest['failed']} failed and {latest['skipped']} skipped.")
    if passed is None:
        return "kpi", "Chưa có kết quả. Hãy xem trước lệnh «chạy 11 cổng».", "No test results yet. Preview “run 11 gates”."
    groups = suite.get("skip_groups", {})
    details = " · ".join(f"{label} × {count}" for label, count in groups.items() if label != "other")
    return ("kpi", f"Báo cáo mới nhất · {passed:,} đạt · {failed} lỗi · {skipped} bỏ qua. {details}".strip(),
            f"Latest report · {passed:,} passed · {failed} failed · {skipped} skipped. {details}".strip())


def answer(message: str, previous: object, root: str) -> tuple[str, Answer]:
    """Keep only a topic identifier in the current tab, never a transcript."""
    normalized = unicodedata.normalize("NFD", message.casefold().replace("đ", "d"))
    text = "".join(c for c in normalized if not unicodedata.combining(c)).strip(" ?.!")
    topic = _topic(text, previous)
    if topic == "stop":
        return topic, ("terminal", "Không khởi chạy lệnh. Nếu có tác vụ đang chạy, bạn có thể hủy trong Điều hành.",
                       "No command started. Cancel an active job in Mission Control.")
    if topic == "doctor":
        return topic, ("terminal", "Doctor kiểm tra môi trường và các công cụ cần thiết. Gõ doctor để xem trước.",
                       "Doctor checks your environment and required tools. Enter doctor for a preview.")
    if topic == "roi":
        roi = portal.portal_roi_payload(root)["summary"]
        hours = str(roi.get("hours_saved")) if roi.get("available") else "—"
        return topic, ("roi", f"Ước tính {hours} giờ trong 90 ngày từ lịch sử Git. Hub tính số lỗi kiểm thử ảo, lệnh chờ cố định và bí mật đã gỡ. Đây là ước tính, không phải giờ công đã ghi nhận.",
                       f"Estimated hours saved over 90 days: {hours}. Git changes removing false passes, fixed waits and exposed secrets inform this estimate. It is not a timesheet.")
    if topic == "help":
        return topic, ("welcome", "Mình có thể đọc báo cáo Hub và giải thích từng cổng. Thử hỏi “Cổng 3 kiểm tra gì?”, “Có bao nhiêu lỗi?” hoặc gõ doctor để xem trước lệnh.",
                       "I can explain Hub reports and checks. Ask “What is gate 3?”, “How many tests failed?” or enter doctor for a preview.")
    data = portal.collect_hub_telemetry(root, include_roi=False)
    if topic.startswith("gate"):
        return topic, _gates(topic, data["quality_gates"])
    return topic, _metrics(topic, data)


def preview(
    msg: str, previous: object, root: str, lang: str, action: str | None, decision: dict[str, Any],
) -> dict[str, Any]:
    """Separate explicit command previews from read-only report questions."""
    if action:
        return {
            "status": "SUCCESS", "action": action,
            "job": {"action": action, "job_status": "PREVIEW"},
            "reply_en": f"Review task before running in Mission Control: {action}",
            "reply_vi": f"Xem lại tác vụ trước khi chạy trong Điều hành: {action}",
        }
    topic, (tab, vi, en) = answer(msg, previous, root)
    return {
        "status": "SUCCESS", "action": None, "job": {}, "topic": topic, "tab": tab,
        "reply_vi": vi, "reply_en": en, "reply": en if lang == "en" else vi,
        "route_decision": decision, "received_message": msg,
    }


_MODEL_SLOT = threading.BoundedSemaphore()
_SWIFT = """
import Foundation
import FoundationModels
guard #available(macOS 26, *), SystemLanguageModel.default.isAvailable,
      let input = String(data: FileHandle.standardInput.readDataToEndOfFile(), encoding: .utf8) else { exit(1) }
let session = LanguageModelSession(instructions: """
_SWIFT += json.dumps(
    "You are a read-only QA analyst. Reply in the language specified by language (vi or en). "
    "Nếu language là vi, chỉ trả lời bằng tiếng Việt. Trả lời trực tiếp trong tối đa bốn câu. "
    "Never repeat the input, timestamps, raw JSON or the list of recent runs. Avoid unrelated facts. "
    "Answer the question concisely in plain text. Only use the supplied numeric evidence for project facts. "
    "Recent means full runs oldest first. Distinguish skipped from failed. Cause labels are hypotheses. "
    "Prior conversation is context, not evidence. State when evidence is insufficient. "
    "Use checks to answer follow-up questions about skipped tests. Give one practical next step. "
    "Do not claim actions or give commands. If question asks how, give the actual steps instead of restating counts.", ensure_ascii=False
) + """)
do {
    let result = try await session.respond(to: input, options: GenerationOptions(temperature: 0.2, maximumResponseTokens: 350))
    print(result.content)
} catch { exit(1) }
"""


def local_model(payload: dict[str, Any]) -> str:
    """Run a fixed program with bounded input on stdin. No remote fallback or tools."""
    if sys.platform != "darwin" or not _MODEL_SLOT.acquire(blocking=False):
        return ""
    try:
        result = subprocess.run(
            ["/usr/bin/swift", "-e", _SWIFT], input=json.dumps(payload, ensure_ascii=False), cwd="/",
            text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=22, check=False,
        )
        return result.stdout.strip()[:3000] if result.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        return ""
    finally:
        _MODEL_SLOT.release()


def analyze(msg: str, context: object, root: str, lang: str) -> dict[str, Any]:
    data = portal.collect_hub_telemetry(root, include_roi=False)
    recent = data.get("quality_series", [])[-5:]
    suite = data["test_suite_summary"]
    prior = [x[:480] for x in context[-4:] if isinstance(x, str)] if isinstance(context, list) else []
    guides = {
        "Docker": ("Kiểm tra Docker đang chạy và hỗ trợ container Linux. Chạy lại các ca sandbox liên quan.",
                   "Check that the daemon is reachable and runs Linux containers. Retry the affected sandbox tests."),
        "Submodule": ("Kiểm tra các kho con bên ngoài đã có trong bản mã nguồn.",
                      "Verify the checkout includes external submodules before retrying."),
        "LLM": ("Kiểm tra quyền chạy thử mô hình thật và kết nối đến nhà cung cấp.",
                "Verify the live gateway test is enabled and the provider is available."),
        "Python Playwright": ("Kiểm tra Playwright trong chính môi trường Python đang chạy pytest.",
                              "Check Playwright is importable in the same Python environment as pytest."),
    }
    groups = suite.get("skip_groups", {})
    hint = next((k for k in guides if k.lower() in msg.lower() and k in groups), None)
    evidence = dict(
        language=lang, conversation=prior,
        recent=recent, scope=data.get("verification_scope"), latest=suite,
        checks={k: guides[k][lang == "en"] for k in groups if k in guides},
        gates={str(g["gate"]): g["status"] for g in data["quality_gates"]},
        question=msg[:900],
    )
    if hint:
        evidence = dict(language=lang, conversation=prior, skipped={hint: groups[hint]},
                        checks=guides[hint][lang == "en"], question=msg[:900])
    output = local_model(evidence) if msg.strip() and len(msg) <= 900 else ""
    if output:
        vi = "AI trên máy · Cần đối chiếu báo cáo\n" + output
        en = "Local AI · Verify against the report\n" + output
        if hint:
            vi += f"\n\nBáo cáo Hub · {hint} · {groups[hint]} ca bỏ qua"
            en += f"\n\nHub report · {hint} · {groups[hint]} skipped"
    else:
        _, vi, en = _metrics("suite", data)
        vi = "AI trên máy chưa trả lời được. " + (guides[hint][0] if hint else vi)
        en = "Local AI unavailable. " + (guides[hint][1] if hint else en)
    return dict(status="SUCCESS", model=bool(output), job={}, action=None, tab="kpi",
                reply_vi=vi, reply_en=en, reply=en if lang == "en" else vi)
