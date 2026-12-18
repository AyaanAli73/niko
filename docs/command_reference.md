# JARVIS Lite Command Reference (Phase 01, Part 1.4)

## General Commands
- **`general.help`** (`help`, `commands`, `madad`, `मदद`, `what can you do`)
  - Usage: `help` or `help <command>`
- **`general.greet`** (`hello`, `hi`, `hey`, `hello jarvis`, `namaste`, `kaise ho`, `कैसे हो`)
  - Usage: `hello jarvis`
- **`general.about`** (`about`, `who are you`, `tum kaun ho`)
- **`general.version`** (`version`, `app version`)
- **`general.capabilities`** (`capabilities`, `features`)

## System Information Commands
- **`system.status`** (`status`, `system status`, `jarvis status`, `system ka status batao`, `सिस्टम स्टेटस`)
- **`system.hardware`** (`hardware`, `hardware info`, `system hardware`)
- **`system.memory`** (`ram`, `memory`, `show ram`, `available ram`, `ram kitni hai`, `system ki ram batao`, `रैम बताओ`)
- **`system.cpu`** (`cpu`, `processor`, `cpu usage`, `cpu kitna use ho raha hai`)
- **`system.storage`** (`storage`, `disk space`, `free storage`, `kitni storage available hai`)
- **`system.resources`** (`resources`, `resource budget`, `budgets`)

## Configuration & Diagnostics Commands
- **`config.show`** (`config`, `show config`, `configuration`, `settings dikhao`)
  - Flags: `--effective`, `--sources`, `--validate`
- **`config.profile`** (`profile`, `performance profile`, `current mode`, `kaunsa mode active hai`)
- **`diagnostics.doctor`** (`doctor`, `health`, `health check`)
- **`diagnostics.environment`** (`environment`, `env`, `verify environment`)
- **`diagnostics.summary`** (`diagnostics`, `audit`)

## Session Commands
- **`session.info`** (`session`, `session info`)
- **`session.clear`** (`clear`, `cls`) — Interactive mode only
- **`session.exit`** (`exit`, `quit`, `bye`, `goodbye`, `jarvis band ho jao`, `assistant close karo`) — Exits JARVIS Lite only (never shuts down Windows)

## Application Commands (Phase 02, Part 2.1)
- **`apps.open`** (`open <app>`, `launch <app>`, `start <app>`, `<app> kholo`, `<app> chalu karo`, `<app> open karo`, `क्रोम खोलो`, `नोटपैड खोलो`, `कैलकुलेटर खोलो`; flag `--dry-run`)
- **`apps.list`** (`apps`, `list apps`, `available apps`, `show supported apps`, `installed apps`; flags `--available`, `--supported`, `--category`, `--refresh`)
- **`apps.info`** (`app info <app>`; flag `--refresh`)
- **`apps.status`** (`app status <app>`, `<app> status`, `is <app> running`, `<app> installed hai kya`; flag `--refresh`)

## Window Management Commands (Phase 02, Part 2.2)
- **`windows.list`** (`windows`, `list windows`, `running windows`; flags `--visible`, `--minimized`, `--maximized`, `--app`)
- **`windows.active`** (`active window`, `current window`, `abhi kaunsa app active hai`)
- **`windows.focus`** (`focus <app|W1>`, `switch to <app>`, `<app> saamne lao`; flag `--dry-run`)
- **`windows.minimize`** (`minimize <app|W1>`, `<app> minimize karo`, `<app> chhota karo`; flag `--dry-run`)
- **`windows.maximize`** (`maximize <app|W1>`, `<app> maximize karo`, `<app> bada kar do`; flag `--dry-run`)
- **`windows.restore`** (`restore <app|W1>`, `<app> normal karo`, `<app> restore karo`; flag `--dry-run`)
- **`windows.move`** (`move <app|W1> to <x> <y>`; flag `--dry-run`)
- **`windows.resize`** (`resize <app|W1> <w> <h>`, `<app> ka size <w> by <h> karo`; flag `--dry-run`)
- **`windows.place`** (`snap <app|W1> <left|right|center>`, `center <app>`, `<app> left side mein rakho`; flag `--dry-run`)
- **`windows.move_to_monitor`** (`move <app|W1> to monitor <1|2|primary>`; flag `--dry-run`)
- **`windows.close`** (`close <app|W1>`, `<app> band karo`; requires `yes`/`no` confirmation; graceful `WM_CLOSE` only)
- **`monitors.list`** (`monitors`, `list monitors`)

## Keyboard and Mouse Commands (Phase 02, Part 2.3)
- **`mouse.position`** (`mouse position`, `cursor position`, `cursor kahan hai`)
- **`mouse.move`** (`move mouse to <x> <y>`, `move cursor to <x> <y>`; flags `--dry-run`, `--client`)
- **`mouse.move_relative`** (`move mouse by <dx> <dy>`, `move cursor by <dx> <dy>`; flag `--dry-run`)
- **`mouse.click`** (`click`, `left click`, `right click`, `middle click`, `click at <x> <y> [in <target>]`, `click twice`; flag `--dry-run`)
- **`mouse.double_click`** (`double click [at <x> <y>]`; flag `--dry-run`)
- **`mouse.scroll`** (`scroll <up|down|left|right> [steps] [in <target>]`, `neeche scroll karo`, `upar scroll karo`; flag `--dry-run`)
- **`mouse.drag`** (`drag mouse from <x1> <y1> to <x2> <y2>`; flag `--dry-run`)
- **`keyboard.press`** (`press <key> in <target>`, `<target> mein <key> press karo`; flag `--dry-run`)
- **`keyboard.repeat`** (`press <key> <N> times in <target>`, `<target> mein <key> <N> baar dabao`; flag `--dry-run`)
- **`keyboard.shortcut`** (`press <shortcut> in <target>`, `<target> mein <shortcut> dabao`; flag `--dry-run`)
- **`keyboard.type_text`** (`type "<text>" into <target>`, `<target> mein "<text>" likho`, `<target> mein "<text>" type karo`; flag `--dry-run`)
- **`automation.stop`** (`stop automation`, `emergency stop`, `automation stop`, `ruko`)

## System Controls Commands (Phase 02, Part 2.4)
- **`audio.get_volume`** (`volume`, `get volume`, `current volume`, `system volume`, `volume kitna hai`, `sound kitna hai`, `अभी वॉल्यूम कितना है`)
- **`audio.set_volume`** (`set volume to <0-100>`, `volume <0-100>`, `वॉल्यूम <N> प्रतिशत करो`; flag `--dry-run`)
- **`audio.increase_volume`** (`volume up`, `increase volume [by N]`, `awaaz thodi badhao`; flag `--dry-run`)
- **`audio.decrease_volume`** (`volume down`, `decrease volume [by N]`, `awaaz kam karo`, `आवाज़ कम करो`; flag `--dry-run`)
- **`audio.get_mute` / `audio.mute` / `audio.unmute`** (`mute status`, `mute`, `sound mute kar do`, `awaaz band karo`, `unmute`, `sound chalu karo`; flag `--dry-run`)
- **`audio.list_devices`** (`audio devices`, `list audio devices`, `current audio device`, `kaunsa speaker connected hai`)
- **`audio.confirm`** (`confirm volume`, `confirm unmute`, `confirm audio`)
- **`display.list` / `display.get_brightness` / `display.set_brightness` / `display.increase_brightness` / `display.decrease_brightness`** (`displays`, `brightness`, `set brightness to <N>`, `brightness up/down`; disabled by default in config; flag `--dry-run`)
- **`battery.status` / `power.status`** (`battery`, `battery status`, `battery kitni bachi hai`, `बैटरी कितनी बची है`, `power status`)
- **`media.status` / `media.play` / `media.pause` / `media.next` / `media.previous`** (`media status`, `play music`, `pause music`, `pause spotify`, `next song`, `previous song`; disabled by default; flag `--dry-run`)
- **`power.lock` / `power.sleep` / `power.hibernate` / `power.shutdown` / `power.restart` / `power.confirm`** (`shutdown computer --dry-run`, `computer band karo`, `lock computer --dry-run`, `confirm shutdown`; disabled by default; `--force` blocked)
- **`system.clarify`** (`band karo` prompts for clarification)

> **Unified Execution Architecture (Part 2.5)**: Core state-changing commands (e.g., `apps.open`, `audio.set_volume`) and programmatic tool calls route through `ToolRequest` -> `ToolRegistry` -> `ToolExecutor` -> `ActionResult` via `jarvis_lite/commands/tool_adapter.py`. CLI developer tools: `scripts.inspect_tools`, `scripts.validate_tool_request`, `scripts.export_tool_schemas`, `scripts.automation_sandbox`, and `scripts.automation_quality_gate`.

## Browser Launch & Safe Navigation Commands (Phase 03, Part 3.1)
- **`browser.launch`** (`launch automation browser [chrome|edge]`, `open chrome in automation mode`, `automation browser kholo`; flags `--dry-run`, `--headless`, `--persistent`, `--ephemeral`)
- **`browser.open_url` / `browser.navigate`** (`open youtube`, `youtube kholo`, `open https://example.com`, `open google.com`, `navigate browser to <url>`, `visit url <url>`; flags `--dry-run`, `--mode default`, `--default`, `--headless`)
- **`browser.open_external`** (`open <url> normally`, `open <url> in default browser`; unverified OS fallback)
- **`browser.status` / `browser.current_url` / `browser.page_info`** (`browser status`, `browser backends`, `current url`, `abhi kaunsa url khula hai`, `page info`)
- **`browser.close`** (`close automation browser`, `automation browser band karo`; closes only JARVIS-owned session)

## Google & YouTube Search Commands (Phase 03, Part 3.2)
- **`browser.search`** (`search Google for <query>`, `search <query> on YouTube`, `Google par <query> search karo`, `YouTube par <query> dhundo`, `गूगल पर <query> खोजो`, `यूट्यूब पर <query> सर्च करो`; flags `--dry-run`, `--default`, `--mode default`; suffixes `normally` / `in default browser`)
- **`browser.last_search`** (`last search`, `last YouTube search`, `last Google search`, `maine abhi kya search kiya`)
- **`browser.repeat_search`** (`repeat last search`, `search again`, `last search dobara karo`; flag `--dry-run`)
- **`browser.clear_search`** (`clear search context`, `clear search state`)

## Scoped File Discovery & Safe Mutations (Phase 04, Parts 4.1–4.2)
- **`files.list_roots`** (`list approved folders`, `which folders can you search`, `kaunse folders approved hain`)
- **`files.find`** (`Find report.pdf in Downloads`, `search Python files on Desktop`, `Downloads mein PDF dhundo`, `डाउनलोड्स में पीडीएफ ढूंढो`; flags `--dry-run`)
- **`files.list_directory`** (`what is inside Downloads`, `list folders on Desktop`)
- **`files.get_metadata`** (`file 2 details`, `metadata of resume.pdf`)
- **`files.find_latest` / `files.search_status` / `files.clear_search_context`** (`latest PDF in Downloads`, `file search status`, `clear file search context`)
- **`files.create_folder`** (`create folder Python Projects on Desktop`, `Desktop par Python Projects folder banao`, `डेस्कटॉप पर नया प्रोजेक्ट नाम का फोल्डर बनाओ`; flag `--dry-run`)
- **`files.create_file`** (`create notes.txt in Downloads`, `create a text file named Notes in Documents`, `Downloads mein notes.txt file banao`, `डाउनलोड्स में नोट्स नाम की टेक्स्ट फाइल बनाओ`; flag `--dry-run`)
- **`files.rename_file` / `files.rename_folder` / `files.rename_confirm`** (`rename report.txt to project.txt in Documents`, `rename file 2 to notes.txt`, `second file ka naam notes.txt kar do`, `rename folder Old Project to New Project on Desktop`, `confirm file rename`; flag `--dry-run`)
- **`files.last_mutation` / `files.mutation_capabilities`** (`show last file operation`, `last file operation batao`, `check folder creation --dry-run`)

## Safe Text Editing & Unicode GUI Typing (Phase 04, Part 4.3)
- **`files.read_text`** (`Read notes.txt in Documents`, `Read file 1`, `Documents mein notes.txt padho`; flag `--dry-run`)
- **`files.create_text`** (`Create a new text file summary.txt on Documents with "Daily summary"`, `Documents mein summary.txt naam ki file banao aur usmein "Daily summary" likho`; flag `--dry-run`)
- **`files.initialize_text`** (`Write "Hello World" into empty.txt in Documents`, `empty.txt mein "Hello World" likho`; writes strictly to 0-byte files)
- **`files.append_text`** (`Append "Meeting at 5 PM" to notes.txt in Documents`, `Documents mein notes.txt mein "Meeting at 5 PM" jodo`; backed up + atomic)
- **`files.replace_text`** (`Replace [first|all] "Hello" with "Namaste" in notes.txt in Documents`, `notes.txt mein "Hello" ko "Namaste" se badlo`)
- **`files.replace_content` / `files.replace_confirm`** (`Replace the entire content of notes.txt in Documents with "Fresh content"`, `confirm text replacement`)
- **`files.preview_edit` / `files.last_edit`** (`Preview the text edit`, `Show last text operation`, `last text operation batao`)
- **`text.type` / `text.inspect_target`** (`Type Unicode "नमस्ते दुनिया" into Notepad`, `Type multiline "Line 1\nLine 2" into Notepad`, `Notepad mein "मेरा नाम अयान है।" type karo`, `Use clipboard paste to type "नमस्ते" into Notepad`, `inspect text target in notepad`, `typing rok do` -> `automation.stop`)

## Document & PDF Operations (Phase 04, Part 4.4)
- **`documents.open`** (`Open first PDF`, `Open first PDF in Chrome`, `Downloads mein Notes.txt Notepad mein kholo`, `डाउनलोड्स में से पहला पीडीएफ खोलो`; flag `--dry-run`)
- **`documents.get_metadata`** (`Show document metadata`, `document metadata batao`; OS metadata without PDF body parsing; flag `--dry-run`)
- **`documents.status` / `documents.clear_context` / `documents.inspect_viewers`** (`Show current document`, `Clear document context`, `List document viewers`)
- **`documents.pdf_metadata` / `documents.pdf_page_count`** (`Get PDF metadata`, `Show page count of this PDF`, `Is this PDF encrypted`, `PDF mein kitne pages hain`; requires optional `pypdf` & permission)
- **`documents.pdf_extract_text`** (`Read page 2 of this PDF`, `Read pages 1 to 3 of this PDF`, `Is PDF ke page 2 se text padho`, `इस पीडीएफ का पेज 2 पढ़ो`; bounded 1-based pages; `Stop PDF extraction` / `पीडीएफ पढ़ना रोक दो` -> `automation.stop`)
- **`documents.pdf_search`** (`Search for "budget" in this PDF`, `Is PDF mein budget search karo`, `पीडीएफ में budget खोजो`; literal Unicode search)

## Reusable Workflows (Phase 04, Part 4.5)
- `list workflows` / `workflows dikhao` → `workflows.list`
- `inspect workflow <id>` / `preview workflow <id> ...` → `workflows.inspect` / `workflows.preview`
- `run workflow <id> ...` / `setup python project <name> in <root>` / `start study workspace` / `setup web project <name>` / `start coding workspace` / `open selected pdf` → `workflows.run` (single bound confirmation for mutating workflows)
- `workflow status` / `workflow history` / `resume workflow` → `workflows.status` / `workflows.history` / `workflows.resume`
- `preview workflow undo` / `undo workflow` → `workflows.preview_undo` / `workflows.execute_undo`
- `stop workflow` → `automation.stop`

## Local AI & Structured Planner Commands (Phase 05, Parts 5.2–5.5)
- **Model lifecycle**: `model status`, `model load`, `model unload` (`local ai band karo`), `model test`
- **Structured planner confirmation & control**: `planner status` (`planner.status`), `planner pending` (`planner.pending`), `planner confirm` (`planner.confirm`), `planner cancel` (`planner.cancel`)
- **CLI & Evaluation Utilities**: `--route-only`, `--model-preview`, `--plan-only`, `scripts.validate_command_corpus`, `scripts.evaluate_planner`, `scripts.benchmark_intelligence`, `scripts.inspect_ai_reliability`, `scripts.intelligence_quality_gate`

## Voice Capture & Microphone Controls (Phase 06, Part 6.1)
- `list microphones` / `show microphones` / `microphone devices dikhao` / `माइक्रोफोन दिखाओ` → `voice.list_mics` *(read-only; flag `--all`)*
- `voice status` / `mic status` / `current microphone batao` / `वर्तमान माइक्रोफोन बताओ` → `voice.status` *(read-only)*
- `select microphone <target>` / `use microphone <target>` → `voice.select_mic`
- `use default microphone` / `reset microphone` → `voice.use_default_mic`
- `test microphone` (`mic test`) → `voice.test_mic` *(requires `voice.capture.enabled = true`; flag `--export-wav` requires opt-in export)*
- `push to talk` (`voice ptt`) → `voice.push_to_talk` *(flags `--panel`, `--seconds`, `--export-wav`)*
- `start recording` / `stop recording` / `cancel recording` / `discard recording` (`recording discard karo`) → `voice.start_recording` / `voice.stop_recording` / `voice.cancel_recording` / `voice.discard_recording`
- `vad status` / `voice vad status` / `noise floor status` → `voice.vad_status` *(read-only Part 6.2 VAD inspection)*
- `calibrate microphone` / `calibrate noise` / `quiet room calibration` → `voice.calibrate_noise` *(bounded 0.5–1.0s statistical noise calibration; audio immediately discarded)*
- `stt status` / `speech recognition status` / `voice stt status` / `whisper status` → `voice.stt_status` *(read-only Part 6.3 Whisper Tiny / whisper.cpp status & privacy posture)*
- `transcribe` / `transcribe audio` / `transcribe capture` / `voice transcribe` → `voice.transcribe` *(preview-only offline transcription of session capture; never auto-executes; flags `--lang`/`--language`)*
- `voice normalizer status` / `normalizer status` → `voice.normalizer_status` *(read-only Part 6.4 Devanagari/Hinglish normalizer policy & lexicon sizes)*
- `voice routing status` / `voice execution mode` → `voice.routing_status` *(read-only Part 6.4 `execution_mode`, review locks, and `stt_assets_verified`)*
- `speech provider status` / `voice provider status` / `voice provider status batao` / `stt providers` → `voice.provider_status` *(read-only Part 6.5 registered Whisper & optional Vosk provider state)*
- `speech provider <whisper|vosk hindi|vosk english>` → `voice.select_provider` *(trusted local/UI explicit provider switch; validates language & availability)*
- `voice mode status` / `wake word status` → `voice.wake_status` *(read-only Part 6.5 push-to-talk default & wake privacy/lifecycle state)*
- `enable wake word` / `wake word on` → `voice.enable_wake` *(explicit local user opt-in only; blocked from workflow/autonomous sources)*
- `disable wake word` / `wake word off` / `stop listening` → `voice.disable_wake` *(disables wake listening immediately & restores closed push-to-talk default)*
- `tts status` / `voice output status` / `speaker status` → `voice.tts_status` *(read-only Part 7.1 Kokoro ONNX, phonemizers, SAPI tokens, and privacy locks)*
- `list voices` / `list tts voices` / `available voices` → `voice.list_voices` *(read-only reviewed voice presets & installed desktop SAPI voices)*
- `test english voice` / `test hindi voice` → `voice.test_en_voice` / `voice.test_hi_voice` *(offline verification synthesis; pass `--play` for explicit speaker output)*
- `stop speaking` / `chup ho jao` → `voice.stop_speaking` *(stops JARVIS-owned TTS synthesis and playback immediately)*

## Planned Future Capabilities (`NOT_IMPLEMENTED`)
- Multi-turn context & reference resolution (Phase 05, Part 5.4) — pending (voice-session context resolution for voice follow-ups implemented in Part 6.4)
- `Listen to my voice` → Continuous background dictation mode (`future.voice.stt`) stays `NOT_IMPLEMENTED`; use explicit Push-to-Talk or opt-in `enable wake word` (never auto-executes)
- `Speak naturally` → Phase 07 Part 7.2–7.5 (`future.voice.tts` full Hinglish TTS text normalization, personality, sentence queue, & cache; Part 7.1 uses `tts status` / `list voices` / `test english voice`)
- `Read the screen` → Phase 08
