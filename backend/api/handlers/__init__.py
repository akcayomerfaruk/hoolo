"""Every request type the interface can send, grouped by feature."""

from api.handlers import (
    agent,
    automations,
    computer,
    conversations,
    data,
    focus,
    home,
    jobs,
    live,
    long_tasks,
    memory,
    notes,
    recording,
    screen,
    screen_control,
    settings,
    setup,
    tools,
    words,
    writing,
)
from api.protocol import Router

router = Router().include(
    agent.router,
    automations.router,
    computer.router,
    conversations.router,
    data.router,
    focus.router,
    home.router,
    jobs.router,
    live.router,
    long_tasks.router,
    memory.router,
    notes.router,
    recording.router,
    screen.router,
    screen_control.router,
    settings.router,
    setup.router,
    tools.router,
    words.router,
    writing.router,
)

__all__ = ["router"]
