# Hoolo

[![CI](https://github.com/akcayomerfaruk/hoolo/actions/workflows/ci.yml/badge.svg)](https://github.com/akcayomerfaruk/hoolo/actions/workflows/ci.yml)

A personal AI assistant for Windows that you can talk to or write to. Hoolo answers questions, controls
the computer, keeps notes and reminders, and does things on its own at the times you choose. Your
conversations and notes stay on your computer.

[Türkçe](README.tr.md)

| Home | Chat |
| :---: | :---: |
| ![Home](docs/screenshots/01-home.png) | ![Chat](docs/screenshots/02-chat.png) |

| Automations | Notes |
| :---: | :---: |
| ![Automations](docs/screenshots/03-automations.png) | ![Notes](docs/screenshots/04-notes.png) |

| My words | Companion |
| :---: | :---: |
| ![My words](docs/screenshots/05-words.png) | ![Companion](docs/screenshots/06-companion.png) |

The pictures show example data.

## Features

- **Chat:** Write, dictate or talk live. Drop in a PDF, Word, text or picture file and ask about it. Search and export past conversations, or start a temporary one that is never saved.
- **Home:** Weather, to-dos, alarms, calendar and the song that is playing, on one page. Start a focus time and Hoolo's notifications wait for the break.
- **Quick window:** `Ctrl+Shift+Space` opens a small question box on top of any program.
- **Companion in the corner:** While you use other programs, Hoolo stays on the screen as a logo, cat, owl, robot or your own picture. Click it to ask, drop a file on it, or press `Alt+Shift+Space` to ask about the word under the mouse. If you turn it on, snapping your fingers, clapping or saying "Hey Hoolo" starts a conversation.
- **Selected text:** Select text in any program and press `Ctrl+Shift+Y` to translate, correct or shorten it, or to write a reply.
- **My words:** Save words with their meaning, sentence and source while you read, and export them to Excel or Lingua. The companion briefly asks about the ones that are due.
- **Meeting and lecture notes:** Hoolo listens, writes down what is said, and ends with a summary and the tasks that came up.
- **Live screen:** Show Hoolo your screen while you talk. It is off until you start it, and windows on your private list are blacked out.
- **Automations:** Let things happen at a time, at intervals, when an app opens, when a file arrives in a folder, when the battery is low or when an alarm is dismissed. Build your own routines from 14 kinds of steps.
- **Computer control:** Volume, brightness, media keys, windows and saved window layouts, apps, lock, sleep and shut down.
- **Using programs for you:** If you allow it, Hoolo does a task in a program by clicking and typing. It is off at first, asks before every task, and stops when you move the mouse.
- **Files:** Find, move, rename and tidy files. Changes can be undone, and deleted files go to the recycle bin.
- **Screen and clipboard:** Copy text from the screen without sending the picture anywhere. An optional clipboard history lives only in memory.
- **Notes, to-dos, alarms and reminders.**
- **Offline mode:** An AI model on your own computer through Ollama, with local speech recognition and Windows voices.
- **Optional accounts:** Spotify, Google Calendar and read-only Gmail.
- **Six themes, in English and Turkish.**

Hoolo asks before it changes, deletes or sends anything. It never types passwords and never pays.

## Installation

You need Windows 10 or 11 (64-bit).

1. Download `Hoolo-Setup` from the [releases page](https://github.com/akcayomerfaruk/hoolo/releases) and run it.
2. Follow the short setup. For the AI, paste a free key from [Google AI Studio](https://aistudio.google.com/apikey), or choose a model from [Ollama](https://ollama.com).

`Hoolo-Portable` runs without being installed. As long as the files are not signed, Windows shows an
"unknown publisher" warning.

## Privacy

There is no Hoolo server and no tracking. What leaves your computer, and when, is listed in
[PRIVACY.md](PRIVACY.md).

## Tech stack

| Layer | Technologies |
|---|---|
| Desktop | Electron 43, React 19, TypeScript, Vite |
| Backend | Python 3.12+, FastAPI, WebSocket on the local machine only |
| Data | SQLite with full-text search, Windows Credential Manager for keys |
| AI and speech | Google Gemini or Ollama, Vosk, Windows voices |
| Testing | pytest, mypy, ruff, Vitest, oxlint, Node test runner with the real app |

## Running from the source code

You need [Python](https://www.python.org/downloads/) 3.12 or later and [Node.js](https://nodejs.org) 22.12 or later.

```powershell
git clone https://github.com/akcayomerfaruk/hoolo.git
cd hoolo
.\start-hoolo.bat
```

The first start prepares everything and takes a few minutes. This version keeps its data
(`.hoolo-dev`) and keys separate from an installed Hoolo.

## Tests

```powershell
# in backend/
..\.venv\Scripts\python.exe -m pytest

# in frontend/
npm.cmd run check
npm.cmd run test:electron
```

The tests use temporary data and fake AI answers, so they do not touch your data or your Gemini quota.

## Documentation

- [Architecture](docs/architecture.md): processes, folders, safety rules, data
- [Development](docs/development.md): running, packaging, releasing a version
- [Testing](docs/testing.md): all checks and the manual tests before a release

## Limitations

- Windows only. Automations run while Hoolo is open.
- Gemini needs an internet connection and has its own usage limits.
- The installation files are not signed yet.

## License

Released under the [MIT License](LICENSE). The licenses of the bundled packages come with the app
(`THIRD_PARTY_LICENSES.txt`). The list of cities is from [GeoNames](https://www.geonames.org) under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
