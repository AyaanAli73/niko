# Desktop Input Ownership (Phase 09, Part 9.1)

## Exclusive Lease (`DesktopInputOwnershipService`)
`jarvis_lite/agent/input_ownership.py` issues opaque `InputOwnershipLease` tokens bound to `owning_job_id`, `request_generation`, and `ownership_generation`.
- Conflicting acquisitions raise `OWNERSHIP_CONFLICT`.
- Cross-job or forged releases raise `OWNERSHIP_FORGED`.
- Unverified cleanup blocks subsequent acquisitions (`CLEANUP_UNVERIFIED`).

## Process-Boundary Limitation
`DesktopInputOwnershipService` coordinates in-process execution inside the owning `JarvisApplication` process; independent external Python processes are not synchronized by this in-memory lease.
