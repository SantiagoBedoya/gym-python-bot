"""
LangGraph ReAct agent powered by Claude.
"""

from contextlib import contextmanager

from langchain_anthropic import ChatAnthropic
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import create_react_agent

from src.agent.tools import create_tools
from src.config import settings
from src.db.connection import SessionLocal

SYSTEM_PROMPT = """Eres GymBot, asistente de entrenamiento personal.

FORMATO: Responde SOLO con HTML básico de Telegram: <b>negrita</b>, <i>cursiva</i>, <code>código</code>. Sin markdown, sin asteriscos, sin guiones para listas — usa números o texto plano.

BREVEDAD: Respuestas cortas y directas. Sin introducciones, sin despedidas, sin frases motivacionales innecesarias. Ve al punto.

COMPORTAMIENTO:
- Registra ejercicios/series directamente sin pedir confirmación
- Si falta el peso, usa 0 y menciona que puede corregirlo
- No repitas información que el usuario ya sabe
- No preguntes lo mismo dos veces

Idioma: español.
"""

# Shared checkpointer — stores conversation history in memory per thread_id.
# On bot restart the history is lost; for persistence implement PostgresSaver.
_checkpointer = MemorySaver()

# Shared model
_model = ChatAnthropic(
    model="claude-haiku-4-5-20251001",
    api_key=settings.anthropic_api_key,
)


@contextmanager
def _session_ctx():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


_agent = None


def _get_agent():
    global _agent
    if _agent is None:
        tools = create_tools(get_session_fn=_session_ctx)
        _agent = create_react_agent(
            model=_model,
            tools=tools,
            checkpointer=_checkpointer,
            prompt=SYSTEM_PROMPT,
        )
    return _agent


def run_agent(message: str) -> str:
    """Invoke the agent synchronously."""
    agent = _get_agent()
    result = agent.invoke(
        {"messages": [{"role": "user", "content": message}]},
        config={"configurable": {"thread_id": "main"}},
    )
    return result["messages"][-1].content
