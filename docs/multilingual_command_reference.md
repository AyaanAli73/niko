# Multilingual Command Reference (Phase 05, Part 5.1)

Supports deterministic routing across **English (`en`)**, **Hindi Devanagari (`hi`)**, and **Romanized Hinglish (`hinglish`)**.

## Supported Semantic Verbs

| Semantic Action | English | Hinglish | Hindi Devanagari |
|---|---|---|---|
| `OPEN` | `open`, `launch`, `start` | `kholo`, `khol do`, `chalu karo` | `खोलो`, `खोल दो` |
| `CLOSE` | `close` | `band karo`, `close kar do` | `बंद करो`, `बंद कर दो` |
| `SEARCH` | `search`, `find` | `dhundo`, `khojo`, `search karo` | `खोजो`, `ढूंढो`, `सर्च करो` |
| `PLAY` | `play` | `chalao`, `play karo` | `चलाओ` |
| `PAUSE` | `pause` | `pause karo`, `roko` | `रोको`, `रोककर रखो` |
| `STOP` | `stop`, `cancel` | `rok do` | `रोक दो` |
| `CREATE` | `create`, `make` | `banao`, `bana do` | `बनाओ`, `बना दो` |
| `RENAME` | `rename` | `naam badlo`, `rename karo` | `नाम बदलो` |
| `TYPE` | `type`, `write`, `insert` | `likho`, `type karo` | `लिखो`, `टाइप करो` |
| `SET` | `set`, `adjust` | `kar do`, `set karo` | `सेट करो`, `कर दो` |
| `INCREASE` | `increase`, `raise` | `badhao` | `बढ़ाओ` |
| `DECREASE` | `decrease`, `lower` | `ghatao`, `kam karo` | `घटाओ`, `कम करो` |
| `MUTE` | `mute` | `mute karo`, `awaaz band karo` | `आवाज़ बंद करो` |

## Supported Numeric & Ordinal Vocabulary

- **Digits**: ASCII `0–100` (`40`, `40%`, `40 percent`, `40 pratishat`) and Devanagari `०–९` (`४०`, `४० प्रतिशत`).
- **Reviewed Words**:
  - English: `zero`–`twenty`, `twenty one`–`ninety nine` (hyphens/spaces), `thirty`, `forty`, `fifty`, `sixty`, `seventy`, `eighty`, `ninety`, `hundred` (`one hundred`).
  - Hinglish: `shunya`, `ek`–`bees`, `pachees`, `tees`, `chalis`/`chaalis`, `pachas`/`pachaas`, `saath`, `sattar`, `assi`, `nabbe`, `sau` (`ek sau`).
  - Hindi Devanagari: `शून्य`, `एक`–`बीस`, `पच्चीस`, `तीस`, `चालीस`, `पचास`, `साठ`, `सत्तर`, `अस्सी`, `नब्बे`, `सौ`.
- **Ordinals (1-based)**: `first`/`1st`/`pehla`/`pehli`/`पहला`/`पहली` (`1`), `second`/`2nd`/`dusra`/`dusri`/`दूसरा`/`दूसरी` (`2`), `third`/`3rd`/`teesra`/`teesri`/`तीसरा`/`तीसरी` (`3`), `fourth`/`4th`/`chautha`/`chauthi`/`चौथा`/`चौथी` (`4`), `fifth`/`5th`/`panchva`/`panchvi`/`पांचवा`/`पांचवी` (`5`).

## Representative Commands

- Applications: `Open Chrome`, `browser khol do`, `क्रोम खोलो`, `Is Chrome running?`
- Windows: `Minimize Chrome`, `VS Code par focus karo`, `नोटपैड मिनिमाइज़ करो`, `Snap Chrome left`
- Audio: `Set volume to 40`, `Volume chalis kar do`, `आवाज़ ४० प्रतिशत कर दो`, `Volume 10 badhao`, `Sound 5 kam karo`
- Browser Search/Media/Tabs: `YouTube par "Learn Python with Ayaan" search karo`, `Google par "React JS vs Angular" search karo`, `Pehli video chalao`, `Dusra tab select karo`
- Files & Editing: `Downloads mein PDF dhundo`, `Desktop par "Python Projects" folder banao`, `Write "Do not delete anything" into notes.txt`, `Type "मेरा नाम अयान है।" in Notepad`
- Documents & Workflows: `First PDF kholo`, `Is PDF mein kitne pages hain`, `Coding workspace ready karo`, `Projects mein "DemoProject" naam ka Python project banao`

## Current Limitations (Pending Future Phases)

- Unlisted compound multi-action sequences (`Open Chrome and Notepad`, `YouTube kholo aur Python search karo`) are rejected rather than partially executed until Phase 09 planning.
- Conversational open-ended questions (`Explain quantum computing`, `Is Chrome a good browser?`) return `FALLBACK_REQUIRED` (`LOCAL_AI_UNAVAILABLE`) until Part 5.2.
- Number words outside the finite reviewed catalog above return `INVALID_ARGUMENT` or fallback cleanly without guessing.
