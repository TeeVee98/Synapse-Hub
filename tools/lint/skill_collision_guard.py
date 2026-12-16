#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""
Tier-2 Skill Routing & Collision Guard (Addy Osmani Pattern)
------------------------------------------------------------
Computes pairwise cosine similarity across all SKILL.md descriptions.
Operates 100% offline with zero LLM tokens using a lightweight suffix-stripping
stemmer heuristic and TF-IDF word frequency representation.

Enforces:
  - Warning when description similarity >= 0.50 (semantic proximity)
  - Critical Error (Quality Gate Failure) when similarity >= 0.75 (ambiguous routing)

Usage:
  python tools/skill_collision_guard.py [--dir .agents/skills] [--threshold 0.75] [--json]
"""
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
except ImportError:  # synapse-ignore: SWALLOWED_EXCEPTION
    pass


import os
import sys
import re
import math
import json
from typing import Any, Dict, List, Optional, Tuple
import argparse
from collections import Counter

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

STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and", "any", "are",
    "aren't", "as", "at", "be", "because", "been", "before", "being", "below", "between", "both",
    "but", "by", "can", "cannot", "could", "couldn't", "did", "didn't", "do", "does", "doesn't",
    "doing", "don't", "down", "during", "each", "few", "for", "from", "further", "had", "hadn't",
    "has", "hasn't", "have", "haven't", "having", "he", "her", "here", "hers", "herself", "him",
    "himself", "his", "how", "i", "if", "in", "into", "is", "isn't", "it", "it's", "its", "itself",
    "let's", "me", "more", "most", "mustn't", "my", "myself", "no", "nor", "not", "of", "off", "on",
    "once", "only", "or", "other", "ought", "our", "ours", "ourselves", "out", "over", "own", "same",
    "shan't", "she", "should", "shouldn't", "so", "some", "such", "than", "that", "the", "their",
    "theirs", "them", "themselves", "then", "there", "these", "they", "this", "those", "through",
    "to", "too", "under", "until", "up", "very", "was", "wasn't", "we", "were", "weren't", "what",
    "when", "where", "which", "while", "who", "whom", "why", "with", "won't", "would", "wouldn't",
    "you", "your", "yours", "yourself", "yourselves", "use", "when", "allows", "provides", "designed"
}


def strip_suffix(word: str) -> str:
    """Lightweight suffix-stripping heuristic (Addy Osmani Tier-2 standard)."""
    if len(word) <= 4:
        return word
    for suffix in ("ing", "tion", "ment", "ness", "able", "ible", "ize", "ise", "ies", "es", "ed", "ly", "al", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[:-len(suffix)]
    return word


def tokenize(text: str) -> List[str]:
    """Tokenizes text, strips punctuation, removes stopwords and applies suffix stripping."""
    words = re.findall(r"\b[a-zA-Z0-9_\-]+\b", text.lower())
    tokens = []
    for w in words:
        cleaned = re.sub(r"^[^a-zA-Z0-9]+|[^a-zA-Z0-9]+$", "", w)
        if len(cleaned) >= 2 and cleaned not in STOPWORDS:
            tokens.append(strip_suffix(cleaned))
    return tokens


def build_tf_vector(tokens: List[str]) -> Dict[str, float]:
    """Builds normalized term-frequency vector (retained for backward compatibility)."""
    counts = Counter(tokens)
    total = len(tokens)
    if total == 0:
        return {}
    return {word: count / total for word, count in counts.items()}


def build_tfidf_vectors(tokenized_docs: Dict[str, List[str]]) -> Dict[str, Dict[str, float]]:
    """Computes smooth TF-IDF vectors (IDF = log((N + 1) / (df + 1)) + 1.0) across corpus documents."""
    n_docs = len(tokenized_docs)
    if n_docs == 0:
        return {}
    doc_freq: Counter[str] = Counter()
    for tokens in tokenized_docs.values():
        doc_freq.update(set(tokens))
    vectors: Dict[str, Dict[str, float]] = {}
    for name, tokens in tokenized_docs.items():
        tf = build_tf_vector(tokens)
        vectors[name] = {
            word: weight * (math.log((n_docs + 1.0) / (doc_freq[word] + 1.0)) + 1.0)
            for word, weight in tf.items()
        }
    return vectors


def cosine_similarity(vec1: Dict[str, float], vec2: Dict[str, float]) -> float:
    """Computes cosine similarity between two term-frequency vectors."""
    intersection = set(vec1.keys()) & set(vec2.keys())
    numerator = sum(vec1[x] * vec2[x] for x in intersection)
    sum1 = sum(v ** 2 for v in vec1.values())
    sum2 = sum(v ** 2 for v in vec2.values())
    denominator = math.sqrt(sum1) * math.sqrt(sum2)
    if not denominator:
        return 0.0
    return float(numerator) / denominator


class SkillCollisionGuard:
    """Audits skill descriptions across repository for routing collisions and ambiguous triggers."""

    def __init__(self, skills_dir: str = ".agents/skills", threshold: float = 0.75, warn_threshold: float = 0.50):
        self.skills_dir = skills_dir
        self.threshold = threshold
        self.warn_threshold = warn_threshold
        self.last_layout_profile: str = "empty"
        self.last_scanned_files: List[str] = []

    def _load_manifest_descriptions(self) -> Dict[str, str]:
        """Loads skill descriptions from skills_manifest.json when directory layout is absent."""
        if self.skills_dir != ".agents/skills":
            return {}
        manifest_path = os.path.join(os.getcwd(), "skills_manifest.json")
        if not os.path.exists(manifest_path):
            return {}
        descriptions: Dict[str, str] = {}
        try:
            with open(manifest_path, "r", encoding="utf-8") as fp:
                manifest = json.load(fp)
            for item in manifest.get("skills", []):
                full_path = os.path.join(os.getcwd(), item.get("path", ""))
                if not os.path.exists(full_path):
                    continue
                skill_name, desc = self._extract_frontmatter(full_path)
                if skill_name and desc:
                    descriptions[skill_name] = desc
                    self.last_scanned_files.append(full_path.replace("\\", "/"))
            if descriptions:
                self.last_layout_profile = "domain_catalog_manifest"
        except (json.JSONDecodeError, OSError) as err:
            sys.stderr.write(f"Warning: Failed to load manifest {manifest_path}: {err}\n")
        return descriptions

    def load_descriptions(self) -> Dict[str, str]:
        """Loads all SKILL.md files and extracts their description strings."""
        descriptions: Dict[str, str] = {}
        self.last_scanned_files = []
        self.last_layout_profile = "empty"
        effective_dir = self.skills_dir
        if not os.path.exists(effective_dir) and effective_dir == ".agents/skills" and os.path.exists("skills"):
            effective_dir = "skills"

        if not os.path.exists(effective_dir):
            return self._load_manifest_descriptions()

        scanned_paths: List[str] = []
        max_rel_depth = 0
        for root, _, files in os.walk(effective_dir):
            for file in sorted(files):
                if file.lower() == "skill.md":
                    full_path = os.path.join(root, file)
                    rel_parts = os.path.relpath(full_path, effective_dir).replace("\\", "/").split("/")
                    max_rel_depth = max(max_rel_depth, len(rel_parts))
                    scanned_paths.append(full_path)
                    skill_name, desc = self._extract_frontmatter(full_path)
                    if skill_name and desc:
                        descriptions[skill_name] = desc
        self.last_scanned_files = sorted(p.replace("\\", "/") for p in scanned_paths)
        if scanned_paths:
            self.last_layout_profile = "workflow_1level" if max_rel_depth <= 2 else "domain_catalog_2level"
        return descriptions

    def load_rules(self, rules_dir: str = ".agents/rules") -> Dict[str, str]:
        """Loads all markdown rule files from rules_dir and extracts their text content."""
        rules: Dict[Any, Any] = {}
        effective_rules = rules_dir
        if not os.path.exists(effective_rules) and effective_rules == ".agents/rules":
            if os.path.exists(os.path.join("playbooks", "standards")):
                effective_rules = os.path.join("playbooks", "standards")
            elif os.path.exists("standards"):
                effective_rules = "standards"
        if not os.path.exists(effective_rules):
            return rules
        for root, _, files in os.walk(effective_rules):
            for f in files:
                if not f.endswith(".md"):
                    continue
                full_path = os.path.join(root, f)
                rel_key = os.path.relpath(full_path, effective_rules)
                content = self._read_rule_text(full_path)
                if content is not None:
                    rules[rel_key] = content
        return rules

    @staticmethod
    def _read_rule_text(full_path: str) -> Optional[str]:
        """Reads a markdown rule file safely, returning None on OS errors."""
        try:
            with open(full_path, "r", encoding="utf-8", errors="ignore") as fp:
                return fp.read()
        except OSError:
            return None

    def audit_rules(self, rules_dir: str = ".agents/rules") -> Tuple[bool, List[Dict[str, Any]]]:
        """Computes pairwise TF-IDF cosine similarity across all rule files."""
        rules = self.load_rules(rules_dir)
        names = sorted(list(rules.keys()))
        tokenized = {name: tokenize(rules[name]) for name in names}
        vectors = build_tfidf_vectors(tokenized)
        findings = []
        has_critical = False
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                name_a = names[i]
                name_b = names[j]
                sim = cosine_similarity(vectors[name_a], vectors[name_b])
                if sim >= self.threshold:
                    has_critical = True
                    findings.append({
                        "level": "CRITICAL",
                        "rule_a": name_a,
                        "rule_b": name_b,
                        "similarity": round(sim, 3),
                        "message": f"Critical Rule Collision: '{name_a}' and '{name_b}' have cosine similarity {sim:.3f} >= {self.threshold}"
                    })
                elif sim >= self.warn_threshold:
                    findings.append({
                        "level": "WARNING",
                        "rule_a": name_a,
                        "rule_b": name_b,
                        "similarity": round(sim, 3),
                        "message": f"Rule Proximity Warning: '{name_a}' and '{name_b}' have similarity {sim:.3f} >= {self.warn_threshold}"
                    })
        return (not has_critical), findings

    def _extract_frontmatter(self, path: str) -> Tuple[str, str]:
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
        except OSError:
            return "", ""

        match = re.search(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
        if match:
            fm = match.group(1)
            name_m = re.search(r"^name:\s*(.+)$", fm, re.MULTILINE)
            desc_m = re.search(r"^description:\s*[\"']?(.*?)[\"']?$", fm, re.MULTILINE)
            name = name_m.group(1).strip() if name_m else os.path.basename(os.path.dirname(path))
            desc = desc_m.group(1).strip() if desc_m else ""
            return name, desc

        fallback_name = os.path.basename(os.path.dirname(path))
        return fallback_name, ""

    def audit(self) -> Tuple[bool, List[Dict[str, Any]]]:
        """
        Computes pairwise TF-IDF cosine similarity.
        Returns (is_clean, report_items).
        """
        descriptions = self.load_descriptions()
        names = sorted(list(descriptions.keys()))
        tokenized = {name: tokenize(descriptions[name]) for name in names}
        vectors = build_tfidf_vectors(tokenized)

        findings = []
        has_critical = False

        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                name_a = names[i]
                name_b = names[j]
                sim = cosine_similarity(vectors[name_a], vectors[name_b])

                if sim >= self.threshold:
                    has_critical = True
                    findings.append({
                        "level": "CRITICAL",
                        "skill_a": name_a,
                        "skill_b": name_b,
                        "similarity": round(sim, 3),
                        "message": f"Critical Collision: '{name_a}' and '{name_b}' have cosine similarity {sim:.3f} >= {self.threshold}"
                    })
                elif sim >= self.warn_threshold:
                    findings.append({
                        "level": "WARNING",
                        "skill_a": name_a,
                        "skill_b": name_b,
                        "similarity": round(sim, 3),
                        "message": f"Proximity Warning: '{name_a}' and '{name_b}' have similarity {sim:.3f} >= {self.warn_threshold}"
                    })

        return (not has_critical), findings


def run_guard(
    skills_dir: str = ".agents/skills",
    threshold: float = 0.75,
    warn_threshold: float = 0.50,
    output_json: bool = False,
    scan_rules: bool = False,
    rules_dir: str = ".agents/rules"
) -> int:
    guard = SkillCollisionGuard(skills_dir, threshold=threshold, warn_threshold=warn_threshold)
    passed, findings = guard.audit()
    if len(guard.last_scanned_files) == 0:
        passed = False
        findings.append({
            "level": "CRITICAL",
            "message": f"No SKILL.md files found under '{skills_dir}'.",
        })

    if scan_rules:
        r_passed, r_findings = guard.audit_rules(rules_dir=rules_dir)
        findings.extend(r_findings)
        passed = passed and r_passed

    if output_json:
        print(json.dumps({
            "skills_dir": skills_dir,
            "layout_profile": guard.last_layout_profile,
            "scanned_count": len(guard.last_scanned_files),
            "scanned_files": guard.last_scanned_files,
            "rules_dir": rules_dir if scan_rules else None,
            "scan_rules": scan_rules,
            "passed": passed,
            "threshold": threshold,
            "warn_threshold": warn_threshold,
            "findings": findings
        }, indent=2))
        return 0 if passed else 1

    print("\n" + "=" * 70)
    print("  TIER-2 SKILL ROUTING & COLLISION GUARD (ADDY OSMANI PATTERN)")
    print("=" * 70)
    print(f"Skills Directory : {skills_dir}")
    if scan_rules:
        print(f"Rules Directory  : {rules_dir} (Audited for rule-to-rule collision)")
    print(f"Collision Threshold: {threshold} (FAIL) | Warning Threshold: {warn_threshold} (WARN)")

    criticals = [f for f in findings if f["level"] == "CRITICAL"]
    warnings = [f for f in findings if f["level"] == "WARNING"]

    if warnings:
        print(f"\n⚠️  {len(warnings)} Near-Neighbor Warnings detected (similarity >= {warn_threshold}):")
        for w in warnings:
            print(f"   - {w['message']}")

    if criticals:
        print(f"\n❌ {len(criticals)} CRITICAL COLLISION(S) detected (similarity >= {threshold}):")
        for c in criticals:
            print(f"   [FAIL] {c['message']}")
        print("\n[DoD BLOCKED] High similarity causes routing ambiguity and context contamination.")
        print("=" * 70 + "\n")
        return 1

    target_str = "All skill descriptions and rule files" if scan_rules else "All skill descriptions"
    print(f"\n✅ [PASS] 0 routing collisions detected. {target_str} uniquely segmented.\n")
    print("=" * 70 + "\n")
    return 0


def main() -> Any:
    parser = argparse.ArgumentParser(description="Tier-2 Skill Routing & Collision Guard")
    parser.add_argument("--dir", default=".agents/skills", help="Directory containing skill packages")
    parser.add_argument("--threshold", type=float, default=0.75, help="Critical similarity threshold (default: 0.75)")
    parser.add_argument("--warn-threshold", type=float, default=0.50, help="Warning similarity threshold (default: 0.50)")
    parser.add_argument("--scan-rules", action="store_true", help="Also audit .agents/rules markdown files for collision")
    parser.add_argument("--rules-dir", default=".agents/rules", help="Directory containing rule files")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format")
    args = parser.parse_args()

    return run_guard(
        skills_dir=args.dir,
        threshold=args.threshold,
        warn_threshold=args.warn_threshold,
        output_json=args.json,
        scan_rules=args.scan_rules,
        rules_dir=args.rules_dir
    )


if __name__ == "__main__":
    sys.exit(main())
