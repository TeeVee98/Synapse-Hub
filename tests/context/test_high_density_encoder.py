# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""4-scenario tests for M1: TOON prefix interning legend & honest token telemetry."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
import json
import os
import sys
from unittest.mock import patch

import pytest

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from tools.context import high_density_encoder as hde
from tools.context import token_telemetry as tt


def test_positive_legend_interning_and_round_trip() -> None:
    """Positive: repeated slash-delimited prefixes are interned and round-trip identically."""
    assert hasattr(hde, "CompactEncodingResultDTO"), "CompactEncodingResultDTO missing"
    assert hasattr(hde, "encode_toon_with_legend"), "encode_toon_with_legend missing"
    assert hasattr(hde, "decode_toon_with_legend"), "decode_toon_with_legend missing"
    records = [
        {"path": f"tools/context/module_{i}.py", "status": "ok", "count": i, "flag": i % 2 == 0}
        for i in range(6)
    ]
    res = hde.encode_toon_with_legend(records, min_savings_pct=15.0)
    assert isinstance(res, hde.CompactEncodingResultDTO)
    assert res.used_compact is True
    assert res.savings_pct >= 15.0
    assert any(prefix == "tools/context/" for _handle, prefix in res.legend)
    assert res.legend[0] == ("@1", "tools/context/")
    assert "@0" not in res.encoded
    assert res.encoded.count("@1") >= 7
    with pytest.raises(FrozenInstanceError):
        res.used_compact = False  # type: ignore[misc]
    decoded = hde.decode_toon_with_legend(res.encoded)
    assert decoded == records
    # Verify exact prefix extraction boundaries
    assert hde._extract_dir_prefix("") is None
    assert hde._extract_dir_prefix("plain_no_slash") is None
    assert hde._extract_dir_prefix("@src/models/a.py") is None
    assert hde._extract_dir_prefix("a/b/c.py") is None
    assert hde._extract_dir_prefix("src/models/a.py") == "src/models/"
    # HighDensityEncoder classmethod wrappers stay consistent
    via_cls = hde.HighDensityEncoder.encode_with_legend(records, min_savings_pct=15.0)
    assert via_cls == res
    assert hde.HighDensityEncoder.decode_with_legend(res.encoded) == records


def test_negative_invalid_and_non_prefix_inputs_fallback_safely() -> None:
    """Negative: malformed payload decodes to [] and uncompressible records fall back to JSON."""
    assert hasattr(hde, "decode_toon_with_legend"), "decode_toon_with_legend missing"
    assert hasattr(hde, "encode_toon_with_legend"), "encode_toon_with_legend missing"
    assert hde.decode_toon_with_legend("not a valid toon payload") == []
    assert hde.decode_toon_with_legend("") == []
    non_dict = hde.encode_toon_with_legend(["not_a_dict"])  # type: ignore[list-item]
    assert non_dict.used_compact is False
    assert non_dict.legend == ()
    assert json.loads(non_dict.encoded) == ["not_a_dict"]
    tiny = [{"a": 1}]
    res = hde.encode_toon_with_legend(tiny, min_savings_pct=15.0)
    assert res.used_compact is False
    assert res.legend == ()
    assert json.loads(res.encoded) == tiny
    literal_at = [
        {"handle": "@user_literal", "path": "src/models/alpha.py"},
        {"handle": "@999", "path": "src/models/beta.py"},
    ]
    enc = hde.encode_toon_with_legend(literal_at, min_savings_pct=1.0)
    decoded = hde.decode_toon_with_legend(enc.encoded) if enc.used_compact else json.loads(enc.encoded)
    assert decoded == literal_at


def test_boundary_empty_and_exact_threshold_fallback() -> None:
    """Boundary: empty list, single-occurrence prefix, and high min_savings_pct threshold."""
    assert hasattr(hde, "encode_toon_with_legend"), "encode_toon_with_legend missing"
    assert hasattr(hde, "decode_toon_with_legend"), "decode_toon_with_legend missing"
    empty_res = hde.encode_toon_with_legend([])
    assert empty_res.used_compact is False
    assert empty_res.encoded == "[]"
    assert empty_res.legend == ()
    assert empty_res.savings_pct == 0.0

    unique_recs = [
        {"path": "alpha_dir/one.py", "note": "first long note payload"},
        {"path": "beta_dir/two.py", "note": "second long note payload"},
    ]
    res_unique = hde.encode_toon_with_legend(unique_recs, min_savings_pct=99.9)
    assert res_unique.used_compact is False
    assert res_unique.legend == ()
    assert json.loads(res_unique.encoded) == unique_recs

    nested = [
        {"path": f"packages/core/item_{i}.ts", "meta": {"ok": True}, "empty": None}
        for i in range(5)
    ]
    enc_nested = hde.encode_toon_with_legend(nested, min_savings_pct=10.0)
    assert enc_nested.used_compact is True
    round_trip = hde.decode_toon_with_legend(enc_nested.encoded)
    assert round_trip[0]["meta"] == {"ok": True}
    assert round_trip[0]["path"] == "packages/core/item_0.ts"
    assert round_trip[0]["empty"] == ""


def test_resilience_honest_savings_telemetry_offline() -> None:
    """CLI/Resilience: HonestSavingsReceiptDTO reports explicit savings_basis offline without negative clamping bugs."""
    assert hasattr(tt, "BYTES_PER_TOKEN_BY_LANGUAGE"), "BYTES_PER_TOKEN_BY_LANGUAGE missing"
    assert hasattr(tt, "HonestSavingsReceiptDTO"), "HonestSavingsReceiptDTO missing"
    assert hasattr(tt, "estimate_honest_savings"), "estimate_honest_savings missing"
    assert "python" in tt.BYTES_PER_TOKEN_BY_LANGUAGE
    assert "generic" in tt.BYTES_PER_TOKEN_BY_LANGUAGE
    assert 1.5 <= tt.BYTES_PER_TOKEN_BY_LANGUAGE["python"] <= 5.0

    raw = "def example():\n    return 'payload'\n" * 20
    served = "def example():\n    return 'payload'\n"
    receipt = tt.estimate_honest_savings(
        "context_slicer",
        raw,
        served,
        language="python",
        savings_basis="modeled_baseline",
        provider_observed=False,
    )
    assert isinstance(receipt, tt.HonestSavingsReceiptDTO)
    assert receipt.tool_name == "context_slicer"
    assert receipt.raw_tokens > receipt.served_tokens
    assert receipt.saved_tokens == receipt.raw_tokens - receipt.served_tokens
    assert receipt.savings_basis == "modeled_baseline"
    assert receipt.provider_observed is False
    with pytest.raises(FrozenInstanceError):
        receipt.saved_tokens = 999  # type: ignore[misc]
    as_dict = receipt.to_dict()
    assert as_dict["savings_basis"] == "modeled_baseline"
    assert as_dict["saved_tokens"] == receipt.saved_tokens

    # Default arguments must preserve provider_observed=False and empty strings return 0 tokens
    default_rcpt = tt.estimate_honest_savings("def_tool", "hello world", "hi")
    assert default_rcpt.provider_observed is False
    assert default_rcpt.savings_basis == "modeled_baseline"
    empty_rcpt = tt.estimate_honest_savings("empty_tool", "", "")
    assert empty_rcpt.raw_tokens == 0
    assert empty_rcpt.served_tokens == 0
    assert empty_rcpt.saved_tokens == 0

    # Heuristic fallback clamps minimum 1 token on non-empty short strings
    tiny_heur = tt.estimate_honest_savings("tiny_h", "a", "a", savings_basis="heuristic_bytes_per_4")
    assert tiny_heur.raw_tokens == 1
    assert tiny_heur.served_tokens == 1
    assert tiny_heur.saved_tokens == 0

    # Token estimator failure triggers offline calibrated ratio fallback (including min 1 token)
    with patch("tools.core.token_estimator.count_tokens", side_effect=RuntimeError("offline")):
        fb_rcpt = tt.estimate_honest_savings("fb_tool", "x", "x", language="python")
        assert fb_rcpt.raw_tokens == 1
        assert fb_rcpt.served_tokens == 1
        fb_big = tt.estimate_honest_savings("fb_big", "x" * 355, "x" * 71, language="python")
        assert fb_big.raw_tokens == 100
        assert fb_big.served_tokens == 20
        assert fb_big.saved_tokens == 80

    expanded = tt.estimate_honest_savings(
        "tiny_tool", "hi", "hello world expanded text", savings_basis="observed_bpe", provider_observed=True
    )
    assert expanded.saved_tokens == 0
    assert expanded.savings_basis == "observed_bpe"
    assert expanded.provider_observed is True

    heur = tt.estimate_honest_savings(
        "h_tool", "a" * 400, "a" * 100, language="unknown_lang", savings_basis="heuristic_bytes_per_4"
    )
    assert heur.raw_tokens == 100
    assert heur.served_tokens == 25
    assert heur.saved_tokens == 75
    assert heur.savings_basis == "heuristic_bytes_per_4"
