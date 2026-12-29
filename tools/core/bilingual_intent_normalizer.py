#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""
tools/core/bilingual_intent_normalizer.py — Zero-Token Bilingual (VI/EN) Intent Normalizer
------------------------------------------------------------------------------------------
Pure Python standard-library O(N) normalizer translating Vietnamese and colloquial QA
phrases, negation markers, and /slash commands into canonical English technical tokens.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from functools import lru_cache
import json
import os
import re
import io
import sys
from types import MappingProxyType
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
import unicodedata

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.core.vietnamese_nlp_utils import (
    RDRExceptionRuleDTO,
    SyllabicAnalysisDTO,
    canonicalize_vietnamese_orthography,
    resolve_longest_match_rdr,
)

# Enforce UTF-8 stdout/stderr encoding
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # synapse-ignore: SWALLOWED_EXCEPTION
        pass

MAX_INPUT_CHARS: int = 8192

_VIETNAMESE_DIACRITIC_RE = re.compile(
    r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]",
    re.IGNORECASE,
)

# Matches standalone /slash-skill commands; excludes URLs (https://...) and Unix paths (/usr/bin/...)
_SLASH_SKILL_RE = re.compile(
    r"(?:^|\s)/([a-z][a-z0-9_-]{1,48})(?=\s|$|[.,:;!?])",
    re.IGNORECASE,
)

_TOKEN_RE = re.compile(r"[a-z0-9_]{2,}")
_FOLDED_WORD_RE = re.compile(r"[a-z0-9]+")

# Inline negation replacements applied on folded text so downstream negation-aware parsers
# (e.g. super_plan_engine.check_ambiguities) detect negated options right before the target noun.
_VI_NEGATION_RE = re.compile(
    r"\b(?:khong\s+su\s+dung|khong\s+dung|khong\s+xai|khong\s+can|khong\s+chon|"
    r"tranh\s+su\s+dung|tranh\s+dung|bo\s+qua|dung\s+su\s+dung|dung\s+dung|dung\s+xai|dung\s+chon|"
    r"cam\s+su\s+dung|cam\s+dung|loai\s+tru|thay\s+vi)\b",
    re.IGNORECASE,
)

# Immutable bilingual QA & software architecture phrase lexicon (folded ASCII -> canonical EN tokens).
# Multi-word phrases avoid English word collisions while supporting both accented and unaccented Vietnamese.
_RAW_PHRASE_LEXICON: Dict[str, Tuple[str, ...]] = {
    # Concurrency / Race Conditions / Payments / Database Locks
    "thanh toan": ("payment", "transaction"),
    "giao dich": ("transaction", "atomic"),
    "bam dup": ("double", "double_click", "duplicate", "idempotent", "race", "condition"),
    "click dup": ("double", "double_click", "duplicate", "idempotent", "race", "condition"),
    "nhan dup": ("double", "double_click", "duplicate", "idempotent", "race", "condition"),
    "bam 2 lan": ("double", "double_click", "duplicate", "idempotent", "race", "condition"),
    "bam hai lan": ("double", "double_click", "duplicate", "idempotent", "race", "condition"),
    "nhan hai lan": ("double", "double_click", "duplicate", "idempotent", "race", "condition"),
    "tru tien 2 lan": ("payment", "double", "duplicate", "idempotent", "race", "transaction"),
    "tru tien hai lan": ("payment", "double", "duplicate", "idempotent", "race", "transaction"),
    "tru 2 lan": ("payment", "double", "duplicate", "idempotent", "race"),
    "tru hai lan": ("payment", "double", "duplicate", "idempotent", "race"),
    "mat tien": ("payment", "transaction", "integrity"),
    "dup tien": ("payment", "double", "duplicate", "idempotent", "race"),
    "cung luc": (),
    "dong loat": ("concurrency", "parallel", "load"),
    "ket cung": ("deadlock", "lock", "concurrency"),
    "treo cung": ("deadlock", "lock", "timeout"),
    "chong cheo": ("race", "concurrency", "conflict"),
    "ghi de": ("overwrite", "race", "concurrency", "lock"),
    "double click": ("double", "double_click", "duplicate", "idempotent", "race"),
    "trung lap": ("duplicate", "idempotent"),
    "lap giao dich": ("duplicate", "idempotent", "transaction"),
    "trung giao dich": ("duplicate", "idempotent", "transaction"),
    "dong thoi": ("concurrency", "concurrent", "race", "parallel"),
    "song song": ("parallel", "concurrency"),
    "nhieu luong": ("thread", "concurrency", "parallel", "race"),
    "da luong": ("thread", "concurrency", "parallel", "race"),
    "xung dot luong": ("race", "condition", "concurrency", "deadlock"),
    "tranh chap": ("race", "condition", "concurrency"),
    "dua tranh": ("race", "condition", "concurrency"),
    "khoa co so du lieu": ("database", "db", "lock", "deadlock", "transaction"),
    "khoa csdl": ("database", "db", "lock", "deadlock", "transaction"),
    "khoa db": ("database", "db", "lock", "deadlock", "transaction"),
    "khoa bang": ("database", "lock", "deadlock", "transaction"),
    "khoa cheo": ("deadlock", "lock", "race", "condition"),
    "be tac": ("deadlock", "lock"),
    "co so du lieu": ("database", "db", "sql", "schema"),
    "csdl": ("database", "db", "sql", "schema"),
    "bat dong bo": ("async", "concurrency"),
    "hang doi": ("queue", "async"),
    "hoan tac": ("rollback", "transaction"),
    "bo nho dem": ("cache", "storage"),
    "luu tru": ("storage", "persist"),
    # Authentication / Identity / Security
    "xac thuc": ("auth", "authentication", "security"),
    "dang nhap": ("login", "auth", "session"),
    "phan quyen": ("authorization", "permission", "auth", "security"),
    "quyen truy cap": ("permission", "authorization", "auth", "security"),
    "phien dang nhap": ("session", "auth", "cookie"),
    "phien lam viec": ("session", "auth"),
    "rot phien": ("session", "auth", "token", "refresh"),
    "vang ra": ("session", "auth", "logout"),
    "lam moi token": ("token", "refresh", "auth", "session", "jwt"),
    "cap lai token": ("token", "refresh", "auth", "session", "jwt"),
    "het han token": ("token", "refresh", "auth", "jwt"),
    "bao mat": ("security", "owasp", "dast"),
    "lo hong": ("security", "vulnerability", "owasp"),
    "tiem ma": ("injection", "security", "owasp"),
    "mat khau": ("credential", "secret", "auth"),
    "thong tin dang nhap": ("credential", "auth", "login"),
    # API / Contracts / Mocking
    "hop dong api": ("api", "contract", "openapi", "schema", "endpoint"),
    "dac ta api": ("api", "openapi", "swagger", "spec", "schema"),
    "ma tran kiem thu": ("matrix", "test", "boundary"),
    "kiem thu api": ("api", "endpoint", "contract", "test"),
    "goi api": ("api", "endpoint", "network"),
    "gia lap mang": ("mock", "intercept", "network", "route", "stub"),
    "gia lap api": ("mock", "intercept", "network", "api", "stub"),
    "gia lap": ("mock", "stub"),
    "chan mang": ("intercept", "network", "mock", "route"),
    "chan request": ("intercept", "network", "mock", "route", "api"),
    "tao stub": ("mock", "stub", "network", "api"),
    "sai lech schema": ("schema", "drift", "contract", "api"),
    "luoc do": ("schema", "contract"),
    # Performance / Load / Latency / SLA
    "hieu nang": ("performance", "latency", "load", "sla"),
    "kiem thu tai": ("load", "stress", "performance", "k6", "jmeter"),
    "chiu tai": ("load", "stress", "performance", "saturation"),
    "tai cao": ("load", "stress", "throughput", "performance"),
    "do tre": ("latency", "slow", "performance"),
    "phan hoi cham": ("latency", "slow", "performance"),
    "bi cham": ("slow", "latency", "performance"),
    "nghen co chai": ("bottleneck", "saturation", "latency", "performance"),
    "qua tai": ("saturation", "backpressure", "load", "rate"),
    "gioi han toc do": ("rate", "limit", "backpressure", "throttling"),
    "het thoi gian cho": ("timeout", "latency"),
    # Testing / Flaky / Healing / Transpiler / Quality Gates / RCA
    "chap chon": ("flaky", "non_deterministic", "quarantine"),
    "khong on dinh": ("flaky", "non_deterministic", "quarantine"),
    "luc duoc luc khong": ("flaky", "non_deterministic", "quarantine"),
    "luc pass luc fail": ("flaky", "non_deterministic", "quarantine"),
    "hay bi fail": ("flaky", "non_deterministic", "quarantine"),
    "cho tinh": ("sleep", "wait", "flaky"),
    "ngu tinh": ("sleep", "wait", "flaky"),
    "kiem tra locator": ("probe", "live", "dom", "playwright"),
    "kiem tra truc tiep locator": ("probe", "live", "dom", "playwright"),
    "sua locator": ("heal", "healing", "self_healing", "locator"),
    "khong sua locator": ("locator",),
    "tu sua locator": ("heal", "healing", "self_healing", "locator"),
    "tu phuc hoi": ("heal", "healing", "self_healing"),
    "chua lanh": ("heal", "healing"),
    "chon phan tu": ("locator", "selector", "dom", "aom"),
    "khong tim thay nut": ("locator", "self_healing", "dom", "aom"),
    "kiem thu tu dong": ("automation", "e2e", "test", "playwright"),
    "tu dong hoa": ("automation", "e2e", "test"),
    "mo hinh trang": ("pom", "page", "locator"),
    "lop trang": ("pom", "page", "locator"),
    "chuyen doi ma": ("transpile", "transpiler"),
    "bien dich cheo": ("transpile", "transpiler"),
    "chuyen doi kich ban": ("transpile", "transpiler"),
    "kiem thu dot bien": ("mutation", "mutant", "micro_mutator"),
    "dot bien": ("mutation", "mutant"),
    "nguyen nhan goc": ("root", "cause", "rca", "autopsy"),
    "phan tich nguyen nhan": ("root", "cause", "rca", "autopsy"),
    "kham nghiem loi": ("autopsy", "rca", "pinpoint"),
    "kham nghiem log": ("autopsy", "triage", "log"),
    "tai cau truc": ("refactor", "redesign", "architecture"),
    "thiet ke lai": ("redesign", "refactor", "architecture"),
    "kien truc": ("architecture", "design"),
    "lap ke hoach": ("plan", "roadmap", "design"),
    "len ke hoach": ("plan", "roadmap", "design"),
    "ke hoach": ("plan", "roadmap", "design"),
    "cong chat luong": ("gate", "verification", "verify_all", "dod"),
    "bat bien": ("invariant", "verification"),
    "kiem chung": ("verification", "verify"),
    "dinh dang": ("format", "lint"),
    "trang thai": ("status", "state"),
    "tro nang": ("accessibility", "wcag", "a11y"),
    "xuat excel": ("export", "excel"),
    "du lieu": ("data",),
    "don dep": (),
    "tap tin": ("file", "files"),
    "tep excel": ("files", "file", "excel", "report", "validator", "schema"),
    "file excel": ("files", "file", "excel", "report", "validator", "schema"),
    "tep csv": ("files", "file", "csv", "report", "validator", "schema"),
    "file csv": ("files", "file", "csv", "report", "validator", "schema"),
    "tep pdf": ("files", "file", "pdf", "report", "validator"),
    "file pdf": ("files", "file", "pdf", "report", "validator"),
    "tieu de cot": ("files", "report", "validator", "schema", "column"),
    "bang tinh": ("files", "excel", "report", "validator"),
    "du lieu thuc": ("files", "report", "validator"),
    "do chi so": ("measure", "perf", "cwv"),
    "chi so": ("metrics",),
    "du lieu gia": ("synthetic", "data", "generator"),
    "tao du lieu gia": ("generate", "synthetic", "data", "generator"),
    "du lieu tong hop": ("synthetic", "data", "generator"),
    "du lieu ngau nhien": ("synthetic", "data", "generator"),
    "gia tri bien": ("boundary", "synthetic", "data", "generator"),
    "sat bien": ("boundary", "synthetic", "data", "generator"),
    "ma rieng": ("unique", "idempotent", "synthetic", "generator"),
    "tao du lieu": ("data",),
    "ban ghi": ("database", "db", "state", "record"),
    "trang thai ban ghi": ("database", "db", "state", "verifier", "record"),
    "rollback sau test": ("database", "db", "rollback", "teardown", "state"),
    "sua loi": ("fix",),
    "va loi": ("fix", "patch"),
    "ra soat": ("audit", "scan"),
    "kiem tra": ("check", "verify"),
    "thiet ke": ("design", "create"),
    "sinh ma tran": ("generate", "matrix"),
    "tao ma tran": ("generate", "matrix"),
    # Mobile, Web Agent Gym, E2E & POM
    "trinh doc man hinh": ("accessibility", "wcag", "a11y", "aria"),
    "lop man hinh": ("mobile", "som", "screen", "appium"),
    "man hinh di dong": ("mobile", "som", "screen", "appium"),
    "ung dung di dong": ("mobile", "app", "appium"),
    "di dong": ("mobile",),
    "da trinh duyet": ("multi_browser", "e2e", "automation", "playwright"),
    "ma tran tuong thich": ("multi_browser", "matrix", "pairwise", "e2e", "playwright"),
    "da thiet bi": ("multi_browser", "matrix", "pairwise", "e2e", "playwright"),
    "da nen tang": ("multi_browser", "matrix", "pairwise", "e2e", "playwright"),
    "chia theo sprint": ("multi_browser", "matrix", "pairwise", "e2e", "playwright"),
    "quy tac retry": ("retry", "governance", "e2e", "automation"),
    "agent duyet web": ("web", "agent", "benchmark", "browsergym"),
    "cham diem agent": ("benchmark", "agent", "web", "browsergym"),
    "duyet web": ("web", "browser", "benchmark"),
    "nhieu nhiem vu": ("benchmark", "tasks", "gym"),
    # Test Design: ADR, RTM, BRD, Exploratory
    "quyet dinh kien truc": ("adr", "architecture", "decision", "design"),
    "quyet dinh ky thuat": ("adr", "architecture", "decision", "design"),
    "ghi quyet dinh": ("adr", "architecture", "decision", "design"),
    "phuong an da can nhac": ("adr", "alternatives", "decision", "architecture"),
    "bao cao ket thuc": ("manual", "rtm", "exit", "report", "bridge"),
    "dot test thu cong": ("manual", "rtm", "execution", "iso_29119"),
    "kiem thu thu cong": ("manual", "test", "design"),
    "ket qua thuc thi": ("execution", "rtm", "manual", "bridge"),
    "truy vet yeu cau": ("rtm", "traceability", "manual", "bridge"),
    "dieu khoan mo ho": ("spec", "brd", "ambiguity", "review"),
    "diem mo ho": ("spec", "ambiguity", "review"),
    "dac ta yeu cau": ("spec", "brd", "requirement", "design"),
    "tai lieu yeu cau": ("spec", "brd", "requirement", "design"),
    "kiem thu kham pha": ("exploratory", "tot", "design"),
    "kiem thu tham do": ("exploratory", "tot", "design"),
    "nhanh kiem thu": ("exploratory", "tot", "branch"),
    # Performance / Load vs CWV
    "tang tai": ("load", "stress", "perf", "ramp"),
    "kich ban tang tai": ("load", "stress", "perf", "k6"),
    "kiem thu ap luc": ("stress", "load", "perf"),
    "ty le loi": ("error", "rate", "sla", "perf"),
    "mang cham": ("throttling", "perf", "cwv", "latency"),
    "giat bo cuc": ("cls", "cwv", "perf", "vitals"),
    "hien thi noi dung": ("lcp", "cwv", "perf", "vitals"),
    # Healing, Resilience, Triage, TDD, Visual
    "dinh vi dong hong": ("agentless", "repair", "localization", "patch"),
    "ban va nho": ("agentless", "repair", "patch", "minimal"),
    "xep hang ban va": ("agentless", "repair", "patch", "candidate"),
    "khoa ban giao": ("antigravity", "sentinel", "verification", "dod"),
    "kiem tra dod": ("dod", "sentinel", "verification", "gate"),
    "cong kiem dinh": ("verification", "gate"),
    "anh failed": ("autopsy", "failure", "triage", "screenshot"),
    "anh chup loi": ("autopsy", "failure", "triage", "screenshot"),
    "buoc test hong": ("autopsy", "failure", "triage", "healing"),
    "cach ly": ("quarantine", "flaky", "resilience"),
    "tro lai regression": ("quarantine", "flaky", "graduation", "resilience"),
    "cay accessibility": ("aom", "accessibility", "tree"),
    "cay tro nang": ("aom", "accessibility", "tree"),
    "phuc hoi locator": ("self_healing", "locator", "aom", "heal"),
    "locator bi doi ten": ("self_healing", "locator", "aom", "heal"),
    "truy nguoc": ("debugging", "systematic", "triage", "root_cause"),
    "tung gia thuyet": ("debugging", "systematic", "hypothesis", "triage"),
    "lap gia thuyet": ("debugging", "hypothesis", "triage"),
    "nguyen nhan loi": ("debugging", "root_cause", "triage"),
    "test do": ("tdd", "red", "failing", "resilience"),
    "test xanh": ("tdd", "green", "passing", "resilience"),
    "so sanh screenshot": ("visual", "regression", "screenshot", "baseline"),
    "anh giao dien": ("visual", "regression", "screenshot", "baseline"),
    "che dong ho": ("visual", "masking", "baseline", "sentinel"),
    "che vung dong": ("visual", "masking", "baseline", "sentinel"),
    "hoi quy hinh anh": ("visual", "regression", "baseline", "sentinel"),
    "tuyen bo hoan thanh": ("verification", "completion", "evidence"),
    # Code Quality
    "do thi goi ham": ("ast", "call_graph", "impact", "graphify"),
    "ban kinh anh huong": ("blast_radius", "ast", "impact", "graphify"),
    "chon test can chay": ("ast", "impact", "graphify", "scope"),
    "tai su dung thu vien": ("lean", "ladder", "stdlib", "reuse"),
    "thu vien chuan": ("lean", "ladder", "stdlib", "reuse"),
    "thang ma tinh gon": ("lean", "ladder", "stdlib", "quality"),
    "bang so sanh token": ("scoreboard", "metrics", "lean", "impact"),
    "so sanh token": ("scoreboard", "metrics", "lean", "impact"),
    "do phuc tap": ("scoreboard", "metrics", "complexity", "impact"),
    "bang diem tac dong": ("scoreboard", "metrics", "lean", "impact"),
    "toan repository": ("repo", "repository", "quality", "audit"),
    "kiem toan suc khoe": ("audit", "health", "quality"),
    "toan repo": ("repo", "repository", "quality", "audit"),
    "chat luong toan": ("repo", "quality", "audit"),
    "xep hang phat hien": ("repo", "quality", "audit", "findings"),
    "doc diff": ("review", "diff", "senior", "quality"),
    "loi logic": ("review", "logic", "senior", "quality"),
    "thieu test": ("review", "coverage", "senior", "quality"),
    "truoc khi merge": ("review", "merge", "senior", "quality"),
    "thu hep patch": ("surgical", "minimal", "scope", "coding"),
    "tung dong trong diff": ("surgical", "minimal", "scope", "diff"),
    "dung yeu cau": ("surgical", "scope", "minimal"),
    "chu thich shortcut": ("debt", "shortcut", "harvester", "quality"),
    "so no ky thuat": ("debt", "ledger", "harvester", "quality"),
    "no ky thuat": ("debt", "harvester", "quality"),
    # Agent Orchestration & Prompting
    "phan shard": ("swarm", "actor", "shard", "mailbox", "orchestration"),
    "dan tac tu": ("swarm", "actor", "orchestration"),
    "chi phi token": ("multi_agent", "optimize", "throughput", "orchestration"),
    "can bang workload": ("multi_agent", "optimize", "workload", "orchestration"),
    "nhat ky su kien": ("event", "stream", "jsonl", "sha256", "orchestration"),
    "dong su kien": ("event", "stream", "sha256", "orchestration"),
    "mat context": ("persistent", "planning", "markdown", "orchestration"),
    "ky uc qa": ("memory", "core", "recall", "archival", "orchestration"),
    "bo nho phan tang": ("memory", "core", "recall", "archival", "orchestration"),
    "tang core": ("memory", "core", "recall", "archival", "orchestration"),
    "yeu cau tho": ("meta_prompt", "prompting", "prompt", "template"),
    "mau dau ra": ("meta_prompt", "prompting", "schema", "prompt"),
    "toi uu prompt": ("mipro", "prompting", "compiler", "optimize"),
    "cua so ma nguon": ("aci", "window", "editing", "prompting"),
    "chinh dung mot doan": ("aci", "surgical_edit", "editing", "prompting"),
    "rut gon log": ("token", "context", "optimizer", "distill", "prompting"),
    "tiet kiem token": ("token", "context", "optimizer", "prompting"),
    "giu traceback": ("token", "context", "optimizer", "traceback", "prompting"),
    # 7 Local Hub Workflows
    "tai hien loi": ("debug", "reproduce", "triage", "traceback"),
    "sua toi thieu": ("debug", "minimal", "patch", "triage"),
    "quy trinh qa thu cong": ("manual", "workflow", "brd", "rtm", "rbt", "iso_29119"),
    "luong qa thu cong": ("manual", "workflow", "brd", "rtm", "rbt", "iso_29119"),
    "dot bien dac ta": ("manual", "spec_mutation", "brd", "rtm", "rbt"),
    "doi soat receipt": ("review", "receipt", "hmac", "verdict", "provenance"),
    "doi soat bien lai": ("review", "receipt", "hmac", "verdict", "provenance"),
    "bien lai red green": ("review", "receipt", "provenance"),
    "test that bai do": ("tdd", "red", "failing", "resilience"),
    "dua verdict": ("review", "verdict", "receipt", "provenance"),
    "verdict danh gia": ("review", "verdict", "provenance"),
    "dong cong viec": ("ship", "closure", "worktree", "adr", "cleanup"),
    "sau phe duyet": ("ship", "closure", "approved", "cleanup"),
    "thu don worktree": ("ship", "worktree", "cleanup", "closure"),
    "luu adr": ("ship", "adr", "archive", "closure"),
    "thuc thi tuan tu": ("solo", "sequential", "milestone", "from_plan"),
    "don tac tu": ("solo", "single_agent", "red", "green", "mutation"),
    "thay doi nhieu module": ("super_plan", "plan", "milestone", "blast_radius", "dag"),
    "chia milestone": ("super_plan", "plan", "milestone", "dag"),
    "trien khai song song": ("teamwork", "parallel", "worktree", "disjoint"),
    "worktree tach biet": ("teamwork", "parallel", "worktree", "disjoint"),
    # Computer Use, RAG/LLM, Observability/Chaos, GraphQL/gRPC, MCP, Formal, Humanize
    "trinh duyet truc tiep": ("cu_live", "computer_use", "browser", "desktop"),
    "dieu khien man hinh": ("cu_live", "computer_use", "browser", "desktop"),
    "bam nut tren man hinh": ("cu_live", "computer_use", "browser", "desktop"),
    "thao tac tren trinh duyet": ("cu_live", "computer_use", "browser", "desktop"),
    "ao giac": ("rag", "llm", "retrieval", "faithfulness", "eval"),
    "do trung thuc": ("rag", "llm", "retrieval", "faithfulness", "eval"),
    "truy xuat ngu canh": ("rag", "llm", "retrieval", "faithfulness", "eval"),
    "danh gia rag": ("rag", "llm", "retrieval", "faithfulness", "eval"),
    "danh gia llm": ("rag", "llm", "retrieval", "faithfulness", "eval"),
    "giam sat he thong": ("observability", "telemetry", "chaos", "alert", "recovery"),
    "canh bao su co": ("observability", "telemetry", "chaos", "alert", "recovery"),
    "thoi gian phuc hoi": ("observability", "telemetry", "chaos", "alert", "recovery"),
    "kiem thu hon loan": ("observability", "telemetry", "chaos", "alert", "recovery"),
    "dau vet phan tan": ("observability", "telemetry", "chaos", "alert", "recovery"),
    "lan truyen null": ("graphql", "grpc", "protobuf", "null", "schema"),
    "tuong thich protobuf": ("graphql", "grpc", "protobuf", "null", "schema"),
    "vuot thu muc": ("mcp", "jsonrpc", "stdio", "security", "traversal"),
    "may chu mcp": ("mcp", "jsonrpc", "stdio", "security", "traversal"),
    "cau noi mcp": ("mcp", "jsonrpc", "stdio", "security", "traversal"),
    "dieu kien tien de": ("formal", "contract", "invariant", "precondition", "postcondition"),
    "dieu kien hau de": ("formal", "contract", "invariant", "precondition", "postcondition"),
    "xac minh hinh thuc": ("formal", "contract", "invariant", "precondition", "postcondition"),
    "van phong ai": ("humanize", "slop", "lint", "prose"),
    "giong ai": ("humanize", "slop", "lint", "prose"),
    "loc van phong": ("humanize", "slop", "lint", "prose"),
    "van phong tu nhien": ("humanize", "slop", "lint", "prose"),
    "chong ai slop": ("humanize", "slop", "lint", "prose"),
}

PHRASE_LEXICON: Mapping[str, Tuple[str, ...]] = MappingProxyType(_RAW_PHRASE_LEXICON)
MAX_NGRAM_SIZE: int = max(len(k.split()) for k in _RAW_PHRASE_LEXICON)

# Pure Vietnamese multi-word signals used to detect unaccented Vietnamese prompts accurately
_UNACCENTED_VI_SIGNALS: frozenset[str] = frozenset(
    k for k in _RAW_PHRASE_LEXICON if k != "double click"
)

# Unambiguous Vietnamese folded words (excluding common English tokens) used to detect
# unaccented freeform Vietnamese prose when >= 2 markers co-occur.
_UNACCENTED_VI_MARKERS: frozenset[str] = frozenset({
    "khong", "duoc", "gium", "giup", "chinh", "nhieu", "nguoi", "muot", "giat",
    "chuyen", "kiem", "thiet", "khoa", "phien", "nhap", "thuc", "luong", "giao",
    "dich", "thanh", "toan", "nghen", "nguyen", "vuot", "quyen", "truoc", "chay",
    "sua", "lam", "phan", "doan", "cho", "viec", "thay", "tranh", "chua", "xong",
    "nhe", "nha", "vay", "hom", "gio", "hang", "chiu", "kho", "nhung", "cac",
    "cua", "nay", "cai", "loi", "sai", "treo", "cham", "qua", "tai", "sao",
    "cung", "luc", "don", "dep", "dien", "sach", "hon",
})

# English domain anchors that disambiguate mixed VI/EN prompts even if Vietnamese words are colloquial
_KNOWN_EN_DOMAIN_TOKENS: frozenset[str] = frozenset({
    "aci", "actor", "adr", "allure", "api", "appium", "archival", "ast",
    "auth", "authentication", "authorization", "autopsy", "aom", "axe",
    "backpressure", "baseline", "bats", "bdd", "brd", "browsergym", "cache",
    "cls", "concurrency", "concurrent", "contract", "cookie", "csv", "cwv",
    "cypress", "database", "dast", "db", "deadlock", "detox", "diff", "dod",
    "dom", "e2e", "endpoint", "excel", "file", "files", "flaky", "fuzz",
    "fuzzer", "gate", "gherkin", "graphify", "graphql", "groovy", "har",
    "heal", "healing", "http", "idempotent", "inp", "invariant", "jenkins",
    "jenkinsfile", "jmeter", "jmx", "jsonl", "jtl", "junit", "jwt", "k6",
    "katalon", "latency", "lcp", "lint", "linter", "load", "locator", "lock",
    "locust", "maestro", "mailbox", "matrix", "migration", "milestone", "mipro",
    "mock", "mongodb", "mutant", "mutation", "mutex", "mysql", "network",
    "newman", "oauth", "openapi", "owasp", "pact", "page", "payment", "pdf",
    "perf", "performance", "playwright", "pom", "postgres", "postgresql",
    "postman", "pytest", "quarantine", "queue", "race", "rbt", "rca", "receipt",
    "redis", "refactor", "refresh", "rollback", "rtm", "schema", "scoreboard",
    "screenshot", "security", "selector", "selenium", "session", "sha256",
    "shard", "sharding", "ship", "sla", "sleep", "solo", "som", "sqlite",
    "status", "stress", "stub", "swagger", "sync", "teamwork", "test", "thread",
    "throughput", "timeout", "token", "traceback", "transaction", "transpile",
    "transpiler", "ttfb", "utf", "verify", "wcag", "worktree", "xpath",
    "rag", "llm", "hallucination", "faithfulness", "otel", "opentelemetry",
    "telemetry", "chaos", "observability", "grpc", "protobuf", "mcp", "jsonrpc",
    "stdio", "i18n", "l10n", "cldr", "rtl", "rattle", "webhook", "iso8583",
    "humanize", "slop",
})

# English colloquial synonym expansions (kept narrow so pure English semantics never drift)
_EN_COLLOQUIAL_EXPANSIONS: Mapping[str, Tuple[str, ...]] = MappingProxyType({
    "double click": ("double", "double_click", "duplicate", "idempotent"),
    "page object": ("pom", "page", "locator"),
    "page class": ("pom", "page", "locator"),
    "screen object": ("mobile", "som", "appium", "screen"),
    "react native": ("mobile", "maestro", "detox"),
    "browsergym": ("web", "agent", "gym", "benchmark"),
    "adr": ("architecture", "decision", "design"),
    "jenkinsfile": ("jenkins", "pipeline", "ci"),
    "call graph": ("ast", "call_graph", "impact", "graphify"),
    "actor mailbox": ("actor", "swarm", "mailbox", "orchestration"),
    "sha 256": ("sha256", "event", "stream", "orchestration"),
    "jsonl": ("jsonl", "event", "stream", "orchestration"),
    "surgical edit": ("aci", "editing", "surgical_edit", "prompting"),
    "stack trace": ("debug", "traceback", "triage"),
    "red green mutation": ("solo", "red", "green", "mutation"),
    "few shot": ("mipro", "prompting", "compiler"),
    "p95": ("latency", "sla", "perf", "load"),
    "p99": ("latency", "sla", "perf", "load"),
    "lcp": ("lcp", "cwv", "perf", "vitals"),
    "inp": ("inp", "cwv", "perf", "vitals"),
    "cls": ("cls", "cwv", "perf", "vitals"),
    "ttfb": ("ttfb", "cwv", "perf", "vitals"),
    "web vitals": ("cwv", "perf", "vitals"),
    "end to end": ("e2e",),
    "root cause": ("rca", "autopsy"),
    "same time": (),
    "at once": ("concurrency", "concurrent", "parallel"),
    "charged twice": ("payment", "double", "duplicate", "idempotent", "race", "condition", "transaction"),
    "billed twice": ("payment", "double", "duplicate", "idempotent", "race", "condition", "transaction"),
    "submitted twice": ("double", "duplicate", "idempotent", "race", "condition"),
    "clicked twice": ("double", "double_click", "duplicate", "idempotent", "race", "condition"),
    "hit twice": ("double", "duplicate", "idempotent", "race", "condition"),
    "concurrent requests": ("concurrency", "concurrent", "race", "parallel"),
    "deadlocked": ("deadlock", "lock", "concurrency"),
    "locks up": ("deadlock", "lock", "timeout"),
    "freezes": ("deadlock", "lock", "timeout", "saturation"),
    "hangs": ("deadlock", "lock", "timeout"),
    "data race": ("race", "condition", "concurrency"),
    "logged out": ("session", "auth", "token", "refresh"),
    "kicked out": ("session", "auth", "token", "refresh"),
    "session expired": ("session", "auth", "token", "refresh"),
    "token expired": ("token", "refresh", "auth", "jwt"),
    "unauthorized access": ("authorization", "security", "permission", "owasp"),
    "privilege escalation": ("authorization", "security", "permission", "owasp"),
    "pass sometimes": ("flaky", "non_deterministic", "quarantine"),
    "fail randomly": ("flaky", "non_deterministic", "quarantine"),
    "fails intermittently": ("flaky", "non_deterministic", "quarantine"),
    "intermittent failure": ("flaky", "non_deterministic", "quarantine"),
    "not deterministic": ("flaky", "non_deterministic", "quarantine"),
    "element not found": ("locator", "self_healing", "dom", "aom"),
    "button not found": ("locator", "self_healing", "dom", "aom"),
    "broken selector": ("locator", "self_healing", "selector"),
    "broken locator": ("locator", "self_healing", "locator"),
    "slow down": ("slow", "latency", "performance"),
    "timing out": ("timeout", "latency", "performance"),
    "high load": ("load", "stress", "saturation", "performance"),
    "memory leak": ("memory", "leak", "performance"),
    "too slow": ("slow", "latency", "performance"),
    "mock server": ("mock", "intercept", "network", "stub"),
    "stub api": ("mock", "api", "stub", "network"),
    "schema mismatch": ("schema", "drift", "contract", "api"),
})

_VAGUE_EN_PHRASE_RE = re.compile(
    r"\b(?:(?:that|this|the)\s+(?:broken|messy|weird|glitched|buggy|old|whole|entire)?\s*(?:thing|part|stuff|piece|spot|glitch)|"
    r"something\s+(?:is\s+)?(?:broken|wrong|weird|off)|"
    r"keeps\s+(?:breaking|glitching|acting\s+weird)|"
    r"from\s+(?:yesterday|earlier|last\s+time)|"
    r"make\s+it\s+(?:smoother|better|work))\b",
    re.IGNORECASE,
)

# Layer 1 anti-homonym & context-guard patterns
_CONCURRENCY_MUTATION_GUARD_RE = re.compile(
    r"\b(?:thanh\s+toan|giao\s+dich|bam|click|clicked|submit|submitted|charge|charged|bill|billed|"
    r"tru\s+tien|mat\s+tien|tranh\s+chap|khoa|db|database|csdl|luong|thread|request|requests|"
    r"ghi|write|update|mutat|double|twice|dup|2\s+lan|hai\s+lan|race|deadlock)\b",
    re.IGNORECASE,
)
_NON_AUTH_TOKEN_CONTEXT_RE = re.compile(
    r"\b(?:crypto|coin|blockchain|nft|erc20|defi|wallet|llm|prompt|kv[\s_-]?cache|context\s+window|"
    r"design\s+token|css|bang\s+gia|gia\s+token|price|market|trading)\b",
    re.IGNORECASE,
)
_AUTH_TOKEN_CONTEXT_RE = re.compile(
    r"\b(?:auth|authentication|authorization|jwt|oauth|oauth2|bearer|session|login|refresh|cookie|sso|"
    r"xac\s+thuc|dang\s+nhap|phien)\b",
    re.IGNORECASE,
)
_MOBILE_UI_CONTEXT_RE = re.compile(
    r"\b(?:appium|ios|android|screen\s+object|lop\s+man\s+hinh|man\s+hinh\s+di\s+dong|maestro|detox|react\s+native|som)\b",
    re.IGNORECASE,
)
_AUTH_SESSION_STRONG_RE = re.compile(
    r"\b(?:cookie|jwt|token|storagestate|phien|vai\s+tro|oauth|oauth2|sso|bearer|rot\s+phien|het\s+han)\b",
    re.IGNORECASE,
)
_CWV_PERF_CONTEXT_RE = re.compile(
    r"\b(?:lcp|inp|cls|ttfb|web\s+vitals|cwv|mang\s+cham|toc\s+do\s+tai\s+trang|cdp)\b",
    re.IGNORECASE,
)
_API_MOCK_STRONG_RE = re.compile(
    r"\b(?:graphql|500|503|429|stub|route|endpoint|api)\b",
    re.IGNORECASE,
)
_DB_SEED_CONTEXT_RE = re.compile(
    r"\b(?:postgresql|postgres|mysql|sqlite|mongodb|database|csdl|ban\s+ghi|rollback|sql|nosql)\b",
    re.IGNORECASE,
)
_SYNTHETIC_DATA_CONTEXT_RE = re.compile(
    r"\b(?:du\s+lieu\s+gia|ngau\s+nhien|tong\s+hop|sat\s+bien|gia\s+tri\s+bien|ma\s+rieng|faker|synthetic)\b",
    re.IGNORECASE,
)
_FILE_REPORT_CONTEXT_RE = re.compile(
    r"\b(?:excel|xlsx|csv|pdf|tieu\s+de\s+cot|bang\s+tinh|bao\s+cao|tep|tai\s+ve)\b",
    re.IGNORECASE,
)
_SPEC_BRD_CONTEXT_RE = re.compile(
    r"\b(?:brd|user\s+story|user\s+stories|gherkin|dac\s+ta|dieu\s+khoan\s+mo\s+ho|tai\s+lieu\s+yeu\s+cau|acceptance\s+criteria)\b",
    re.IGNORECASE,
)
_DEBUG_HYPOTHESIS_CONTEXT_RE = re.compile(
    r"\b(?:gia\s+thuyet|truy\s+nguoc|nguyen\s+nhan|hypothesis|root\s+cause|rca|debug)\b",
    re.IGNORECASE,
)
_SOLO_EXEC_CONTEXT_RE = re.compile(
    r"\b(?:thuc\s+thi\s+tuan\s+tu|red\s+green\s+mutation|don\s+tac\s+tu|solo_runner|from\s+plan)\b",
    re.IGNORECASE,
)
_PLAN_CREATE_CONTEXT_RE = re.compile(
    r"\b(?:lap\s+ke\s+hoach|len\s+ke\s+hoach|tao\s+ke\s+hoach|blast\s+radius|chia\s+milestone|super\s+plan|verdict|doi\s+soat)\b",
    re.IGNORECASE,
)
_APP_FORM_NON_QA_RE = re.compile(
    r"\b(?:form|dang\s+ky|dau\s+vao|input\s+validation|signup|register)\b",
    re.IGNORECASE,
)
_TEARDOWN_CONTEXT_RE = re.compile(
    r"\b(?:test|tests|fixture|fixtures|seed|seeder|database|db|du\s+lieu|ban\s+ghi|sau\s+khi\s+test|aftereach|teardown)\b",
    re.IGNORECASE,
)
_QA_SIGNAL_RE = re.compile(
    r"\b(?:test|tests|testing|qa|fixture|fixtures|seed|seeder|synthetic|mock|playwright|cypress|"
    r"selenium|pytest|k6|jmeter|openapi|swagger|wcag|a11y|flaky|locator|mutation|verify_all|skill|"
    r"maestro|detox|appium|katalon|bats|pact|locust|gherkin|bdd|allure|junit|rbt|rtm|brd|browsergym|e2e|pom|som)\b",
    re.IGNORECASE,
)

# Declarative Ripple-Down Rules (RDR) replacing nested homonym if/elif branches
RDR_HOMONYM_RULES: Tuple[RDRExceptionRuleDTO, ...] = (
    RDRExceptionRuleDTO(
        ngram="cung luc",
        default_tokens=(),
        positive_context_pattern=_CONCURRENCY_MUTATION_GUARD_RE.pattern,
        negative_context_pattern=None,
        override_tokens=("concurrency", "concurrent", "race", "condition", "parallel"),
    ),
    RDRExceptionRuleDTO(
        ngram="same time",
        default_tokens=(),
        positive_context_pattern=_CONCURRENCY_MUTATION_GUARD_RE.pattern,
        negative_context_pattern=None,
        override_tokens=("concurrency", "concurrent", "race", "condition", "parallel"),
    ),
    RDRExceptionRuleDTO(
        ngram="don dep",
        default_tokens=(),
        positive_context_pattern=_TEARDOWN_CONTEXT_RE.pattern,
        negative_context_pattern=None,
        override_tokens=("teardown", "cleanup"),
    ),
    RDRExceptionRuleDTO(
        ngram="token",
        default_tokens=(),
        positive_context_pattern=_AUTH_TOKEN_CONTEXT_RE.pattern,
        negative_context_pattern=_NON_AUTH_TOKEN_CONTEXT_RE.pattern,
        override_tokens=("token",),
        conflict_tag="token_homonym_conflict",
    ),
    RDRExceptionRuleDTO(
        ngram="dang nhap",
        default_tokens=("login", "auth", "session"),
        positive_context_pattern=_MOBILE_UI_CONTEXT_RE.pattern,
        negative_context_pattern=_AUTH_SESSION_STRONG_RE.pattern,
        override_tokens=("login",),
    ),
    RDRExceptionRuleDTO(
        ngram="gia lap mang",
        default_tokens=("mock", "intercept", "network", "route", "stub"),
        positive_context_pattern=_CWV_PERF_CONTEXT_RE.pattern,
        negative_context_pattern=_API_MOCK_STRONG_RE.pattern,
        override_tokens=("network", "throttling", "perf", "cwv"),
    ),
    RDRExceptionRuleDTO(
        ngram="tao du lieu",
        default_tokens=("data",),
        positive_context_pattern=_DB_SEED_CONTEXT_RE.pattern,
        negative_context_pattern=_SYNTHETIC_DATA_CONTEXT_RE.pattern,
        override_tokens=("database", "db", "seed", "state"),
    ),
    RDRExceptionRuleDTO(
        ngram="du lieu",
        default_tokens=("data",),
        positive_context_pattern=_FILE_REPORT_CONTEXT_RE.pattern,
        negative_context_pattern=_SYNTHETIC_DATA_CONTEXT_RE.pattern,
        override_tokens=("tabular", "files", "report"),
    ),
    RDRExceptionRuleDTO(
        ngram="ra soat",
        default_tokens=("audit", "scan"),
        positive_context_pattern=_SPEC_BRD_CONTEXT_RE.pattern,
        negative_context_pattern=None,
        override_tokens=("review", "spec", "brd", "design"),
    ),
    RDRExceptionRuleDTO(
        ngram="kiem chung",
        default_tokens=("verification", "verify"),
        positive_context_pattern=_DEBUG_HYPOTHESIS_CONTEXT_RE.pattern,
        negative_context_pattern=None,
        override_tokens=("hypothesis", "debugging", "triage"),
    ),
    RDRExceptionRuleDTO(
        ngram="ke hoach",
        default_tokens=("plan", "roadmap", "design"),
        positive_context_pattern=_SOLO_EXEC_CONTEXT_RE.pattern,
        negative_context_pattern=_PLAN_CREATE_CONTEXT_RE.pattern,
        override_tokens=("solo", "milestone", "execution"),
    ),
)

_COMBINED_LEXICON: Dict[str, Tuple[str, ...]] = {
    **dict(_EN_COLLOQUIAL_EXPANSIONS),
    **_RAW_PHRASE_LEXICON,
}

# Common short English words that incidentally resemble valid Vietnamese CV/CVC syllables
_COMMON_EN_FUNCTION_WORDS: frozenset[str] = frozenset({
    "go", "to", "my", "in", "on", "at", "an", "am", "no", "so", "me", "be", "he", "we",
    "by", "or", "as", "do", "up", "it", "is", "of", "if", "the", "can", "run", "not",
    "now", "new", "old", "all", "any", "may", "get", "set", "let", "use", "try", "end",
    "and", "but", "cut", "put", "hot", "lot", "got", "big", "bug", "log", "tag", "tab",
    "web", "job", "hub", "add", "odd", "men", "ten", "sun", "fun", "man", "van", "ban",
    "pan", "win", "pin", "sin", "son", "ton", "one", "two", "hat", "cat", "bat", "rat",
    "mat", "sat", "fat", "pat", "map", "tap", "cap", "gap", "lap", "nap", "top", "pop",
    "cop", "hop", "cup", "tip", "dip", "hip", "lip", "rip", "sip", "zip", "bit", "hit",
    "sit", "fit", "kit", "pit", "lit", "wit", "bet", "met", "net", "pet", "wet", "yet",
    "home", "page", "name", "time", "file", "code", "line", "node", "mode", "role",
    "type", "item", "rule", "gate", "rate", "lock", "test", "fix", "check", "update",
    "year", "footer", "banner", "copyright", "typo", "constant", "part", "from",
})


def is_non_auth_token_context(text: str, _folded: Optional[str] = None) -> bool:
    """Returns True when 'token' is used in a non-auth context (e.g., crypto, pricing, LLM, CSS) without auth signals."""
    if not text and not _folded:
        return False
    folded = _folded if _folded is not None else strip_vietnamese_diacritics(text)
    if "token" not in folded:
        return False
    if "token" not in _FOLDED_WORD_RE.findall(folded):
        return False
    return bool(_NON_AUTH_TOKEN_CONTEXT_RE.search(folded) and not _AUTH_TOKEN_CONTEXT_RE.search(folded))


def build_clarification_questions(raw_text: str = "") -> Tuple[Dict[str, Any], ...]:
    """Builds structured domain-disambiguation MCQs when bilingual intent lacks technical anchors."""
    preview = (raw_text or "").strip()[:80]
    suffix = f" for '{preview}'" if preview else ""
    return (
        {
            "category": "context_clarification",
            "question": f"Which technical domain or layer is affected{suffix}?",
            "options": [
                "Backend concurrency, database locks, or payment/transaction state",
                "Web UI automation, flaky waits, or Page Object locators (Playwright/Selenium)",
                "API contract, OpenAPI schema, or network mocking",
                "Authentication, JWT/session refresh, or security audit",
                "Performance, load saturation, or latency SLA",
            ],
            "recommended": None,
            "resolved_by_invariant": False,
            "excluded_by_negation": [],
            "counter_arguments": {},
            "recommended_counter_argument": "",
        },
    )


@dataclass(frozen=True)
class NormalizedIntentDTO:
    """Immutable DTO representing a normalized bilingual user intent."""

    raw_text: str
    canonical_text: str
    canonical_tokens: Tuple[str, ...]
    slash_skill: Optional[str] = None
    has_vietnamese: bool = False
    matched_domain_tokens: Tuple[str, ...] = ()
    unmapped_vietnamese: bool = False
    unmapped_english: bool = False
    needs_clarification: bool = False
    clarifying_questions: Tuple[Dict[str, Any], ...] = ()
    ambiguous_context: bool = False
    context_conflicts: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, object]:
        return {
            "raw_text": self.raw_text,
            "canonical_text": self.canonical_text,
            "canonical_tokens": list(self.canonical_tokens),
            "slash_skill": self.slash_skill,
            "has_vietnamese": self.has_vietnamese,
            "matched_domain_tokens": list(self.matched_domain_tokens),
            "unmapped_vietnamese": self.unmapped_vietnamese,
            "unmapped_english": self.unmapped_english,
            "needs_clarification": self.needs_clarification,
            "clarifying_questions": list(self.clarifying_questions),
            "ambiguous_context": self.ambiguous_context,
            "context_conflicts": list(self.context_conflicts),
        }


_VI_FOLD_TRANS = str.maketrans({
    "à": "a", "á": "a", "ạ": "a", "ả": "a", "ã": "a",
    "â": "a", "ầ": "a", "ấ": "a", "ậ": "a", "ẩ": "a", "ẫ": "a",
    "ă": "a", "ằ": "a", "ắ": "a", "ặ": "a", "ẳ": "a", "ẵ": "a",
    "è": "e", "é": "e", "ẹ": "e", "ẻ": "e", "ẽ": "e",
    "ê": "e", "ề": "e", "ế": "e", "ệ": "e", "ể": "e", "ễ": "e",
    "ì": "i", "í": "i", "ị": "i", "ỉ": "i", "ĩ": "i",
    "ò": "o", "ó": "o", "ọ": "o", "ỏ": "o", "õ": "o",
    "ô": "o", "ồ": "o", "ố": "o", "ộ": "o", "ổ": "o", "ỗ": "o",
    "ơ": "o", "ờ": "o", "ớ": "o", "ợ": "o", "ở": "o", "ỡ": "o",
    "ù": "u", "ú": "u", "ụ": "u", "ủ": "u", "ũ": "u",
    "ư": "u", "ừ": "u", "ứ": "u", "ự": "u", "ử": "u", "ữ": "u",
    "ỳ": "y", "ý": "y", "ỵ": "y", "ỷ": "y", "ỹ": "y",
    "đ": "d",
    "À": "a", "Á": "a", "Ạ": "a", "Ả": "a", "Ã": "a",
    "Â": "a", "Ầ": "a", "Ấ": "a", "Ậ": "a", "Ẩ": "a", "Ẫ": "a",
    "Ă": "a", "Ằ": "a", "Ắ": "a", "Ặ": "a", "Ẳ": "a", "Ẵ": "a",
    "È": "e", "É": "e", "Ẹ": "e", "Ẻ": "e", "Ẽ": "e",
    "Ê": "e", "Ề": "e", "Ế": "e", "Ệ": "e", "Ể": "e", "Ễ": "e",
    "Ì": "i", "Í": "i", "Ị": "i", "Ỉ": "i", "Ĩ": "i",
    "Ò": "o", "Ó": "o", "Ọ": "o", "Ỏ": "o", "Õ": "o",
    "Ô": "o", "Ồ": "o", "Ố": "o", "Ộ": "o", "Ổ": "o", "Ỗ": "o",
    "Ơ": "o", "Ờ": "o", "Ớ": "o", "Ợ": "o", "Ở": "o", "Ỡ": "o",
    "Ù": "u", "Ú": "u", "Ụ": "u", "Ủ": "u", "Ũ": "u",
    "Ư": "u", "Ừ": "u", "Ứ": "u", "Ự": "u", "Ử": "u", "Ữ": "u",
    "Ỳ": "y", "Ý": "y", "Ỵ": "y", "Ỷ": "y", "Ỹ": "y",
    "Đ": "d",
})


def strip_vietnamese_diacritics(text: str) -> str:
    """Folds Vietnamese diacritics (including đ/Đ) into plain ASCII lowercase text in O(N)."""
    if not text:
        return ""
    folded = text.translate(_VI_FOLD_TRANS)
    if folded.isascii():
        return folded.lower()
    decomposed = unicodedata.normalize("NFD", folded)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return stripped.lower()


def extract_slash_skill(text: str) -> Optional[str]:
    """Extracts the first explicit /slash-skill invocation, ignoring URLs and Unix paths."""
    if not text:
        return None
    match = _SLASH_SKILL_RE.search(text)
    if not match:
        return None
    return match.group(1).lower()


def _has_unaccented_vi_signal(
    words: Sequence[str],
    folded: str,
    analysis: SyllabicAnalysisDTO,
    has_vi_negation: bool,
) -> bool:
    """Detects unaccented Vietnamese via negation, markers, lexicon signals, or phonotactics."""
    if has_vi_negation or analysis.had_telex_or_shorthand:
        return True
    if sum(1 for w in words if w in _UNACCENTED_VI_MARKERS) >= 2:
        return True
    padded = f" {' '.join(words)} "
    if any(f" {sig} " in padded for sig in _UNACCENTED_VI_SIGNALS):
        return True
    non_en_words = [
        w for w in words if w not in _COMMON_EN_FUNCTION_WORDS and w not in _KNOWN_EN_DOMAIN_TOKENS
    ]
    return bool(
        analysis.total_alpha_tokens >= 3
        and analysis.vi_syllable_ratio >= 0.70
        and len(non_en_words) >= 2
    )


def _compose_canonical_text_and_tokens(
    base_text: str,
    has_vi_negation: bool,
    neg_rewritten_folded: str,
    matched_en_tokens: Sequence[str],
) -> Tuple[str, Tuple[str, ...]]:
    """Builds canonical_text and deduplicated canonical_tokens cleanly (nesting <= 2)."""
    extra_parts: List[str] = []
    if has_vi_negation:
        extra_parts.append(neg_rewritten_folded)
    if matched_en_tokens:
        base_ascii_tokens = set(_TOKEN_RE.findall(base_text.lower()))
        new_tokens = [t for t in matched_en_tokens if t not in base_ascii_tokens]
        if new_tokens:
            extra_parts.append(" ".join(new_tokens))

    canonical_text = f"{base_text} {' '.join(extra_parts)}" if extra_parts else base_text
    tok_list: List[str] = []
    seen_tok: set[str] = set()
    for raw_tok in _TOKEN_RE.findall(canonical_text.lower()):
        if raw_tok not in seen_tok:
            seen_tok.add(raw_tok)
            tok_list.append(raw_tok)
    return canonical_text, tuple(tok_list)


@lru_cache(maxsize=256)
def _normalize_bilingual_intent_cached(text: str) -> NormalizedIntentDTO:
    """Cached pure-stdlib bilingual normalization pipeline (O(N), max nesting <= 3)."""
    bounded = text[:MAX_INPUT_CHARS]
    stripped = bounded.strip()
    if not stripped:
        return NormalizedIntentDTO(
            raw_text=text,
            canonical_text="",
            canonical_tokens=(),
            slash_skill=None,
            has_vietnamese=False,
        )

    slash_skill = extract_slash_skill(stripped)
    has_raw_diacritics = bool(_VIETNAMESE_DIACRITIC_RE.search(stripped))
    analysis = canonicalize_vietnamese_orthography(
        stripped,
        restore_diacritics=False,
        expand_guarded_telex=not has_raw_diacritics,
    )
    canonical_input = analysis.canonical_nfc_text or stripped
    has_diacritics = has_raw_diacritics or bool(_VIETNAMESE_DIACRITIC_RE.search(canonical_input))
    folded = strip_vietnamese_diacritics(canonical_input)

    neg_rewritten_folded = _VI_NEGATION_RE.sub("without", folded)
    has_vi_negation = neg_rewritten_folded != folded
    words = _FOLDED_WORD_RE.findall(folded)

    matched_en_tokens, rdr_conflicts = resolve_longest_match_rdr(
        words=words,
        folded_text=folded,
        lexicon=_COMBINED_LEXICON,
        rdr_rules=RDR_HOMONYM_RULES,
        max_ngram=MAX_NGRAM_SIZE,
    )

    has_unaccented_vi = _has_unaccented_vi_signal(words, folded, analysis, has_vi_negation)
    has_vietnamese = has_diacritics or has_unaccented_vi

    canonical_text, tok_tuple = _compose_canonical_text_and_tokens(
        canonical_input, has_vi_negation, neg_rewritten_folded, matched_en_tokens
    )

    conflicts: List[str] = list(rdr_conflicts)
    if (
        _APP_FORM_NON_QA_RE.search(folded)
        and not _QA_SIGNAL_RE.search(folded)
        and slash_skill is None
        and "app_validation_vs_qa_data" not in conflicts
    ):
        conflicts.append("app_validation_vs_qa_data")

    matched_domain_set = set(matched_en_tokens) | (set(tok_tuple) & _KNOWN_EN_DOMAIN_TOKENS)
    if "token" in matched_domain_set and is_non_auth_token_context(canonical_input, _folded=folded):
        matched_domain_set.discard("token")
    matched_domain_tokens = tuple(t for t in tok_tuple if t in matched_domain_set)

    unmapped_vietnamese = bool(
        has_vietnamese and not matched_domain_tokens and slash_skill is None and len(words) >= 2
    )
    unmapped_english = bool(
        not has_vietnamese
        and not matched_domain_tokens
        and slash_skill is None
        and len(words) >= 3
        and _VAGUE_EN_PHRASE_RE.search(canonical_input)
    )
    needs_clarification = unmapped_vietnamese or unmapped_english
    clarifying_questions = build_clarification_questions(stripped) if needs_clarification else ()

    return NormalizedIntentDTO(
        raw_text=text,
        canonical_text=canonical_text,
        canonical_tokens=tok_tuple,
        slash_skill=slash_skill,
        has_vietnamese=has_vietnamese,
        matched_domain_tokens=matched_domain_tokens,
        unmapped_vietnamese=unmapped_vietnamese,
        unmapped_english=unmapped_english,
        needs_clarification=needs_clarification,
        clarifying_questions=clarifying_questions,
        ambiguous_context=bool(conflicts),
        context_conflicts=tuple(conflicts),
    )


def normalize_bilingual_intent(text: str) -> NormalizedIntentDTO:
    """Maps Vietnamese & colloquial QA phrases into canonical English technical tokens in O(N) time with 0 LLM tokens."""
    if not isinstance(text, str):
        return NormalizedIntentDTO(
            raw_text="",
            canonical_text="",
            canonical_tokens=(),
            slash_skill=None,
            has_vietnamese=False,
        )
    return _normalize_bilingual_intent_cached(text)


def normalize_bilingual_text(text: str) -> str:
    """Convenience helper returning canonical_text for a prompt."""
    return normalize_bilingual_intent(text).canonical_text


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Zero-Token Bilingual (VI/EN) Technical Intent Normalizer"
    )
    parser.add_argument("--text", type=str, required=True, help="Raw user prompt text to normalize")
    parser.add_argument("--json", action="store_true", help="Output JSON DTO")
    args = parser.parse_args(argv)

    dto = normalize_bilingual_intent(args.text)
    if args.json:
        print(json.dumps(dto.to_dict(), indent=2, ensure_ascii=False))
    else:
        print(f"Has Vietnamese : {dto.has_vietnamese}")
        print(f"Slash Skill    : {dto.slash_skill}")
        print(f"Canonical Text : {dto.canonical_text}")
        print(f"Tokens ({len(dto.canonical_tokens)}): {', '.join(dto.canonical_tokens)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
