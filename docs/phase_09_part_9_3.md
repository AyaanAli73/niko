# Phase 09, Part 9.3 — Intelligent Context Awareness & Conversational Follow-Up Resolution

## 1. Objective & Scope
Part 9.3 extends `AgentController` (Part 9.1) and `WorkflowExecutor` (Part 9.2) with bounded, ephemeral, short-term conversational context across jobs — without SQLite persistence, vector databases, or background monitoring loops (persistent memory belongs to Part 9.4).

## 2. Architecture & Added Files
- `niko/agent/context/models.py`: Typed immutable contracts (`ContextRecord`, `VerifiedResultSet`, `ResultDescriptor`, `SelectionContext`, `ClarificationState`, `ParsedReference`, `ContextResolutionResult`).
- `niko/agent/context/store.py`: Thread-safe bounded `ShortTermContextStore` (`ttl_seconds=120`, `max_lifetime_seconds=300`, `max_context_records=20`, `max_result_sets=5`, `max_results_per_set=20`, `max_context_bytes=32768`).
- `niko/agent/context/reference_parser.py` & `classifier.py`: Multilingual Hindi/Hinglish/English follow-up classification, negation/correction preservation, and false-positive search guards.
- `niko/agent/context/freshness.py` & `clarification.py`: TTL, page/session, and foreground-window freshness verification plus generation-bound clarifications.
- `niko/agent/context/resolver.py`: Rules-first `DeterministicContextResolver` + `OptionalQwenContextResolver` (reusing `LocalModelService`, strictly rejecting unknown candidate IDs).
- `niko/agent/context/publisher.py` & `manager.py`: Cross-job `ContextPublisher` (never publishes cancelled/unverified steps) and `ContextManager`.
- CLIs: `scripts/inspect_context.py`, `scripts/benchmark_context.py`.

## 3. Intra-Workflow (Part 9.2) vs Cross-Job (Part 9.3) References
- **Part 9.2 (`EphemeralWorkflowResultStore`)**: Strictly bound to one `(job_id, plan_id)`, cleared in `finally` on workflow completion.
- **Part 9.3 (`ContextPublisher` -> `ShortTermContextStore`)**: Extracts only sanitized, immutable contextual descriptors at verified job boundaries. Cross-job descriptors are contextual evidence only, never reusable execution handles or inherited approvals.
