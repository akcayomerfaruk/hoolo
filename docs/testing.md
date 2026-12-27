# Testing

| Type | Tool | Location |
| --- | --- | --- |
| Service | pytest | `backend/tests/` |
| Unit and component | Vitest, Testing Library | Next to the file, `*.test.ts(x)` |
| Real desktop app | Node test runner, Electron | `frontend/tests/` |

Tests use fake AI answers and temporary data. They do not use the Gemini quota or touch personal data.

In `backend/`, after `..\.venv\Scripts\python.exe -m pip install -e ".[all,dev]"`:

```powershell
..\.venv\Scripts\python.exe -m ruff check .
..\.venv\Scripts\python.exe -m ruff format --check .
..\.venv\Scripts\python.exe -m mypy .
..\.venv\Scripts\python.exe -m pytest
```

In `frontend/`:

```powershell
npm.cmd run check
npm.cmd run test:electron
```

`npm run check` runs formatting, lint, unit tests and the build. `npm run format` fixes the formatting. `npm run screenshots` renews the pictures in the README with example data. `test:electron` opens the built app with its own folder, port and key names.

To run the desktop tests against the packaged app, from the main folder:

```powershell
npm.cmd --prefix frontend run pack:dir
$env:HOOLO_TEST_EXECUTABLE = "$PWD\release\win-unpacked\Hoolo.exe"
npm.cmd --prefix frontend run test:electron
```

GitHub runs all of these on every push to `main` that changes more than the documentation, and checks the packages for known vulnerabilities every week.

## Manual tests

These need a real device or account, so automated tests do not replace them. Go through them with the installed package before a release.

### Installation

- [ ] Install, open, close and remove it on a clean Windows without Python and Node.js.
- [ ] The data of an older Hoolo appears in the new version.
- [ ] Install a new version over the old one: conversations, alarms and "Start with Windows" are kept.
- [ ] After removing Hoolo, no task that starts with `Hoolo-Job-` is left in Windows Task Scheduler.

### Appearance

- [ ] Go through the whole first setup: language, character, theme, AI and voice. Listen to every voice.
- [ ] The country is right. Find and choose your city, then ask "How is the weather today?" in the chat.
- [ ] Restore an old backup made under the name NOVA in **Settings > My data**.
- [ ] The Turkish voice says the name as "Hulo".
- [ ] Text is easy to read in all six themes.
- [ ] Lists, the calendar and menus stay inside the window at a Windows scale of 100%, 125% and 150%.
- [ ] Set a reminder with the keyboard alone.

### Sound

- [ ] Dictation: start and cancel; start and turn into text.
- [ ] Download offline speech recognition and dictate without internet.
- [ ] Have an answer read aloud and stop it.
- [ ] Live conversation: talk, interrupt, continue in writing, end.
- [ ] Turn on calling by voice and teach your phrase three times. Calling starts a conversation; television and music do not.
- [ ] Make a short meeting recording in Notes, first with the microphone only, then with the computer's sound. The text, summary and tasks are right.
- [ ] During a recording, try to close the window and unplug the microphone: the recording is not lost.
- [ ] After plugging headphones in and out, the sound comes from the right device.

### Companion

- [ ] Minimize Hoolo: the companion is in the corner, a click opens the panel, and it stays where it is dragged.
- [ ] `Alt+Shift+Space` over a word in Chrome gives the right word and sentence. Try a PDF, Word and other programs too.
- [ ] Click the companion with text selected: the selection appears in the panel.
- [ ] Say "Save this": the word is in My words. Export it for Lingua and import it there.
- [ ] Turn on the double snap and choose the sensitivity in the trial area. Typing and music do not trigger it.
- [ ] Select text in Chrome, Word and a messaging program and press `Ctrl+Shift+Y`: translate, correct, replace. The clipboard returns to its earlier content.
- [ ] The companion asks about a word that is due.
- [ ] It hides during a full screen video and comes back afterwards. Its place is right on a second screen and at other scales.
- [ ] Show your screen in a live conversation: questions about it are answered correctly, for longer than two minutes.
- [ ] Hoolo cannot describe a program that is on the private list.
- [ ] Lock the computer: the microphone and screen sharing stop.

### AI

- [ ] The Gemini key is accepted, a question is answered and an answer can be stopped.
- [ ] Drop in a PDF, a Word file and a picture and ask about them.
- [ ] Chat offline with Ollama.
- [ ] Disconnect and reconnect the internet: there is a clear error, then it works again.

### Home

- [ ] Weather, today's to-dos, alarms and calendar are right.
- [ ] The song from Spotify or YouTube appears; pause and next work.
- [ ] Start a focus time: Hoolo's notifications wait for the break, alarms still ring.
- [ ] Change the speaking style: the answers follow it.

### Using programs for you

Start with something harmless, such as Calculator.

- [ ] Turn it on in **Settings > Privacy and memory**. Say "Multiply 12 by 30 in Calculator": it asks first, then does it.
- [ ] While it works, move the mouse, and another time press Esc: it stops at once.
- [ ] Have it write something in Notepad and save it: it asks again before saving.
- [ ] Ask it to press the payment button on a shopping page: it does not.

### Computer

- [ ] Volume, brightness and media keys.
- [ ] Arrange windows side by side, save the layout, change it and bring it back.
- [ ] Copying to the clipboard and the clipboard history.
- [ ] Copy text from the screen.
- [ ] Tidy a trial folder and undo it; delete a file and find it in the recycle bin.
- [ ] Start a shutdown and cancel it during the 60 second warning; then really put the computer to sleep.

### Scheduled tasks

- [ ] Set an alarm for one minute later; try it while the computer sleeps too.
- [ ] Run one automation with every trigger.
- [ ] With staying in the background on, close the window: Hoolo is in the tray and automations run.
- [ ] `Ctrl+Shift+Space` opens the quick window while another program is in front.

### Accounts

- [ ] Connect, use and disconnect Spotify, Google Calendar and Gmail.
