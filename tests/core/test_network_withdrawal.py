# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
# Project: Synapse-Hub (https://github.com/TeeVee98/Synapse-Hub)

"""TC-55 unit tests for M87 owner-authorized withdrawal, close-vs-merge race, and cumulative recall."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import pytest

from tools.hub import network_release as nr
from tools.orchestration import network_client as nc
from tools.orchestration import network_policy as np_mod


def test_m87_tc55_withdrawal_states_close_vs_merge_race_and_private_instructions() -> None:
    dig = "a" * 64
    org_pol = np_mod.SharingPolicy("community", True, True, 1, "9001", "github")

    # Private mode gives offline instructions only, never contacts remote
    priv_pol = np_mod.resolve_sharing_policy(None)
    priv_rcpt = nc.request_withdrawal(dig, policy=priv_pol, owner_authorized=True, sequence=1)
    assert isinstance(priv_rcpt, nc.WithdrawalReceipt)
    assert priv_rcpt.state == "offline_instructions"
    assert "private" in priv_rcpt.reason.lower()
    with pytest.raises(FrozenInstanceError):
        priv_rcpt.state = "erased"  # type: ignore[misc]

    # Missing owner authorization fails closed
    with pytest.raises(PermissionError, match="owner"):
        nc.request_withdrawal(dig, policy=org_pol, owner_authorized=False, sequence=1)

    # Close-vs-merge race: merged PR requires signed recall sequence, never claims erased
    merged = nc.request_withdrawal(
        dig, policy=org_pol, owner_authorized=True, sequence=3,
        pr_number=42, remote_pr_state="merged",
    )
    assert merged.state == "merged_recall_required"
    assert merged.sequence == 3
    assert "erased" not in merged.reason.lower() or "cannot" in merged.reason.lower()

    # Open PR transitions to closed
    closed = nc.request_withdrawal(
        dig, policy=org_pol, owner_authorized=True, sequence=2,
        pr_number=42, remote_pr_state="open",
    )
    assert closed.state == "closed"

    # Already-closed repeated withdrawal is idempotent
    rep = nc.request_withdrawal(
        dig, policy=org_pol, owner_authorized=True, sequence=2,
        pr_number=42, remote_pr_state="closed",
    )
    assert rep.state == "closed"

    # Cumulative revocation persists across key rotation and recovery
    r1 = nr.append_revocation((), "1" * 64)
    r2 = nr.append_revocation(r1, dig)
    assert r2 == ("1" * 64, dig)
    assert nr.append_revocation(r2, dig) == r2
