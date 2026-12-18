"""Tests for Part 9.1 exclusive DesktopInputOwnership lease & forgery prevention."""

from __future__ import annotations

import pytest

from jarvis_lite.agent.errors import AgentError
from jarvis_lite.agent.input_ownership import DesktopInputOwnershipService, InputOwnershipLease


def test_exclusive_ownership_blocks_conflict_and_forgery() -> None:
    own = DesktopInputOwnershipService()
    lease_a = own.acquire(job_id="job-a", request_generation=1, allowed_operation_scope="mouse")
    assert own.validate(lease_a) is True

    with pytest.raises(AgentError) as exc_conf:
        own.acquire(job_id="job-b", request_generation=2, allowed_operation_scope="keyboard")
    assert exc_conf.value.code == "OWNERSHIP_CONFLICT"

    forged = InputOwnershipLease(
        lease_id="fake",
        owning_job_id="job-b",
        request_generation=2,
        ownership_generation=1,
        acquisition_timestamp=0.0,
        allowed_operation_scope="mouse",
    )
    with pytest.raises(AgentError) as exc_forg:
        own.release(forged)
    assert exc_forg.value.code == "OWNERSHIP_FORGED"

    # Unverified cleanup blocks subsequent acquisition
    own.release(lease_a, cleanup_verified=False, reason="Key up failed")
    with pytest.raises(AgentError) as exc_blk:
        own.acquire(job_id="job-c", request_generation=3)
    assert exc_blk.value.code == "CLEANUP_UNVERIFIED"
