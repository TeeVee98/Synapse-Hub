#!/usr/bin/env python3
# SPDX-FileCopyrightText: © 2026 Thế Vị (@TeeVee98) <https://github.com/TeeVee98/Synapse-Hub>
# SPDX-License-Identifier: MIT

"""
Universal Local Semantic Memory Cache & Self-Healing Resolver
-------------------------------------------------------------
Provides 100% Offline, Zero-Token diagnostic resolution for known test failures.
Stores repair recommendations in project-local SQLite (.synapse/cache.db).
When identical failures occur, returns pre-tested patches with 0 LLM Tokens.

Features:
1. Positive Memory Cache (healing_cache): Pre-tested, verified code patches.
2. Negative Memory Cache (failed_fixes): Blacklist tracking incorrect patches,
   preventing AI Agents from falling into Blind Retry Loops.
"""
from __future__ import annotations

import os
import io
import sys

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:
    import tools  # noqa: F401
except ImportError:
    pass


import sys
import os
import sqlite3
import json
import argparse
import re
import math
import time
import functools
from collections import Counter
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable, Literal, TypeVar, cast, Dict

if TYPE_CHECKING:
    from tools.context.transcript_benchmark import DiscoveryLearningDTO

from tools.core import repair_memory

_F = TypeVar("_F", bound=Callable[..., Any])

# Enforce UTF-8 stdout encoding for Windows console compatibility
if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

def _find_project_root() -> Any:
    """Respect an explicit project boundary, otherwise discover it from the working directory."""
    explicit = os.environ.get("SYNAPSE_PROJECT_ROOT", "").strip()
    if explicit:
        return os.path.abspath(explicit)
    curr = os.path.abspath(os.getcwd())
    start = curr
    while True:
        if any(os.path.exists(os.path.join(curr, m)) for m in ("package.json", "PROJECT_AI_GUIDE.md", ".git", "pyproject.toml")):
            return curr
        parent = os.path.dirname(curr)
        if parent == curr:
            break
        curr = parent
    return start


GLOBAL_DIR = os.path.expanduser("~/.agent_memory")
GLOBAL_DB = os.path.join(GLOBAL_DIR, "global_cache.db")
LOCAL_DIR = os.path.join(_find_project_root(), ".synapse")
LOCAL_DB = os.path.join(LOCAL_DIR, "cache.db")


def resolve_db_path(use_local: bool=False) -> Any:
    """
    Returns the SQLite database path.
    Defaults to project-local store (.synapse/cache.db) to prevent cross-project NDA/IP leakage.
    Global memory (~/.agent_memory/global_cache.db) is only used when SYNAPSE_GLOBAL_CACHE=1
    or when explicit use_local=False is called with SYNAPSE_GLOBAL_CACHE enabled.
    Zero filesystem mutation on module import: directories are lazy-created upon connection.
    """
    if os.environ.get("SYNAPSE_CACHE_DB"):
        return os.environ.get("SYNAPSE_CACHE_DB")
    if os.environ.get("SYNAPSE_GLOBAL_CACHE", "").lower() in ("1", "true", "yes") and not use_local:
        return GLOBAL_DB
    return LOCAL_DB


DB_FILE = resolve_db_path()

SECRET_PATTERNS = [
    (re.compile(r'(?i)(api[_-]?key|secret|token|password|auth|passwd|credential)[\s:=]+["\']?([a-zA-Z0-9_\-\.]{8,})["\']?'), r'\1="[REDACTED]"'),
    (re.compile(r'-----BEGIN[ A-Z_-]+PRIVATE KEY-----[\s\S]+?-----END[ A-Z_-]+PRIVATE KEY-----'), '[REDACTED_PRIVATE_KEY]'),
    (re.compile(r'https?://([^:]+):([^@]+)@'), r'https://\1:[REDACTED]@'),
    (re.compile(r'Bearer\s+[a-zA-Z0-9_\-\.]{15,}'), 'Bearer [REDACTED_TOKEN]'),
]


def sanitize_text(text: Any) -> Any:
    """Redacts passwords, API tokens, and private keys before persisting to SQLite memory."""
    if not text or not isinstance(text, str):
        return text or ""
    sanitized = text
    for pattern, repl in SECRET_PATTERNS:
        sanitized = pattern.sub(repl, sanitized)
    return sanitized


def djb2_hash(s: str) -> str:
    """Computes a 32-bit unsigned DJB2 hash formatted as an 8-char hex string."""
    h = 5381
    for byte in s.encode('utf-8', errors='ignore'):
        h = (((h << 5) + h) + byte) & 0xFFFFFFFF
    return f"{h:08x}"


def compute_error_fingerprint(error_type: str, error_msg: str, stack_anchor: str = "") -> str:
    """
    Computes a deterministic, normalized fingerprint hash for an error (Boost B5).
    Strips volatile elements (timestamps, hex addresses, line numbers, durations) so semantically
    identical errors across test runs produce the identical deterministic DJB2 fingerprint.
    """
    norm_type = (error_type or "").strip().lower()
    msg = error_msg or ""
    # Strip hex memory addresses
    msg = re.sub(r'0x[0-9a-fA-F]+', '0xADDR', msg)
    # Strip ISO/standard timestamps (with or without date)
    msg = re.sub(r'\b\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?\b', 'TIMESTAMP', msg)
    msg = re.sub(r'\b\d{2}:\d{2}:\d{2}(?:\.\d+)?\b', 'TIMESTAMP', msg)
    # Strip execution durations like 3000ms or 2.5s
    msg = re.sub(r'\b\d+(?:\.\d+)?(?:ms|s)\b', 'DUR', msg)
    # Strip variable line numbers in filenames like "file.py:123" or "line 42"
    msg = re.sub(r':\d+\b', ':LINE', msg)
    msg = re.sub(r'\bline \d+\b', 'line LINE', msg, flags=re.IGNORECASE)
    # Collapse whitespace
    msg = re.sub(r'\s+', ' ', msg).strip()[:200]

    anchor = (stack_anchor or "").strip().lower().replace('\\', '/')
    if anchor:
        anchor = re.sub(r':\d+\b', ':LINE', anchor)
        anchor = re.sub(r'\bline \d+\b', 'line LINE', anchor, flags=re.IGNORECASE)
        raw = f"{norm_type}:{msg}@{anchor}"
    else:
        raw = f"{norm_type}:{msg}"
    return f"fp_{djb2_hash(raw)}"


def group_errors_by_fingerprint(error_list: list[Any], repeat_threshold: int = 3) -> dict[str, Any]:
    """
    Groups error events by fingerprint and detects repeated errors (exceeding repeat_threshold).
    """
    grouped: Dict[Any, Any] = {}
    for item in error_list:
        err_type = item.get("error_type") or item.get("type") or "UnknownError"
        err_msg = item.get("error_message") or item.get("message") or item.get("symptom") or ""
        anchor = item.get("stack_anchor") or item.get("file") or ""
        fp = compute_error_fingerprint(err_type, err_msg, anchor)
        if fp not in grouped:
            grouped[fp] = {
                "fingerprint": fp,
                "count": 0,
                "is_repeated": False,
                "error_type": err_type,
                "sample_message": err_msg,
                "items": []
            }
        grouped[fp]["count"] += 1
        if grouped[fp]["count"] >= repeat_threshold:
            grouped[fp]["is_repeated"] = True
        grouped[fp]["items"].append(item)
    return grouped


SEED_SOLUTIONS = [
    {
        "error_signature": "ElementClickInterceptedException",
        "module_name": "GLOBAL",
        "symptom": "Modal backdrop or PrimeNG overlay (.p-component-overlay) blocks button click.",
        "root_cause": "Angular PrimeNG animation fade-out latency.",
        "groovy_patch": "waitForElementNotVisible(By.cssSelector(\".p-component-overlay, .modal-backdrop\"), 5);\nfindElement(by).click();"
    },
    {
        "error_signature": "Save_Button_Disabled",
        "module_name": "GLOBAL",
        "symptom": "Save button [ Submit ] remains dimmed/disabled.",
        "root_cause": "Angular Reactive Form missing synthetic input/change event or required field empty.",
        "groovy_patch": "WebElement el = findElement(By.cssSelector(\"input[formcontrolname='code']\"));\njsSetInput(el, uniqueCode);"
    },
    {
        "error_signature": "StaleElementReferenceException",
        "module_name": "GLOBAL",
        "symptom": "Element is not attached to the DOM.",
        "root_cause": "Angular re-rendered DOM node after async API response.",
        "groovy_patch": "for (int i = 0; i < 3; i++) {\n    try {\n        waitForElementVisible(by, 5);\n        findElement(by).click();\n        break;\n    } catch (StaleElementReferenceException e) {\n        waitForPageLoaded(5);\n    }\n}"
    },
    {
        "error_signature": "Duplicate_Code_Error",
        "module_name": "GLOBAL",
        "symptom": "Toast alert: 'Code already exists' or 'Data already exists'.",
        "root_cause": "Hardcoded or non-unique test identifier collided with existing record.",
        "groovy_patch": "String code = BasePage.uniqueCode(\"AUTO_\");"
    },
    {
        "error_signature": "PrimeNG_Dropdown_Empty",
        "module_name": "GLOBAL",
        "symptom": "Dropdown item not clicked or panel not visible.",
        "root_cause": "Overlay panel (.p-dropdown-panel) has not rendered when click dispatched.",
        "groovy_patch": "waitForElementVisible(By.cssSelector(\".p-dropdown-panel\"), 5);\nfindElement(By.xpath(\"//li[contains(., '\" + text + \"')]\")).click();"
    },
    {
        "error_signature": "BlockUI_TimeoutException",
        "module_name": "GLOBAL",
        "symptom": "Timeout waiting for table or form interaction.",
        "root_cause": "PrimeNG loading mask (.p-blockui, .p-progress-spinner) still active.",
        "groovy_patch": "waitForElementNotVisible(By.cssSelector(\".p-blockui, .p-progress-spinner\"), 10);"
    }
]

SEED_LESSONS_LEARNED = [
    {
        "page_context": "Checkout / Payment",
        "error_signature": "ElementClickInterceptedException",
        "root_cause": "Debounce 300ms hoặc PrimeNG overlay (.p-component-overlay) đang mờ dần.",
        "failed_attempt": "findElement(By.id('confirm-btn')).click();",
        "successful_fix": "waitForElementNotVisible('.p-component-overlay', 5); jsClick(btn);",
        "lesson_summary": "Tại Checkout/Payment, button Confirm bị debounce hoặc overlay animation; không click trực tiếp mà phải đợi overlay biến mất hoặc dùng clickJS/clickSafe."
    },
    {
        "page_context": "Auth / Reactive Forms",
        "error_signature": "Save_Button_Disabled / FormInvalid",
        "root_cause": "Angular Reactive Form không nhận native DOM value do thiếu Zone.js synthetic input event.",
        "failed_attempt": "input.sendKeys(uniqueCode); submitBtn.click();",
        "successful_fix": "jsSetInput(input, uniqueCode); qa.audit();",
        "lesson_summary": "Tại các form Angular/React, sendKeys chay không trigger validity; bắt buộc dispatch synthetic input/change event hoặc dùng qa.audit."
    },
    {
        "page_context": "Data Mining / Async Table",
        "error_signature": "StaleElementReferenceException",
        "root_cause": "Bảng dữ liệu re-render DOM node sau khi nhận API response bất đồng bộ.",
        "failed_attempt": "tableRows.get(0).click();",
        "successful_fix": "waitForElementNotVisible('.p-blockui, .p-progress-spinner', 10); retryClick(row);",
        "lesson_summary": "Tại bảng dữ liệu async, tuyệt đối không click row ngay lập tức; phải đợi BlockUI/Spinner biến mất hoàn toàn để tránh Stale Element."
    }
]

SEED_FAILED_FIXES = [
    {
        "error_signature": "StaleElementReferenceException",
        "attempted_patch": "Thread.sleep(3000); findElement(by).click();",
        "failure_reason": "Causes pipeline flakiness; fails whenever network lag or server response exceeds static sleep duration.",
        "agent_role": "pom-crafter"
    },
    {
        "error_signature": "ElementClickInterceptedException",
        "attempted_patch": "new Actions(driver).moveToElement(el).click().perform();",
        "failure_reason": "Still blocked by modal backdrop because backdrop element sits physically above target element in z-index.",
        "agent_role": "failure-analyst"
    },
    {
        "error_signature": "Save_Button_Disabled",
        "attempted_patch": "el.sendKeys(uniqueCode);",
        "failure_reason": "Standard Selenium sendKeys does not fire Angular Zone.js synthetic input/change events, leaving formControl invalid.",
        "agent_role": "pom-crafter"
    }
]


def retry_on_locked(max_retries: int = 5, initial_delay: float = 0.05, backoff: float = 2.0) -> Callable[[_F], _F]:
    """Decorator to retry SQLite operations if database is locked or busy."""
    def decorator(func: _F) -> _F:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            delay = initial_delay
            last_err = None
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except sqlite3.OperationalError as e:
                    last_err = e
                    err_msg = str(e).lower()
                    if "locked" in err_msg or "busy" in err_msg:
                        time.sleep(delay)  # synapse-ignore: HARD_DELAY_ANTI_PATTERN
                        delay *= backoff
                    else:
                        raise
            if last_err:
                raise last_err
        return cast(_F, wrapper)
    return decorator


class ManagedConnection(sqlite3.Connection):
    """Resilient SQLite connection that automatically commits/rollbacks and closes on context exit."""
    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> Literal[False]:
        try:
            super().__exit__(exc_type, exc_val, exc_tb)
        finally:
            self.close()
        return False


def get_db(db_path: Any=None, timeout: float=30.0) -> Any:
    """Returns a resilient SQLite connection configured with WAL mode, busy timeout, and auto-close."""
    target = db_path or resolve_db_path()
    parent_dir = os.path.dirname(os.path.abspath(target))
    if parent_dir and not os.path.exists(parent_dir):
        os.makedirs(parent_dir, exist_ok=True)
    conn = sqlite3.connect(target, timeout=timeout, factory=ManagedConnection)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=30000;")
    except sqlite3.Error as e:
        sys.stderr.write(f"Notice: SQLite PRAGMA configuration skipped: {e}\n")
    return conn


def _create_telemetry_table(cursor: sqlite3.Cursor) -> None:
    # 4. Flaky Test Historical Telemetry & Quarantine Matrix
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS test_telemetry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            test_id TEXT NOT NULL,
            run_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            status TEXT NOT NULL,
            is_retry INTEGER DEFAULT 0,
            duration_ms REAL DEFAULT 0.0,
            error_signature TEXT DEFAULT '',
            context TEXT DEFAULT ''
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_telemetry_test_id ON test_telemetry (test_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_telemetry_timestamp ON test_telemetry (run_timestamp)")


@retry_on_locked()
def init_db(seed: bool=True, target_db: Any=None) -> None:
    current_db = target_db or DB_FILE
    with get_db(current_db) as conn:
        cursor = conn.cursor()
        repair_memory.initialize(conn)
        # 1. Positive Memory Table (Verified Working Patches)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS healing_cache (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                error_signature TEXT NOT NULL,
                module_name TEXT DEFAULT 'GLOBAL',
                symptom TEXT,
                root_cause TEXT,
                code_patch TEXT DEFAULT '',
                groovy_patch TEXT NOT NULL,
                hit_count INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(error_signature, module_name)
            )
        """)
        try:
            cursor.execute("ALTER TABLE healing_cache ADD COLUMN code_patch TEXT DEFAULT ''")
        except sqlite3.OperationalError as _err:
            import logging
            logging.getLogger("cache_resolver").debug("code_patch column already exists: %s", _err)

        # 2. Negative Memory Table (Blacklist of Failed Fix Attempts)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS failed_fixes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                error_signature TEXT NOT NULL,
                attempted_patch TEXT NOT NULL,
                failure_reason TEXT NOT NULL,
                agent_role TEXT DEFAULT 'pom-crafter',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 3. Episodic Reflexion Table (Historical Lessons Learned)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS lessons_learned (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                page_context TEXT DEFAULT 'GLOBAL',
                error_signature TEXT NOT NULL,
                root_cause TEXT,
                failed_attempt TEXT,
                successful_fix TEXT,
                lesson_summary TEXT NOT NULL,
                hit_count INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        _create_telemetry_table(cursor)
        conn.commit()

        # Migrate existing solutions from local DB if initializing global DB for the first time
        if current_db == GLOBAL_DB and os.path.exists(LOCAL_DB):
            try:
                with get_db(LOCAL_DB) as local_conn:
                    rows = local_conn.execute("SELECT * FROM healing_cache").fetchall()
                    for r in rows:
                        cursor.execute("""
                            INSERT OR IGNORE INTO healing_cache
                            (error_signature, module_name, symptom, root_cause, groovy_patch, hit_count)
                            VALUES (?, ?, ?, ?, ?, ?)
                        """, (r["error_signature"], r["module_name"], r["symptom"], r["root_cause"], r["groovy_patch"], r["hit_count"]))
                    conn.commit()
            except (sqlite3.Error, OSError) as e:
                sys.stderr.write(f"Notice: Local cache migration skipped: {e}\n")

        if seed:
            for s in SEED_SOLUTIONS:
                cursor.execute("""
                    INSERT OR IGNORE INTO healing_cache
                    (error_signature, module_name, symptom, root_cause, groovy_patch)
                    VALUES (?, ?, ?, ?, ?)
                """, (s["error_signature"], s["module_name"], s["symptom"], s["root_cause"], s["groovy_patch"]))

            for f in SEED_FAILED_FIXES:
                cursor.execute("""
                    SELECT COUNT(*) as cnt FROM failed_fixes
                    WHERE error_signature = ? AND attempted_patch = ?
                """, (f["error_signature"], f["attempted_patch"]))
                if cursor.fetchone()["cnt"] == 0:
                    cursor.execute("""
                        INSERT INTO failed_fixes (error_signature, attempted_patch, failure_reason, agent_role)
                        VALUES (?, ?, ?, ?)
                    """, (f["error_signature"], f["attempted_patch"], f["failure_reason"], f["agent_role"]))

            for les in SEED_LESSONS_LEARNED:
                cursor.execute("""
                    SELECT COUNT(*) as cnt FROM lessons_learned
                    WHERE error_signature = ? AND page_context = ?
                """, (les["error_signature"], les["page_context"]))
                if cursor.fetchone()["cnt"] == 0:
                    cursor.execute("""
                        INSERT INTO lessons_learned
                        (page_context, error_signature, root_cause, failed_attempt, successful_fix, lesson_summary)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (les["page_context"], les["error_signature"], les["root_cause"], les["failed_attempt"], les["successful_fix"], les["lesson_summary"]))
            conn.commit()


# Stop-words list filtering generic stacktrace, code runtime & English grammar noise
STOP_WORDS = {
    # English stop words
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can", "cannot", "could", "couldn't",
    "did", "didn't", "do", "does", "doesn't", "doing", "don't", "down", "during",
    "each", "few", "for", "from", "further", "had", "hadn't", "has", "hasn't",
    "have", "haven't", "having", "he", "her", "here", "hers", "herself", "him",
    "himself", "his", "how", "i", "if", "in", "into", "is", "isn't", "it", "it's",
    "its", "itself", "let's", "me", "more", "most", "mustn't", "my", "myself",
    "no", "nor", "not", "of", "off", "on", "once", "only", "or", "other", "ought",
    "our", "ours", "ourselves", "out", "over", "own", "same", "shan't", "she",
    "should", "shouldn't", "so", "some", "such", "than", "that", "that's", "the",
    "their", "theirs", "them", "themselves", "then", "there", "there's", "these",
    "they", "they'd", "they'll", "they're", "they've", "this", "those", "through",
    "to", "too", "under", "until", "up", "very", "was", "wasn't", "we", "we'd",
    "we'll", "we're", "we've", "were", "weren't", "what", "what's", "when", "where",
    "which", "while", "who", "whom", "why", "with", "won't", "would", "wouldn't",
    "you", "you'd", "you'll", "you're", "you've", "your", "yours", "yourself",

    # Java / Groovy / Selenium / Katalon Stacktrace & Runtime Boilerplate Noise
    "org", "com", "net", "io", "java", "lang", "util", "reflect", "sun", "native",
    "impl", "accessor", "unknown", "source", "line", "method", "thread", "run",
    "call", "invoke", "invoker", "kms", "katalon", "core", "webui", "keyword",
    "builtin", "driver", "webdriver", "remote", "http", "internal", "client",
    "server", "session", "step", "tc", "test", "tests", "case", "suite", "runner",
    "element", "elements", "locator", "find", "finding", "found", "selenium",
    "openqa", "chrome", "firefox", "edge", "safari", "webkit",

    # Generic Error Noise (present in almost all failure traces)
    "exception", "error", "failed", "failure", "caused", "cause", "trace",
    "stacktrace", "message", "warning", "info", "debug", "null", "object"
}


def tokenize(text: Any) -> Any:
    """
    Extracts tokens with CamelCase decomposition and Stop-words stripping.
    Preserves specific domain identifiers while eliminating generic stacktrace noise.
    """
    if not text:
        return []
    words = re.findall(r'[a-zA-Z0-9_\-]+', text)
    tokens = []
    for w in words:
        w_lower = w.lower().strip("-_")
        # Filter Katalon / Framework built-in keyword class noise (e.g. ClickKeyword, SetTextKeyword)
        if w_lower.endswith("keyword"):
            continue
        if len(w_lower) >= 2 and w_lower not in STOP_WORDS:
            tokens.append(w_lower)
        # Split CamelCase: "ElementClickIntercepted" -> "click", "intercepted"
        camel_parts = re.findall(r'[A-Z]?[a-z]+|[A-Z]+(?=[A-Z][a-z]|\d|\W|$)|\d+', w)
        if len(camel_parts) > 1:
            for cp in camel_parts:
                cp_lower = cp.lower().strip("-_")
                if len(cp_lower) >= 2 and cp_lower not in STOP_WORDS and not cp_lower.endswith("keyword"):
                    tokens.append(cp_lower)
    return tokens


def compute_tfidf_similarities(query: Any, documents: Any) -> Any:
    """
    Computes TF-IDF weighted cosine similarity between a query and a candidate document corpus.
    Applies inverse document frequency to dampen frequent boilerplate words and amplify
    rare diagnostic markers (e.g. 'stale', 'intercepted', 'ng-invalid').
    """
    query_tokens = tokenize(query)
    if not query_tokens or not documents:
        return [0.0] * len(documents)

    doc_tokens_list = [tokenize(doc) for doc in documents]
    all_docs = [query_tokens] + doc_tokens_list
    total_docs = len(all_docs)

    # Document Frequency across the combined corpus
    df: Counter[str] = Counter()
    for doc in all_docs:
        for token in set(doc):
            df[token] += 1

    # Smoothed IDF: ln(1 + N / (1 + df)) + 1
    idf = {t: math.log(1.0 + total_docs / (1.0 + freq)) + 1.0 for t, freq in df.items()}

    def get_tfidf_vec(tokens: Any) -> Any:
        tf = Counter(tokens)
        vec = {}
        for t, count in tf.items():
            vec[t] = (1.0 + math.log(count)) * idf.get(t, 1.0)
        return vec

    def norm(vec: Any) -> Any:
        return math.sqrt(sum(val ** 2 for val in vec.values()))

    query_vec = get_tfidf_vec(query_tokens)
    query_norm = norm(query_vec)
    if not query_norm:
        return [0.0] * len(documents)

    scores = []
    for doc_tokens in doc_tokens_list:
        if not doc_tokens:
            scores.append(0.0)
            continue
        doc_vec = get_tfidf_vec(doc_tokens)
        doc_norm = norm(doc_vec)
        if not doc_norm:
            scores.append(0.0)
            continue
        dot = sum(query_vec[t] * doc_vec[t] for t in set(query_vec.keys()) & set(doc_vec.keys()))
        scores.append(float(dot) / (query_norm * doc_norm))

    return scores


def compute_cosine_similarity(text1: Any, text2: Any) -> Any:
    """
    Computes tokenized Cosine Similarity between two texts with stop-words filtration.
    """
    tokens1 = tokenize(text1)
    tokens2 = tokenize(text2)
    if not tokens1 or not tokens2:
        return 0.0
    vec1 = Counter(tokens1)
    vec2 = Counter(tokens2)
    intersection = set(vec1.keys()) & set(vec2.keys())
    if not intersection:
        return 0.0
    numerator = sum([vec1[x] * vec2[x] for x in intersection])
    sum1 = sum([val**2 for val in vec1.values()])
    sum2 = sum([val**2 for val in vec2.values()])
    denominator = math.sqrt(sum1) * math.sqrt(sum2)
    if not denominator:
        return 0.0
    return float(numerator) / denominator


def get_failed_fixes(error_signature: Any) -> Any:
    """Retrieves all previously recorded failed fix attempts for this error signature."""
    init_db(seed=True)
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM failed_fixes
            WHERE error_signature = ? OR error_signature LIKE ?
            ORDER BY created_at DESC
        """, (error_signature, f"%{error_signature}%"))
        return [dict(r) for r in cursor.fetchall()]


@retry_on_locked()
def record_failed_fix(error_signature: Any, attempted_patch: Any, failure_reason: Any, agent_role: str="pom-crafter") -> Any:
    """Records a failed bug fix attempt into negative memory so AI agents will never repeat it."""
    error_signature = sanitize_text(error_signature)
    attempted_patch = sanitize_text(attempted_patch)
    failure_reason = sanitize_text(failure_reason)
    init_db(seed=True)
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO failed_fixes (error_signature, attempted_patch, failure_reason, agent_role)
            VALUES (?, ?, ?, ?)
        """, (error_signature, attempted_patch, failure_reason, agent_role))
        conn.commit()
        return True


@retry_on_locked()
def record_outcome(error_signature: str, module_name: str, patch: str, outcome: str,
                   run_id: str, *, verified: bool = False) -> bool:
    """Record a repair result in the local project only. A lookup is never an outcome."""
    repair_memory.validate(error_signature, module_name, patch, outcome, run_id)
    if sanitize_text(patch) != patch:
        raise ValueError("Refusing sensitive repair text")
    if not repair_memory.enabled():
        return False
    init_db(seed=False, target_db=LOCAL_DB)
    with get_db(LOCAL_DB) as conn:
        return repair_memory.record(conn, error_signature, module_name, patch, outcome, run_id, verified)


def _legacy_match(conn: sqlite3.Connection, error: str, module: str, threshold: float,
                  blocked: set[str]) -> tuple[sqlite3.Row, str, float] | None:
    """Preserve exact, shared, substring and semantic match priority after negative filtering."""
    rows = conn.execute("""
        SELECT * FROM healing_cache WHERE module_name IN (?, 'GLOBAL')
        ORDER BY CASE WHEN module_name=? THEN 0 ELSE 1 END, id
    """, (module, module)).fetchall()
    denied_pairs = {(r[0], r[1].strip()) for r in conn.execute(
        "SELECT error_signature, attempted_patch FROM failed_fixes"
    )}
    eligible = []
    for row in rows:
        patch = (row["code_patch"] or row["groovy_patch"]).strip()
        if patch and patch not in blocked and (row["error_signature"], patch) not in denied_pairs:
            eligible.append(row)
    for row in eligible:
        if row["error_signature"] == error:
            return row, "EXACT_MODULE" if row["module_name"] == module else "GLOBAL_MATCH", 1.0
    for row in eligible:
        if any(error.casefold() in text.casefold() for text in (row["error_signature"], row["symptom"] or "")):
            return row, "FUZZY_SQL", 1.0
    if eligible:
        corpus = [f"{r['error_signature']} {r['symptom']} {r['root_cause']}" for r in eligible]
        scores = compute_tfidf_similarities(error, corpus)
        best = max(range(len(scores)), key=scores.__getitem__)
        score = scores[best]
        if score > 0 and score >= threshold:
            return eligible[best], f"SEMANTIC_TFIDF ({score*100:.1f}%)", score
    return None


def query_solution(error_signature: str, module_name: str = "GLOBAL", threshold: float = 0.35,
                   *, target_db: str | None = None) -> Any:
    """Suggest a repair scoped to this project and module, or return negative evidence alone."""
    if not isinstance(error_signature, str) or not error_signature.strip():
        return None
    if not isinstance(module_name, str) or not module_name.strip():
        raise ValueError("Expected a non-empty module name")
    target = target_db or DB_FILE
    init_db(seed=True, target_db=target)
    with get_db(target) as conn:
        error = sanitize_text(error_signature)
        conn.create_function("normalize_error", 1, repair_memory.normalize)
        failures = [dict(row) for row in conn.execute("""
            SELECT * FROM failed_fixes
            WHERE instr(error_signature, ?) > 0 OR normalize_error(error_signature) = ?
            ORDER BY id DESC
        """, (error, repair_memory.normalize(error)))]
        if repair_memory.enabled() and target != GLOBAL_DB:
            denied = {f["attempted_patch"].strip() for f in failures}
            learned, rejected = repair_memory.rank(conn, error_signature, module_name, denied)
            if learned:
                learned["failed_fixes"] = (rejected + failures)[:10]
                return learned
            failures = rejected + failures
        blocked = {f["attempted_patch"].strip() for f in failures}
        match = _legacy_match(conn, error, module_name, threshold, blocked)
        failures = failures[:10]
        if match:
            row, strategy, confidence = match
            conn.execute("UPDATE healing_cache SET hit_count = hit_count + 1 WHERE id = ?", (row["id"],))
            patch = row["code_patch"] or row["groovy_patch"]
            return dict(dict(row), code_patch=patch, groovy_patch=patch, match_type=strategy,
                        confidence=confidence, failed_fixes=failures)
        if failures:
            return {
                "error_signature": sanitize_text(error_signature), "module_name": module_name,
                "symptom": "Unknown solution", "root_cause": "Unknown", "code_patch": None,
                "groovy_patch": None, "match_type": "NEGATIVE_MEMORY_ONLY",
                "confidence": 0.0, "failed_fixes": failures,
            }
        return None


@retry_on_locked()
def learn_solution(error_signature: Any, module_name: Any, symptom: Any, root_cause: Any, groovy_patch: Any, code_patch: Any=None) -> Any:
    """Saves a verified solution into positive memory."""
    patch = sanitize_text(code_patch or groovy_patch)
    error_signature = sanitize_text(error_signature)
    symptom = sanitize_text(symptom)
    root_cause = sanitize_text(root_cause)
    init_db(seed=True)
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO healing_cache (error_signature, module_name, symptom, root_cause, groovy_patch, code_patch)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(error_signature, module_name) DO UPDATE SET
                symptom = excluded.symptom,
                root_cause = excluded.root_cause,
                groovy_patch = excluded.groovy_patch,
                code_patch = excluded.code_patch
        """, (error_signature, module_name or "GLOBAL", symptom, root_cause, patch, patch))
        conn.commit()
        return True


@retry_on_locked()
def sync_db() -> Any:
    """Bidirectional synchronization between Global Central Memory and Local Project Cache."""
    global DB_FILE
    # Initialize schemas for both Global and Local stores prior to sync
    DB_FILE = resolve_db_path(use_local=False)
    init_db(seed=True, target_db=GLOBAL_DB)
    DB_FILE = resolve_db_path(use_local=True)
    init_db(seed=False, target_db=LOCAL_DB)

    with get_db(GLOBAL_DB) as g_conn, get_db(LOCAL_DB) as l_conn:
        # 1. Sync positive cache
        g_rows = g_conn.execute("SELECT * FROM healing_cache").fetchall()
        for r in g_rows:
            l_conn.execute("""
                INSERT INTO healing_cache (error_signature, module_name, symptom, root_cause, groovy_patch, hit_count)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(error_signature, module_name) DO UPDATE SET
                    symptom = excluded.symptom,
                    root_cause = excluded.root_cause,
                    groovy_patch = excluded.groovy_patch
            """, (r["error_signature"], r["module_name"], r["symptom"], r["root_cause"], r["groovy_patch"], r["hit_count"]))
        l_conn.commit()

        l_rows = l_conn.execute("SELECT * FROM healing_cache").fetchall()
        for r in l_rows:
            g_conn.execute("""
                INSERT INTO healing_cache (error_signature, module_name, symptom, root_cause, groovy_patch, hit_count)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(error_signature, module_name) DO UPDATE SET
                    symptom = excluded.symptom,
                    root_cause = excluded.root_cause,
                    groovy_patch = excluded.groovy_patch
            """, (r["error_signature"], r["module_name"], r["symptom"], r["root_cause"], r["groovy_patch"], r["hit_count"]))
        g_conn.commit()

        # 2. Sync negative failed fixes
        g_failed = g_conn.execute("SELECT * FROM failed_fixes").fetchall()
        for f in g_failed:
            l_conn.execute("""
                INSERT OR IGNORE INTO failed_fixes (error_signature, attempted_patch, failure_reason, agent_role)
                VALUES (?, ?, ?, ?)
            """, (f["error_signature"], f["attempted_patch"], f["failure_reason"], f["agent_role"]))
        l_conn.commit()

        # 3. Sync lessons learned
        g_lessons = g_conn.execute("SELECT * FROM lessons_learned").fetchall()
        for r in g_lessons:
            l_conn.execute("""
                INSERT OR IGNORE INTO lessons_learned
                (page_context, error_signature, root_cause, failed_attempt, successful_fix, lesson_summary, hit_count)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (r["page_context"], r["error_signature"], r["root_cause"], r["failed_attempt"], r["successful_fix"], r["lesson_summary"], r["hit_count"]))
        l_conn.commit()

        return len(g_rows)


@retry_on_locked()
def record_lesson(page_context: Any, error_signature: Any, root_cause: Any, failed_attempt: Any, successful_fix: Any, lesson_summary: Any) -> Any:
    """
    Episodic Reflexion Memory:
    Records a concise lesson learned (maximum 2 lines) into SQLite for cross-session reflection after secret sanitization.
    """
    init_db(seed=True)
    page_context = sanitize_text(page_context or "GLOBAL")
    error_signature = sanitize_text(error_signature)
    root_cause = sanitize_text(root_cause)
    failed_attempt = sanitize_text(failed_attempt)
    successful_fix = sanitize_text(successful_fix)
    lesson_summary = sanitize_text(lesson_summary.strip())
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO lessons_learned
            (page_context, error_signature, root_cause, failed_attempt, successful_fix, lesson_summary)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (page_context, error_signature, root_cause, failed_attempt, successful_fix, lesson_summary))
        conn.commit()
        return True


def query_lessons(context_or_keyword: Any, limit: int=2, *, target_db: str | None = None) -> Any:
    """
    Episodic Reflexion Memory Query:
    Retrieves the top N (default: 2) most relevant historical lessons learned for a given page, flow, or error.
    Returns: List[Dict[str, Any]]
    """
    init_db(seed=True, target_db=target_db)
    if not context_or_keyword:
        context_or_keyword = "GLOBAL"

    with get_db(target_db) as conn:
        cursor = conn.cursor()
        rows = cursor.execute("SELECT * FROM lessons_learned").fetchall()
        if not rows:
            return []

        scored = []
        q_lower = context_or_keyword.lower()
        for r in rows:
            combined = f"{r['page_context']} {r['error_signature']} {r['lesson_summary']} {r['root_cause'] or ''}"
            sim_score = compute_cosine_similarity(context_or_keyword, combined)

            # Boost score for explicit matches in page_context or error_signature
            if r["page_context"] and r["page_context"].lower() in q_lower:
                sim_score += 0.40
            if r["error_signature"] and r["error_signature"].lower() in q_lower:
                sim_score += 0.35

            scored.append((sim_score, dict(r)))

        scored.sort(key=lambda x: x[0], reverse=True)
        top_results = [item[1] for item in scored[:limit]]

        for item in top_results:
            cursor.execute("UPDATE lessons_learned SET hit_count = hit_count + 1 WHERE id = ?", (item["id"],))
        conn.commit()

        return top_results


@retry_on_locked()
def record_test_telemetry(test_id: Any, status: Any, is_retry: int=0, duration_ms: float=0.0, error_signature: str="", context: str="", target_db: Any=None) -> Any:
    """
    Records an individual test execution into persistent SQLite telemetry.
    Used for computing 30-day historical flakiness index and auto-quarantine decisions.
    """
    error_signature = sanitize_text(error_signature)
    context = sanitize_text(context)
    init_db(seed=True, target_db=target_db)
    current_db = target_db or DB_FILE
    with get_db(current_db) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO test_telemetry (test_id, status, is_retry, duration_ms, error_signature, context)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (test_id, status.upper(), int(is_retry), float(duration_ms), error_signature, context))
        conn.commit()
        return True


def get_flaky_telemetry(days: int=30, min_runs: int=2, threshold: float=0.15, target_db: Any=None) -> Any:
    """
    Queries historical test telemetry and calculates the Flaky Ratio across the given window.
    Flaky Ratio = (retry_pass_count + fail_then_pass_transitions) / total_runs.
    """
    init_db(seed=True, target_db=target_db)
    current_db = target_db or DB_FILE
    with get_db(current_db) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                test_id,
                COUNT(*) as total_runs,
                SUM(CASE WHEN status = 'PASS' THEN 1 ELSE 0 END) as pass_count,
                SUM(CASE WHEN status = 'FAIL' THEN 1 ELSE 0 END) as fail_count,
                SUM(CASE WHEN status = 'PASS' AND is_retry = 1 THEN 1 ELSE 0 END) as retry_pass_count,
                AVG(duration_ms) as avg_duration_ms
            FROM test_telemetry
            WHERE run_timestamp >= datetime('now', '-' || ? || ' days')
            GROUP BY test_id
            HAVING total_runs >= ?
        """, (days, min_runs))
        rows = cursor.fetchall()
        candidates = []
        for r in rows:
            total = r["total_runs"]
            retry_passes = r["retry_pass_count"] or 0
            fails = r["fail_count"] or 0
            passes = r["pass_count"] or 0
            # If test both passes and fails across runs, or passes on retry
            flaky_events = retry_passes + (1 if fails > 0 and passes > 0 else 0)
            flaky_ratio = round(min(1.0, flaky_events / max(1, total)), 3)
            quarantine = flaky_ratio >= threshold and passes > 0

            candidates.append({
                "test_id": r["test_id"],
                "total_runs": total,
                "pass_count": passes,
                "fail_count": fails,
                "retry_pass_count": retry_passes,
                "flaky_ratio": flaky_ratio,
                "avg_duration_ms": round(r["avg_duration_ms"] or 0.0, 1),
                "quarantine_recommended": quarantine
            })
        candidates.sort(key=lambda x: x["flaky_ratio"], reverse=True)
        return candidates


def get_stats() -> Any:
    init_db(seed=True)
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) as total_solutions, SUM(hit_count) as total_hits FROM healing_cache")
        row = cursor.fetchone()
        total_sol = row["total_solutions"] or 0
        total_hits = row["total_hits"] or 0
        saved_tokens = total_hits * 2000

        cursor.execute("SELECT COUNT(*) as total_failed FROM failed_fixes")
        total_failed = cursor.fetchone()["total_failed"] or 0

        cursor.execute("SELECT COUNT(*) as total_lessons FROM lessons_learned")
        total_lessons = cursor.fetchone()["total_lessons"] or 0

        cursor.execute("SELECT COUNT(*) as total_telemetry FROM test_telemetry")
        total_telemetry = cursor.fetchone()["total_telemetry"] or 0

        cursor.execute("SELECT error_signature, module_name, hit_count FROM healing_cache ORDER BY hit_count DESC")
        top_solutions = [dict(r) for r in cursor.fetchall()]

        return {
            "total_solutions": total_sol,
            "total_hits": total_hits,
            "total_failed_fixes": total_failed,
            "total_lessons_learned": total_lessons,
            "total_telemetry_records": total_telemetry,
            "estimated_tokens_saved": saved_tokens,
            "solutions": top_solutions
        }


@retry_on_locked()
def purge_cache(keep_seeds: bool=True, target_db: Any=None) -> Any:
    """Clears SQLite memory cache, preserving default seed solutions if keep_seeds=True."""
    target = target_db or DB_FILE
    init_db(seed=False, target_db=target)
    with get_db(target) as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM repair_outcomes")
        cursor.execute("DELETE FROM failed_fixes")
        cursor.execute("DELETE FROM lessons_learned")
        cursor.execute("DELETE FROM test_telemetry")
        if keep_seeds:
            cursor.execute("DELETE FROM healing_cache WHERE module_name != 'GLOBAL'")
        else:
            cursor.execute("DELETE FROM healing_cache")
        conn.commit()
    if keep_seeds:
        init_db(seed=True, target_db=target)
    return True


def export_cache(target_db: Any=None) -> Any:
    """Exports all positive solutions, negative failed fixes, and lessons learned to a structured dictionary."""
    target = target_db or DB_FILE
    init_db(seed=True, target_db=target)
    with get_db(target) as conn:
        healing = [dict(r) for r in conn.execute("SELECT * FROM healing_cache").fetchall()]
        failed = [dict(r) for r in conn.execute("SELECT * FROM failed_fixes").fetchall()]
        lessons = [dict(r) for r in conn.execute("SELECT * FROM lessons_learned").fetchall()]
        telemetry = [dict(r) for r in conn.execute("SELECT * FROM test_telemetry").fetchall()]
    return {
        "exported_at": datetime.now().isoformat(),
        "database": target,
        "healing_cache": healing,
        "failed_fixes": failed,
        "lessons_learned": lessons,
        "test_telemetry": telemetry,
    }


def _repair_cli(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    if args.command == "feedback":
        try:
            recorded = record_outcome(args.error, args.module, args.patch, args.outcome, args.run_id)
        except ValueError as exc:
            parser.error(str(exc))
        print(json.dumps({"recorded": recorded, "enabled": repair_memory.enabled()}))
        return

    if args.command == "query":
        if not args.module.strip():
            parser.error("Expected a non-empty module name")
        sol = query_solution(args.error, args.module, target_db=DB_FILE)
        if args.json:
            print(json.dumps(sol))
            if sol is None:
                sys.exit(1)
            return
        if sol:
            print("==================================================")
            if sol.get("groovy_patch"):
                if "evidence" in sol:
                    print("Prior repair suggestion. Verify before use.", sol["evidence"])
                else:
                    print("Cached solution. Verify before use.")
                print(f"Database Scope  : {'LOCAL' if DB_FILE == LOCAL_DB else 'GLOBAL CENTRAL (~/.agent_memory)'}")
                print(f"Match Strategy  : {sol.get('match_type', 'EXACT')}")
                print(f"Error Signature : {sol.get('error_signature', sanitize_text(args.error))}")
                print(f"Module Scope    : {sol['module_name']}")
                print(f"Root Cause      : {sol['root_cause']}")
                print(f"Hit Count       : {sol.get('hit_count', 0)}")
                print("--------------------------------------------------")
                print("💡 Recommended Healing Patch:")
                print(sol["groovy_patch"])
            else:
                print(f"⚠️ [NO VERIFIED SOLUTION YET] for error: '{sanitize_text(args.error)}'")

            failed_fixes = sol.get("failed_fixes", [])
            if failed_fixes:
                print("--------------------------------------------------")
                print(f"🚫 FORBIDDEN ANTI-PATCHES ({len(failed_fixes)} previously failed - DO NOT REPEAT):")
                for idx, ff in enumerate(failed_fixes, 1):
                    print(f"  {idx}. [FAILED ATTEMPT by {ff.get('agent_role', 'agent')}]:")
                    print(f"     Patch : {ff.get('attempted_patch')}")
                    print(f"     Reason: {ff.get('failure_reason')}")
            print("==================================================")
        else:
            print(f"❌ [CACHE MISS] No cached solution found for: '{sanitize_text(args.error)}'. Triggering LLM reasoning.")
            sys.exit(1)


_USER_REJECTION_PATTERNS = (
    "user doesn't want to proceed",
    "rejected by user",
    "operation cancelled by user",
    "aborted by user",
    "permission denied by user",
    "declined by user",
)

_CLI_ERROR_CATEGORIES = (
    ("unknown_flag", ("unknown option", "unrecognized arguments", "unknown flag", "invalid option", "no such option")),
    ("command_not_found", ("command not found", "is not recognized as an internal", "no such command", "executable file not found")),
    ("missing_arg", ("missing argument", "arguments are required", "expected argument", "requires an argument", "missing required")),
    ("permission_denied", ("permission denied", "eacces", "eperm", "access is denied")),
    ("wrong_path", ("no such file or directory", "cannot find the path", "enoent", "file not found")),
)


def is_user_rejection_output(output: str) -> bool:
    """Returns True when tool output reflects a user cancellation rather than a CLI defect."""
    low = (output or "").lower()
    return any(pat in low for pat in _USER_REJECTION_PATTERNS)


def classify_cli_error(
    output: str,
) -> Literal["unknown_flag", "command_not_found", "missing_arg", "permission_denied", "wrong_path", "other"]:
    """Classifies CLI stderr/stdout into a normalized error category."""
    low = (output or "").lower()
    for category, patterns in _CLI_ERROR_CATEGORIES:
        if any(pat in low for pat in patterns):
            return cast(
                Literal["unknown_flag", "command_not_found", "missing_arg", "permission_denied", "wrong_path", "other"],
                category,
            )
    return "other"


def mine_cli_correction_pairs(events: list[dict[str, object]]) -> DiscoveryLearningDTO:
    """Mines deduplicated chronological fail->succeed CLI correction pairs, skipping user rejections."""
    from tools.context.transcript_benchmark import DiscoveryLearningDTO

    pending_by_base: dict[str, tuple[str, str]] = {}
    seen: dict[tuple[str, str], None] = {}
    for ev in events:
        cmd = str(ev.get("command") or "").strip()
        if not cmd:
            continue
        base = cmd.split()[0]
        raw_exit = ev.get("exit_code", 0)
        exit_code = int(raw_exit) if isinstance(raw_exit, (int, str)) and not isinstance(raw_exit, bool) else 0
        output = str(ev.get("output") or "")
        if exit_code != 0:
            if is_user_rejection_output(output):
                continue
            pending_by_base[base] = (cmd, classify_cli_error(output))
        elif base in pending_by_base:
            bad_cmd, err_kind = pending_by_base.pop(base)
            if bad_cmd != cmd:
                seen[(f"{err_kind}:{bad_cmd}", cmd)] = None
    rules = tuple(seen.keys())
    return DiscoveryLearningDTO(
        missed_command_count=0,
        recoverable_bytes=0,
        bucket_counts=(),
        correction_rules_count=len(rules),
        rules=rules,
    )


def _run_mine_corrections_cli(args: argparse.Namespace) -> None:
    if not os.path.isfile(args.events):
        print(f"❌ Events file not found: {args.events}")
        sys.exit(1)
    events: list[dict[str, object]] = []
    with open(args.events, "r", encoding="utf-8", errors="replace") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line:
                continue
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                events.append(parsed)
    mined = mine_cli_correction_pairs(events)
    persisted = 0
    if args.persist:
        for bad_key, good_cmd in mined.rules:
            if record_lesson("CLI", bad_key, "cli_error", bad_key, good_cmd, f"Prefer `{good_cmd}` instead of `{bad_key}`"):
                persisted += 1
    payload = {
        "correction_rules_count": mined.correction_rules_count,
        "persisted_count": persisted,
        "rules": [list(pair) for pair in mined.rules],
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"Mined {mined.correction_rules_count} CLI correction rule(s) (persisted={persisted}).")


def _add_memory_subparsers(subparsers: Any) -> None:
    query_parser = subparsers.add_parser("query", help="Query solution & anti-patches for an error (Zero Token)")
    query_parser.add_argument("--error", required=True, help="Error signature or keyword")
    query_parser.add_argument("--module", default="GLOBAL", help="Module or Page Class name")
    query_parser.add_argument("--json", action="store_true", help="Print structured advice and evidence")

    feedback = subparsers.add_parser("feedback", help="Report a tested repair outcome to project-local memory")
    feedback.add_argument("--error", required=True)
    feedback.add_argument("--module", default="GLOBAL")
    feedback.add_argument("--patch", required=True)
    feedback.add_argument("--outcome", required=True, choices=["pass", "fail"])
    feedback.add_argument("--run-id", required=True, help="Stable test run identifier for deduplication")

    learn_parser = subparsers.add_parser("learn", help="Save verified solution into positive memory")
    learn_parser.add_argument("--error", required=True, help="Error signature")
    learn_parser.add_argument("--module", default="GLOBAL", help="Module or Page Class name")
    learn_parser.add_argument("--symptom", required=True, help="Symptom description")
    learn_parser.add_argument("--cause", required=True, help="Root cause")
    learn_parser.add_argument("--patch", required=True, help="Working patch code")

    failed_parser = subparsers.add_parser("record-failed", help="Record a failed fix attempt into negative memory blacklist")
    failed_parser.add_argument("--error", required=True, help="Error signature being diagnosed")
    failed_parser.add_argument("--patch", required=True, help="The failed patch code or attempted action")
    failed_parser.add_argument("--reason", required=True, help="Why this fix failed or regression caused")
    failed_parser.add_argument("--role", default="pom-crafter", help="Agent role that attempted the fix")

    lesson_record_parser = subparsers.add_parser("record-lesson", help="Record a 2-line lesson learned into episodic memory")
    lesson_record_parser.add_argument("--context", default="GLOBAL", help="Page name or workflow context (e.g., 'Checkout', 'Login')")
    lesson_record_parser.add_argument("--error", required=True, help="Error signature or breaking symptom")
    lesson_record_parser.add_argument("--cause", default="", help="Root cause explanation")
    lesson_record_parser.add_argument("--failed", default="", help="Failed attempt or anti-pattern")
    lesson_record_parser.add_argument("--fix", default="", help="Successful fix pattern")
    lesson_record_parser.add_argument("--lesson", required=True, help="Short lesson summary (maximum 2 lines)")

    lesson_get_parser = subparsers.add_parser("get-lessons", help="Retrieve top 2 historical lessons learned for context")
    lesson_get_parser.add_argument("--context", required=True, help="Page, flow, or error keyword to match")
    lesson_get_parser.add_argument("--limit", type=int, default=2, help="Number of lessons to retrieve (default: 2)")


def _add_telemetry_subparsers(subparsers: Any) -> None:
    telem_record_parser = subparsers.add_parser("record-telemetry", help="Record individual test run outcome into telemetry")
    telem_record_parser.add_argument("--test-id", required=True, help="Test case identifier or class#method")
    telem_record_parser.add_argument("--status", required=True, choices=["PASS", "FAIL"], help="Execution status")
    telem_record_parser.add_argument("--retry", type=int, default=0, help="Whether this run was an automated retry (1 or 0)")
    telem_record_parser.add_argument("--duration", type=float, default=0.0, help="Run duration in ms")
    telem_record_parser.add_argument("--error", default="", help="Error signature if failed")
    telem_record_parser.add_argument("--context", default="", help="Environment or workflow context")

    flaky_get_parser = subparsers.add_parser("get-flaky", help="Query historical flaky test candidates from telemetry")
    flaky_get_parser.add_argument("--days", type=int, default=30, help="Lookback window in days (default: 30)")
    flaky_get_parser.add_argument("--min-runs", type=int, default=2, help="Minimum runs required (default: 2)")
    flaky_get_parser.add_argument("--threshold", type=float, default=0.15, help="Flaky ratio threshold for quarantine (default: 0.15)")

    subparsers.add_parser("stats", help="View memory cache statistics (Positive & Negative)")

    fp_parser = subparsers.add_parser("fingerprint", help="Generate deterministic DJB2 error fingerprint")
    fp_parser.add_argument("--type", default="UnknownError", help="Error type/class (e.g. AssertionError)")
    fp_parser.add_argument("--msg", required=True, help="Error message / symptom")
    fp_parser.add_argument("--stack", default="", help="Optional stack anchor or file:function")

    rep_parser = subparsers.add_parser("detect-repeated", help="Group errors by fingerprint and flag repeated occurrences")
    rep_parser.add_argument("--file", required=True, help="Path to JSON file containing list of error objects")
    rep_parser.add_argument("--threshold", type=int, default=3, help="Repeat threshold (default: 3)")

    subparsers.add_parser("sync", help="Synchronize Global Central Memory with Local Project Cache")

    purge_parser = subparsers.add_parser("purge", help="Clear SQLite memory cache")
    purge_parser.add_argument("--all", action="store_true", help="Clear all entries including default seed solutions")

    export_parser = subparsers.add_parser("export", help="Export memory cache and lessons to JSON")
    export_parser.add_argument("-o", "--output", help="Output file path (default: stdout)")

    mine_parser = subparsers.add_parser("mine-corrections", help="Mine fail->succeed CLI correction pairs from JSONL events")
    mine_parser.add_argument("--events", required=True, help="Path to JSONL command events file")
    mine_parser.add_argument("--persist", action="store_true", help="Persist mined rules into episodic memory lessons")
    mine_parser.add_argument("--json", action="store_true", help="Emit JSON report")

    subparsers.add_parser("init", help="Initialize and seed database")


def _build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Enterprise Central Agent Memory & Self-Healing Resolver")
    parser.add_argument("--local", action="store_true", help="Force local project memory_cache.db instead of Global Central Memory")
    subparsers = parser.add_subparsers(dest="command")
    _add_memory_subparsers(subparsers)
    _add_telemetry_subparsers(subparsers)
    return parser


def _handle_memory_write_cli(args: Any) -> bool:
    if args.command == "learn":
        if learn_solution(args.error, args.module, args.symptom, args.cause, args.patch):
            print(f"✅ [POSITIVE MEMORY LEARNED] Solution for '{args.error}' ({args.module}) cached successfully.")
        return True
    if args.command == "record-failed":
        if record_failed_fix(args.error, args.patch, args.reason, args.role):
            print(f"🚫 [NEGATIVE MEMORY RECORDED] Failed fix attempt for '{args.error}' added to blacklist.")
            print(f"   Agent Role : {args.role}")
            print(f"   Reason     : {args.reason}")
        return True
    if args.command == "record-lesson":
        if record_lesson(args.context, args.error, args.cause, args.failed, args.fix, args.lesson):
            print(f"🧠 [EPISODIC REFLEXION RECORDED] Lesson for context '{args.context}' cached successfully.")
            print(f"   Error Signature : {args.error}")
            print(f"   Lesson (2 lines): {args.lesson.strip()}")
        return True
    return False


def _handle_lessons_and_telemetry_cli(args: Any) -> bool:
    if args.command == "get-lessons":
        lessons = query_lessons(args.context, limit=args.limit)
        print("==================================================")
        print(f"🧠 [EPISODIC REFLEXION MEMORY] Top {len(lessons)} Lessons for: '{args.context}'")
        print("==================================================")
        if not lessons:
            print("  (Zero relevant lessons in cache yet. Proceeding with clean reasoning.)")
        else:
            for idx, les in enumerate(lessons, 1):
                print(f"📌 [Lesson {idx}] Context: {les['page_context']} | Trigger: {les['error_signature']}")
                print(f"   💡 Rule: {les['lesson_summary']}")
                if les.get("failed_attempt") or les.get("successful_fix"):
                    print(f"   ⚠️ Anti-Pattern: {les.get('failed_attempt') or 'N/A'}")
                    print(f"   ✅ Proven Fix  : {les.get('successful_fix') or 'N/A'}")
        print("==================================================")
        return True
    if args.command == "record-telemetry":
        if record_test_telemetry(
            args.test_id,
            args.status,
            is_retry=args.retry,
            duration_ms=args.duration,
            error_signature=args.error,
            context=args.context,
        ):
            print(f"📊 [TELEMETRY RECORDED] {args.test_id} -> {args.status} (Retry={args.retry}, {args.duration}ms)")
        return True
    if args.command == "get-flaky":
        flaky_list = get_flaky_telemetry(days=args.days, min_runs=args.min_runs, threshold=args.threshold)
        print("==================================================")
        print(f"📈 [HISTORICAL FLAKINESS TELEMETRY ({args.days} Days)]")
        print("==================================================")
        if not flaky_list:
            print("  (Zero flaky tests detected above threshold. Suite is stable.)")
        else:
            for item in flaky_list:
                status_icon = "🚨 [QUARANTINE]" if item["quarantine_recommended"] else "ℹ️ [OBSERVE]"
                print(f"{status_icon} {item['test_id']}")
                print(f"   Runs: {item['total_runs']} | Passes: {item['pass_count']} | Fails: {item['fail_count']} | Retry Passes: {item['retry_pass_count']}")
                print(f"   Flaky Ratio: {item['flaky_ratio']*100:.1f}% | Avg Duration: {item['avg_duration_ms']}ms")
        print("==================================================")
        return True
    return False


def _handle_stats_and_maintenance_cli(args: Any) -> bool:
    if args.command == "stats":
        stats = get_stats()
        print("==================================================")
        print(f"📊 AGENT MEMORY CACHE STATISTICS ({'LOCAL' if DB_FILE == LOCAL_DB else 'GLOBAL CENTRAL'})")
        print(f"Database Path           : {DB_FILE}")
        print(f"Verified Solutions (✅)  : {stats['total_solutions']}")
        print(f"Failed Fixes Blacklist (🚫): {stats['total_failed_fixes']}")
        print(f"Lessons Learned (🧠)      : {stats.get('total_lessons_learned', 0)}")
        print(f"Total Cache Hits        : {stats['total_hits']}")
        print(f"Estimated Tokens Saved  : ~{stats['estimated_tokens_saved']:,} tokens")
        print("--------------------------------------------------")
        print("Top Solutions by Hit Count:")
        for s in stats["solutions"]:
            print(f" - [{s['hit_count']} hits] {s['error_signature']} ({s['module_name']})")
        print("==================================================")
        return True
    if args.command == "sync":
        count = sync_db()
        print(f"✅ [MEMORY SYNC] Bidirectional sync completed ({count} solutions synchronized between Global & Local).")
        return True
    if args.command == "purge":
        all_entries = getattr(args, "all", False)
        purge_cache(keep_seeds=not all_entries)
        scope_str = "All memory entries cleared (including default seeds)" if all_entries else "User entries cleared (seed solutions preserved)"
        print(f"✅ [MEMORY PURGE] SQLite cache purged: {scope_str} at {DB_FILE}")
        return True
    if args.command == "export":
        data = export_cache()
        if getattr(args, "output", None):
            with open(args.output, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            print(f"✅ [MEMORY EXPORT] Exported memory cache to: {args.output}")
        else:
            print(json.dumps(data, indent=2))
        return True
    return False


def _handle_fingerprint_and_repeat_cli(args: Any) -> bool:
    if args.command == "fingerprint":
        fp = compute_error_fingerprint(args.type, args.msg, args.stack)
        print(f"🔑 Error Fingerprint: {fp}")
        print(f"   Normalized Type  : {args.type.strip().lower()}")
        print(f"   Raw Message      : {args.msg[:120]}")
        if args.stack:
            print(f"   Stack Anchor     : {args.stack}")
        return True
    if args.command == "detect-repeated":
        if not os.path.exists(args.file):
            print(f"❌ Error file not found: {args.file}")
            sys.exit(1)
        with open(args.file, "r", encoding="utf-8", errors="replace") as f:
            error_data = json.load(f)
        if isinstance(error_data, dict) and "errors" in error_data:
            error_data = error_data["errors"]
        elif not isinstance(error_data, list):
            error_data = [error_data]
        grouped = group_errors_by_fingerprint(error_data, repeat_threshold=args.threshold)
        print("==================================================")
        print(f"🔍 [ERROR FINGERPRINT GROUPING] Processed {len(error_data)} errors -> {len(grouped)} unique groups")
        print("==================================================")
        repeated_count = 0
        for fp, group in grouped.items():
            status_tag = f"🚨 [REPEATED ERROR >= {args.threshold}x]" if group["is_repeated"] else "ℹ️ [OBSERVE]"
            if group["is_repeated"]:
                repeated_count += 1
            print(f"{status_tag} {fp} ({group['count']}x)")
            print(f"   Type: {group['error_type']} | Sample: {group['sample_message'][:100]}")
        print("==================================================")
        if repeated_count > 0:
            print(f"⚠️  Alert: {repeated_count} error fingerprints exceeded repeat threshold ({args.threshold}x).")
            sys.exit(2)
        print("✅ Zero repeated errors exceeded threshold.")
        return True
    return False


def main() -> None:
    global DB_FILE
    parser = _build_cli_parser()
    args = parser.parse_args()
    if args.local:
        DB_FILE = LOCAL_DB if args.command == "query" else resolve_db_path(use_local=True)
    else:
        DB_FILE = resolve_db_path(use_local=False)

    if args.command in ("feedback", "query"):
        _repair_cli(args, parser)
        return
    if _handle_memory_write_cli(args):
        return
    if _handle_lessons_and_telemetry_cli(args):
        return
    if _handle_stats_and_maintenance_cli(args):
        return
    if _handle_fingerprint_and_repeat_cli(args):
        return
    if args.command == "mine-corrections":
        _run_mine_corrections_cli(args)
        return
    if args.command == "init" or args.command is None:
        init_db(seed=True)
        print(f"✅ Central Agent Memory initialized at: {DB_FILE}")


if __name__ == "__main__":
    main()
