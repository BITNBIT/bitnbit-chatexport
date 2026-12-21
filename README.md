# BitNBit ChatExport — WhatsApp to PDF & Markdown

**Keep a clear, lasting history of the WhatsApp conversations that matter to you.**

WhatsApp is part of everyday life. Important details, decisions and shared files can be difficult to revisit inside a long conversation. BitNBit ChatExport turns the data you export from your own chats into an organized personal archive on Windows and macOS: messages, dates, participants and attachments stay together in a readable timeline.

Keep a conversation for personal reference, revisit what was said and when, or share selected documents for your own purposes. PDF and tabular exports make the same history usable by people, spreadsheets and optional AI tools. The app preserves available export data; it does not certify authenticity or recover missing history.

[Italiano](docs/README.it.md) · [Français](docs/README.fr.md) · [Releases](https://github.com/BITNBIT/bitnbit-chatexport/releases)

## Download

- [Windows - download ChatExport 1.1 (ZIP)](https://github.com/BITNBIT/bitnbit-chatexport/releases/latest/download/BitNBitChatExport-Windows.zip)
- [macOS Apple Silicon - download ChatExport 1.1 (ZIP)](https://github.com/BITNBIT/bitnbit-chatexport/releases/latest/download/BitNBitChatExport-macOS-AppleSilicon.zip)
- [All release files and source](https://github.com/BITNBIT/bitnbit-chatexport/releases/latest)




Built by **BitNBit · Vincenzo Ciccarelli**. Local processing, no account, no chat uploads.

## Features

- **New in 1.1:** the ⓘ button can check GitHub for a newer version, only when you ask (it reads the public releases page and sends no chat data).

- Import Android/iPhone WhatsApp exports: ZIP (including extensionless archives), extracted folders or TXT with media nearby.
- Read a conversation with photos, playable voice notes and videos, or switch to a **structured table**.
- Export **PDF, Markdown, CSV, TXT/TSV and JSON**. Text exports use one record per message with date, time, sender, content, attachment, status and edited flag.
- PDF generation is built in: page numbers, date bookmarks, embedded audio/video/documents and original structured Unicode data in `chat-data.json`.
- Markdown includes relative links to attachments copied into a companion media folder. Keep the document and that folder together when sharing.
- CSV/TSV neutralize spreadsheet formulas; JSON and Markdown preserve original text. JSON schema: `bitnbit.chat.v1`.
- UI and generated document labels: **Italian, English, French**. Original messages are never translated.
- Optional SHA-256 source fingerprint; light/dark interface; custom BitNBit icon.
- Local **MCP stdio server** for AI clients: import, list, search/read table records, export and OCR image attachments with Tesseract.

## Install on Windows

Download the [Windows ZIP directly](https://github.com/BITNBIT/bitnbit-chatexport/releases/latest/download/BitNBitChatExport-Windows.zip), extract it, then open `BitNBitChatExport.exe`. No Python installation is needed for the executable. Microsoft Edge WebView2 Runtime is required for the window; it is normally available on supported Windows systems.

From source: install **Python 3.10+**, then double-click `Avvia.bat`. It creates a project-local virtual environment and installs the dependencies.

## Install on macOS

Download the [macOS Apple Silicon ZIP directly](https://github.com/BITNBIT/bitnbit-chatexport/releases/latest/download/BitNBitChatExport-macOS-AppleSilicon.zip). Builds are unsigned/not notarized; the GitHub workflow builds the app on macOS, while interactive validation on a physical Mac is still pending. Intel users can run from source or build locally.

From source:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

You can also run `bash Avvia.command` from the project directory. A native Python installation from python.org is recommended.

## Export a chat

In WhatsApp, open a conversation → More → Export chat → Include media. Save the archive, open it in ChatPDF and choose your participant name. Use **Conversation / Table**, choose the export format and click **Export**. TXT imports find media next to the file; importing a ZIP is the most reliable way to keep attachments together.

The app only sees what the export contains. It cannot recover omitted attachments, deleted messages or earlier history that was not exported. Sent time has no inferred timezone. Ambiguous dates default to day/month; check the resulting dates when importing US-style exports.

## Command line

```bash
python wachat.py chat.zip -o archive.pdf --language en --sha256
python wachat.py chat.zip --format md --language fr --sha256
python wachat.py chat.zip --format json
```

Use a new output name to preserve previous exports. The GUI asks for a destination; batch PDF export uses the chosen output folder.

## Local AI and MCP

See [MCP configuration](docs/MCP.md). The server exposes files only inside the `--root` directory you configure. It does not send files to an AI service. Your MCP client controls whether returned data is subsequently sent to a remote model.

OCR is optional and requires a separately installed Tesseract executable and language packs. Audio transcription, cloud connectors, mobile apps and app-store packages are **not included in 1.0**.

## Build and test

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
# Windows
python -m PyInstaller --clean --noconfirm --onefile --windowed --name BitNBitChatExport --icon ui/icon.ico --add-data "ui;ui" app.py
# macOS
python -m PyInstaller --clean --noconfirm --windowed --name "BitNBit ChatExport" --icon ui/icon.icns --add-data "ui:ui" app.py
```

GitHub Actions runs tests on Windows and macOS and creates native build artifacts. Version tags (`v*`) publish build archives to Releases. Python source can be run on either system independently of binary build availability.

## Privacy and limitations

- Imports and previews use a temporary local folder, removed on normal exit; original files are not changed. A crash may leave temporary files.
- Shared exports and companion folders contain personal data. Choose recipients deliberately.
- PDF uses Noto Sans; some emoji/non-Latin glyphs may not display. Exact message content is included in the embedded JSON and in textual exports.
- PDF attachments are in the attachment pane of compatible readers (e.g. Acrobat); they are not executable playback controls on a PDF page. Some viewers hide attachments.
- HEIC preview is optional: install `pillow-heif` separately. ffmpeg is optional for video thumbnails and is never bundled.
- The SHA-256 identifies source bytes (or the deterministic directory manifest); it does not certify authenticity or completeness.
- No mobile version is shipped in this desktop release. No claim is made of Mac interactive testing on this Windows workstation.

## Author, permissions and support

**Vincenzo Ciccarelli · BitNBit** · [ORCID 0009-0001-9269-1237](https://orcid.org/0009-0001-9269-1237)

[GitHub author profile](https://github.com/BITNBIT/BITNBIT) · [Official website](https://www.bitnbit.com/) · [Buy Me a Coffee](https://buymeacoffee.com/bitnbit) · [Request permission](mailto:bitnbitdeveloper@gmail.com)

**All rights reserved for the project's original code and assets.** You may use the unmodified official application to archive your own conversations. Copying, modifying, redistributing, rebranding or publishing derivative products/extensions requires prior contact and written permission from the author. Merely sending a notification is not authorization. See the [full terms](LICENSE). This is not an open-source license.

Your chat data and exports remain yours. Third-party dependencies keep their own licenses; see [third-party notices](THIRD_PARTY_NOTICES.md). Public GitHub hosting permits viewing/forking under GitHub's applicable terms; this notice does not override those terms, mandatory law or rights granted for previously distributed versions. No exclusive copyright claim is made over the abstract idea of archiving conversations.

PyMuPDF is not used or bundled. WhatsApp is a trademark of Meta; BitNBit ChatExport is independent and not affiliated with Meta.

Keywords: WhatsApp chat export, WhatsApp to PDF, chat to Markdown, conversation archive, CSV, JSON, local AI, MCP, Windows, macOS.
