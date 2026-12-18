"""路由包。"""
from . import chat, events, handoff, intents, knowledge, llm, monitor, projects

ALL_ROUTERS = [
    chat.router,
    llm.router,
    knowledge.router,
    projects.router,
    events.router,
    intents.router,
    handoff.router,
    monitor.router,
]

__all__ = ["ALL_ROUTERS"]
