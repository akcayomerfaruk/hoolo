# Architecture

Hoolo runs as two processes. Electron manages the window, the React interface and the Windows shell (tray, shortcuts, notifications). A Python service manages the AI, the tools, the automations and the data.

```text
Electron (frontend/electron)
├── React interface (frontend/src)
│     └── ws://127.0.0.1:8555/ws  →  with a key created at every start
└── Python service (backend), started, watched and closed by Electron
      ├── api/          requests, events, connection
      ├── core/         chat, approvals, sound, scheduler
      ├── providers/    Gemini, Ollama, Vosk, Windows voices
      ├── actions/      tools the AI can use
      ├── automations/  triggers and steps
      ├── desktop/      Windows control (never uses the network)
      ├── documents/    reading PDF, Word, text and picture files
      └── memory/       SQLite, backup, restore
```

## Where to change what

| Task | Place |
| --- | --- |
| New tool | `backend/actions/`: written with `@tool` and found automatically. Add its name to the `tool.*` texts in `frontend/src/i18n/`; a test checks this. |
| New automation step or trigger | `backend/automations/model.py` with `steps.py` or `engine.py`; `features/automations/` in the interface |
| Request from the interface | `backend/api/handlers/`: `@router.on("type")` and a pydantic model; `client.request("type")` in the interface |
| Event sent to the interface | Add it to the list in `backend/api/events.py`, send it with `bus.emit` |
| Page of the main window | `frontend/src/pages.ts` loads it when it is first shown; its place in the menu is in `MainWindow.tsx`, the small windows are in `SmallWindow.tsx` |
| Setting | `backend/config/settings.py` |
| Button, list, calendar, menu | `frontend/src/ui/`; screens use only these shared parts, colors are in `styles/themes.css` |
| Topics and publishers of the news | `backend/core/news_sources.py`; the names of the topics are also in `i18n/` as `topic.*` |
| Countries and cities | `frontend/src/features/places/`; `scripts/build_cities.py` creates `cities.txt` from GeoNames data |
| Text | `i18n/tr.ts` and `en.ts` in the interface; `text("Türkçe", "English")` in the backend |
| Colors and layout | `frontend/src/styles/` |
| Window, tray, shortcut | `frontend/electron/` |
| Companion in the corner | Window in `frontend/electron/pet.mjs`, look and snap detection in `frontend/src/features/companion/` |
| Word under the mouse, live screen | `backend/desktop/pointer.py` and `sight.py` |
| Actions on selected text | `backend/desktop/selection.py`; panel in `features/companion/WritingPanel.tsx` |
| Home page, current song | `frontend/src/features/home/`, `backend/api/handlers/home.py`, `backend/desktop/media.py` |
| Focus time | `backend/core/focus.py`, `frontend/src/features/focus/` |
| Word reviews | Intervals in `backend/memory/words.py` (`REVIEW_DAYS`), asking in `features/words/asking.ts` |
| Calling by voice | `features/companion/voiceprint.ts` and `call.ts` |
| Meeting and lecture notes | Transcript and summary in `backend/core/recording.py`, sound capture in `features/recording/` |
| Using a program for the user | Loop in `backend/core/screen_control.py`, rules in `core/screen_rules.py`, eyes and hands in `desktop/screen_hands.py` |

## Requests and answers

Every message has the form `{type, payload}`. The interface sends a `request_id`; the answer carries the same number and a type that ends with `.result` or `.error`. Request fields are checked with pydantic and unknown fields are rejected. The requests of a window are handled in the order they were sent. A route that may take long is registered with `slow=True` and runs beside the others, so it never holds up the chat. While the AI writes, `message.partial` carries the answer as far as it has come; `message.assistant` follows with the whole answer, which is the only one that is saved. The first message must be `auth`, and only the app's own page can connect.

## Safety rules

- Every tool has a risk. Everything except `read` and `open` waits for the user's approval (`core/tool_gateway.py`). A tool with an unknown risk asks too.
- Once text written by someone else enters the chat (a document, mail, the screen, the clipboard), opening a web address also needs approval. An instruction hidden in that text cannot carry information out inside an address.
- Risky steps of an automation are approved once, when it is created.
- File tools work only in personal folders. The main folders cannot be moved or deleted, and every change can be undone.
- Shutting down and restarting warn 60 seconds ahead and never force programs to close.
- Keys are kept in Windows Credential Manager. They are never written to the interface, the logs or a backup.
- Windows on the private list (`desktop/privacy.py`) are not read and are blacked out in the live screen. A name matches when it appears in the program name or the window title.
- Using programs is off at first. The AI only suggests the next step; `core/screen_rules.py` decides whether it happens. Payment, password, card and verification steps never do. Sending, deleting, saving, buttons without a readable name and a new program are asked about again. Esc or a mouse movement stops the task at once.
- Only the page in the main window may record the computer's sound. Instead of the screen it receives Hoolo's own window, which is closed immediately.
- The window is isolated: the interface has no access to Node, cannot open other pages and uses only the functions in `preload.cjs`.

## Companion and live conversation

The microphone and the live conversation always belong to the main window, which keeps working while hidden. The companion is a separate window. It shows the state of the main window and can only send it the commands `talk`, `stop`, `mute`, `share` and `say`. While closed it takes no focus, so clicking it does not clear the selection in the user's program. The text is read first, then the panel opens.

Snap detection (`snap.ts`) looks for short, high sounds that fade at once, and ignores them if there is another sound before or after. It prefers missing a snap to a false alarm.

For calling by voice, the phrase the user says three times is turned into numbers and stored, and what is heard is compared with them. No model is needed and any phrase can be taught, but another person's voice may not be recognized.

## Meeting and lecture notes

The interface sends the sound in parts of four seconds. About every two minutes, at a quiet moment, the service turns the sound into text and adds it to the note. What the user writes in the note is kept. The sound is never written to disk. When the recording ends, a summary and a list of tasks are created. During a recording the window cannot be closed and the computer does not go to sleep by itself.

## Data

The installed app uses `%APPDATA%\hoolo`, the source code uses `.hoolo-dev`, and their keys are separate too. Schema changes are in the ordered `MIGRATIONS` list in `memory/db.py`. A released step is never changed; a new one is added at the end. A verified backup is made before every change. Restoring and deleting everything happen at the next start, because the files are in use until then.

## Known limits

- Automations run while Hoolo is open. Staying in the background and starting with Windows are turned on in the settings. Alarms and reminders are also written to Windows Task Scheduler, which can open Hoolo.
- Spotify uses port 8555. If the port is taken, Hoolo opens on another one, but Spotify cannot connect.
- Selected text can be read in programs that support Windows accessibility. In others, the word under the mouse is recognized from the screen.
- When using a program, Hoolo cannot drag, and cannot send keys to programs that run as administrator.
- Offline speech recognition gets more words wrong in meeting notes than Gemini does.
- Text recognition needs the language to be installed in Windows.
