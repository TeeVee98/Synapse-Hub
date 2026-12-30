#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/core/skill_router.py — Context-Aware Skill Router (Rule 7 Mechanical Sensor)
----------------------------------------------------------------------------------
Eliminates naive keyword-stuffing false positives in Invariant 7 (Skill-First Hard Blocker).
Instead of matching 27 raw keywords anywhere in the prompt text, this sensor evaluates:
  1. Intent Classification: ACTION vs DIAGNOSTIC vs INQUIRY.
  2. Scope Analysis: Maps targeted/touched file paths to registered skill domains.
  3. Micro-Fix Exemption: Verifies single-line hotfixes do not trigger unwanted context bloat.

Skill-First is triggered ONLY when:
  (Intent == ACTION or DIAGNOSTIC) AND (Touched Files match a Skill Domain OR Explicit Skill Invoked)
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from functools import lru_cache
import json
import os
import re
import sys
import threading
from typing import Any, Dict, List, Literal, Optional, Sequence, Set, Tuple

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_ROOT = os.path.dirname(_SCRIPT_DIR)
_REPO_ROOT = os.path.abspath(os.path.join(_TOOLS_ROOT, ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.core.bilingual_intent_normalizer import (
    build_clarification_questions,
    normalize_bilingual_intent,
    strip_vietnamese_diacritics,
)
from tools.core.vietnamese_nlp_utils import canonicalize_vietnamese_orthography
from tools.core.bm25_retriever import BM25Index, ScoreCalibrator, char_ngrams
from tools.core.skill_utterances_registry import SKILL_ROUTE_SPECS, SkillRouteSpec, get_skill_route_spec


@dataclass(frozen=True)
class BoundedRouteMatchDTO:
    """Bounded [0, 1] utterance similarity and calibrated probability for a skill route."""

    skill_id: str
    domain: str
    raw_bounded_score: float
    calibrated_confidence: float
    matched_utterances: Tuple[str, ...]


@dataclass(frozen=True)
class SkillRouteVerdictDTO:
    """Typed Skill-First routing verdict contract."""

    intent: str
    is_triggered: bool
    is_exempt: bool
    recommended_skill: Optional[str]
    skill_md_path: Optional[str]
    score: float = 0.0
    needs_clarification: bool = False
    clarification_reason: Optional[str] = None
    calibrated_confidence: float = 0.0
    matched_utterances: Tuple[str, ...] = ()


@dataclass(frozen=True)
class ViEvalCaseDTO:
    """Single held-out Vietnamese router evaluation case contract (Wave 2)."""

    case_id: str
    prompt: str
    expected_skill: Optional[str]
    acceptable_siblings: Tuple[str, ...]
    expected_intent: Literal["ACTION", "DIAGNOSTIC", "INQUIRY"]
    target_files: Tuple[str, ...]
    domain: str


@dataclass(frozen=True)
class ViRouterEvalSummaryDTO:
    """Aggregated Vietnamese router evaluation metrics and confusion pairs (Wave 2)."""

    total_cases: int
    exact_hits: int
    acceptable_sibling_hits: int
    wrong_skill_hits: int
    false_abstentions: int
    true_negative_rejections: int
    exact_accuracy: float
    effective_accuracy: float
    per_domain_exact: Dict[str, float]
    confusion_pairs: Tuple[Tuple[str, str, int], ...]


MIN_FILELESS_CONFIDENCE_SCORE: int = 4
MIN_UTTERANCE_RAW_SCORE: float = 0.17

_UTTERANCE_INDEX_LOCK = threading.Lock()
_UTTERANCE_ROUTER_SINGLETON: Optional["CalibratedUtteranceRouterIndex"] = None


class CalibratedUtteranceRouterIndex:
    """Thread-safe in-memory bounded BM25 + char-ngram + Platt calibrated utterance index."""

    def __init__(self, specs: Sequence[SkillRouteSpec] = SKILL_ROUTE_SPECS) -> None:
        self.specs: Tuple[SkillRouteSpec, ...] = tuple(specs)
        self.spec_by_id: Dict[str, SkillRouteSpec] = {s.skill_id: s for s in self.specs}
        self.index = BM25Index(k1=1.2, b=0.5)
        self.doc_to_skill: Dict[str, str] = {}
        self.doc_to_utterance: Dict[str, str] = {}
        self._gram_ids: Dict[str, int] = {}
        self._doc_masks: Dict[str, Tuple[int, int]] = {}

        for spec in self.specs:
            utterances = spec.utterances_en + spec.utterances_vi
            title = spec.skill_id.replace("-", " ")
            for idx, utt in enumerate(utterances):
                doc_id = f"{spec.skill_id}::{idx}"
                self.index.add_document(doc_id=doc_id, title=title, content=utt, source=spec.domain)
                self.doc_to_skill[doc_id] = spec.skill_id
                self.doc_to_utterance[doc_id] = utt
                grams = char_ngrams(strip_vietnamese_diacritics(f"{title} {utt}"))
                mask = 0
                for gram in grams:
                    mask |= 1 << self._gram_ids.setdefault(gram, len(self._gram_ids))
                self._doc_masks[doc_id] = mask, len(grams)

        self.index.build()
        # Deterministic Platt probability calibration anchored to bounded BM25+ngram score bands
        anchor_scores = (0.02, 0.05, 0.08, 0.11, 0.13, 0.16, 0.20, 0.26, 0.34, 0.44, 0.58, 0.75)
        anchor_labels = [1 if s >= 0.15 else 0 for s in anchor_scores]
        self.calibrator = ScoreCalibrator.fit(anchor_scores, anchor_labels, method="platt")

    def _score_query_docs(self, q_text: str) -> Dict[str, float]:
        """Scores indexed utterance docs for a single query leg in [0, 1]."""
        bm25_hits = self.index.score_bounded(q_text, positive_only=True)
        if not bm25_hits:
            return {}
        q_ngrams = char_ngrams(strip_vietnamese_diacritics(q_text))
        # Unknown grams contribute to the union but never to the intersection.
        query_mask = 0
        for gram in q_ngrams:
            if gram in self._gram_ids:
                query_mask |= 1 << self._gram_ids[gram]
        doc_scores: Dict[str, float] = {}
        for doc_id, bm25_sc in bm25_hits:
            mask, count = self._doc_masks[doc_id]
            overlap = (query_mask & mask).bit_count()
            union = len(q_ngrams) + count - overlap
            jaccard = (overlap / union) if union else 0.0
            doc_scores[doc_id] = min(max(0.80 * bm25_sc + 0.20 * jaccard, 0.0), 1.0)
        return doc_scores

    def match_routes(
        self,
        query: str,
        top_k: int = 5,
        raw_query: Optional[str] = None,
    ) -> List[BoundedRouteMatchDTO]:
        """Scores bilingual routes in [0, 1] via dual-leg (canonical + raw) utterance aggregation."""
        q_clean = (query or "").strip()
        if not q_clean:
            return []
        doc_scores = self._score_query_docs(q_clean)
        raw_clean = (raw_query or "").strip()
        if raw_clean and raw_clean != q_clean:
            for doc_id, raw_sc in self._score_query_docs(raw_clean).items():
                if raw_sc > doc_scores.get(doc_id, 0.0):
                    doc_scores[doc_id] = raw_sc
        if not doc_scores:
            return []

        per_skill: Dict[str, List[Tuple[float, str]]] = {}
        for doc_id, fused in doc_scores.items():
            sid = self.doc_to_skill[doc_id]
            per_skill.setdefault(sid, []).append((fused, self.doc_to_utterance[doc_id]))

        matches: List[BoundedRouteMatchDTO] = []
        for sid, hits in per_skill.items():
            hits.sort(key=lambda item: item[0], reverse=True)
            top_hits = hits[: max(top_k, 1)]
            max_sc = top_hits[0][0]
            mean_sc = sum(h[0] for h in top_hits) / len(top_hits)
            agg_raw = round(min(max(0.75 * max_sc + 0.25 * mean_sc, 0.0), 1.0), 6)
            cal_conf = self.calibrator.predict_proba(agg_raw)
            spec = self.spec_by_id[sid]
            matched_utts = tuple(h[1] for h in top_hits[:2])
            matches.append(
                BoundedRouteMatchDTO(
                    skill_id=sid,
                    domain=spec.domain,
                    raw_bounded_score=agg_raw,
                    calibrated_confidence=cal_conf,
                    matched_utterances=matched_utts,
                )
            )
        matches.sort(key=lambda m: (-m.raw_bounded_score, m.skill_id))
        return matches


def get_utterance_router_index() -> CalibratedUtteranceRouterIndex:
    """Returns the thread-safe singleton CalibratedUtteranceRouterIndex."""
    global _UTTERANCE_ROUTER_SINGLETON
    if _UTTERANCE_ROUTER_SINGLETON is None:
        with _UTTERANCE_INDEX_LOCK:
            if _UTTERANCE_ROUTER_SINGLETON is None:
                _UTTERANCE_ROUTER_SINGLETON = CalibratedUtteranceRouterIndex()
    return _UTTERANCE_ROUTER_SINGLETON


def _strip_leading_dot_slash(path_str: str) -> str:
    norm = str(path_str or "").replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


# Path to domain mappings
DOMAIN_PATH_PATTERNS = {
    "01-web-automation": [
        re.compile(r"^(?:tests/e2e/|cypress/|playwright/|katalon/|pages/)", re.IGNORECASE),
        re.compile(r"^Scripts/|(?i:^scripts/.*\.groovy$)"),
        re.compile(
            r"(?:^|/|_|(?<=[a-z0-9])(?=[A-Z]))(?:base_page|page|locator|pom)(?=[._/-]|(?=[A-Z])|$).*\.(?:py|ts|js|groovy)$"
            r"|.*\.(?:spec|cy)\.(?:py|ts|js)$",
            re.IGNORECASE,
        ),
    ],
    "02-test-design": [
        re.compile(r"^(?:tests/manual/|docs/test-design/|features/)", re.IGNORECASE),
        re.compile(
            r".*\.feature$"
            r"|(?:^|/|[._-])(?:brd|manual(?:_tc|_test)|test[_-]?case[s]?|test[_-]?suite|testcase[s]?|suite|cases|rbt|rtm)"
            r"(?=[._/-]|$).*\.(?:md|xlsx|csv)$",
            re.IGNORECASE,
        ),
    ],
    "03-api-and-contracts": [
        re.compile(r"^(?:tests/api/|tests/contracts/|swagger/|openapi/|pacts/|graphql/|proto/)", re.IGNORECASE),
        re.compile(r".*(?:api|endpoint|contract|pact|fuzz|payment|idempotency|webhook|iso8583).*\.(?:py|ts|json|yaml|yml)$", re.IGNORECASE),
        re.compile(r".*\.(?:proto|graphql|gql)$", re.IGNORECASE),
    ],
    "04-performance-and-load": [
        re.compile(r"^(?:tests/perf/|Reports/perf/|jmeter/|k6/|locust/)", re.IGNORECASE),
        re.compile(r".*\.(?:jmx|jtl)$", re.IGNORECASE),
        re.compile(r".*(?:chaos|observability|otel|slo).*\.(?:py|ts|json|ya?ml)$", re.IGNORECASE),
    ],
    "05-security-and-compliance": [
        re.compile(r"^(?:tests/security/|docs/security/)", re.IGNORECASE),
        re.compile(r".*(?:asvs|owasp|wcag|dast|security).*\.(?:py|ts|json)$", re.IGNORECASE),
    ],
    "06-healing-and-resilience": [
        re.compile(r"^(?:tools/heal/|tests/resilience/)", re.IGNORECASE),
        re.compile(r".*(?:flaky|heal|quarantine|reflexion).*\.py$", re.IGNORECASE),
    ],
    "07-data-and-state": [
        re.compile(r"^(?:fixtures/|tests/data/|migrations/)", re.IGNORECASE),
        re.compile(r".*(?:seed|fixture|database).*\.(?:sql|json|py)$", re.IGNORECASE),
        re.compile(r".*(?:locale|i18n|l10n|cldr).*\.(?:py|ts|js|json|html)$", re.IGNORECASE),
    ],
    "08-code-quality": [
        re.compile(r"^(?:tools/lint/|skills/08-code-quality/)", re.IGNORECASE),
        re.compile(r".*(?:linter|ratchet|ast_parser|mutator).*\.py$", re.IGNORECASE),
    ],
    "09-ci-and-devops": [
        re.compile(r"^(?:\.github/workflows/|\.gitlab-ci|jenkins/|skills/09-ci-and-devops/)", re.IGNORECASE),
        re.compile(r".*(?:workflow|pipeline).*\.(?:ya?ml|groovy)$", re.IGNORECASE),
    ],
    "10-agent-orchestration": [
        re.compile(r"^(?:tools/orchestration/|tools/mcp/|skills/10-agent-orchestration/)", re.IGNORECASE),
        re.compile(r".*(?:swarm|orchestrat|fsm|super_plan|harvester|mcp).*\.(?:py|json)$", re.IGNORECASE),
    ],
    "11-ai-and-prompting": [
        re.compile(r"^(?:prompts/|templates/ai_bridges/|skills/11-ai-and-prompting/|tests/eval/)", re.IGNORECASE),
        re.compile(r".*(?:prompt|mipro|meta_prompt).*\.(?:md|json)$", re.IGNORECASE),
        re.compile(r".*(?:rag|llm_eval|eval_sentinel).*\.(?:py|md|json)$", re.IGNORECASE),
    ],
}

INQUIRY_PATTERNS = [
    re.compile(r"\b(?:what\s+(?:is|does)|how\s+does|how\s+do|explain|tell\s+me\s+about|describe|where\s+is|why\s+is|read-only)\b", re.IGNORECASE),
    re.compile(r"\b(?:chưa\s*\?|đã\s+làm\s+chưa|là\s+gì|như\s+thế\s+nào|giải\s+thích|tại\s+sao)\b", re.IGNORECASE),
    re.compile(r"\b(?:chua\s*\?|da\s+lam\s+chua|la\s+gi|nhu\s+the\s+nao|giai\s+thich|tai\s+sao|hoat\s+dong\s+sao)\b", re.IGNORECASE),
    re.compile(r"^\s*(?:show|display|list|find|search|survey|diff)\b", re.IGNORECASE),
]

_CONCEPTUAL_INQUIRY_GUARD_RE = re.compile(
    r"\b(?:what\s+(?:is|does)|how\s+does|how\s+do|explain|tell\s+me\s+about|"
    r"là\s+gì|như\s+thế\s+nào|giải\s+thích|tại\s+sao|"
    r"la\s+gi|nhu\s+the\s+nao|giai\s+thich|tai\s+sao|hoat\s+dong\s+sao)\b",
    re.IGNORECASE,
)

DIAGNOSTIC_PATTERNS = [
    re.compile(
        r"\b(?:audit|scan|doctor|diagnos(?:e|tic)|verify-all|verify|validate|evaluate|check-invariants|lint|analyze|triage|health-check|"
        r"inspect|investigate|troubleshoot|debug|profile|measure|"
        r"(?:can|could|would|please)\s+(?:you\s+)?check|check\s+(?:why|if|whether|for))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:kiểm\s+tra|kiểm\s+chứng|kiểm\s+định|kiểm\s+toán|đo\s+lường|đo|rà\s+soát|đánh\s+giá|phát\s+hiện|điều\s+tra|khám\s+nghiệm|phân\s+tích|quét|"
        r"khảo\s+sát|phản\s+biện|đọc\s+diff|đối\s+soát|đối\s+chiếu|truy\s+ngược|truy\s+vết|"
        r"kiem\s+tra|kiem\s+chung|kiem\s+dinh|kiem\s+toan|do\s+luong|do\s+(?:chi\s+so|hieu\s+nang|toc\s+do)|ra\s+soat|danh\s+gia|"
        r"phat\s+hien|dieu\s+tra|kham\s+nghiem|phan\s+tich|quet|khao\s+sat|phan\s+bien|"
        r"doc\s+diff|doi\s+soat|doi\s+chieu|truy\s+nguoc|truy\s+vet)\b",
        re.IGNORECASE,
    ),
]

_IMPERATIVE_DIAGNOSTIC_LEAD = re.compile(
    r"^\s*(?:please\s+|hãy\s+|hay\s+)?(?:"
    r"check|compare|detect|trace|find\s+gaps|review|audit|scan|inspect|verify|validate|evaluate|debug|profile|measure|compute|scope|query|"
    r"đọc\s+diff|đối\s+soát|đối\s+chiếu|truy\s+ngược|truy\s+vết|truy\s+vấn|kiểm\s+định|kiểm\s+toán|kiểm\s+thử|khảo\s+sát|phản\s+biện|xác\s+minh|"
    r"doc\s+diff|doi\s+soat|doi\s+chieu|truy\s+nguoc|truy\s+vet|truy\s+van|kiem\s+dinh|kiem\s+toan|kiem\s+thu|khao\s+sat|phan\s+bien|xac\s+minh)\b",
    re.IGNORECASE,
)

@dataclass(frozen=True)
class RouterAuditFixSpecDTO:
    added_en_action_verbs: Tuple[str, ...]
    disambiguated_skill_ids: Tuple[str, ...]
    stateless_cache_reset: bool = True


ROUTER_AUDIT_SPEC = RouterAuditFixSpecDTO(
    added_en_action_verbs=(
        "transform", "benchmark", "compile", "stress-test", "intercept", "stub", "inject",
        "orchestrate", "enforce", "require", "apply", "display", "harvest", "record", "persist",
        "distill", "shrink", "prune", "minify",
    ),
    disambiguated_skill_ids=(
        "senior-code-review", "review", "security-dast-sentinel",
        "skillspector-security-guard", "file-and-report-validator", "review-spec", "actor-qa-swarm",
    ),
)
_QA_ACTION_VERBS = "|".join(ROUTER_AUDIT_SPEC.added_en_action_verbs)

ACTION_PATTERNS = [
    re.compile(
        r"\b(?:implement|create|refactor|fix|add|write|author|build|update|delete|modify|bump|publish|release|execute|run|"
        r"generate|design|mock|heal|transpile|export|convert|redo|rework|improve|optimize|clean\s+up|patch|resolve|"
        rf"{_QA_ACTION_VERBS}|configure|seed|quarantine|manage|make\s+(?:the|this|that|it))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:thực\s+hiện|thực\s+thi|viết|sửa|tạo|nâng\s+cấp|triển\s+khai|chạy|vá\s+lỗi|thiết\s+kế|sinh|giả\s+lập|chuyển\s+đổi|chuyển|xuất|tự\s+sửa|tái\s+cấu\s+trúc|"
        r"xây\s+dựng|quản\s+lý|cấu\s+hình|làm\s+lại|làm\s+giùm|sửa\s+giùm|sửa\s+giúp|chỉnh\s+giúp|xử\s+lý|khắc\s+phục|tối\s+ưu|"
        r"tách|chấm\s+điểm|ghi|lập|định\s+vị|khóa|cách\s+ly|so\s+sánh|mở|rút\s+gọn|thu\s+hẹp|đóng|lưu|"
        r"gom|soạn|biên\s+dịch|biến|chặn|tổng\s+hợp|áp\s+dụng|điều\s+phối|đồng\s+bộ|nạp|bật|thiết\s+lập|"
        r"phân\s+(?:shard|mảnh|bổ|tách|chia)|chia|khởi\s+động|tái\s+hiện|thu\s+dọn|phục\s+hồi|khoanh\s+vùng|"
        r"(?:dùng|sử\s+dụng)\s+(?:computer[\s-]use|cu-live|trình\s+duyệt)|lọc\s+văn\s+phong|"
        r"thuc\s+hien|thuc\s+thi|viet|sua|tao|nang\s+cap|trien\s+khai|chay|va\s+loi|thiet\s+ke|gia\s+lap|chuyen\s+doi|chuyen|xuat|tu\s+sua|tai\s+cau\s+truc|"
        r"xay\s+dung|quan\s+ly|cau\s+hinh|lam\s+lai|lam\s+gium|sua\s+gium|sua\s+giup|chinh\s+giup|xu\s+ly|khac\s+phuc|toi\s+uu|"
        r"tach|cham\s+diem|ghi|lap\s+(?:bao\s+cao|ke\s+hoach|kich\s+ban|bang|so|ma\s+tran|gia\s+thuyet)|"
        r"dinh\s+vi|khoa|cach\s+ly|so\s+sanh|mo\s+(?:cua\s+so|trinh\s+duyet|file|tep|ma\s+nguon)|"
        r"gom|soan|bien\s+dich|chan\s+(?:request|mang|xac\s+nhan|ban\s+giao)|tong\s+hop|ap\s+dung|dieu\s+phoi|dong\s+bo|nap\s+(?:du\s+lieu|ban\s+ghi)|thiet\s+lap|"
        r"rut\s+gon|thu\s+hep|dong\s+(?:cong\s+viec|chu\s+trinh|tac\s+vu|nhanh|worktree)|luu|"
        r"phan\s+(?:shard|manh|bo|tach|chia)|chia|khoi\s+dong|tai\s+hien|thu\s+don|phuc\s+hoi|khoanh\s+vung|"
        r"(?:dung|su\s+dung)\s+(?:computer[\s-]use|cu-live|trinh\s+duyet)|loc\s+van\s+phong)\b",
        re.IGNORECASE,
    ),
]

IMPERATIVE_ACTION_LEAD = re.compile(
    r"^\s*(?:please\s+|hãy\s+|hay\s+)?(?:implement|create|refactor|fix|add|write|author|build|update|delete|modify|bump|publish|release|generate|design|mock|heal|transpile|export|convert|redo|rework|improve|optimize|distill|shrink|prune|minify|"
    r"transform|benchmark|compile|stress-test|intercept|stub|inject|orchestrate|enforce|require|apply|display|harvest|record|persist|"
    r"reuse|test|automate|craft|architect|structure|document|parse|explore|simulate|derive|perform|eliminate|repair|upgrade|isolate|practice|prevent|produce|simplify|minimize|collect|set\s+up|coordinate|distribute|tune|reduce|replay|maintain|resume|store|compact|search|rewrite|use|navigate|compress|certify|archive|shard|"
    r"make\s+(?:the|this|that|it)|thu\s+(?:thập|thap)|"
    r"tự\s+động\s+test|tự\s+động\s+hóa|chuẩn\s+hóa|cấu\s+trúc|mô\s+phỏng|khôi\s+phục|thay\s+thế|dọn\s+dẹp|tránh|đọc\s+lát\s+cắt|nén|giảm\s+phình|lên\s+kế\s+hoạch|"
    r"tu\s+dong\s+test|tu\s+dong\s+hoa|chuan\s+hoa|cau\s+truc|mo\s+phong|khoi\s+phuc|thay\s+the|don\s+dep|tranh|doc\s+lat\s+cat|nen|giam\s+phinh|len\s+ke\s+hoach|"
    r"thực\s+hiện|thực\s+thi|viết|sửa|tạo|vá\s+lỗi|thiết\s+kế|sinh|giả\s+lập|chuyển\s+đổi|chuyển|xuất|tự\s+sửa|tái\s+cấu\s+trúc|làm\s+lại|làm\s+giùm|xử\s+lý|khắc\s+phục|tối\s+ưu|"
    r"tách|chấm\s+điểm|ghi|lập|định\s+vị|khóa|cách\s+ly|so\s+sánh|mở|rút\s+gọn|thu\s+hẹp|đóng|lưu|"
    r"gom|soạn|biên\s+dịch|biến|chặn|tổng\s+hợp|áp\s+dụng|điều\s+phối|đồng\s+bộ|nạp|bật|thiết\s+lập|"
    r"phân\s+(?:shard|mảnh|bổ|tách|chia)|chia|khởi\s+động|tái\s+hiện|thu\s+dọn|phục\s+hồi|khoanh\s+vùng|"
    r"(?:dùng|sử\s+dụng)\s+(?:computer[\s-]use|cu-live|trình\s+duyệt)|lọc\s+văn\s+phong|"
    r"thuc\s+hien|thuc\s+thi|viet|sua|tao|va\s+loi|thiet\s+ke|gia\s+lap|chuyen\s+doi|chuyen|xuat|tu\s+sua|tai\s+cau\s+truc|lam\s+lai|lam\s+gium|xu\s+ly|khac\s+phuc|toi\s+uu|"
    r"tach|cham\s+diem|ghi|lap\s+(?:bao\s+cao|ke\s+hoach|kich\s+ban|bang|so|ma\s+tran|gia\s+thuyet)|"
    r"dinh\s+vi|khoa|cach\s+ly|so\s+sanh|mo\s+(?:cua\s+so|trinh\s+duyet|file|tep|ma\s+nguon)|"
    r"gom|soan|bien\s+dich|chan\s+(?:request|mang|xac\s+nhan|ban\s+giao)|tong\s+hop|ap\s+dung|dieu\s+phoi|dong\s+bo|nap\s+(?:du\s+lieu|ban\s+ghi)|thiet\s+lap|"
    r"rut\s+gon|thu\s+hep|dong\s+(?:cong\s+viec|chu\s+trinh|tac\s+vu|nhanh|worktree)|luu|"
    r"phan\s+(?:shard|manh|bo|tach|chia)|chia|khoi\s+dong|tai\s+hien|thu\s+don|phuc\s+hoi|khoanh\s+vung|"
    r"(?:dung|su\s+dung)\s+(?:computer[\s-]use|cu-live|trinh\s+duyet)|loc\s+van\s+phong)\b",
    re.IGNORECASE,
)

_POLITE_VI_REQUEST_TAIL_RE = re.compile(
    r"(?:duoc\s+khong|gium\s+(?:minh|toi|em|voi)|giup\s+(?:minh|toi|em|voi)|voi|nhe|nha)\s*\?$",
    re.IGNORECASE,
)
_POLITE_EN_REQUEST_LEAD_RE = re.compile(
    r"^\s*(?:can|could|would|will)\s+you\s+(?:please\s+)?(?:fix|redo|rework|update|improve|check|inspect|investigate|troubleshoot|debug|help)\b",
    re.IGNORECASE,
)
_VI_SYMPTOM_DIAGNOSTIC_RE = re.compile(
    r"\b(?:bi\s+(?:loi|rot|treo|vang|tru|hong|fail|crash|mat)|het\s+han|rot\s+phien|khong\s+tim\s+thay)\b",
    re.IGNORECASE,
)

_VI_LOCATOR_BUTTON_LABEL_RE = re.compile(
    r"\blocator\s+(?:(?:của|cua)\s+)?(?:nút|nut)\s+"
    r"""(?:"[^"\n]+"|“[^”\n]+”|'[^'\n]+'|‘[^’\n]+’|\w+)""",
    re.IGNORECASE,
)

_VI_DIACRITIC_PRESENT_RE = re.compile(
    r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]",
    re.IGNORECASE,
)


def classify_intent(prompt: str) -> str:
    return classify_intent_stateless(prompt)


def classify_intent_stateless(prompt: str) -> Literal["ACTION", "DIAGNOSTIC", "INQUIRY"]:
    """Classifies user prompt intent into ACTION, DIAGNOSTIC, or INQUIRY."""
    p = (prompt or "").strip()
    if not p:
        return "INQUIRY"
    has_raw_diacritics = bool(_VI_DIACRITIC_PRESENT_RE.search(p))
    canonical_p = (
        canonicalize_vietnamese_orthography(
            p,
            restore_diacritics=False,
            expand_guarded_telex=not has_raw_diacritics,
        ).canonical_nfc_text
        or p
    )
    folded = strip_vietnamese_diacritics(canonical_p)
    targets = (p, canonical_p, folded)
    is_conceptual_inquiry = any(_CONCEPTUAL_INQUIRY_GUARD_RE.search(t) for t in targets)

    # 1. Explicit leading imperative mutation or diagnostic verb (unless framed as conceptual inquiry)
    if not is_conceptual_inquiry:
        if any(IMPERATIVE_ACTION_LEAD.search(t) for t in targets):
            return "ACTION"
        if any(_IMPERATIVE_DIAGNOSTIC_LEAD.search(t) for t in targets):
            return "DIAGNOSTIC"

    # 1b. Explicit /review or post-code review requests route to DIAGNOSTIC (read-only)
    if _REVIEW_INTENT_RE.search(p) and not _REVIEW_SPEC_GUARD_RE.search(p):
        return "DIAGNOSTIC"

    # 2. Explicit conceptual/read-only inquiry framing takes precedence over incidental verbs
    if any(pat.search(t) for t in targets for pat in INQUIRY_PATTERNS):
        if not is_conceptual_inquiry and any(pat.search(t) for t in targets for pat in DIAGNOSTIC_PATTERNS):
            return "DIAGNOSTIC"
        return "INQUIRY"

    # 3. A verb used as a button label is not an instruction to perform the action.
    action_targets = (_VI_LOCATOR_BUTTON_LABEL_RE.sub(" ", t) for t in targets)
    if any(pat.search(t) for t in action_targets for pat in ACTION_PATTERNS):
        return "ACTION"

    # 4. Diagnostic inspects without modifying (including explicit Vietnamese defect symptom reports)
    if any(pat.search(t) for t in targets for pat in DIAGNOSTIC_PATTERNS):
        return "DIAGNOSTIC"
    if not p.endswith("?") and _VI_SYMPTOM_DIAGNOSTIC_RE.search(folded):
        return "DIAGNOSTIC"

    # 5. Pure inquiry fallback
    return "INQUIRY"


def map_files_to_domains(target_files: List[str]) -> Set[str]:
    """Maps a list of relative or absolute file paths to skill domain IDs."""
    matched_domains: Set[str] = set()
    for fp in target_files:
        norm_fp = _strip_leading_dot_slash(fp)
        if _USER_MANUAL_DOC_RE.search(norm_fp):
            continue
        for domain, patterns in DOMAIN_PATH_PATTERNS.items():
            if any(p.search(norm_fp) for p in patterns):
                matched_domains.add(domain)
    return matched_domains


def load_skills_index(repo_root: str = _REPO_ROOT) -> Dict[str, Any]:
    """Loads skills_index.json from repo root."""
    idx_path = os.path.join(repo_root, "skills_index.json")
    if os.path.isfile(idx_path):
        try:
            with open(idx_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            pass
    return {"skills": []}


def load_tool_catalog(repo_root: str = _REPO_ROOT) -> Dict[str, Any]:
    """Loads tools/TOOL_CATALOG.json with offline-safe fallback."""
    cat_path = os.path.join(repo_root, "tools", "TOOL_CATALOG.json")
    if os.path.isfile(cat_path):
        try:
            with open(cat_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and isinstance(data.get("tools"), list):
                return data
        except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
            pass
    return {"tools": []}


_USER_MANUAL_DOC_RE = re.compile(
    r"(?:user[-_\s]manual|owner[-_\s]manual|reference[-_\s]manual|user[-_\s]guide)",
    re.IGNORECASE,
)


_CONTEXT_DOMAIN_CURATION: Tuple[Tuple[str, Tuple[re.Pattern[str], ...], Tuple[re.Pattern[str], ...], Tuple[str, ...], Tuple[str, ...]], ...] = (
    (
        "01-web-automation",
        (
            re.compile(r"^(?:tests/e2e/|pages/|cypress/|playwright/|katalon/)", re.IGNORECASE),
            re.compile(r"^Scripts/|(?i:^scripts/.*\.groovy$)"),
            re.compile(
                r"(?:^|/|_|(?<=[a-z0-9])(?=[A-Z]))(?:base_page|page|locator|pom)(?=[._/-]|(?=[A-Z])|$).*\.(?:py|ts|js|groovy)$"
                r"|.*\.(?:spec|cy)\.(?:py|ts|js)$",
                re.IGNORECASE,
            ),
        ),
        (
            re.compile(
                r"(?:@playwright/test|\bplaywright\b|\bpage\.locator\b|\bpage\.getByRole\b|\bBasePage\b|\bcy\.(?:visit|get)\b|\bkatalon\b"
                r"|\bcross[-_\s]browser\b|\bcompatibility\s+matrix\b|\bpairwise\b|ma\s+trận\s+tương\s+thích|đa\s+nền\s+tảng|đa\s+thiết\s+bị|đa\s+trình\s+duyệt)",
                re.IGNORECASE,
            ),
        ),
        ("clean-pom-crafter", "e2e-testing-patterns", "playwright-live-interaction"),
        ("tools/lint/infer_linter.py", "tools/heal/auto_heal.py", "tools/api/pairwise_generator.py"),
    ),
    (
        "03-api-and-contracts",
        (
            re.compile(r"^(?:api/|tests/api/|openapi/|swagger/|pacts/)", re.IGNORECASE),
            re.compile(r"(?:^|/|[._-])(?:openapi|swagger|contract|pact|api_drift)(?=[._/-]|$).*\.(?:py|ts|js|json|ya?ml)$", re.IGNORECASE),
        ),
        (
            re.compile(r"(?:\bopenapi\b|\bswagger\b|\bpact\b|/api/v\d+|APIRouter\b|@app\.(?:get|post|put|delete)\b)", re.IGNORECASE),
        ),
        ("api-spec-to-e2e-matrix", "consumer-driven-contract-testing", "api-network-mocking-interception"),
        ("tools/api/api_drift_sentinel.py", "tools/api/contract_validator.py", "tools/api/generate_api_matrix.py"),
    ),
    (
        "05-security-and-compliance",
        (
            re.compile(r"^(?:tests/security/|docs/security/|src/auth/|auth/)", re.IGNORECASE),
            re.compile(r"(?:^|/|[._-])(?:asvs|owasp|wcag|dast|security|auth|oauth|jwt_guard|jwt|session|rbac)(?=[._/-]|$).*\.(?:py|ts|js|json)$", re.IGNORECASE),
        ),
        (
            re.compile(r"(?:\bOWASP\b|\bASVS\b|\bIDOR\b|\bBOLA\b|\bWCAG\b|\bjwt\b|\boauth2\b|\benforce_rbac\b|\brbac\b)", re.IGNORECASE),
        ),
        ("security-dast-sentinel", "auth-session-and-cookie-manager", "wcag-audit-patterns"),
        ("tools/security/asvs_auditor.py", "tools/security/security_scanner.py", "tools/contrib/wcag_audit.py"),
    ),
    (
        "04-performance-and-load",
        (
            re.compile(r"^(?:tests/perf/|Reports/perf/|jmeter/|k6/|locust/)", re.IGNORECASE),
            re.compile(r".*\.(?:jmx|jtl|k6\.js)$|(?:^|/|[._-])(?:load|stress|perf)(?=[._/-]|$).*\.(?:js|ts|py)$", re.IGNORECASE),
        ),
        (
            re.compile(r"(?:['\"]k6/http['\"]|\bHttpUser\b|\bJMeter\b|\bp95_ms\b|\bload\s+test|\bstress\s+test)", re.IGNORECASE),
        ),
        ("backend-load-and-stress-patterns", "web-vitals-and-performance-profiler"),
        ("tools/perf/benchmark_perf_runner.py", "tools/perf/jtl_analyzer.py", "tools/perf/slow_test_profiler.py"),
    ),
    (
        "02-test-design",
        (
            re.compile(r"^(?:tests/manual/|docs/test-design/|features/)", re.IGNORECASE),
            re.compile(
                r".*\.feature$"
                r"|(?:^|/|[._-])(?:brd|manual(?:_tc|_test)|test[_-]?case[s]?|test[_-]?suite|testcase[s]?|suite|cases|rbt|rtm)"
                r"(?=[._/-]|$).*\.(?:md|xlsx|csv)$",
                re.IGNORECASE,
            ),
        ),
        (
            re.compile(r"(?:\bISO\s*29119\b|\bBRD\b|\bAC-\d+|\bREQ-\d+|\bYC-\d+|\bScenario:\s)", re.IGNORECASE),
        ),
        ("rbt-manual-testing", "manual-qa-and-rtm-bridge", "gherkin-to-suite"),
        ("tools/contrib/template_excel_exporter.py", "tools/transpiler/gherkin_suite.py", "tools/orchestration/tot_exploratory_tester.py"),
    ),
    (
        "11-ai-and-prompting",
        (), (),
        ("ai-rag-and-llm-eval",),
        ("tools/lint/ai_eval_sentinel.py", "tools/ai/agent_aut_harness.py"),
    ),
    (
        "06-healing-and-resilience",
        (
            re.compile(r"^(?:tools/heal/|tests/resilience/)", re.IGNORECASE),
            re.compile(r"(?:^|/|[._-])(?:flaky|quarantine|healing|reflexion|autopsy)(?=[._/-]|$).*\.py$", re.IGNORECASE),
        ),
        (
            re.compile(
                r"(?:\bflaky\b|\bintermittent\b|\bquarantine\b|\bjunit\b|\bfailure\s+autopsy\b"
                r"|\b(?:triage|investigate)\b.*\bpytest\b|\bpytest\b.*\b(?:fail|failing|failed|flaky|triage)\b)",
                re.IGNORECASE,
            ),
        ),
        ("flaky-test-sentinel-and-quarantine", "systematic-debugging", "failure-autopsy-and-healing"),
        ("tools/report/pinpoint_failure.py", "tools/lint/flaky_detector.py", "tools/heal/auto_heal.py"),
    ),
)


def _rank_context_domains(
    target_files: Sequence[str],
    diff_text: str,
    task: str,
) -> List[str]:
    norm_files = [_strip_leading_dot_slash(f) for f in target_files if str(f).strip()]
    signal_text = f"{diff_text or ''}\n{task or ''}".strip()
    scored: List[Tuple[int, int, str]] = []
    for idx, (domain_id, path_pats, content_pats, _skills, _tools) in enumerate(_CONTEXT_DOMAIN_CURATION):
        path_hits = sum(
            1
            for fp in norm_files
            if not _USER_MANUAL_DOC_RE.search(fp) and any(pat.search(fp) for pat in path_pats)
        )
        diff_hits = sum(1 for pat in content_pats if diff_text and pat.search(diff_text))
        task_hits = sum(1 for pat in content_pats if task and pat.search(task))
        total = path_hits * 3 + diff_hits * 2 + task_hits * 2
        if total == 0 and signal_text and any(pat.search(signal_text) for pat in content_pats):
            total = 2
        if domain_id == "11-ai-and-prompting":
            from tools.ai.solo_rag_context import classify_solo_rag

            if classify_solo_rag(task or "", tuple(norm_files), ()).checks:
                total = 2
        if total > 0:
            scored.append((total, -idx, domain_id))
    scored.sort(reverse=True)
    return [dom for _tot, _neg_idx, dom in scored]


def _match_context_domains(
    target_files: Sequence[str],
    diff_text: str,
    task: str,
) -> List[str]:
    return _rank_context_domains(target_files, diff_text, task)


def _score_curated_entry_affinity(key: str, entry: Dict[str, Any], signal_text: str) -> int:
    if not signal_text:
        return 0
    tokens = {
        tok
        for tok in re.split(r"[^a-z0-9]+", f"{key} {entry.get('summary', '')} {entry.get('description', '')}".lower())
        if len(tok) >= 3
    }
    sig_words = set(re.findall(r"[a-z0-9]{2,}", signal_text.lower()))
    if "jwt" in sig_words or "token" in sig_words or "session" in sig_words:
        sig_words.add("auth")
    return len(tokens & sig_words)


def _checked_skill_rates(repo_root: str) -> Dict[Tuple[str, str], float]:
    """Read the local telemetry snapshot without locking, repairing or rewriting it."""
    path = os.path.join(repo_root, "reports", "session_telemetry_ledger.json")
    try:
        with open(path, encoding="utf-8") as stream:
            rows = json.load(stream)
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(rows, list):
        return {}
    samples: Dict[Tuple[str, str], Dict[str, str]] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("skill_read") != "observed_true":
            continue
        if row.get("output_check_completed") != "observed_true" or row.get("skill_outcome") not in ("PASS", "FAIL"):
            continue
        domain, skill, session = row.get("task_type"), row.get("skill_id"), row.get("session_id")
        if not isinstance(domain, str) or not isinstance(skill, str) or not isinstance(session, str):
            continue
        if not domain.strip() or not skill.strip() or not session.strip():
            continue
        runs = samples.setdefault((domain, skill), {})
        outcome = row["skill_outcome"]
        if runs.setdefault(session, outcome) != outcome:
            runs[session] = "conflict"
    rates = {}
    for key, runs in samples.items():
        checked = [value for value in runs.values() if value != "conflict"]
        if len(checked) >= 3:
            rates[key] = checked.count("PASS") / len(checked)
    return rates


def _collect_curated_items(
    domains: Sequence[str],
    curation_map: Dict[str, Any],
    curated_idx: int,
    catalog_by_key: Dict[str, Dict[str, Any]],
    limit: int,
    fields: Tuple[str, ...],
    signal_text: str = "",
    rates: Optional[Dict[Tuple[str, str], float]] = None,
) -> List[Dict[str, str]]:
    """Collects bounded, domain-balanced, deduplicated skill or tool metadata verified against loaded catalogs."""
    if limit <= 0 or not domains:
        return []
    selected: List[Dict[str, str]] = []
    seen_keys: Set[str] = set()
    domain_queues: List[List[Tuple[str, Dict[str, Any]]]] = []
    for dom in domains:
        spec = curation_map.get(dom)
        if not spec:
            continue
        q: List[Tuple[str, Dict[str, Any]]] = []
        for key in spec[curated_idx]:
            entry = catalog_by_key.get(key)
            if entry is not None:
                q.append((key, entry))
        if rates:
            # Leave unmeasured skills in their original slots and preserve ties.
            slots = [idx for idx, (key, _) in enumerate(q) if (dom, key) in rates]
            ranked = sorted((q[idx] for idx in slots), key=lambda pair: rates[dom, pair[0]], reverse=True)
            for idx, item in zip(slots, ranked):
                q[idx] = item
        if q:
            domain_queues.append(q)

    # Pass 1: give every matched domain primary representation before single-domain saturation
    for q in domain_queues:
        for key, entry in q:
            if key in seen_keys:
                continue
            seen_keys.add(key)
            selected.append({fld: str(entry.get(fld, "")) for fld in fields})
            break
        if len(selected) >= limit:
            return selected

    # Pass 2: rank remaining candidates across matched domains by task/diff affinity, then round-robin order
    remaining: List[Tuple[int, int, str, Dict[str, Any]]] = []
    for dom_idx, q in enumerate(domain_queues):
        for pos, (key, entry) in enumerate(q):
            if key in seen_keys:
                continue
            aff = _score_curated_entry_affinity(key, entry, signal_text)
            remaining.append((-aff, pos, key, entry))
    remaining.sort(key=lambda item: (item[0], item[1], item[2]))
    for _neg_aff, _pos, key, entry in remaining:
        if len(selected) >= limit:
            break
        if key in seen_keys:
            continue
        seen_keys.add(key)
        selected.append({fld: str(entry.get(fld, "")) for fld in fields})
    return selected


@dataclass(frozen=True)
class ContextDomainRouteDTO:
    """Bounded domain skill & TOOL_CATALOG recommendations from target files and diff snippets."""

    matched_domains: Tuple[str, ...]
    recommended_skills: Tuple[Dict[str, str], ...]
    recommended_tools: Tuple[Dict[str, str], ...]


def resolve_context_skills_and_tools(
    task: str = "",
    target_files: Optional[List[str]] = None,
    diff_text: str = "",
    repo_root: str = _REPO_ROOT,
    max_skills: int = 3,
    max_tools: int = 3,
) -> Dict[str, Any]:
    """Detects engineering domains from files/diff and attaches matching SKILL.md and TOOL_CATALOG tools."""
    files_list = list(target_files) if target_files else []
    matched_domains = _match_context_domains(files_list, diff_text, task)
    if not matched_domains:
        return {"matched_domains": [], "recommended_skills": [], "recommended_tools": []}

    skills_by_id = {
        str(s["id"]): s
        for s in load_skills_index(repo_root).get("skills", [])
        if isinstance(s, dict) and s.get("id")
    }
    tools_by_file = {
        str(t["file"]): t
        for t in load_tool_catalog(repo_root).get("tools", [])
        if isinstance(t, dict) and t.get("file")
    }
    curation_map = {item[0]: item for item in _CONTEXT_DOMAIN_CURATION}

    signal_text = f"{diff_text or ''}\n{task or ''}".strip()
    dto = ContextDomainRouteDTO(
        matched_domains=tuple(matched_domains),
        recommended_skills=tuple(
            _collect_curated_items(
                matched_domains,
                curation_map,
                3,
                skills_by_id,
                max(0, int(max_skills)),
                ("id", "domain", "path", "summary"),
                signal_text=signal_text,
                rates=_checked_skill_rates(repo_root),
            )
        ),
        recommended_tools=tuple(
            _collect_curated_items(
                matched_domains,
                curation_map,
                4,
                tools_by_file,
                max(0, int(max_tools)),
                ("file", "command", "category", "description"),
                signal_text=signal_text,
            )
        ),
    )
    payload = asdict(dto)
    payload["matched_domains"] = list(dto.matched_domains)
    payload["recommended_skills"] = list(dto.recommended_skills)
    payload["recommended_tools"] = list(dto.recommended_tools)
    return payload


META_WORKFLOW_SKILLS: List[Dict[str, Any]] = [
    {
        "id": "super-plan",
        "domain": "10-agent-orchestration",
        "path": ".agent/skills/super-plan/SKILL.md",
        "stack_triggers": ["super-plan", "plan", "roadmap", "dag", "architecture", "milestone"],
        "summary": "Deep Spec-Driven Planning Pipeline: Risk Routing, Ambiguity Gate, Execution DAG, Plan Mutation, and Harvesting",
    },
    {
        "id": "solo",
        "domain": "10-agent-orchestration",
        "path": ".agent/skills/solo/SKILL.md",
        "stack_triggers": ["solo", "tdd", "red", "green", "mutation", "purple", "from-plan"],
        "summary": "Single-Agent Verification Loop with 4 Pillars: Red QA -> Blue Dev -> Live Mutation -> Purple Auditor",
    },
    {
        "id": "review",
        "domain": "08-code-quality",
        "path": ".agent/skills/review/SKILL.md",
        "stack_triggers": ["review", "code-review", "diff", "pr", "simplify", "provenance"],
        "summary": "Closed-Loop Post-Code Adversarial Reviewer reconciling /solo diffs and HMAC receipts against /super-plan contracts",
    },
    {
        "id": "cu-live",
        "domain": "10-agent-orchestration",
        "path": ".agent/skills/cu-live/SKILL.md",
        "stack_triggers": ["cu-live", "computer-use", "cu-session", "synapse_cu_browser"],
        "summary": "Autonomous in-chat Computer Use QA workflow driving a warm visible Chrome session via MCP tools or cu session CLI",
    },
    {
        "id": "release-qa",
        "domain": "01-web-automation",
        "path": ".agent/skills/release-qa/SKILL.md",
        "stack_triggers": ["release-qa", "prod-smoke", "release-check", "production-smoke", "post-deploy"],
        "summary": "Production release QA workflow combining 80% Playwright Python headless regression with 20% /cu-live headless smoke verification and Go/No-Go sign-off",
    },
]

_SUPER_PLAN_INTENT_RE = re.compile(
    r"(?:/super-plan\b|\bsuper[-_\s]plan\b|\bimplementation[\s_-]plan\b|\bexecution\s+dag\b|\barchitectural\s+(?:plan|roadmap|blueprint)\b)",
    re.IGNORECASE,
)
_SOLO_INTENT_RE = re.compile(
    r"(?:/solo\b|\bsolo_runner\b|\bplan_dag_bridge\b|(?<!\S)--from-plan\b|\bred\s*->\s*green\b|\bsingle[-_\s]agent\s+tdd\b)",
    re.IGNORECASE,
)
_REVIEW_SPEC_GUARD_RE = re.compile(
    r"(?:/review-spec\b|\breview[-_\s]spec\b|\bfunctional\s+spec\b|\.feature\b|\bgherkin\b|\bbrd\b|\buser\s+stor(?:y|ies)\b|\bspecification\b)",
    re.IGNORECASE,
)
_SENIOR_REVIEW_GUARD_RE = re.compile(
    r"\b(?:senior\s+developer|before\s+merging)\b",
    re.IGNORECASE,
)
_POST_SOLO_REVIEW_RE = re.compile(
    r"\b(?:audit\s+completed\s+/solo|plan\s+compliance\s+bugs|simplify\s+lenses)\b",
    re.IGNORECASE,
)
_TEAMWORK_BEFORE_REVIEW_RE = re.compile(
    r"\b(?:parallel\s+test\s+matrix|disjoint\s+worker\s+branches)\b",
    re.IGNORECASE,
)
_REVIEW_INTENT_RE = re.compile(
    r"(?:(?:^|\s)/review(?!-)\b|\bcode\s+review\b|\bpr\s+review\b|\breview\s+(?:diff|changes|code|commit|pr|pull\s+request|implementation|solo)\b|\bpost[-_\s]solo\s+review\b)",
    re.IGNORECASE,
)


_PR_SOURCE_RE = re.compile(r"\b(?:pull request|pr|diff)\b", re.IGNORECASE)
_PR_QUALITY_RE = re.compile(
    r"\b(?:coverage|concurrency|race conditions?|edge cases?|source lines?|ma nguon|do phu)\b",
    re.IGNORECASE,
)
_CU_LIVE_INTENT_RE = re.compile(
    r"(?:(?:^|\s)/cu-live\b|\bcu[-_\s]live\b|\bcomputer[-_\s]use\b|\bsynapse_cu_browser\b|\bcu[-_\s]session\b)",
    re.IGNORECASE,
)
_RELEASE_QA_INTENT_RE = re.compile(
    r"(?:(?:^|\s)/release-qa\b|\brelease[-_\s]qa\b|\bprod(?:uction)?[-_\s]smoke\b|\brelease[-_\s]check\b|\bpost[-_\s]deploy\s+(?:qa|smoke|check)\b)",
    re.IGNORECASE,
)
_REVIEW_CONTRACT_RE = re.compile(r"(?:/review\b|--plan\b|--strict-solo\b|\breceipts?\b)", re.IGNORECASE)


def _detect_meta_workflow_skill(
    prompt: str,
    target_files: List[str],
    intent: str,
    repo_root: str = _REPO_ROOT,
) -> Optional[Dict[str, Any]]:
    """Detects explicit or scope-triggered /super-plan, /solo, /review, /cu-live, and /release-qa meta-skills."""
    p = prompt or ""
    by_id = {s["id"]: s for s in META_WORKFLOW_SKILLS}
    if _TEAMWORK_BEFORE_REVIEW_RE.search(p):
        return None
    if _POST_SOLO_REVIEW_RE.search(p):
        return by_id["review"]
    # Explicit slash commands take highest precedence over incidental file names (e.g. implementation_plan.md)
    if re.search(r"(?:^|\s)/release-qa\b", p, re.IGNORECASE):
        return by_id["release-qa"]
    if re.search(r"(?:^|\s)/solo\b", p, re.IGNORECASE):
        return by_id["solo"]
    if re.search(r"(?:^|\s)/super-plan\b", p, re.IGNORECASE):
        return by_id["super-plan"]
    if re.search(r"(?:^|\s)/review(?!-)\b", p, re.IGNORECASE):
        return by_id["review"]
    if _CU_LIVE_INTENT_RE.search(p):
        return by_id["cu-live"]
    if _RELEASE_QA_INTENT_RE.search(p):
        return by_id["release-qa"]
    if _REVIEW_INTENT_RE.search(p) and not _REVIEW_SPEC_GUARD_RE.search(p) and not _SENIOR_REVIEW_GUARD_RE.search(p):
        return by_id["review"]
    if _SOLO_INTENT_RE.search(p):
        return by_id["solo"]
    if _SUPER_PLAN_INTENT_RE.search(p):
        return by_id["super-plan"]
    # Multi-file TDD execution (> 2 runtime files) routes to /solo meta-skill
    if intent == "ACTION" and len(target_files) > 2:
        if any(
            f.replace("\\", "/").startswith(("tools/design/", "tools/orchestration/", "tools/lint/"))
            for f in target_files
        ):
            return by_id["solo"]
    return None


def _scan_local_agent_skills_dir(agent_skills_dir: str, by_id: Dict[str, Dict[str, Any]]) -> None:
    """Scans .agent/skills/* subdirectories and registers any uncatalogued local SKILL.md."""
    try:
        entries = sorted(os.listdir(agent_skills_dir))
    except OSError as exc:
        sys.stderr.write(f"[skill_router] Unable to scan .agent/skills directory: {exc}\n")
        return
    for entry in entries:
        skill_md = os.path.join(agent_skills_dir, entry, "SKILL.md")
        if os.path.isfile(skill_md) and entry not in by_id:
            if entry == "manual":
                triggers = ["manual-qa", "brd", "rbt", "rtm", "iso-29119", "spec_mutation"]
            else:
                triggers = [entry, *entry.split("-")]
            by_id[entry] = {
                "id": entry,
                "domain": "10-agent-orchestration",
                "path": f".agent/skills/{entry}/SKILL.md",
                "stack_triggers": triggers,
                "summary": f"Local agent workflow skill: {entry}",
            }


def load_agent_local_skills(repo_root: str = _REPO_ROOT) -> List[Dict[str, Any]]:
    """Loads .agent/skills/* metadata merged with META_WORKFLOW_SKILLS (deduplicated by id)."""
    by_id: Dict[str, Dict[str, Any]] = {s["id"]: dict(s) for s in META_WORKFLOW_SKILLS}
    agent_skills_dir = os.path.join(repo_root, ".agent", "skills")
    if os.path.isdir(agent_skills_dir):
        _scan_local_agent_skills_dir(agent_skills_dir, by_id)
    return list(by_id.values())


_GENERIC_SID_TOKENS: frozenset[str] = frozenset({
    "to", "in", "on", "of", "and", "or", "at", "by", "as", "for", "test", "tests", "testing",
})


def _build_exemption_result(
    intent: str,
    exempt_reason: str,
    needs_clarification: bool = False,
    clarification_reason: Optional[str] = None,
    clarifying_questions: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Builds a backward-compatible exempt routing dictionary."""
    return {
        "intent": intent,
        "is_triggered": False,
        "is_exempt": True,
        "exempt_reason": exempt_reason,
        "matched_domains": [],
        "matched_skills": [],
        "recommended_skill": None,
        "skill_md_path": None,
        "score": 0.0,
        "calibrated_confidence": 0.0,
        "matched_utterances": [],
        "needs_clarification": needs_clarification,
        "clarification_reason": clarification_reason,
        "clarifying_questions": clarifying_questions or [],
        "ambiguous_context": False,
        "context_conflicts": [],
    }


def _collect_all_skills(repo_root: str) -> List[Dict[str, Any]]:
    """Loads and deduplicates indexed skills plus local .agent/skills metadata."""
    indexed = list(load_skills_index(repo_root).get("skills", []))
    seen_ids: Set[str] = {str(s.get("id", "")) for s in indexed}
    all_skills = list(indexed)
    for ls in load_agent_local_skills(repo_root):
        sid = str(ls.get("id", ""))
        if sid not in seen_ids:
            all_skills.append(ls)
            seen_ids.add(sid)
    return all_skills


def _find_explicit_skill(
    raw_prompt: str,
    slash_skill: Optional[str],
    all_skills: Sequence[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Resolves explicit /slash skill or verbatim skill-id reference in prompt."""
    if slash_skill:
        for s in all_skills:
            if str(s.get("id", "")).lower() == slash_skill:
                return s
    prompt_lower = raw_prompt.lower()
    for s in all_skills:
        sid = str(s.get("id", ""))
        if not sid or sid in ("solo", "review", "debug", "manual", "ship", "teamwork"):
            continue
        if re.search(rf"(?<![a-z0-9\-]){re.escape(sid)}(?![a-z0-9\-])", prompt_lower):
            return s
    if (
        _PR_SOURCE_RE.search(raw_prompt)
        and _PR_QUALITY_RE.search(strip_vietnamese_diacritics(raw_prompt))
        and not _REVIEW_CONTRACT_RE.search(raw_prompt)
    ):
        return next((s for s in all_skills if s.get("id") == "senior-code-review"), None)

    folded_lower = strip_vietnamese_diacritics(raw_prompt).lower()
    if "skillspector" in folded_lower or (
        any(tok in folded_lower for tok in ("prompt injection", "chen lenh", "skill markdown", "skill ai agent", "ky nang ai agent"))
        and any(tok in folded_lower for tok in ("mcp", "skill", "security", "bao mat", "audit", "guard"))
    ):
        return next((s for s in all_skills if s.get("id") == "skillspector-security-guard"), None)
    if (
        any(tok in folded_lower for tok in ("excel", "csv", "xlsx"))
        and any(tok in folded_lower for tok in ("bao cao", "report", "validate", "xuat", "kiem tra"))
        and not any(tok in folded_lower for tok in ("rbt", "brd", "test case", "iso 29119"))
    ):
        return next((s for s in all_skills if s.get("id") == "file-and-report-validator"), None)
    if (
        any(tok in folded_lower for tok in ("user story", "acceptance criteria"))
        and any(tok in folded_lower for tok in ("edge case", "ambiguit", "audit", "review", "spec"))
        and not any(tok in folded_lower for tok in ("codebase", "repository", "pull request"))
    ):
        return next((s for s in all_skills if s.get("id") == "review-spec"), None)
    if (
        any(tok in folded_lower for tok in ("message broker", "hang doi thong diep", "actor model", "actor swarm"))
        and any(tok in folded_lower for tok in ("shard", "chia manh", "worker", "swarm", "parallel", "song song"))
    ):
        return next((s for s in all_skills if s.get("id") == "actor-qa-swarm"), None)
    if (
        any(tok in folded_lower for tok in ("root cause", "nguyen nhan goc"))
        and any(tok in folded_lower for tok in ("step by step", "before patching", "four phase", "truoc khi", "bai ban"))
        and not any(tok in folded_lower for tok in ("junit", "locator", "selector", "screenshot", "auto heal"))
    ):
        return next((s for s in all_skills if s.get("id") == "systematic-debugging"), None)
    return None


def _build_prompt_word_sets(norm_dto: Any) -> Tuple[Set[str], Set[str]]:
    """Extracts base and plural-expanded word sets from normalized prompt."""
    normalized_prompt = norm_dto.canonical_text.lower()
    if "page object" in normalized_prompt:
        normalized_prompt += " pom"
    if "end to end" in normalized_prompt or "end-to-end" in normalized_prompt:
        normalized_prompt += " e2e"
    prompt_words = set(re.findall(r"[a-z0-9]{2,}", normalized_prompt)) | set(norm_dto.canonical_tokens)
    if "design token" in normalized_prompt and not (
        prompt_words
        & {
            "spec", "brd", "bdd", "gherkin", "rbt", "adr", "architecture",
            "manual", "test", "exploratory", "api", "contract", "audit", "wcag",
        }
    ):
        prompt_words.discard("design")
    if "database" in prompt_words:
        prompt_words.add("db")
    expanded = set(prompt_words)
    for pw in prompt_words:
        if len(pw) > 3:
            expanded.add(pw + "s")
            if pw.endswith("s"):
                expanded.add(pw[:-1])
    return prompt_words, expanded


@lru_cache(maxsize=512)
def _skill_terms(skill_id: str, summary: str) -> Tuple[Tuple[str, ...], frozenset[str]]:
    """Cache only catalog terms, never user prompts or outcomes."""
    tokens = tuple(tok for tok in skill_id.lower().split("-") if len(tok) >= 2 and tok not in _GENERIC_SID_TOKENS)
    return tokens, frozenset(re.findall(r"[a-z0-9]{3,}", summary.lower()))


def _prefix_groups(words: Set[str]) -> Dict[str, List[str]]:
    groups: Dict[str, List[str]] = {}
    for word in words:
        if len(word) >= 4:
            groups.setdefault(word[:2], []).append(word)
    return groups


def _score_skill_lexical(skill_entry: Dict[str, Any], prefixes: Dict[str, List[str]], expanded_words: Set[str]) -> int:
    """Computes lexical stack_triggers + skill-id + summary overlap score (nesting <= 2)."""
    triggers = [t.lower() for t in skill_entry.get("stack_triggers", []) if t]
    score = sum(4 for trig in triggers if trig in expanded_words)
    sid_tokens, sum_words = _skill_terms(str(skill_entry.get("id", "")), str(skill_entry.get("summary", "")))
    for tok in sid_tokens:
        if tok in expanded_words:
            score += 3
        elif tok[:2] in prefixes and any(tok.startswith(w) or w.startswith(tok) for w in prefixes[tok[:2]]):
            score += 2
    return score + len(expanded_words & sum_words)


def _rank_fileless_candidates(
    all_skills: Sequence[Dict[str, Any]],
    prompt_words: Set[str],
    expanded_words: Set[str],
    route_by_id: Dict[str, BoundedRouteMatchDTO],
    context_conflicts: List[str],
) -> Tuple[List[Dict[str, Any]], float, float, List[str]]:
    """Ranks file-less skills by fusing lexical trigger scores with calibrated utterance matches."""
    if "app_validation_vs_qa_data" in context_conflicts:
        return [], 0.0, 0.0, []

    qualified: List[Tuple[float, int, float, Dict[str, Any], Optional[BoundedRouteMatchDTO]]] = []
    best_unqualified_conf = 0.0
    prefixes = _prefix_groups(prompt_words)
    for s in all_skills:
        sid = str(s.get("id", ""))
        lex = _score_skill_lexical(s, prefixes, expanded_words)
        rm = route_by_id.get(sid)
        spec = get_skill_route_spec(sid)
        threshold = spec.confidence_threshold if spec else 0.42
        conf = rm.calibrated_confidence if rm is not None else 0.0
        raw_utt = rm.raw_bounded_score if rm is not None else 0.0
        best_unqualified_conf = max(best_unqualified_conf, conf)

        utt_qualified = rm is not None and raw_utt >= MIN_UTTERANCE_RAW_SCORE and conf >= threshold
        if lex >= MIN_FILELESS_CONFIDENCE_SCORE or utt_qualified:
            utt_weight = 28.0 if conf >= 0.75 else 10.0
            fused_rank = float(lex) + (conf * utt_weight if utt_qualified else 0.0)
            qualified.append((fused_rank, lex, conf, s, rm))

    if not qualified:
        return [], 0.0, round(best_unqualified_conf, 6), []

    qualified.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    top_fused, top_lex, top_conf, top_skill, top_rm = qualified[0]
    if len(qualified) >= 2:
        _, sec_lex, _, sec_skill, _ = qualified[1]
        is_cross_domain_tie = (
            top_skill.get("domain") != sec_skill.get("domain")
            and top_lex > 0
            and abs(top_lex - sec_lex) <= 1
            and top_lex < 8
        )
        if is_cross_domain_tie and "close_cross_domain_skill_tie" not in context_conflicts:
            context_conflicts.append("close_cross_domain_skill_tie")

    effective_conf = max(top_conf, min(round(top_lex / 10.0, 6), 0.99)) if top_lex >= MIN_FILELESS_CONFIDENCE_SCORE else top_conf
    utts = list(top_rm.matched_utterances) if top_rm is not None else []
    return [item[3] for item in qualified[:5]], round(top_fused, 4), round(min(effective_conf, 1.0), 6), utts


def _rank_file_matched_candidates(
    matched_skills: Sequence[Dict[str, Any]],
    prompt_words: Set[str],
    expanded_words: Set[str],
    route_by_id: Dict[str, BoundedRouteMatchDTO],
    rates: Optional[Dict[Tuple[str, str], float]] = None,
) -> Tuple[List[Dict[str, Any]], float, float, List[str]]:
    """Ranks domain-matched skills by fusing lexical overlap with calibrated utterance confidence."""
    scored: List[Tuple[float, int, float, Dict[str, Any], Optional[BoundedRouteMatchDTO]]] = []
    prefixes = _prefix_groups(prompt_words)
    for skill in matched_skills:
        sid = str(skill.get("id", ""))
        lex = _score_skill_lexical(skill, prefixes, expanded_words)
        rm = route_by_id.get(sid)
        spec = get_skill_route_spec(sid)
        threshold = spec.confidence_threshold if spec else 0.42
        conf = rm.calibrated_confidence if rm is not None else 0.0
        raw_utt = rm.raw_bounded_score if rm is not None else 0.0
        utt_qualified = rm is not None and raw_utt >= MIN_UTTERANCE_RAW_SCORE and conf >= threshold
        utt_bonus = (conf * 10.0) if utt_qualified else (conf * 3.0 if rm is not None else 0.0)
        scored.append((float(lex) + utt_bonus, lex, conf, skill, rm))
    scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    if rates:
        # Break only exact relevance ties within the winning domain.
        domain = str(scored[0][3].get("domain", ""))
        tied = [i for i, row in enumerate(scored) if row[:3] == scored[0][:3]
                and row[3].get("domain") == domain and (domain, row[3]["id"]) in rates]
        ranked = sorted((scored[i] for i in tied), key=lambda row: rates[domain, row[3]["id"]], reverse=True)
        for idx, item in zip(tied, ranked):
            scored[idx] = item
    top_fused, top_lex, top_conf, _top_skill, top_rm = scored[0]
    cal_conf = (
        top_rm.calibrated_confidence
        if top_rm is not None
        else min(round(top_lex / 10.0, 6), 0.99)
    )
    utts = list(top_rm.matched_utterances) if top_rm is not None else []
    return [item[3] for item in scored], round(top_fused, 4), round(min(cal_conf, 1.0), 6), utts


def _resolve_skill_md_path(recommended_skill: Optional[Dict[str, Any]], repo_root: str) -> Optional[str]:
    """Resolves SKILL.md path from skills_index entry or falls back to skills_manifest.json."""
    if not recommended_skill:
        return None
    skill_md_path = recommended_skill.get("path")
    rec_id = recommended_skill.get("id")
    if skill_md_path or not rec_id:
        return skill_md_path
    manifest_path = os.path.join(repo_root, "skills_manifest.json")
    if not os.path.isfile(manifest_path):
        return None
    try:
        with open(manifest_path, "r", encoding="utf-8") as mf:
            items = json.load(mf).get("skills", [])
        return next((item.get("path") for item in items if item.get("id") == rec_id), None)
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        return None


def _is_explicit_inquiry_prompt(raw_prompt: str) -> bool:
    """Determines whether a prompt is an explicit conceptual question (not a polite action request)."""
    stripped = raw_prompt.strip()
    folded = strip_vietnamese_diacritics(stripped)
    is_polite = bool(
        _POLITE_VI_REQUEST_TAIL_RE.search(folded) or _POLITE_EN_REQUEST_LEAD_RE.search(stripped)
    )
    if any(pat.search(t) for t in (stripped, folded) for pat in INQUIRY_PATTERNS):
        return True
    return bool(stripped.endswith("?") and not is_polite)


_WORKFLOW_REFERENCE = re.compile(
    r"(?<![\w/])(?:/|\$(?:synapse-hub:)?)(solo|ship|teamwork|super-plan)([\w/-]*)", re.I
)
_REFERENCE_ONLY = re.compile(
    r"\b(?:do not|don't|never|without|avoid|explain|what is|khong|dung chay|dung dung|giai thich)"
    r"(?:\s+(?:run|use|invoke|chay|dung|su dung))?\s*$", re.I
)


_DATA_LINE = re.compile(
    r"^\s*>|\b(?:(?:tool )?output|log|example|file says|vi du|ket qua cong cu)\s*:"
    r"|\b(?:log containing|why does|what does|tai sao)\s*$", re.I
)
_QUOTED_WORKFLOW = re.compile(
    r"```[\s\S]*?(?:```|\Z)|`[^`\n]*`|\"[^\"\n]*\"|(?<!\w)'[^'\n]*'(?!\w)"
)


def _workflow_requests(prompt: str) -> str:
    """Normalize named commands without treating quoted or denied mentions as requests."""
    if not _WORKFLOW_REFERENCE.search(prompt):
        return prompt
    prompt = _QUOTED_WORKFLOW.sub(lambda span: _WORKFLOW_REFERENCE.sub("", span.group()), prompt)

    def replace(match: re.Match[str]) -> str:
        prefix = prompt[:match.start()]
        if _DATA_LINE.search(strip_vietnamese_diacritics(prefix.rpartition("\n")[2])):
            return ""
        token = match.group(1)
        if match.group(2):
            return ""
        if (prefix.endswith(('"', "'", "`")) or re.search(r"\b\u0111\u1eebng\s*$", prefix, re.I)
                or _REFERENCE_ONLY.search(strip_vietnamese_diacritics(prefix))):
            return ""
        return "/" + token

    return _WORKFLOW_REFERENCE.sub(replace, prompt)


def _bounded_hotfix(files: List[str], prompt: str) -> bool:
    if len(files) > 1:
        return False
    if re.search(r"auth|security|schema|payment|runner|migration|base_?page|middleware|database|\bcore\b",
                 " ".join(files + [prompt]), re.I):
        return False
    if re.search(r"\b(?:api|locator|assertion|security|tests?)\b", prompt, re.I):
        return False
    return not map_files_to_domains(files) or bool(re.match(r"fix (?:a )?(?:typo|spelling)\b", prompt, re.I))


def _filter_excluded_workflow_skills(
    prompt: str,
    raw_prompt: str,
    intent: str,
    files: List[str],
    all_skills: List[Dict[str, Any]],
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """Filters workflow skills mentioned without an active request."""
    if raw_prompt == prompt:
        return None, all_skills
    mentioned = {m.group(1).lower() for m in _WORKFLOW_REFERENCE.finditer(prompt or "")}
    active = {m.group(1).lower() for m in _WORKFLOW_REFERENCE.finditer(raw_prompt)}
    excluded = mentioned - active
    if excluded and not active and not files and not re.search(r"[,;\n]", raw_prompt):
        return _build_exemption_result(intent, "Workflow mentioned without a request"), all_skills
    return None, [s for s in all_skills if s.get("id") not in excluded]


def _resolve_domain_and_explicit_skills(
    raw_prompt: str,
    intent: str,
    files: List[str],
    norm_dto: Any,
    all_skills: List[Dict[str, Any]],
    slash_matched: Optional[Dict[str, Any]],
    repo_root: str,
) -> Tuple[Optional[Dict[str, Any]], Set[str], List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Resolves matched domains, candidate skills, and any explicit/meta workflow skill."""
    matched_domains = map_files_to_domains(files)
    # A web Page Class can require locator repair across the file-domain boundary.
    if "01-web-automation" in matched_domains and {"heal", "locator"}.issubset(norm_dto.canonical_tokens):
        matched_domains.add("06-healing-and-resilience")
    matched_skills = [s for s in all_skills if s.get("domain", "") in matched_domains]
    explicit_skill = slash_matched or _find_explicit_skill(raw_prompt, None, all_skills)
    if explicit_skill is not None and explicit_skill not in matched_skills:
        matched_skills.insert(0, explicit_skill)
    if explicit_skill is not None and explicit_skill.get("domain"):
        matched_domains.add(str(explicit_skill["domain"]))

    meta_skill = _detect_meta_workflow_skill(raw_prompt, files, intent, repo_root)
    if meta_skill is not None:
        if meta_skill not in matched_skills:
            matched_skills.insert(0, meta_skill)
        matched_domains.add(meta_skill["domain"])
        explicit_skill = explicit_skill or meta_skill

    if files and not matched_domains and not explicit_skill:
        inferred_task_domains = set(_match_context_domains(files, "", raw_prompt))
        if not inferred_task_domains:
            exempt = _build_exemption_result(
                intent=intent,
                exempt_reason=f"Touched files ({len(files)} files) fall outside managed skill domains",
            )
            return exempt, matched_domains, matched_skills, explicit_skill
        matched_domains.update(inferred_task_domains)
        matched_skills = [s for s in all_skills if s.get("domain", "") in matched_domains]
    return None, matched_domains, matched_skills, explicit_skill


def _build_trigger_response(
    intent: str,
    raw_prompt: str,
    files: List[str],
    norm_dto: Any,
    matched_domains: Set[str],
    matched_skills: List[Dict[str, Any]],
    recommended_skill: Optional[Dict[str, Any]],
    top_score: float,
    calibrated_conf: float,
    matched_utts: List[str],
    context_conflicts: List[str],
    repo_root: str,
) -> Dict[str, Any]:
    """Builds the structured Rule 7 trigger evaluation payload."""
    is_triggered = recommended_skill is not None
    rec_id = recommended_skill.get("id") if recommended_skill else None
    skill_md_path = _resolve_skill_md_path(recommended_skill, repo_root)
    needs_clarification = bool(
        not is_triggered and not files and intent in ("ACTION", "DIAGNOSTIC") and norm_dto.needs_clarification
    )
    clarification_reason = (
        "Unmapped colloquial or underspecified prompt without target files or recognizable technical domain tokens."
        if needs_clarification
        else None
    )
    clarifying_questions = (
        list(norm_dto.clarifying_questions or build_clarification_questions(raw_prompt))
        if needs_clarification
        else []
    )
    return {
        "intent": intent,
        "is_triggered": is_triggered,
        "is_exempt": not is_triggered,
        "exempt_reason": None if is_triggered else "No matching skill above confidence threshold",
        "matched_domains": sorted(list(matched_domains)),
        "matched_skills": matched_skills,
        "recommended_skill": rec_id,
        "skill_md_path": skill_md_path,
        "score": top_score,
        "calibrated_confidence": round(min(max(calibrated_conf, 0.0), 1.0), 6),
        "matched_utterances": matched_utts,
        "needs_clarification": needs_clarification,
        "clarification_reason": clarification_reason,
        "clarifying_questions": clarifying_questions,
        "ambiguous_context": bool(context_conflicts),
        "context_conflicts": context_conflicts,
    }


def evaluate_skill_first_trigger(
    prompt: str,
    target_files: Optional[List[str]] = None,
    is_single_line_hotfix: bool = False,
    repo_root: str = _REPO_ROOT,
) -> Dict[str, Any]:
    """Evaluates whether Rule 7 (Skill-First Hard Blocker) is mechanically triggered (nesting <= 3)."""
    raw_prompt = _workflow_requests(prompt or "")
    norm_dto = normalize_bilingual_intent(raw_prompt)
    intent = classify_intent(raw_prompt)
    files = target_files or []
    early_exempt, all_skills = _filter_excluded_workflow_skills(
        prompt, raw_prompt, intent, files, _collect_all_skills(repo_root)
    )
    if early_exempt is not None:
        return early_exempt

    slash_matched = (
        next((s for s in all_skills if str(s.get("id", "")).lower() == norm_dto.slash_skill), None)
        if norm_dto.slash_skill
        else None
    )
    if slash_matched is not None and (
        (_POST_SOLO_REVIEW_RE.search(raw_prompt) and slash_matched.get("id") == "solo")
        or (_TEAMWORK_BEFORE_REVIEW_RE.search(raw_prompt) and slash_matched.get("id") == "review")
    ):
        slash_matched = None
    meta_explicit = bool(
        _SUPER_PLAN_INTENT_RE.search(raw_prompt)
        or _SOLO_INTENT_RE.search(raw_prompt)
        or (_REVIEW_INTENT_RE.search(raw_prompt) and not _REVIEW_SPEC_GUARD_RE.search(raw_prompt))
        or slash_matched is not None
    )
    if intent == "INQUIRY" and not meta_explicit:
        if not _is_explicit_inquiry_prompt(raw_prompt) and not files and norm_dto.needs_clarification:
            return _build_exemption_result(
                intent=intent,
                exempt_reason="Underspecified prompt requires context clarification",
                needs_clarification=True,
                clarification_reason="Unmapped colloquial or underspecified prompt without target files or recognizable technical domain tokens.",
                clarifying_questions=list(norm_dto.clarifying_questions or build_clarification_questions(raw_prompt)),
            )
        return _build_exemption_result(intent=intent, exempt_reason="Pure inquiry intent (read-only conceptual question or explanation)")

    if is_single_line_hotfix and not meta_explicit and _bounded_hotfix(files, raw_prompt):
        return _build_exemption_result(intent=intent, exempt_reason="Single-line micro-fix exemption (no architectural boundary crossed)")

    domain_exempt, matched_domains, matched_skills, explicit_skill = _resolve_domain_and_explicit_skills(
        raw_prompt, intent, files, norm_dto, all_skills, slash_matched, repo_root
    )
    if domain_exempt is not None:
        return domain_exempt

    if slash_matched is None and _USER_MANUAL_DOC_RE.search(raw_prompt):
        if not any(kw in raw_prompt.lower() for kw in ("brd", "rbt", "rtm", "iso 29119", "test case")):
            return _build_exemption_result(intent=intent, exempt_reason="Documentation/user-manual task does not trigger QA workflow")

    prompt_words, expanded_words = _build_prompt_word_sets(norm_dto)
    route_by_id: Dict[str, BoundedRouteMatchDTO] = {
        m.skill_id: m for m in get_utterance_router_index().match_routes(norm_dto.canonical_text, top_k=5, raw_query=raw_prompt)
    }
    context_conflicts: List[str] = list(norm_dto.context_conflicts) if not files else []
    top_score = 0.0
    calibrated_conf = 0.0
    matched_utts: List[str] = []
    if not files and not matched_skills and not explicit_skill:
        matched_skills, top_score, calibrated_conf, matched_utts = _rank_fileless_candidates(
            all_skills, prompt_words, expanded_words, route_by_id, context_conflicts
        )
        if matched_skills and matched_skills[0].get("domain"):
            matched_domains.add(str(matched_skills[0]["domain"]))
    elif matched_skills:
        matched_skills, top_score, calibrated_conf, matched_utts = _rank_file_matched_candidates(
            matched_skills, prompt_words, expanded_words, route_by_id, _checked_skill_rates(repo_root)
        )

    recommended_skill = explicit_skill or (matched_skills[0] if matched_skills else None)
    if explicit_skill is not None:
        top_score = float(max(MIN_FILELESS_CONFIDENCE_SCORE, _score_skill_lexical(explicit_skill, _prefix_groups(prompt_words), expanded_words)))
        calibrated_conf = 1.0
        exp_rm = route_by_id.get(str(explicit_skill.get("id", "")))
        if exp_rm is not None:
            matched_utts = list(exp_rm.matched_utterances)
    return _build_trigger_response(
        intent, raw_prompt, files, norm_dto, matched_domains, matched_skills,
        recommended_skill, top_score, calibrated_conf, matched_utts, context_conflicts, repo_root,
    )


def resolve_skill_version(skill_md_path: Optional[str]) -> Optional[str]:
    """Read the Hub's top-level SemVer scalar from a delimited YAML header."""
    if not skill_md_path:
        return None
    try:
        with open(skill_md_path, encoding="utf-8") as stream:
            if stream.readline().rstrip() != "---":
                return None
            version = None
            for line in stream:
                if line.rstrip() == "---":
                    return version
                match = re.fullmatch(r"""version:[ \t]*(["']?)(\d+\.\d+\.\d+)\1(?:[ \t]+#.*)?""", line.rstrip())
                if match:
                    version = match.group(2)
    except (OSError, UnicodeError):
        return None
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Context-Aware Skill Router (Rule 7 Mechanical Sensor)")
    parser.add_argument("--record-telemetry", action="store_true", help="Append the observed recommendation")
    parser.add_argument("--ledger", "--ledger-file", dest="ledger_file", help="Skill telemetry ledger path")
    parser.add_argument("--release-window", help="Release window for the observation")
    parser.add_argument("--prompt", required=True, help="User request or task prompt")
    parser.add_argument("--files", nargs="*", default=[], help="Target or touched file paths")
    parser.add_argument("--micro-fix", action="store_true", help="Flag as single-line micro-fix")
    parser.add_argument("--repo-root", default=_REPO_ROOT, help="Repository root path")
    parser.add_argument("--json", action="store_true", help="Output pure JSON")
    args = parser.parse_args()

    result = evaluate_skill_first_trigger(
        prompt=args.prompt,
        target_files=args.files,
        is_single_line_hotfix=args.micro_fix,
        repo_root=args.repo_root,
    )

    if args.record_telemetry and result.get("recommended_skill"):
        from tools.core.telemetry import record_skill_telemetry_event

        path = result.get("skill_md_path")
        record_skill_telemetry_event(
            result["recommended_skill"], skill_version=resolve_skill_version(os.path.join(args.repo_root, path) if path else None),
            task_type=result["intent"], release_window=args.release_window, ledger_file=args.ledger_file,
            skill_recommended="observed_true",
        )

    if args.json:
        print(json.dumps(result, indent=2))
        return 0

    print("======================================================================")
    print("🎯 CONTEXT-AWARE SKILL ROUTER (RULE 7 SENSOR)")
    print("======================================================================")
    print(f"  Intent Detected    : {result['intent']}")
    print(f"  Skill-First Status : {'TRIGGERED' if result['is_triggered'] else 'EXEMPT'}")
    if result.get("needs_clarification"):
        print(f"  Clarification      : REQUIRED ({result.get('clarification_reason')})")
        for idx, q in enumerate(result.get("clarifying_questions", []), 1):
            print(f"    {idx}. {q.get('question')}")
    if result.get("ambiguous_context"):
        print(f"  Ambiguous Context  : YES ({', '.join(result.get('context_conflicts', []))})")
    if result["is_exempt"]:
        print(f"  Exemption Reason   : {result['exempt_reason']}")
    else:
        print(f"  Matched Domains    : {', '.join(result['matched_domains']) or 'General'}")
        print(f"  Recommended Skill  : {result['recommended_skill']}")
        print(f"  Required SKILL.md  : {result['skill_md_path']}")
    print("======================================================================")
    return 0


if __name__ == "__main__":
    sys.exit(main())
