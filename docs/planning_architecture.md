# JARVIS Lite — Multi-Step Planning Architecture (Phase 09 Part 9.2)

```
User Request
   │
   ▼
classify_instruction_complexity()
   ├─► UNSUPPORTED_OR_BLOCKED ──► Refusal (no execution)
   ├─► CLARIFICATION_REQUIRED ──► Clarifying question (AgentState.CLARIFYING)
   ├─► SINGLE_STEP / COMPOUND_DETERMINISTIC ──► build_deterministic_plan()
   └─► MULTI_STEP_REASONING ──► LocalQwenPlannerAdapter (1 repair max, JSON-only)
   │
   ▼
PlanValidator (max 8 steps, ToolRegistry schemas, DAG deps, $ref allowlist)
   │
   ▼
WorkflowExecutor (sequential, 60s exec / 180s job / 15s step monotonic budgets)
   ├─► EphemeralWorkflowResultStore ($ref resolution from verified steps)
   ├─► AgentExecutionFacade + DesktopInputOwnershipService
   └─► evaluate_retry_eligibility (read-only only, <=1/step, <=2/workflow)
```
