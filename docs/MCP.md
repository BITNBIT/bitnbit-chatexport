# Local MCP tools

Run the server with the project Python environment. No extra MCP dependencies are required; transport is newline-delimited JSON-RPC over stdio.

```json
{
  "mcpServers": {
    "bitnbit-chatexport": {
      "command": "/absolute/path/to/.venv/bin/python",
      "args": ["/absolute/path/to/mcp_server.py", "--root", "/absolute/path/to/your/chats"]
    }
  }
}
```

Windows: use `.venv\Scripts\python.exe` and escaped backslashes in JSON paths. On Mac use `.venv/bin/python`. Replace all example paths; configuration is not installed into any AI client automatically.

Tools:
- `import_chat`: load an archive, TXT or extracted folder inside `--root`.
- `list_chats`: enumerate this session’s imports.
- `read_messages`: structured, paginated records, with optional text search.
- `export_chat`: PDF, Markdown, CSV, TSV or JSON; refuses to overwrite an existing destination.
- `ocr_attachment`: OCR an imported image with local Tesseract (requires executable and language packs).
- `capabilities`: report OCR availability and transcription status.

The server is designed for local AI clients and agents, not only conversational assistance. It never uploads chats. An AI client may itself send tool results to a remote service, according to its configuration. Restrict `--root` to the intended folder; do not point it at the entire disk. Local OCR is optional and is not included in the base app executable. Voice transcription is planned, not implemented in 1.0.

Protocol versions: 2024-11-05, 2025-03-26, 2025-06-18. Tested initialization, tool discovery, import/search/export and path boundaries. OCR execution requires Tesseract and has not been validated on this workstation.
