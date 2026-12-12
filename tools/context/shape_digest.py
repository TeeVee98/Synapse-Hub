#!/usr/bin/env python3
# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)
# Author: Thế Vị (@TeeVee98) | MIT License

"""tools/context/shape_digest.py — Structure-Aware Shape Digest Engine.

Clean-room MIT implementation providing statistical anomaly digests for large
structured payloads within strict UTF-8 byte budgets:
  1. JSON Skewed-Key / Categorical Outliers (`json_skewed`)
  2. JSON Numeric Extremes (`json_extremes`)
  3. Drain-Style Log Template Anomaly Miner (`drain_lines`)
  4. BM25-Ranked JSON Object Row Query (`query_json_rows`)
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import logging
import math
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import io
import sys
from typing import Literal

_TOOLS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO_ROOT = os.path.dirname(_TOOLS_ROOT)
for _p in (_REPO_ROOT, _TOOLS_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.core.bm25_retriever import BM25Index

if isinstance(sys.stdout, io.TextIOWrapper):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError) as exc:
        logging.getLogger(__name__).debug("stdio utf-8 reconfigure skipped: %s", exc)
if isinstance(sys.stderr, io.TextIOWrapper):
    try:
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, OSError) as exc:
        logging.getLogger(__name__).debug("stdio utf-8 reconfigure skipped: %s", exc)

SHAPE_MIN_ROWS = 20
SHAPE_RARE_MAX = 2
SHAPE_RARE_UNITS_MAX = 9
SHAPE_CATEGORICAL_MAX = 8
SHAPE_DOMINANT_RATIO = 0.90
SHAPE_SIMILARITY = 0.50
SHAPE_MAX_CLUSTERS = 64
SHAPE_COMMON_MAX = 4
SHAPE_EXTREME_KEYS = 2
_ABSENT = "(absent)"
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


@dataclass(frozen=True)
class ShapeDigestResultDTO:
    strategy: Literal["json_skewed", "json_extremes", "drain_lines", "none"]
    header: str
    digest_text: str
    rare_units_count: int
    bytes_used: int


def _utf8_bytes(text: str) -> int:
    return len(text.encode("utf-8"))


def _parse_json_object_rows(text: str) -> Optional[Tuple[List[Dict[str, object]], List[str]]]:
    stripped = text.lstrip()
    if not stripped.startswith("["):
        return None
    try:
        parsed = json.loads(stripped)
    except (ValueError, TypeError):
        return None
    if not isinstance(parsed, list) or len(parsed) < SHAPE_MIN_ROWS:
        return None
    if not all(isinstance(item, dict) for item in parsed):
        return None
    objs: List[Dict[str, object]] = parsed
    keys: List[str] = []
    seen: Set[str] = set()
    for obj in objs:
        for k in obj.keys():
            ks = str(k)
            if ks not in seen:
                seen.add(ks)
                keys.append(ks)
    return objs, keys


def _rare_from_distribution(
    total_rows: int,
    positions_by_val: Dict[str, List[int]],
    counts_by_val: Dict[str, int],
) -> List[int]:
    distinct = len(counts_by_val)
    if distinct < 2 or distinct > SHAPE_CATEGORICAL_MAX:
        return []
    ordered = sorted(counts_by_val.items(), key=lambda kv: kv[1], reverse=True)
    if distinct <= SHAPE_RARE_MAX + 1:
        top_count = ordered[0][1]
        if top_count < SHAPE_DOMINANT_RATIO * total_rows or (total_rows - top_count) > SHAPE_RARE_MAX:
            return []
        rare_indices: List[int] = []
        for val, _ in ordered[1:]:
            rare_indices.extend(positions_by_val.get(val, []))
        return rare_indices

    common = [(v, c) for v, c in ordered if c > SHAPE_RARE_MAX]
    one_offs = [(v, c) for v, c in ordered if c <= SHAPE_RARE_MAX]
    if len(common) < 2 or not one_offs:
        return []
    rare_indices = []
    for val, _ in one_offs:
        rare_indices.extend(positions_by_val.get(val, []))
    return rare_indices


def _query_terms(query: str) -> Set[str]:
    return {tok.lower() for tok in _TOKEN_RE.findall(query or "") if len(tok) >= 2}


def _rank_strings(texts: Sequence[str], query: str) -> List[float]:
    if not texts:
        return []
    terms = _query_terms(query)
    if not terms:
        return [1.0 for _ in texts]
    idx = BM25Index()
    for i, t in enumerate(texts):
        idx.add_document(str(i), "", t)
    idx.build()
    hits = idx.search(" ".join(sorted(terms)), top_k=len(texts))
    scores = [0.0 for _ in texts]
    for h in hits:
        scores[int(h["doc_id"])] = float(h["score"])
    if any(s > 0.0 for s in scores):
        return scores
    # Fallback substring overlap check
    out: List[float] = []
    for t in texts:
        tl = t.lower()
        out.append(float(sum(1 for term in terms if term in tl)))
    return out


def _fit_json_row(
    row: Dict[str, object],
    must_keep_keys: Sequence[str],
    named_keys: Set[str],
    budget_bytes: int,
) -> Optional[str]:
    whole = json.dumps(row, ensure_ascii=False, separators=(",", ":"))
    if _utf8_bytes(whole) <= budget_bytes:
        return whole
    own_keys = [str(k) for k in row.keys()]

    def priority_tier(k: str) -> int:
        if k in must_keep_keys:
            return 0
        if k in named_keys:
            return 1
        v = row[k]
        if v is None or isinstance(v, (str, int, float, bool)):
            return 2
        return 3

    ordered = sorted(own_keys, key=lambda k: (priority_tier(k), own_keys.index(k)))
    chosen: Set[str] = set()
    used = 2  # "{}"
    rendered_fields: Dict[str, str] = {}
    for k in ordered:
        frag = f"{json.dumps(k, ensure_ascii=False)}:{json.dumps(row[k], ensure_ascii=False, separators=(',', ':'))}"
        cost = _utf8_bytes(frag) + (1 if chosen else 0)
        if used + cost > budget_bytes:
            continue
        chosen.add(k)
        rendered_fields[k] = frag
        used += cost
    if not all(k in chosen for k in must_keep_keys):
        return None
    return "{" + ",".join(rendered_fields[k] for k in own_keys if k in chosen) + "}"


def _has_digit(token: str) -> bool:
    return any("0" <= ch <= "9" for ch in token)


class ShapeDigestEngine:
    """Extracts anomaly-focused digests from large JSON arrays or structured line logs."""

    def _json_skewed_shape(
        self,
        objs: List[Dict[str, object]],
        keys: List[str],
        query: str,
    ) -> Optional[Tuple[str, List[Tuple[int, str, Tuple[Dict[str, object], List[str], Set[str]]]]]]:
        outliers: Dict[int, List[str]] = {}
        for k in keys:
            pos_map: Dict[str, List[int]] = {}
            cnt_map: Dict[str, int] = {}
            is_scalar = True
            for i, obj in enumerate(objs):
                if k not in obj:
                    val_str = _ABSENT
                else:
                    v = obj[k]
                    if isinstance(v, (dict, list)):
                        is_scalar = False
                        break
                    val_str = json.dumps(v, ensure_ascii=False)
                cnt_map[val_str] = cnt_map.get(val_str, 0) + 1
                bucket = pos_map.setdefault(val_str, [])
                if len(bucket) <= SHAPE_RARE_MAX:
                    bucket.append(i)
                if len(cnt_map) > SHAPE_CATEGORICAL_MAX:
                    break
            if not is_scalar:
                continue
            for idx in _rare_from_distribution(len(objs), pos_map, cnt_map):
                outliers.setdefault(idx, []).append(k)

        if not outliers or len(outliers) > SHAPE_RARE_UNITS_MAX:
            return None

        key_scores = _rank_strings(keys, query)
        named = {k for k, s in zip(keys, key_scores) if s > 0.0}
        header = f"{len(objs)} objects {{{','.join(keys)}}}, {len(outliers)} rare:"
        units: List[Tuple[int, str, Tuple[Dict[str, object], List[str], Set[str]]]] = []
        for idx, skewed_keys in outliers.items():
            rank_text = json.dumps(objs[idx], ensure_ascii=False)
            units.append((idx, rank_text, (objs[idx], skewed_keys, named)))
        return header, units

    def _json_extremes_shape(
        self,
        objs: List[Dict[str, object]],
        keys: List[str],
        query: str,
    ) -> Optional[Tuple[str, List[Tuple[int, str, Tuple[Dict[str, object], List[str], Set[str]]]]]]:
        key_scores = _rank_strings(keys, query)
        named = {k for k, s in zip(keys, key_scores) if s > 0.0}
        picks: Dict[int, str] = {}
        used_keys = 0
        for k in keys:
            if k not in named or used_keys >= SHAPE_EXTREME_KEYS:
                continue
            if not all(
                isinstance(o.get(k), (int, float))
                and not isinstance(o.get(k), bool)
                and math.isfinite(float(o[k]))  # type: ignore[arg-type]
                for o in objs
            ):
                continue
            hi = 0
            lo = 0
            for i in range(1, len(objs)):
                val_raw = objs[i][k]
                hi_raw = objs[hi][k]
                lo_raw = objs[lo][k]
                val = float(val_raw) if isinstance(val_raw, (int, float)) else 0.0
                if val > (float(hi_raw) if isinstance(hi_raw, (int, float)) else 0.0):
                    hi = i
                if val < (float(lo_raw) if isinstance(lo_raw, (int, float)) else 0.0):
                    lo = i
            if hi == lo:
                continue
            used_keys += 1
            picks[hi] = k
            picks[lo] = k

        if not picks:
            return None
        extreme_cols = sorted(set(picks.values()))
        header = f"{len(objs)} objects {{{','.join(keys)}}}, extremes of {','.join(extreme_cols)}:"
        units: List[Tuple[int, str, Tuple[Dict[str, object], List[str], Set[str]]]] = []
        for idx, col in picks.items():
            units.append((idx, "", (objs[idx], [col], named)))
        return header, units

    def _drain_line_shape(
        self,
        text: str,
    ) -> Optional[Tuple[str, List[Tuple[int, str, str]]]]:
        lines = text.replace("\r\n", "\n").splitlines()
        if len(lines) < SHAPE_MIN_ROWS:
            return None

        clusters: List[Dict[str, Any]] = []
        groups: Dict[Tuple[int, str], List[Dict[str, Any]]] = {}

        for line_idx, raw_line in enumerate(lines):
            raw_toks = [t for t in raw_line.split(" ") if t]
            norm_toks = ["<*>" if _has_digit(t) else t for t in raw_toks]
            g_key = (len(norm_toks), norm_toks[0] if norm_toks else "")
            candidates = groups.setdefault(g_key, [])
            matched: Optional[Dict[str, Any]] = None
            for cl in candidates:
                tpl: List[str] = cl["tpl"]
                if not tpl:
                    matched = cl
                    break
                same = sum(1 for a, b in zip(tpl, norm_toks) if a == b or a == "<*>" or b == "<*>")
                if same / len(tpl) >= SHAPE_SIMILARITY:
                    matched = cl
                    break

            if matched is None:
                if len(clusters) >= SHAPE_MAX_CLUSTERS:
                    return None
                matched = {
                    "tpl": list(norm_toks),
                    "count": 0,
                    "lines": [],
                    "pos_counts": [{} for _ in raw_toks],
                    "pos_positions": [{} for _ in raw_toks],
                }
                candidates.append(matched)
                clusters.append(matched)
            else:
                tpl = matched["tpl"]
                for i in range(len(tpl)):
                    if tpl[i] != norm_toks[i]:
                        tpl[i] = "<*>"

            matched["count"] = int(matched["count"]) + 1
            line_list: List[int] = matched["lines"]
            if len(line_list) <= SHAPE_RARE_MAX:
                line_list.append(line_idx)
            pos_counts: List[Dict[str, int]] = matched["pos_counts"]
            pos_positions: List[Dict[str, List[int]]] = matched["pos_positions"]
            for i, tok in enumerate(raw_toks):
                pos_counts[i][tok] = pos_counts[i].get(tok, 0) + 1
                pos_positions[i].setdefault(tok, []).append(line_idx)

        common_clusters = [c for c in clusters if int(c["count"]) > SHAPE_RARE_MAX]
        if not common_clusters or len(common_clusters) > SHAPE_COMMON_MAX:
            return None

        rare_line_indices: Set[int] = set()
        for cl in clusters:
            if int(cl["count"]) <= SHAPE_RARE_MAX:
                rare_line_indices.update(cl["lines"])
            else:
                cnt = int(cl["count"])
                for p_cnt, p_pos in zip(cl["pos_counts"], cl["pos_positions"]):
                    rare_line_indices.update(_rare_from_distribution(cnt, p_pos, p_cnt))

        if not rare_line_indices or len(rare_line_indices) > SHAPE_RARE_UNITS_MAX:
            return None

        sorted_rare = sorted(rare_line_indices)
        header = f"{len(lines)} lines, {len(common_clusters)} common template(s), {len(sorted_rare)} rare:"
        units = [(idx, lines[idx], lines[idx]) for idx in sorted_rare]
        return header, units

    def compute_digest(
        self,
        text: str,
        query: str,
        budget_bytes: int = 256,
    ) -> Optional[ShapeDigestResultDTO]:
        """Computes a byte-bounded anomaly digest if structure is detected."""
        if not text or not text.strip() or budget_bytes <= 0:
            return None

        parsed = _parse_json_object_rows(text)
        if parsed is not None:
            objs, keys = parsed
            skewed = self._json_skewed_shape(objs, keys, query)
            if skewed is not None:
                return self._render_json_units("json_skewed", skewed[0], skewed[1], query, budget_bytes, direct=False)
            extremes = self._json_extremes_shape(objs, keys, query)
            if extremes is not None:
                return self._render_json_units("json_extremes", extremes[0], extremes[1], query, budget_bytes, direct=True)
            return None

        drain = self._drain_line_shape(text)
        if drain is not None:
            header, line_units = drain
            scores = _rank_strings([u[1] for u in line_units], query)
            order = sorted(
                [i for i, s in enumerate(scores) if s > 0.0],
                key=lambda i: (-scores[i], line_units[i][0]),
            )
            if not order:
                order = list(range(len(line_units)))
            picked: List[Tuple[int, str]] = []
            used = 0
            for i in order:
                pos, _, raw_line = line_units[i]
                formatted = f"[{pos}] {raw_line}"
                sep = 1 if picked else 0
                cost = _utf8_bytes(formatted) + sep
                if used + cost > budget_bytes:
                    continue
                picked.append((pos, formatted))
                used += cost
            if not picked:
                return None
            picked.sort(key=lambda p: p[0])
            body_lines = [p[1] for p in picked]
            if used + 1 + _utf8_bytes(header) <= budget_bytes:
                body_lines.insert(0, header)
            digest_text = "\n".join(body_lines)
            return ShapeDigestResultDTO(
                strategy="drain_lines",
                header=header,
                digest_text=digest_text,
                rare_units_count=len(picked),
                bytes_used=_utf8_bytes(digest_text),
            )
        return None

    def _render_json_units(
        self,
        strategy: Literal["json_skewed", "json_extremes"],
        header: str,
        units: List[Tuple[int, str, Tuple[Dict[str, object], List[str], Set[str]]]],
        query: str,
        budget_bytes: int,
        direct: bool,
    ) -> Optional[ShapeDigestResultDTO]:
        if direct:
            order = list(range(len(units)))
        else:
            scores = _rank_strings([u[1] for u in units], query)
            order = sorted([i for i, s in enumerate(scores) if s > 0.0], key=lambda i: (-scores[i], units[i][0]))
            if not order:
                order = list(range(len(units)))

        picked: List[Tuple[int, str]] = []
        used = 0
        for i in order:
            pos, _, payload = units[i]
            row_dict, keep_keys, named_keys = payload
            prefix = f"[{pos}] "
            sep = 1 if picked else 0
            avail = budget_bytes - used - sep - _utf8_bytes(prefix)
            if avail < 8:
                continue
            row_json = _fit_json_row(row_dict, keep_keys, named_keys, avail)
            if row_json is None:
                continue
            rendered = f"{prefix}{row_json}"
            cost = _utf8_bytes(rendered) + sep
            if used + cost > budget_bytes:
                continue
            picked.append((pos, rendered))
            used += cost

        if not picked:
            return None
        picked.sort(key=lambda p: p[0])
        body_lines = [p[1] for p in picked]
        if used + 1 + _utf8_bytes(header) <= budget_bytes:
            body_lines.insert(0, header)
        digest_text = "\n".join(body_lines)
        return ShapeDigestResultDTO(
            strategy=strategy,
            header=header,
            digest_text=digest_text,
            rare_units_count=len(picked),
            bytes_used=_utf8_bytes(digest_text),
        )

    def query_json_rows(
        self,
        text: str,
        query: str,
        max_rows: int = 5,
        row_budget_bytes: int = 800,
        offset: int = 0,
    ) -> Optional[ShapeDigestResultDTO]:
        """BM25-ranks objects in a JSON array and formats matching rows within budget."""
        parsed = _parse_json_object_rows(text)
        if parsed is None or not query or not query.strip():
            return None
        objs, keys = parsed
        row_texts = [json.dumps(o, ensure_ascii=False) for o in objs]
        scores = _rank_strings(row_texts, query)
        matched = sorted([i for i, s in enumerate(scores) if s > 0.0], key=lambda i: (-scores[i], i))
        if not matched:
            return None
        named = {k for k, s in zip(keys, _rank_strings(keys, query)) if s > 0.0}
        header = f"{len(objs)} objects {{{','.join(keys)}}}:"
        lines: List[str] = [header]
        page = matched[max(0, offset) : max(0, offset) + max(1, max_rows)]
        rendered_count = 0
        for idx in page:
            row_str = _fit_json_row(objs[idx], [], named, max(32, row_budget_bytes))
            if row_str is None:
                continue
            lines.append(f"[{idx}] {row_str}")
            rendered_count += 1
        if rendered_count == 0:
            return None
        digest_text = "\n".join(lines)
        return ShapeDigestResultDTO(
            strategy="json_skewed",
            header=header,
            digest_text=digest_text,
            rare_units_count=rendered_count,
            bytes_used=_utf8_bytes(digest_text),
        )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Synapse Structure-Aware Shape Digest Engine")
    parser.add_argument("--file", required=True, help="Path to JSON or log file")
    parser.add_argument("--query", default="", help="Focus query terms")
    parser.add_argument("--budget", type=int, default=256, help="Maximum UTF-8 byte budget")
    parser.add_argument("--json", action="store_true", help="Emit JSON result")
    args = parser.parse_args(list(argv) if argv is not None else None)

    if not os.path.isfile(args.file):
        sys.stderr.write(f"File not found: {args.file}\n")
        return 1
    with open(args.file, "r", encoding="utf-8", errors="replace") as fh:
        raw = fh.read()
    engine = ShapeDigestEngine()
    res = engine.compute_digest(raw, query=args.query, budget_bytes=args.budget)
    if res is None:
        payload = {"strategy": "none", "header": "", "digest_text": "", "rare_units_count": 0, "bytes_used": 0}
    else:
        payload = {
            "strategy": res.strategy,
            "header": res.header,
            "digest_text": res.digest_text,
            "rare_units_count": res.rare_units_count,
            "bytes_used": res.bytes_used,
        }
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(payload["digest_text"] or "[NO_STRUCTURE_DIGEST]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
