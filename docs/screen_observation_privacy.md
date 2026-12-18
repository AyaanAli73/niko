# Screen Observation Privacy & Security (Phase 08, Part 8.1)

## Protected Windows & Processes (`privacy_policy.py`)
- Rejects secure desktops, lock screens, UAC prompts (`consent.exe`, `credentialuibroker.exe`, `logonui.exe`, `lockapp.exe`), password managers (`keepass.exe`, `keepassxc.exe`, `1password.exe`, `bitwarden.exe`, `lastpass.exe`), and credential dialogs before creating a UIA root.

## Two-Stage Privacy-Aware Property Inspection
- **Stage A (Structural)**: Reads only `RuntimeId`, `ControlType`, `IsPassword`, `AutomationId`, and `ClassName`.
- **Stage B (Metadata)**: Skips `get_name()` completely on `IsPassword=True`, credential-keyword fields, `EDIT`, `DOCUMENT`, and restricted branches (`SENSITIVE_PASSWORD_OMITTED`, `RESTRICTED_TEXT_REDACTED`, `PROTECTED_BRANCH_OMITTED`). Never requests `ValuePattern.Value` or `TextPattern` text.
- **Untrusted Screen Content**: Accessibility labels are treated strictly as untrusted data and never executed as assistant instructions (`allow_model_direct_observation = false`).
- **Memory-Only Storage**: `save_observations = false`, `persist_raw_tree = false`, `log_control_contents = false`.
