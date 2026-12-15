# PyCode — Portable Python IDE with AI Chat

Lightweight portable Python IDE with built-in OpenAI-compatible AI chat.
Runs from a USB drive, no installation needed.

## Features

- Python editor with syntax highlighting, line numbers, auto-indent
- Run code (F5) with output/error panel
- AI chat pane: OpenAI-compatible API, streaming responses
- Insert AI code into editor, replace selection, or run directly
- API key stored with Windows DPAPI encryption
- Portable: config saved in `data/` folder next to the exe

## Build

Requires Python 3.10+ on Windows.

```
pip install -r requirements.txt
build.bat
```

The exe appears in `dist/PyCode.exe`. Copy it to your USB drive.

## Usage

1. Run `PyCode.exe`
2. In the AI Chat panel (right side), enter your API key, base URL, and model
3. Click **Save** to persist settings
4. Write Python code in the editor, press F5 to run
5. Chat with the AI — it sees your current editor code as context
6. Use **Insert** / **Replace** / **Run** buttons to apply AI suggestions

## Keyboard Shortcuts

| Key | Action |
|-----|--------|
| F5 | Run code |
| Ctrl+N | New file |
| Ctrl+O | Open file |
| Ctrl+S | Save file |
| Ctrl+Shift+S | Save As |
| Enter | Send chat message |
| Shift+Enter | Newline in chat input |

## API Configuration

- **API Key**: stored encrypted with DPAPI on Windows, base64 fallback on other OS
- **Base URL**: any OpenAI-compatible endpoint (OpenAI, local llama.cpp, Ollama, etc.)
- **Model**: model name (default: gpt-4o-mini)

Config file: `data/config.json` next to the exe.

## Requirements

- Windows 10+ (for DPAPI; runs on other OS with base64 key fallback)
- Python 3.10+ (for building)
- No admin rights needed
