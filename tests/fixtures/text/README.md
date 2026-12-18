# Phase 04 Part 4.3 Plain-Text Test Fixtures

Deterministic offline fixtures generated strictly inside temporary test directories via `build_text_fixtures(target_dir)`:

- `utf8.txt`: Standard UTF-8 without BOM
- `utf8_bom.txt`: UTF-8 with BOM (`\xef\xbb\xbf`) and CRLF endings
- `utf16_le.txt`: UTF-16 Little Endian with BOM and Devanagari text
- `utf16_be.txt`: UTF-16 Big Endian with BOM
- `crlf.txt`: Windows CRLF line endings
- `lf.txt`: Unix LF line endings
- `mixed_newlines.txt`: Mixed CRLF + LF + CR line endings (preserved carefully on append/replace)
- `empty.txt`: 0-byte empty text file for `files.initialize_text`
- `hindi.txt`: Devanagari Hindi UTF-8 text
- `emoji.txt`: Non-BMP astral Unicode code points (`😀`, `🚀`, `✨`, `🌍`) for surrogate-pair safety tests
- `duplicate_matches.txt`: Multiple identical `"Hello"` occurrences for ambiguity & occurrence-index tests
- `invalid_encoding.txt`: Malformed byte stream triggering strict `TEXT_ENCODING_UNSUPPORTED`
- `oversized.txt`: >1 MiB payload triggering `TEXT_FILE_TOO_LARGE`
- `binary_disguised.txt`: Binary bytes containing NUL (`\x00`) inside `.txt` filename
- `external_change.txt`: Used for external-modification SHA-256/inode conflict detection (`TEXT_CONTENT_CONFLICT`)
