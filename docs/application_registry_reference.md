# Application Registry Reference (Phase 02, Part 2.1)

## Supported Applications (13 Built-in Definitions)
### Essential Tier
- `google_chrome` (`BROWSER`): `chrome`, `google chrome`, `chrome browser`, `क्रोम`
- `microsoft_edge` (`BROWSER`): `edge`, `microsoft edge`, `edge browser`, `msedge`
- `vscode` (`DEVELOPMENT`): `vscode`, `vs code`, `visual studio code`, `code editor`
- `notepad` (`PRODUCTIVITY`): `notepad`, `note pad`, `text editor`, `नोटपैड`
- `calculator` (`SYSTEM_UTILITY`): `calculator`, `calc`, `कैलकुलेटर`
- `file_explorer` (`FILE_MANAGER`): `file explorer`, `explorer`, `files`, `windows explorer`, `फाइल एक्सप्लोरर`

### Extended Tier (Optional)
- `mozilla_firefox`, `brave`, `paint`, `task_manager`, `windows_settings`, `vlc`, `spotify`

### Generic Browser Alias
- `browser` / `web browser` resolves to `[applications].preferred_browser` (default `google_chrome`).

## Discovery Order & Launch Methods
1. Explicit validated local path (when provided).
2. Read-only `winreg` `HKCU`/`HKLM` `App Paths` (64-bit and 32-bit views).
3. Candidate installation paths expanded safely via environment variables (`%ProgramFiles%`, `%LocalAppData%`, `%SystemRoot%`).
4. Registered packaged AUMID (where defined).

Approved launch methods: `DIRECT_EXECUTABLE` (`subprocess.Popen(..., shell=False)`), `FIXED_WINDOWS_BROKER` (`explorer.exe ms-settings:`), and `PACKAGED_APP_ACTIVATION`.

## Limitations
- Start Menu `.lnk` shortcut resolution is not implemented without an extra COM dependency.
- Custom user-added application config (`allow_custom_applications`) is disabled by default (`false`).
- Window manipulation (focus, minimize, maximize, close) belongs to Part 2.2.
