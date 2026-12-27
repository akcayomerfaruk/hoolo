"""Hoolo working by itself in a program: only what the rules allow, and never against the user."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import pytest

from actions import initialize_tools
from actions import screen_control as action
from config.settings import Settings
from core import screen_control as module
from core import screen_rules as rules
from core.screen_control import ScreenTask, Step
from desktop import input_devices, screen_hands
from desktop.screen_hands import Element, ScreenHands, View
from desktop.screen_text import Word
from desktop.windows import Box, Window


def window(process: str = "mspaint", handle: int = 1, title: str = "Resim", pid: int = 0) -> Window:
    return Window(handle, title, process, Box(100, 100, 1001, 501), False, False, pid)


MIDDLE = (600, 350)
PAINT, BROWSER, SHELL = window(), window("chrome", 2, "Sayfa"), window("powershell", 3)


class FakeHands:
    def __init__(self) -> None:
        self.now = PAINT
        self.under: Window | None = None
        self.allowed = {"mspaint"}
        self.elements = {None: Element("Metin", editable=True), MIDDLE: Element("Fırça")}
        self.words: list[list[Word]] = []
        self.done: list[tuple[object, ...]] = []
        self.back = False
        self.after: Callable[[], None] = lambda: None

    def begin(self) -> None: ...

    def watch(self) -> None: ...

    def user_is_back(self) -> bool:
        return self.back

    def allow(self, found: Window) -> None:
        self.allowed.add(found.process)

    def is_allowed(self, found: Window) -> bool:
        return found.process in self.allowed

    def front(self) -> Window:
        return self.now

    async def look(self, found: Window) -> View:
        return View(found, found.box, b"", self.words)

    def window_at(self, x: int, y: int) -> Window | None:
        return self.under or self.now

    async def element(self, at: tuple[int, int] | None = None) -> Element:
        return self.elements.get(at, Element())

    async def act(self, kind: str, *, at: tuple[int, int] = (0, 0), written: str = "", steps: int = 0) -> None:
        self.done.append((kind, written or steps or at))
        self.after()


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "_SETTLE_SECONDS", 0)
    monkeypatch.setattr(module, "_LET_GO_SECONDS", 0)


def play(
    hands: FakeHands, *steps: Step, allow: bool | Callable[[], bool] = True
) -> tuple[module.Control, list[str], list[str]]:
    """Returns how it ended, what the user was asked, and what the AI was told."""
    questions: list[str] = []
    prompts: list[str] = []
    waiting = list(steps)

    async def decide(prompt: str, view: View) -> Step:
        prompts.append(prompt)
        return waiting.pop(0) if waiting else Step(action="done", note="Bitti")

    async def approve(question: str) -> bool:
        questions.append(question)
        return allow() if callable(allow) else allow

    control = asyncio.run(ScreenTask("Bir daire çiz", PAINT, hands, decide, approve).run())
    return control, questions, prompts


CLICK = Step(action="click", x=500, y=500, note="Fırçayı seçiyorum")


def test_ordinary_steps_happen_without_questions() -> None:
    hands = FakeHands()
    control, questions, prompts = play(
        hands,
        CLICK,
        Step(action="type", text="Merhaba"),
        Step(action="press", keys="Ctrl + A"),
        Step(action="scroll", direction="up"),
    )
    assert (control.state, control.note, control.step) == ("done", "Bitti", 5)
    assert questions == []
    assert hands.done == [("click", MIDDLE), ("type", "Merhaba"), ("press", "ctrl+a"), ("scroll", 5)]
    assert "Bir daire çiz" in prompts[0] and "1. click (500, 500) → yapıldı" in prompts[1]


@pytest.mark.parametrize("name", ["Gönder", "Sil", "Kaydet", "Delete", "Send message", "Kabul et", "Kurulum.exe"])
def test_sending_deleting_and_saving_are_asked_first(name: str) -> None:
    hands = FakeHands()
    hands.elements[MIDDLE] = Element(name)
    control, questions, _ = play(hands, CLICK, allow=False)
    assert control.state == "stopped" and hands.done == []
    assert name in questions[0] and "mspaint" in questions[0]
    control, _, _ = play(hands, CLICK, allow=True)
    assert control.state == "done" and hands.done == [("click", MIDDLE)]


def test_a_button_that_changed_while_the_user_was_asked_is_not_pressed() -> None:
    hands = FakeHands()
    hands.elements[MIDDLE] = Element("Gönder")

    def answer() -> bool:
        hands.elements[MIDDLE] = Element("Hepsini sil")
        return True

    _, _, prompts = play(hands, CLICK, allow=answer)
    assert hands.done == [] and "ekran değişti" in prompts[1]


def test_the_written_label_counts_when_the_program_names_nothing() -> None:
    hands = FakeHands()
    hands.elements[MIDDLE] = Element()
    hands.words = [[Word("Mesajı", 440, 240, 60, 20), Word("gönder", 505, 240, 60, 20)], [Word("Sil", 900, 10, 30, 20)]]
    _, questions, _ = play(hands, CLICK, allow=False)
    assert "Mesajı gönder" in questions[0] and "Sil" not in questions[0]
    # An icon: the AI's own words can make it more careful, never less.
    hands.words = []
    _, questions, _ = play(hands, Step(action="click", note="Mesajı gönderiyorum"), allow=False)
    assert len(questions) == 1


def test_nameless_things_are_asked_about_once_in_a_program() -> None:
    hands = FakeHands()
    hands.elements[MIDDLE] = Element()
    _, questions, _ = play(hands, CLICK, allow=False)
    assert "Fırçayı seçiyorum" in questions[0] and hands.done == []
    _, questions, _ = play(hands, CLICK, CLICK)
    assert len(questions) == 1 and len(hands.done) == 2
    hands.elements[MIDDLE] = Element(editable=True)  # Clicking into a text field changes nothing.
    assert play(hands, CLICK)[1] == []


@pytest.mark.parametrize("name", ["Satın al", "Ödemeye geç", "Siparişi tamamla", "Buy now", "Place your order"])
def test_paying_is_never_done(name: str) -> None:
    hands = FakeHands()
    hands.elements[MIDDLE] = Element(name)
    control, questions, _ = play(hands, CLICK)
    assert (control.state, questions, hands.done) == ("stopped", [], [])
    hands.elements[None] = Element(name)
    assert play(hands, Step(action="press", keys="enter"))[0].state == "stopped" and hands.done == []


@pytest.mark.parametrize(
    "line", ["Doğrulama kodunu gir", "I'm not a robot", "Kart numarası", "CVV", "Enter the verification code"]
)
def test_codes_and_cards_are_left_to_the_user(line: str) -> None:
    hands = FakeHands()
    hands.words = [[Word(part, 0, 0, 10, 10) for part in line.split()]]
    control, _, prompts = play(hands, CLICK)
    assert control.state == "stopped" and hands.done == []
    assert prompts == []  # Such a screen is not even sent to the AI.


def test_passwords_and_card_numbers_are_never_typed() -> None:
    hands = FakeHands()
    hands.elements[None] = Element("Şifre", editable=True, password=True)
    assert play(hands, Step(action="type", text="gizli"))[0].state == "stopped"
    hands.elements = {MIDDLE: Element("Şifre", editable=True, password=True), None: Element("Metin", editable=True)}
    assert play(hands, CLICK)[0].state == "stopped"
    assert play(hands, Step(action="type", text="4111 1111 1111 1111"))[0].state == "stopped"
    assert hands.done == []


def test_keys_outside_a_text_field_are_asked_first() -> None:
    hands = FakeHands()
    hands.elements[None] = Element("Gelen kutusu")
    _, questions, _ = play(hands, Step(action="type", text="#"), allow=False)
    assert "#" in questions[0] and hands.done == []
    hands.elements[None] = Element("Mesaj yaz", editable=True)
    assert "Enter" in play(hands, Step(action="press", keys="enter"), allow=False)[1][0]
    hands.elements[None] = Element("Adres ve arama çubuğu", editable=True)
    assert play(hands, Step(action="press", keys="enter"))[1] == []
    assert hands.done == [("press", "enter")]
    # In the file manager the same key starts programs.
    hands.now = window("explorer")
    hands.allowed.add("explorer")
    assert len(play(hands, Step(action="press", keys="enter"))[1]) == 1


def test_unknown_keys_and_commands_are_refused() -> None:
    hands = FakeHands()
    _, questions, prompts = play(
        hands,
        Step(action="press", keys="alt+f4"),
        Step(action="press", keys="ctrl+v"),
        Step(action="type", text="javascript:alert(1)"),
        Step(action="type", text="a" * 501),
        Step(action="click", x=1200),
    )
    assert (hands.done, questions) == ([], [])
    assert prompts[-1].count("yapılmadı") == 5
    hands.elements[None] = Element("Terminal 1, bash", editable=True)
    assert play(hands, Step(action="type", text="dir"))[0].state == "stopped"


def test_other_programs_need_their_own_yes() -> None:
    hands = FakeHands()
    hands.under = BROWSER
    _, _, prompts = play(hands, CLICK)
    assert hands.done == [] and "başka bir program" in prompts[1]
    hands.under = None
    hands.now = BROWSER
    control, questions, _ = play(hands, CLICK, allow=False)
    assert control.state == "stopped" and "chrome" in questions[0] and hands.done == []
    control, questions, _ = play(hands, CLICK, CLICK)
    assert control.state == "done" and len(questions) == 1 and len(hands.done) == 2
    hands.now = SHELL
    control, questions, _ = play(hands, CLICK)
    assert control.state == "stopped" and questions == []


def test_its_own_windows_are_not_pressed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOOLO_PARENT_PID", "77")
    hands = FakeHands()
    hands.under = window("mspaint", 9, pid=77)
    _, _, prompts = play(hands, CLICK)
    assert hands.done == [] and "kendi penceresi" in prompts[1]


def test_a_new_window_in_front_stops_the_step() -> None:
    hands = FakeHands()

    async def element(at: tuple[int, int] | None = None) -> Element:
        return Element()

    async def look(found: Window) -> View:
        hands.now = window(handle=8)
        return View(found, found.box)

    hands.element, hands.look = element, look  # type: ignore[method-assign]
    _, _, prompts = play(hands, CLICK)
    assert hands.done == [] and "pencere değişti" in prompts[1]


def test_the_user_can_always_take_over() -> None:
    hands = FakeHands()
    hands.after = lambda: setattr(hands, "back", True)
    control, _, _ = play(hands, CLICK, CLICK)
    assert control.state == "stopped" and len(hands.done) == 1

    async def scenario() -> tuple[module.Control, float]:
        slow = FakeHands()

        async def decide(prompt: str, view: View) -> Step:
            await asyncio.sleep(30)
            return CLICK

        async def approve(question: str) -> bool:
            return True

        task = ScreenTask("x", PAINT, slow, decide, approve)
        running = asyncio.create_task(task.run())
        await asyncio.sleep(0.1)
        started = asyncio.get_running_loop().time()
        task.stop()
        return await running, asyncio.get_running_loop().time() - started

    control, seconds = asyncio.run(scenario())
    assert control.state == "stopped" and seconds < 1


def test_it_does_not_go_on_forever() -> None:
    hands = FakeHands()
    control, _, _ = play(hands, *[CLICK] * 30)
    assert control.state == "failed" and len(hands.done) == 4
    hands = FakeHands()
    control, _, _ = play(hands, *[Step(action="scroll")] * 30)
    assert control.state == "stopped" and len(hands.done) == module.MAX_STEPS


def test_rules_leave_ordinary_words_alone() -> None:
    for harmless in ("Gönderilenler", "Uygulamalar", "İndirilenler", "Fırça", "Dosya", "Silgi", "Modeller", "Araçlar"):
        assert not rules.has_consequences(harmless) and not rules.is_paying(harmless), harmless
    assert not rules.is_secret_text("4111 1111 1111 1112") and not rules.is_secret_text("0212 555 44 33")
    assert not rules.is_search_box("Araçlar")


def test_hands_notice_the_mouse_and_escape(monkeypatch: pytest.MonkeyPatch) -> None:
    now = {"mouse": (10, 10), "input": 1, "escape": False}
    monkeypatch.setattr(screen_hands, "cursor_position", lambda: now["mouse"])
    monkeypatch.setattr(input_devices, "last_input", lambda: now["input"])
    monkeypatch.setattr(input_devices, "was_pressed", lambda name: now["escape"])
    hands = ScreenHands(PAINT, "")
    hands.watch()
    assert not hands.user_is_back()
    now.update(mouse=(14, 12), input=2)  # The desk trembles.
    assert not hands.user_is_back()
    now.update(mouse=(40, 10), input=3)
    assert hands.user_is_back()
    hands.watch()
    now.update(input=4)  # A key.
    assert hands.user_is_back()
    hands.watch()
    now.update(escape=True)
    assert hands.user_is_back()


def test_private_windows_and_hoolo_itself_are_not_worked_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOOLO_PARENT_PID", "77")
    front = {"window": window("Hoolo", 5, pid=77)}
    monkeypatch.setattr(screen_hands, "front_window", lambda: front["window"])
    monkeypatch.setattr(screen_hands, "describe_window", lambda handle: PAINT)
    raised: list[Window] = []
    monkeypatch.setattr(screen_hands, "bring_to_front", lambda found: raised.append(found) or found)
    hands = ScreenHands(PAINT, "Banka")
    assert hands.front() == PAINT and raised == [PAINT]
    front["window"] = window("chrome", 6, "Banka - Giriş")
    with pytest.raises(module.DesktopError, match="gizli"):
        hands.front()


def test_the_tool_is_off_until_the_user_wants_it(monkeypatch: pytest.MonkeyPatch, isolated_db: object) -> None:
    initialize_tools(Settings(gemini_api_key="test"))
    from actions import get_tool

    definition = get_tool("use_computer")
    assert definition is not None and not definition.enabled
    initialize_tools(Settings(gemini_api_key="test", screen_control_enabled=True))
    assert definition.enabled and definition.resolve_risk({}) == "screen_capture"

    monkeypatch.setattr(action, "list_windows", lambda: [PAINT, SHELL, BROWSER])
    started: list[str] = []
    monkeypatch.setattr(
        action.screen_control,
        "start",
        lambda goal, found, private: started.append(goal) or module.Control("1", goal, found.process),
    )
    assert "mspaint" in definition.summarize({"task": "Bir daire çiz"})
    assert asyncio.run(action.use_computer("Bir daire çiz")).startswith("mspaint")
    for task, program in (("Bu ürünü satın al", ""), ("Komut yaz", "powershell"), ("", ""), ("Çiz", "yok")):
        assert asyncio.run(action.use_computer(task, program)).startswith("Hata:")
    assert started == ["Bir daire çiz"]
