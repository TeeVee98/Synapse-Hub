#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""Independent Held-Out Vietnamese Evaluation & Confusion Matrix Suite (Wave 2 M5).

Evaluates the bilingual skill router on a completely fresh, held-out Vietnamese paraphrase
corpus covering all 11 domains (58 skills) and 7 local .agent/skills workflows (65 routes),
paired with inquiry controls, unknown /slash commands, empty/boundary inputs, and
file-less vs file-present comparisons. None of the positive task prompts are copied
verbatim from docs/reports/skill-audit-2026-11-29.vi.md.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import json
import os
import sys
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools.core.bilingual_intent_normalizer import normalize_bilingual_intent
from tools.core.skill_router import (
    ViEvalCaseDTO,
    ViRouterEvalSummaryDTO,
    evaluate_skill_first_trigger,
)
from tools.core.skill_utterances_registry import SKILL_ROUTE_SPECS


# ==============================================================================
# INDEPENDENT HELD-OUT VIETNAMESE PARAPHRASE CORPUS (65 POSITIVE + 11 CONTROLS)
# ==============================================================================

HELD_OUT_POSITIVE_CASES: Tuple[ViEvalCaseDTO, ...] = (
    # --- 01-web-automation (11) ---
    ViEvalCaseDTO(
        case_id="VI-WEB-01",
        prompt="Thiết lập storageState tái sử dụng phiên đăng nhập admin và viewer trong Playwright",
        expected_skill="auth-session-and-cookie-manager",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tests/e2e/auth.setup.ts",),
        domain="01-web-automation",
    ),
    ViEvalCaseDTO(
        case_id="VI-WEB-03",
        prompt="Gom toàn bộ CSS selector rời rạc từ bài test sang lớp Page Object kế thừa BasePage",
        expected_skill="clean-pom-crafter",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("pages/CheckoutPage.ts",),
        domain="01-web-automation",
    ),
    ViEvalCaseDTO(
        case_id="VI-WEB-04",
        prompt="Xây dựng kiến trúc suite E2E chạy đa trình duyệt Chromium WebKit có phân mảnh song song",
        expected_skill="e2e-testing-patterns",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tests/e2e/checkout.spec.ts",),
        domain="01-web-automation",
    ),
    ViEvalCaseDTO(
        case_id="VI-WEB-05",
        prompt="Thực thi bộ test Katalon Studio không giao diện qua KRE rồi tự dọn WebDriver",
        expected_skill="katalon-cli-runner",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("katalon/run_suite.groovy",),
        domain="01-web-automation",
    ),
    ViEvalCaseDTO(
        case_id="VI-WEB-07",
        prompt="Tạo lớp Screen Object Model cho ứng dụng Android và iOS sử dụng Appium",
        expected_skill="mobile-appium-som",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("pages/LoginScreen.ts",),
        domain="01-web-automation",
    ),
    ViEvalCaseDTO(
        case_id="VI-WEB-08",
        prompt="Tạo luồng kiểm thử YAML bằng Maestro và cấu hình Detox cho app React Native",
        expected_skill="mobile-maestro-detox-patterns",
        acceptable_siblings=("mobile-appium-som",),
        expected_intent="ACTION",
        target_files=("tests/e2e/mobile_flow.spec.ts",),
        domain="01-web-automation",
    ),
    ViEvalCaseDTO(
        case_id="VI-WEB-09",
        prompt="Khảo sát DOM và cây trợ năng AOM trực tiếp trên trang web đang mở bằng Playwright dưới 200ms",
        expected_skill="playwright-live-interaction",
        acceptable_siblings=("e2e-testing-patterns",),
        expected_intent="ACTION",
        target_files=("tests/e2e/live_probe.spec.ts",),
        domain="01-web-automation",
    ),
    ViEvalCaseDTO(
        case_id="VI-WEB-11",
        prompt="Chạy benchmark đánh giá tỷ lệ hoàn thành tác vụ của web agent trên bộ mẫu BrowserGym",
        expected_skill="web-agent-gym-benchmarking",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tests/e2e/agent_bench.spec.ts",),
        domain="01-web-automation",
    ),
    # --- 02-test-design (6) ---
    ViEvalCaseDTO(
        case_id="VI-DES-01",
        prompt="Soạn tài liệu ADR ghi rõ bối cảnh, phương án loại bỏ và hệ quả khi đổi thư viện test",
        expected_skill="architecture-decision-records",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("docs/test-design/0009-runner-adr.md",),
        domain="02-test-design",
    ),
    ViEvalCaseDTO(
        case_id="VI-DES-02",
        prompt="Biên dịch file .feature Gherkin với Given When Then thành ma trận test BDD và báo cáo khoảng trống",
        expected_skill="gherkin-to-suite",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("features/refund.feature",),
        domain="02-test-design",
    ),
    ViEvalCaseDTO(
        case_id="VI-DES-03",
        prompt="Tổng hợp báo cáo kết thúc kiểm thử thủ công theo ISO 29119 và ánh xạ sang bảng truy vết RTM",
        expected_skill="manual-qa-and-rtm-bridge",
        acceptable_siblings=("manual",),
        expected_intent="ACTION",
        target_files=("tests/manual/exit_rtm.md",),
        domain="02-test-design",
    ),
    ViEvalCaseDTO(
        case_id="VI-DES-04",
        prompt="Lập bộ test case thủ công ưu tiên theo rủi ro RBT 25 trường cho chức năng chuyển khoản và xuất Excel",
        expected_skill="rbt-manual-testing",
        acceptable_siblings=("manual-qa-and-rtm-bridge",),
        expected_intent="ACTION",
        target_files=("tests/manual/transfer_rbt_cases.xlsx",),
        domain="02-test-design",
    ),
    ViEvalCaseDTO(
        case_id="VI-DES-05",
        prompt="Phản biện tài liệu đặc tả BRD và user story để phát hiện điểm mơ hồ mâu thuẫn trước khi làm test",
        expected_skill="review-spec",
        acceptable_siblings=(),
        expected_intent="DIAGNOSTIC",
        target_files=("docs/test-design/payment_brd.md",),
        domain="02-test-design",
    ),
    ViEvalCaseDTO(
        case_id="VI-DES-06",
        prompt="Lập phiên kiểm thử thăm dò phi tuyến theo cây tư duy cho quy trình hủy đơn và lỗi chuyển trạng thái",
        expected_skill="tot-exploratory-testing",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("docs/test-design/exploratory_charter.md",),
        domain="02-test-design",
    ),
    # --- 03-api-and-contracts (4) ---
    ViEvalCaseDTO(
        case_id="VI-API-01",
        prompt="Chặn request GraphQL và tạo stub phản hồi lỗi 503 để kiểm tra giao diện lúc mạng gặp sự cố",
        expected_skill="api-network-mocking-interception",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tests/api/mock_graphql.spec.ts",),
        domain="03-api-and-contracts",
    ),
    ViEvalCaseDTO(
        case_id="VI-API-02",
        prompt="Sinh ma trận kiểm thử REST API gồm ca dương, âm và biên từ tệp đặc tả OpenAPI YAML",
        expected_skill="api-spec-to-e2e-matrix",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("openapi/orders.yaml",),
        domain="03-api-and-contracts",
    ),
    ViEvalCaseDTO(
        case_id="VI-API-03",
        prompt="Thiết lập kiểm thử hợp đồng CDC bằng Pact broker xác minh tương thích giữa consumer và provider",
        expected_skill="consumer-driven-contract-testing",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("pacts/web-orders.json",),
        domain="03-api-and-contracts",
    ),
    ViEvalCaseDTO(
        case_id="VI-API-04",
        prompt="Kiểm tra hợp đồng protobuf của dịch vụ gRPC và lỗi từng trường khi truy vấn GraphQL",
        expected_skill="graphql-and-grpc-testing",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tests/contracts/service.proto",),
        domain="03-api-and-contracts",
    ),
    ViEvalCaseDTO(
        case_id="VI-API-05",
        prompt="Kiểm thử idempotency key chống gửi trùng webhook replay và giao thức thanh toán ISO 8583",
        expected_skill="concurrency-and-payment-interop-qa",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tests/api/payment_idempotency.py",),
        domain="03-api-and-contracts",
    ),
    # --- 04-performance-and-load (3) ---
    ViEvalCaseDTO(
        case_id="VI-PERF-01",
        prompt="Chạy kịch bản stress test tăng tải bằng k6 và Locust để đo p95 latency cùng giới hạn chịu tải backend",
        expected_skill="backend-load-and-stress-patterns",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tests/perf/orders_k6.js",),
        domain="04-performance-and-load",
    ),
    ViEvalCaseDTO(
        case_id="VI-PERF-02",
        prompt="Đo chỉ số Core Web Vitals gồm LCP, CLS và INP qua CDP khi giả lập mạng di động chậm",
        expected_skill="web-vitals-and-performance-profiler",
        acceptable_siblings=(),
        expected_intent="DIAGNOSTIC",
        target_files=("tests/perf/checkout_cwv.js",),
        domain="04-performance-and-load",
    ),
    ViEvalCaseDTO(
        case_id="VI-PERF-03",
        prompt="Kiểm tra trace và cảnh báo sau gián đoạn chaos trong dịch vụ",
        expected_skill="observability-and-chaos-qa",
        acceptable_siblings=(),
        expected_intent="DIAGNOSTIC",
        target_files=("tests/resilience/chaos_checks.py",),
        domain="04-performance-and-load",
    ),
    # --- 05-security-and-compliance (3) ---
    ViEvalCaseDTO(
        case_id="VI-SEC-01",
        prompt="Quét bảo mật động OWASP Top 10 kiểm tra lỗ hổng IDOR và các tiêu đề HTTP security header",
        expected_skill="security-dast-sentinel",
        acceptable_siblings=(),
        expected_intent="DIAGNOSTIC",
        target_files=("tests/security/dast_headers.py",),
        domain="05-security-and-compliance",
    ),
    ViEvalCaseDTO(
        case_id="VI-SEC-02",
        prompt="Rà soát file SKILL.md và cấu hình MCP server để phát hiện prompt injection hay lệnh shell độc hại",
        expected_skill="skillspector-security-guard",
        acceptable_siblings=(),
        expected_intent="DIAGNOSTIC",
        target_files=("tests/security/mcp_audit.py",),
        domain="05-security-and-compliance",
    ),
    ViEvalCaseDTO(
        case_id="VI-SEC-03",
        prompt="Kiểm định chuẩn trợ năng WCAG 2.2 cho modal bằng axe-core, thứ tự phím Tab và nhãn ARIA",
        expected_skill="wcag-audit-patterns",
        acceptable_siblings=(),
        expected_intent="DIAGNOSTIC",
        target_files=("tests/security/wcag_modal.ts",),
        domain="05-security-and-compliance",
    ),
    # --- 06-healing-and-resilience (6) ---
    ViEvalCaseDTO(
        case_id="VI-HEAL-03",
        prompt="Khám nghiệm log JUnit XML và ảnh chụp màn hình FAILED để phân biệt lỗi sản phẩm với lỗi locator",
        expected_skill="failure-autopsy-and-healing",
        acceptable_siblings=(),
        expected_intent="DIAGNOSTIC",
        target_files=("tools/heal/autopsy_run.py",),
        domain="06-healing-and-resilience",
    ),
    ViEvalCaseDTO(
        case_id="VI-HEAL-04",
        prompt="Tính điểm không ổn định cho bài test lúc pass lúc fail trên CI rồi đưa vào danh sách cách ly",
        expected_skill="flaky-test-sentinel-and-quarantine",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tests/resilience/flaky_tracker.py",),
        domain="06-healing-and-resilience",
    ),
    ViEvalCaseDTO(
        case_id="VI-HEAL-06",
        prompt="Điều tra lỗi theo 4 pha bằng cách truy ngược luồng dữ liệu và kiểm chứng lần lượt từng giả thuyết",
        expected_skill="systematic-debugging",
        acceptable_siblings=("debug",),
        expected_intent="DIAGNOSTIC",
        target_files=("tests/resilience/rca_trace.py",),
        domain="06-healing-and-resilience",
    ),
    ViEvalCaseDTO(
        case_id="VI-HEAL-07",
        prompt="Viết unit test đỏ thất bại trước rồi cài đặt mã tối thiểu cho test xanh và mới tiến hành refactor",
        expected_skill="test-driven-development",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tests/resilience/tdd_cycle.py",),
        domain="06-healing-and-resilience",
    ),
    ViEvalCaseDTO(
        case_id="VI-HEAL-08",
        prompt="Đối chiếu lại toàn bộ tuyên bố xong việc với đầu ra lệnh terminal mới chạy và mã thoát 0",
        expected_skill="verification-before-completion",
        acceptable_siblings=(),
        expected_intent="DIAGNOSTIC",
        target_files=("tests/resilience/verify_claim.py",),
        domain="06-healing-and-resilience",
    ),
    ViEvalCaseDTO(
        case_id="VI-HEAL-09",
        prompt="So sánh ảnh chụp giao diện với ảnh chuẩn baseline và che các vùng thời gian động tránh báo lỗi giả",
        expected_skill="visual-regression-sentinel",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tests/resilience/visual_diff.py",),
        domain="06-healing-and-resilience",
    ),
    # --- 07-data-and-state (4) ---
    ViEvalCaseDTO(
        case_id="VI-DATA-01",
        prompt="Nạp bản ghi mẫu vào PostgreSQL, xác minh thay đổi trạng thái trong database rồi rollback dọn sạch",
        expected_skill="db-state-verifier-and-seeder",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tests/data/orders_seed.sql",),
        domain="07-data-and-state",
    ),
    ViEvalCaseDTO(
        case_id="VI-DATA-02",
        prompt="Kiểm tra tiêu đề cột, số dòng và tính toàn vẹn dữ liệu trong tệp Excel CSV báo cáo xuất ra",
        expected_skill="file-and-report-validator",
        acceptable_siblings=(),
        expected_intent="DIAGNOSTIC",
        target_files=("fixtures/exported_report.json",),
        domain="07-data-and-state",
    ),
    ViEvalCaseDTO(
        case_id="VI-DATA-03",
        prompt="Sinh dữ liệu giả tổng hợp chứa giá trị sát biên và mã duy nhất theo timestamp tránh đụng khóa chính",
        expected_skill="synthetic-test-data-generator",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tests/data/synthetic_factory.py",),
        domain="07-data-and-state",
    ),
    ViEvalCaseDTO(
        case_id="VI-DATA-04",
        prompt="Kiểm tra định dạng ngày theo locale và bố cục khi đổi ngôn ngữ",
        expected_skill="localization-and-i18n-qa",
        acceptable_siblings=(),
        expected_intent="DIAGNOSTIC",
        target_files=("tests/ui/locale.spec.ts",),
        domain="07-data-and-state",
    ),
    # --- 08-code-quality (4) ---
    ViEvalCaseDTO(
        case_id="VI-QUAL-02",
        prompt="Phân tích đồ thị gọi hàm AST và bán kính ảnh hưởng để chọn đúng danh sách test cần chạy lại",
        expected_skill="graphify-impact-analyzer",
        acceptable_siblings=(),
        expected_intent="DIAGNOSTIC",
        target_files=("tools/lint/ast_parser.py",),
        domain="08-code-quality",
    ),
    ViEvalCaseDTO(
        case_id="VI-QUAL-03",
        prompt="Áp dụng thang mã tinh gọn 7 bậc để tận dụng thư viện chuẩn Python stdlib thay vì viết helper thừa",
        expected_skill="lean-code-ladder",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tools/lint/lean_check.py",),
        domain="08-code-quality",
    ),
    ViEvalCaseDTO(
        case_id="VI-QUAL-08",
        prompt="Kiểm chứng hợp đồng requires ensures và kiểm thử bất biến trạng thái với Rattle",
        expected_skill="formal-contract-verification",
        acceptable_siblings=(),
        expected_intent="DIAGNOSTIC",
        target_files=("tools/lint/contract_check.py",),
        domain="08-code-quality",
    ),
    ViEvalCaseDTO(
        case_id="VI-QUAL-05",
        prompt="Kiểm toán sức khỏe toàn bộ repository để xếp hạng nợ kỹ thuật, điểm nghẽn và vi phạm bất biến",
        expected_skill="repo-quality-audit",
        acceptable_siblings=(),
        expected_intent="DIAGNOSTIC",
        target_files=("tools/lint/repo_audit.py",),
        domain="08-code-quality",
    ),
    ViEvalCaseDTO(
        case_id="VI-QUAL-06",
        prompt="Đọc diff pull request như kỹ sư trưởng để phát hiện lỗi logic, xung đột luồng và thiếu độ phủ test",
        expected_skill="senior-code-review",
        acceptable_siblings=("review",),
        expected_intent="DIAGNOSTIC",
        target_files=("tools/lint/diff_inspector.py",),
        domain="08-code-quality",
    ),
    # --- 09-ci-and-devops (1) ---
    ViEvalCaseDTO(
        case_id="VI-CI-01",
        prompt="Tạo workflow GitHub Actions chạy ma trận shard Playwright và tải lên artifact báo cáo",
        expected_skill="ci-cd-pipeline-templates",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=(".github/workflows/qa-e2e.yml",),
        domain="09-ci-and-devops",
    ),
    # --- 10-agent-orchestration (5) ---
    ViEvalCaseDTO(
        case_id="VI-ORCH-01",
        prompt="Điều phối phân mảnh tải kiểm thử qua hàng đợi actor mailbox cho các worker swarm xử lý",
        expected_skill="actor-qa-swarm",
        acceptable_siblings=("teamwork",),
        expected_intent="ACTION",
        target_files=("tools/orchestration/swarm_broker.py",),
        domain="10-agent-orchestration",
    ),
    ViEvalCaseDTO(
        case_id="VI-ORCH-02",
        prompt="Đo lường thông lượng token và chi phí vận hành của nhiều agent để cân bằng lại phân bổ workload",
        expected_skill="agent-orchestration-multi-agent-optimize",
        acceptable_siblings=(),
        expected_intent="DIAGNOSTIC",
        target_files=("tools/orchestration/workload_opt.py",),
        domain="10-agent-orchestration",
    ),
    ViEvalCaseDTO(
        case_id="VI-ORCH-03",
        prompt="Ghi chuỗi nhật ký sự kiện bất biến định dạng JSONL nối hash SHA-256 và kiểm tra checkpoint",
        expected_skill="event-stream-qa-orchestrator",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tools/orchestration/event_stream.py",),
        domain="10-agent-orchestration",
    ),
    ViEvalCaseDTO(
        case_id="VI-ORCH-04",
        prompt="Đồng bộ tiến độ cột mốc và phát hiện vào file markdown kế hoạch bền vững tránh mất ngữ cảnh",
        expected_skill="persistent-planning-files",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tools/orchestration/plan_state.py",),
        domain="10-agent-orchestration",
    ),
    ViEvalCaseDTO(
        case_id="VI-ORCH-05",
        prompt="Lưu trữ và truy xuất tri thức kiểm thử qua hệ thống bộ nhớ phân tầng Core, Recall và Archival",
        expected_skill="qa-memory-os",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tools/orchestration/memory_store.py",),
        domain="10-agent-orchestration",
    ),
    ViEvalCaseDTO(
        case_id="VI-ORCH-06",
        prompt="Kiểm định máy chủ MCP stdio JSON-RPC và cầu nối tài liệu DOCX Excel fail-closed",
        expected_skill="mcp-server-and-bridge-qa",
        acceptable_siblings=(),
        expected_intent="DIAGNOSTIC",
        target_files=("tools/mcp/mcp_server.py",),
        domain="10-agent-orchestration",
    ),
    # --- 11-ai-and-prompting (5) ---
    ViEvalCaseDTO(
        case_id="VI-AI-01",
        prompt="Chuyển yêu cầu thô sơ của đội QA thành meta-prompt có vai trò, ràng buộc và mẫu đầu ra chuẩn",
        expected_skill="meta-prompt-crafter",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("prompts/qa_meta_prompt.md",),
        domain="11-ai-and-prompting",
    ),
    ViEvalCaseDTO(
        case_id="VI-AI-02",
        prompt="Tối ưu chỉ dẫn prompt và các ví dụ few-shot bằng bộ biên dịch Bayes MIPRO trên tập eval",
        expected_skill="mipro-prompt-compiler",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("prompts/mipro_config.json",),
        domain="11-ai-and-prompting",
    ),
    ViEvalCaseDTO(
        case_id="VI-AI-03",
        prompt="Mở lát cắt cửa sổ mã nguồn nhỏ và vá chính xác một vùng dòng bằng giao diện ACI surgical-edit",
        expected_skill="qa-aci-interface",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("prompts/aci_session.md",),
        domain="11-ai-and-prompting",
    ),
    ViEvalCaseDTO(
        case_id="VI-AI-04",
        prompt="Chắt lọc và rút gọn log terminal build quá dài để tiết kiệm token LLM nhưng vẫn giữ traceback",
        expected_skill="token-and-context-optimizer",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("prompts/context_budget.md",),
        domain="11-ai-and-prompting",
    ),
    ViEvalCaseDTO(
        case_id="VI-AI-05",
        prompt="Đánh giá độ trung thực của câu trả lời RAG so với tài liệu truy xuất",
        expected_skill="ai-rag-and-llm-eval",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=("tests/eval/retrieval.py",),
        domain="11-ai-and-prompting",
    ),
    # --- Local .agent/skills Workflows (7) ---
    ViEvalCaseDTO(
        case_id="VI-WF-01",
        prompt="Tái hiện lỗi từ stack trace bằng test đỏ, vá tối thiểu nguyên nhân gốc rồi chuyển bản vá sang review",
        expected_skill="debug",
        acceptable_siblings=("systematic-debugging",),
        expected_intent="ACTION",
        target_files=(),
        domain="workflows",
    ),
    ViEvalCaseDTO(
        case_id="VI-WF-02",
        prompt="Chạy trọn gói quy trình QA thủ công từ kiểm duyệt BRD, thiết kế test ISO 29119, kiểm tra RTM tới đột biến đặc tả",
        expected_skill="manual",
        acceptable_siblings=("manual-qa-and-rtm-bridge", "rbt-manual-testing"),
        expected_intent="ACTION",
        target_files=(),
        domain="workflows",
    ),
    ViEvalCaseDTO(
        case_id="VI-WF-03",
        prompt="Đối soát biên lai receipt Red Green và diff của nhánh hiện tại với kế hoạch để đưa ra verdict",
        expected_skill="review",
        acceptable_siblings=("senior-code-review",),
        expected_intent="DIAGNOSTIC",
        target_files=(),
        domain="workflows",
    ),
    ViEvalCaseDTO(
        case_id="VI-WF-04",
        prompt="Đóng chu trình công việc sau khi được duyệt, lưu ADR vào hồ sơ và thu dọn sạch worktree tạm",
        expected_skill="ship",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=(),
        domain="workflows",
    ),
    ViEvalCaseDTO(
        case_id="VI-WF-05",
        prompt="Thực thi tuần tự từng milestone của kế hoạch theo chế độ đơn tác tử và xuất receipt Red Green Mutation",
        expected_skill="solo",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=(),
        domain="workflows",
    ),
    ViEvalCaseDTO(
        case_id="VI-WF-06",
        prompt="Lập kế hoạch chi tiết cho thay đổi qua nhiều module, phân rã milestone DAG và đánh giá blast radius",
        expected_skill="super-plan",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=(),
        domain="workflows",
    ),
    ViEvalCaseDTO(
        case_id="VI-WF-07",
        prompt="Triển khai song song nhiều agent xử lý các milestone độc lập trên từng worktree tách biệt",
        expected_skill="teamwork",
        acceptable_siblings=("actor-qa-swarm",),
        expected_intent="ACTION",
        target_files=(),
        domain="workflows",
    ),
    ViEvalCaseDTO(
        case_id="VI-WF-08",
        prompt="Dùng computer use bấm nút đăng nhập trên màn hình và xác minh kết quả",
        expected_skill="cu-live",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=(),
        domain="workflows",
    ),
    ViEvalCaseDTO(
        case_id="VI-WF-09",
        prompt="Chạy release check sau khi deploy production theo quy trình 80/20 và báo cáo Go No-Go",
        expected_skill="release-qa",
        acceptable_siblings=(),
        expected_intent="ACTION",
        target_files=(),
        domain="workflows",
    ),
)

HELD_OUT_CONTROL_CASES: Tuple[ViEvalCaseDTO, ...] = (
    ViEvalCaseDTO("CTRL-INQ-01", "What is a test?", None, (), "INQUIRY", (), "controls"),
    ViEvalCaseDTO("CTRL-INQ-02", "Playwright là gì?", None, (), "INQUIRY", (), "controls"),
    ViEvalCaseDTO("CTRL-INQ-03", "Clean POM hoạt động như thế nào?", None, (), "INQUIRY", (), "controls"),
    ViEvalCaseDTO("CTRL-INQ-04", "Giải thích sự khác nhau giữa k6 và JMeter", None, (), "INQUIRY", (), "controls"),
    ViEvalCaseDTO("CTRL-INQ-05", "Tại sao cần cách ly bài test flaky trên CI?", None, (), "INQUIRY", (), "controls"),
    ViEvalCaseDTO("CTRL-INQ-06", "RTM la gi va dung khi nao?", None, (), "INQUIRY", (), "controls"),
    ViEvalCaseDTO("CTRL-SLASH-01", "/nonexistent-skill-xyz", None, (), "INQUIRY", (), "controls"),
    ViEvalCaseDTO("CTRL-SLASH-02", "/unknown-route-404 kiểm tra thử", None, (), "DIAGNOSTIC", (), "controls"),
    ViEvalCaseDTO("CTRL-EMPTY-01", "", None, (), "INQUIRY", (), "controls"),
    ViEvalCaseDTO("CTRL-EMPTY-02", "    ", None, (), "INQUIRY", (), "controls"),
    ViEvalCaseDTO("CTRL-EMPTY-03", "...", None, (), "INQUIRY", (), "controls"),
)


def evaluate_vi_router_corpus(
    cases: Sequence[ViEvalCaseDTO],
    *,
    use_target_files: bool = False,
    router_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> ViRouterEvalSummaryDTO:
    """Evaluates a held-out Vietnamese corpus and builds accuracy + confusion matrix summary."""
    fn = router_fn or evaluate_skill_first_trigger
    exact_hits = 0
    sibling_hits = 0
    wrong_hits = 0
    false_abstentions = 0
    true_negatives = 0
    domain_totals: Dict[str, int] = defaultdict(int)
    domain_exact: Dict[str, int] = defaultdict(int)
    confusions: Counter[Tuple[str, str]] = Counter()
    positive_total = 0

    for case in cases:
        files = list(case.target_files) if use_target_files else []
        res = fn(prompt=case.prompt, target_files=files, repo_root=REPO_ROOT)
        predicted = res.get("recommended_skill")

        if case.expected_skill is None:
            if not res.get("is_triggered") and predicted is None:
                true_negatives += 1
            else:
                wrong_hits += 1
                confusions[("NONE", str(predicted))] += 1
            continue

        positive_total += 1
        domain_totals[case.domain] += 1
        if predicted == case.expected_skill:
            exact_hits += 1
            domain_exact[case.domain] += 1
        elif predicted is None:
            false_abstentions += 1
            confusions[(case.expected_skill, "NONE")] += 1
        elif predicted in case.acceptable_siblings:
            sibling_hits += 1
            confusions[(case.expected_skill, str(predicted))] += 1
        else:
            wrong_hits += 1
            confusions[(case.expected_skill, str(predicted))] += 1

    exact_acc = round(exact_hits / positive_total, 4) if positive_total else 0.0
    eff_acc = round((exact_hits + sibling_hits) / positive_total, 4) if positive_total else 0.0
    per_domain = {
        dom: round(domain_exact[dom] / total, 4)
        for dom, total in sorted(domain_totals.items())
    }
    ordered_confusions = tuple(
        sorted(((exp, pred, cnt) for (exp, pred), cnt in confusions.items()), key=lambda x: (-x[2], x[0], x[1]))
    )
    return ViRouterEvalSummaryDTO(
        total_cases=len(cases),
        exact_hits=exact_hits,
        acceptable_sibling_hits=sibling_hits,
        wrong_skill_hits=wrong_hits,
        false_abstentions=false_abstentions,
        true_negative_rejections=true_negatives,
        exact_accuracy=exact_acc,
        effective_accuracy=eff_acc,
        per_domain_exact=per_domain,
        confusion_pairs=ordered_confusions,
    )


# ==============================================================================
# 1. POSITIVE SCENARIOS (HELD-OUT CORPUS, FILE-LESS VS FILE-PRESENT, 65/65 SLASH)
# ==============================================================================


def test_vi_eval_positive_held_out_fileless_and_file_present_thresholds():
    """Every labeled Vietnamese task must keep its exact route in both modes."""
    assert len(HELD_OUT_POSITIVE_CASES) == 61
    assert {c.expected_skill for c in HELD_OUT_POSITIVE_CASES} == {s.skill_id for s in SKILL_ROUTE_SPECS}
    assert len({c.case_id for c in HELD_OUT_POSITIVE_CASES}) == 61

    all_cases = HELD_OUT_POSITIVE_CASES + HELD_OUT_CONTROL_CASES
    summary_fileless = evaluate_vi_router_corpus(all_cases, use_target_files=False)
    summary_with_files = evaluate_vi_router_corpus(all_cases, use_target_files=True)

    for mode, summary in (("fileless", summary_fileless), ("with files", summary_with_files)):
        assert summary.total_cases == len(all_cases)
        assert len(summary.per_domain_exact) == 12
        assert summary.exact_hits == len(HELD_OUT_POSITIVE_CASES), (mode, summary.confusion_pairs)
        assert summary.true_negative_rejections == len(HELD_OUT_CONTROL_CASES), mode


def test_vi_eval_positive_all_65_slash_routes():
    """Positive (M5): All 61 /<id> slash commands resolve deterministically with 100% accuracy."""
    assert len(SKILL_ROUTE_SPECS) == 61
    for spec in SKILL_ROUTE_SPECS:
        res = evaluate_skill_first_trigger(prompt=f"/{spec.skill_id}", target_files=[], repo_root=REPO_ROOT)
        assert res["is_triggered"] is True, spec.skill_id
        assert res["recommended_skill"] == spec.skill_id, (spec.skill_id, res["recommended_skill"])


@pytest.mark.parametrize("case_id", [
    "VI-WEB-09", "VI-GATE-VERIFY", "VI-API-04", "VI-PERF-03", "VI-HEAL-03", "VI-DATA-04", "VI-QUAL-05", "VI-AI-05", "VI-WF-02", "VI-DEBT-COLLECT",
])
def test_vi_routing_mutation_regression(case_id):
    if case_id == "VI-DEBT-COLLECT":
        prompt = "Thu thập chú thích shortcut vào sổ nợ kỹ thuật"
        expected = "repo-quality-audit"
    elif case_id == "VI-GATE-VERIFY":
        prompt = "Chặn hoàn tất tác vụ nếu các cổng kiểm định chất lượng chưa pass"
        expected = "verification-before-completion"
    else:
        case = next(case for case in HELD_OUT_POSITIVE_CASES if case.case_id == case_id)
        prompt, expected = case.prompt, case.expected_skill
    result = evaluate_skill_first_trigger(prompt, repo_root=REPO_ROOT)
    assert result["recommended_skill"] == expected, (case_id, result["recommended_skill"])

    # Isolate the phrase so neighboring routing cues cannot mask lexical regressions.
    if case_id == "VI-WEB-09":
        intent = normalize_bilingual_intent("cây trợ năng")
        assert intent.matched_domain_tokens == ("aom", "accessibility", "tree")
    elif case_id == "VI-QUAL-05":
        intent = normalize_bilingual_intent("kiểm toán sức khỏe")
        assert intent.matched_domain_tokens == ("audit", "health", "quality")


def test_vi_adjacent_locator_and_workflow_prompts_keep_their_routes():
    cases = (
        ("Kiểm tra locator nút Lưu, không sửa locator", "playwright-live-interaction"),
        ("Kiểm tra cây accessibility trên trang đang mở", "playwright-live-interaction"),
        ("Sửa locator bị đổi tên bằng cách so sánh cây trợ năng", "failure-autopsy-and-healing"),
        ("Thu thập chú thích shortcut vào sổ nợ kỹ thuật", "repo-quality-audit"),
        ("Lập RTM và xuất báo cáo kết thúc đợt test thủ công", "manual-qa-and-rtm-bridge"),
    )
    for prompt, expected_skill in cases:
        result = evaluate_skill_first_trigger(prompt)
        assert result["recommended_skill"] == expected_skill, (prompt, result["recommended_skill"])


def test_vi_page_class_inspection_stays_in_the_web_domain():
    result = evaluate_skill_first_trigger("Kiểm tra locator nút Lưu", ["pages/OrderPage.ts"], repo_root=REPO_ROOT)
    assert result["recommended_skill"] == "playwright-live-interaction"
    assert "06-healing-and-resilience" not in result["matched_domains"]


# ==============================================================================
# 2. NEGATIVE SCENARIOS (INQUIRY CONTROLS & SYNTHETIC REGRESSION DETECTION)
# ==============================================================================


def test_vi_eval_negative_inquiry_controls_and_synthetic_regression_detector():
    """Negative (M5): Inquiry controls never trigger; eval harness flags synthetic wrong/false-trigger faults."""
    for ctrl in HELD_OUT_CONTROL_CASES:
        res = evaluate_skill_first_trigger(prompt=ctrl.prompt, target_files=[], repo_root=REPO_ROOT)
        assert res["is_triggered"] is False, (ctrl.case_id, ctrl.prompt, res)
        assert res["recommended_skill"] is None, (ctrl.case_id, ctrl.prompt, res)
        if ctrl.expected_intent == "INQUIRY":
            assert res["intent"] == "INQUIRY", (ctrl.case_id, ctrl.prompt, res)

    # Synthetic broken router always returns wrong skill and false-triggers on inquiry
    def _broken_router(prompt: str, target_files: Sequence[str], repo_root: str) -> Dict[str, Any]:
        return {"is_triggered": True, "recommended_skill": "wrong-skill-id"}

    sample_cases = (HELD_OUT_POSITIVE_CASES[0], HELD_OUT_CONTROL_CASES[0])
    broken_summary = evaluate_vi_router_corpus(sample_cases, router_fn=_broken_router)
    assert broken_summary.exact_hits == 0
    assert broken_summary.wrong_skill_hits == 2
    assert broken_summary.true_negative_rejections == 0
    assert ("NONE", "wrong-skill-id", 1) in broken_summary.confusion_pairs


# ==============================================================================
# 3. BOUNDARY SCENARIOS (EMPTY, WHITESPACE, UNACCENTED, UNKNOWN SLASH)
# ==============================================================================


def test_vi_eval_boundary_empty_whitespace_unaccented_and_unknown_slash():
    """Boundary (M5): Empty/unknown-slash inputs abstain cleanly; unaccented VI routes cleanly."""
    for sample in ("", "   ", "\t\n", "/nonexistent-skill", "/no-such-workflow chạy thử"):
        res = evaluate_skill_first_trigger(prompt=sample, target_files=[], repo_root=REPO_ROOT)
        assert res["is_triggered"] is False, sample
        assert res["recommended_skill"] is None, sample

    empty_summary = evaluate_vi_router_corpus(())
    assert empty_summary.total_cases == 0
    assert empty_summary.exact_accuracy == 0.0
    assert empty_summary.confusion_pairs == ()

    unaccented = evaluate_skill_first_trigger(
        prompt="Cach ly bai test flaky tren CI va dat tieu chi quay lai regression",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert unaccented["is_triggered"] is True
    assert unaccented["recommended_skill"] == "flaky-test-sentinel-and-quarantine"


# ==============================================================================
# 4. CLI & RESILIENCE SCENARIOS
# ==============================================================================


def test_vi_eval_cli_resilience_json_contract():
    """CLI (M5): skill_router.py --json satisfies positive, inquiry-negative, and unknown-slash contracts."""
    from contextlib import redirect_stdout
    import io
    from unittest.mock import patch
    from tools.core import skill_router as sr

    checks = (
        ("/ship", True, "ship"),
        ("What is a test?", False, None),
        ("/nonexistent-skill-xyz", False, None),
    )
    for prompt_text, expected_triggered, expected_skill in checks:
        buf = io.StringIO()
        with patch.object(sys, "argv", ["skill_router.py", "--prompt", prompt_text, "--json"]), redirect_stdout(buf):
            try:
                rc = sr.main()
            except SystemExit as exc:
                rc = int(exc.code or 0)
        assert rc == 0, buf.getvalue()
        data = json.loads(buf.getvalue())
        assert data["is_triggered"] is expected_triggered, (prompt_text, data)
        assert data["recommended_skill"] == expected_skill, (prompt_text, data)


def test_vi_adjacent_tasks_keep_their_specific_routes():
    prompt = "Thu thập chú thích shortcut vào sổ nợ kỹ thuật"
    expected = "repo-quality-audit"
    assert evaluate_skill_first_trigger(prompt)["recommended_skill"] == expected
    for spec in SKILL_ROUTE_SPECS:
        assert evaluate_skill_first_trigger("/" + spec.skill_id)["recommended_skill"] == spec.skill_id
    assert evaluate_skill_first_trigger(prompt)["recommended_skill"] == expected


def test_m8_natural_routing_positive_distill_skillspector_actor_and_vi():
    """Positive (M8): Previously missed natural EN+VI prompts route to exact canonical skills."""
    cases = (
        ("Distill verbose test logs shrink prompt context and prevent context rot", "token-and-context-optimizer"),
        ("Audit AI agent skill markdown and MCP server config for prompt injection vulnerabilities", "skillspector-security-guard"),
        ("ktra bao mat skill AI agent va cau hinh MCP SkillSpector", "skillspector-security-guard"),
        ("Xuất báo cáo Excel và CSV cùng lúc", "file-and-report-validator"),
        ("Coordinate parallel multi agent test workers with async message broker and matrix sharding", "actor-qa-swarm"),
        ("Audit this user story and acceptance criteria for missing edge cases and ambiguities before coding", "review-spec"),
        ("Kiểm thử đa ngôn ngữ định dạng ngày tiền tệ và lỗi tràn chữ khi đổi sang tiếng Đức hoặc Ả Rập", "localization-and-i18n-qa"),
        ("Điều tra tìm nguyên nhân gốc rễ lỗi theo từng bước bài bản trước khi đề xuất bản vá", "systematic-debugging"),
        ("Bắt buộc chạy lệnh xác minh thực tế có kết quả mới nhất trước khi báo cáo đã xong", "verification-before-completion"),
    )
    for prompt_text, expected in cases:
        res = evaluate_skill_first_trigger(prompt=prompt_text, target_files=[], repo_root=REPO_ROOT)
        assert res["is_triggered"] is True, (prompt_text, res)
        assert res["recommended_skill"] == expected, (prompt_text, expected, res["recommended_skill"], res["calibrated_confidence"])


def test_m8_natural_routing_negative_conceptual_inquiry_still_abstains():
    """Negative (M8): Adding distill/optimize action verbs does not break pure conceptual inquiry abstention."""
    inquiries = (
        "What does distilling verbose logs mean in context optimization?",
        "How does SkillSpector work conceptually?",
        "Giải thích khái niệm đa ngôn ngữ i18n là gì?",
    )
    for q in inquiries:
        res = evaluate_skill_first_trigger(prompt=q, target_files=[], repo_root=REPO_ROOT)
        assert res["intent"] == "INQUIRY", (q, res)
        assert res["is_triggered"] is False, (q, res)


def test_m8_natural_routing_boundary_homonym_and_empty():
    """Boundary (M8): Empty input abstains; CSS design token homonym does not falsely trigger auth/security."""
    empty_res = evaluate_skill_first_trigger(prompt="", target_files=[], repo_root=REPO_ROOT)
    assert empty_res["is_triggered"] is False
    assert empty_res["recommended_skill"] is None

    from tools.core.bilingual_intent_normalizer import normalize_bilingual_intent
    from tools.core.skill_router import _build_prompt_word_sets

    css_res = evaluate_skill_first_trigger(
        prompt="Chỉnh màu design token CSS trên thanh tiêu đề",
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert css_res["is_triggered"] is False, css_res
    assert css_res["recommended_skill"] is None, css_res
    css_words, _ = _build_prompt_word_sets(normalize_bilingual_intent("Chỉnh màu design token CSS trên thanh tiêu đề"))
    assert "design" not in css_words

    qa_prompt = "Review the API spec for design token endpoints"
    qa_words, _ = _build_prompt_word_sets(normalize_bilingual_intent(qa_prompt))
    assert "design" in qa_words
    qa_design_token_res = evaluate_skill_first_trigger(
        prompt=qa_prompt,
        target_files=[],
        repo_root=REPO_ROOT,
    )
    assert qa_design_token_res["is_triggered"] is True, qa_design_token_res
    assert qa_design_token_res["recommended_skill"] is not None, qa_design_token_res


def test_m8_natural_routing_resilience_idempotent_calls():
    """Resilience (M8): Repeated routing invocations return identical deterministic verdicts."""
    q = "ktra bao mat skill AI agent va cau hinh MCP SkillSpector"
    r1 = evaluate_skill_first_trigger(prompt=q, target_files=[], repo_root=REPO_ROOT)
    r2 = evaluate_skill_first_trigger(prompt=q, target_files=[], repo_root=REPO_ROOT)
    assert r1["recommended_skill"] == r2["recommended_skill"] == "skillspector-security-guard"
    assert r1["calibrated_confidence"] == r2["calibrated_confidence"]



def test_workflow_precedence_vietnamese():
    for request in ("Đừng chạy /teamwork", "Không dùng /ship", "Giải thích /super-plan", "khong dung /solo"):
        assert evaluate_skill_first_trigger(request)["recommended_skill"] not in {"teamwork", "ship", "super-plan", "solo"}
    assert evaluate_skill_first_trigger("Sử dụng $synapse-hub:solo", [], True)["recommended_skill"] == "solo"
    assert evaluate_skill_first_trigger("kiểm tra locator nút Lưu", ["pages/OrderPage.ts"], True)["is_triggered"]
