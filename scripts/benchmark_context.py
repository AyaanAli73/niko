"""Lightweight benchmark for Part 9.3 context classification, lookup & resolution."""

from __future__ import annotations

import json
import sys
import time

from niko.agent.context.manager import ContextManager
from niko.agent.context.models import (
    ContextRecord,
    ContextType,
    ResultDescriptor,
    VerifiedResultSet,
)
from niko.config import ConfigurationManager


def main() -> int:
    cfg = ConfigurationManager().load().config
    mgr = ContextManager(config=cfg)
    now = time.monotonic()

    rec = mgr.store.publish_record(
        ContextRecord(
            context_id="ctx_bench",
            context_type=ContextType.BROWSER_SEARCH_CONTEXT,
            source_job_id="job_bench",
            source_plan_id="plan_bench",
            source_step_id="s1",
            created_at_monotonic=now,
            last_verified_monotonic=now,
            expires_at_monotonic=now + 120.0,
            max_lifetime_monotonic=now + 300.0,
            context_generation=0,
            app_identity="youtube",
            browser_session_id="sess_1",
            browser_page_id="page_1",
            query_text="Python tutorial",
        )
    )
    mgr.store.publish_result_set(
        VerifiedResultSet(
            result_set_id="rs_bench",
            originating_context_id=rec.context_id,
            source_job_id="job_bench",
            app_identity="youtube",
            browser_session_id="sess_1",
            originating_page_id="page_1",
            verified_query="Python tutorial",
            observation_generation=rec.context_generation,
            results=tuple(
                ResultDescriptor(
                    result_id=f"vid_{i}",
                    ordinal=i,
                    result_type="video",
                    display_label=f"Python Video {i}",
                    safe_target_descriptor=f"vid_{i}",
                    result_set_id="rs_bench",
                    app_identity="youtube",
                    verification_provenance="bench",
                )
                for i in range(1, 6)
            ),
            is_complete_set=True,
            created_at_monotonic=now,
            expires_at_monotonic=now + 120.0,
            max_lifetime_monotonic=now + 300.0,
        )
    )

    t0 = time.perf_counter()
    for _ in range(100):
        mgr.resolve_user_input("Doosri video chalao")
    ordinal_ms = ((time.perf_counter() - t0) * 1000.0) / 100.0

    t1 = time.perf_counter()
    for _ in range(100):
        mgr.resolve_user_input("Calculator kholo")
    indep_ms = ((time.perf_counter() - t1) * 1000.0) / 100.0

    print(
        json.dumps(
            {
                "avg_ordinal_followup_ms": round(ordinal_ms, 4),
                "avg_independent_command_ms": round(indep_ms, 4),
                "context_stats": mgr.get_status(),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
