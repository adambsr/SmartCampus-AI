"""Choose one conversational response or delegate an official question to SA-54."""

import re
from collections.abc import Mapping, Sequence
from typing import Literal

from psycopg import Connection
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import get_settings
from app.core.errors import AppError
from app.schemas.grounded_answer import GroundedAnswer
from app.services import grounded_answers, tariff_scope
from app.services.chat_model import get_system_prompt
from app.services.conversation_context import build_chat_messages, get_llm_tokenizer
from app.services.ollama import OllamaChatModel


class _Turn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    action: Literal["reply", "clarify", "search"]
    text: str = Field(min_length=1)


_OFFICIAL = re.compile(
    r"\b(?:prérequis|admissions?|inscriptions?|échéances?|conditions d[’']entrée|dates? limites?)\b",
    re.I,
)
_SOCIAL = re.compile(
    r"^(?:(?:bonjour|salut|bonsoir)(?:[, !]+(?:ça va|comment vas-tu))?|merci(?:\s+(?:beaucoup|bien))?"
    r"|chokr[ae]n|aslema)[\s!?.]*$", re.I,
)
_PERSONAL = re.compile(
    r"\b(?:ce que j[’']aime|mes (?:intérêts|préférences|loisirs)|je me sens|j[’']ai peur)\b",
    re.I,
)
_ADVICE = re.compile(r"\bcomment (?:faire mon choix|me décider|m[’']organiser|choisir ma filière)\b", re.I)


def _official_topic(text: str) -> bool:
    return bool(_OFFICIAL.search(text) or tariff_scope.TARIFF.search(text) or tariff_scope.CAMPUS.search(text))


def respond(conn: Connection, question: str, *, history: Sequence[Mapping[str, str]] = ()) -> str | GroundedAnswer:
    question = question.strip()
    if not question:
        raise AppError("INVALID_QUESTION", "Provide a non-empty question.", 422)
    settings = get_settings()
    messages = build_chat_messages(
        system_prompt=get_system_prompt(), content=question, history=history,
        settings=settings, tokenizer=get_llm_tokenizer(settings),
    )
    try:
        decision = _Turn.model_validate_json(
            OllamaChatModel(settings).generate_json(messages, _Turn.model_json_schema())
        )
    except ValidationError:
        raise AppError("LLM_INVALID_RESPONSE", "Invalid conversation decision.", 502) from None

    # Saved assistant replies can resolve a reference but cannot authorize an official claim.
    # Use all bounded user turns for the guard even if the router prompt dropped some for space.
    recent_history = history[-settings.llm_history_turns * 2:] if settings.llm_history_turns else ()
    user_history = [message for message in recent_history if message["role"] == "user"]
    scoped_query = tariff_scope.contextual_query(question, recent_history)
    official_context = any(message.get("grounding_status") for message in recent_history) or any(
        _official_topic(message["content"]) for message in user_history
    )
    conversational = _SOCIAL.fullmatch(question) or _PERSONAL.search(question) or _ADVICE.search(question)
    needs_grounding = _official_topic(question) or bool(
        not conversational and (scoped_query or official_context)
    )
    unsafe = re.search(r"\[\d+\]|€|\b(?:EUR|TND|DT|euros?|dinars?)\b", decision.text, re.I)
    if not unsafe:
        if decision.action == "reply" and not needs_grounding:
            return decision.text
        if decision.action == "clarify" and decision.text.endswith("?") and decision.text.count("?") == 1:
            if not needs_grounding or (not recent_history and not tariff_scope.CAMPUS.search(question)):
                return GroundedAnswer(status="clarification_needed", answer=decision.text)

    query = scoped_query or question
    clarification = tariff_scope.clarification(
        query, compare=bool(tariff_scope.COMPARISON.search(question) and tariff_scope.TARIFF.search(question)),
    )
    if clarification:
        return GroundedAnswer(status="clarification_needed", answer=clarification)
    if recent_history and scoped_query is None and not tariff_scope.CAMPUS.search(question):
        return grounded_answers.answer_question(conn, question, history=recent_history)
    return grounded_answers.answer_question(conn, question, resolved_query=query)
