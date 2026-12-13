"""Choose one conversational response or delegate an official question to SA-54."""

import re
from collections.abc import Mapping, Sequence
from typing import Literal

from psycopg import Connection
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import get_settings
from app.core.errors import AppError
from app.schemas.grounded_answer import GroundedAnswer
from app.services import grounded_answers
from app.services.chat_model import get_system_prompt
from app.services.conversation_context import build_chat_messages, get_llm_tokenizer
from app.services.ollama import OllamaChatModel


class _Turn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    action: Literal["reply", "clarify", "search"]
    text: str = Field(min_length=1)


_OFFICIAL = re.compile(
    r"\b(?:frais|tarifs?|prix|coûte|coût|tuition|fees?|prérequis|admissions?|inscriptions?|"
    r"échéances?|tranches?|conditions d[’']entrée|dates? limites?)\b", re.I,
)
_CAMPUS = re.compile(r"\b(?:IIT|ISB)\b", re.I)


def _needs_tariff_category(query: str) -> bool:
    """IIT publishes separate standard, international and NAU price lists."""
    lower = query.lower()
    return (
        set(_CAMPUS.findall(query.upper())) == {"IIT"}
        and bool(re.search(r"frais|scolarité|tarif|coûte|coût|prix|tranches?", lower))
        and bool(re.search(r"scolarité|ingénieur|licence|prépa|architecture|année|génie", lower))
        and not re.search(r"étrang|international|standard|national|tunisien|\bnau\b|\btnd\b|\beur\b|€|compar", lower)
    )


def _follow_up(question: str, proposed: str, messages: Sequence[Mapping[str, str]]) -> str:
    """Use only search terms the conversation supports, excluding system instructions."""
    words = re.compile(r"\b[\w]+(?:-[\w]+)*\b")
    known = {w.casefold() for message in messages[1:] for w in words.findall(message["content"])}
    terms = [word for word in words.findall(proposed) if word.casefold() in known]
    query = " ".join(terms)
    if not set(_CAMPUS.findall(question.upper())) <= set(_CAMPUS.findall(query.upper())):
        return question
    if not terms or not any(len(term) > 2 for term in terms):
        return question
    # Preserve explicit constraints if the reformulation dropped part of the request.
    query_words = {w.casefold() for w in terms}
    if any(len(w) > 3 and w.casefold() not in query_words for w in words.findall(question)):
        return f"{question} ({query})"
    return query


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

    # Route recognizable prices and citation markers through evidence checks.
    unsafe = re.search(r"\[\d+\]|€|\b(?:EUR|TND|DT|euros?|dinars?)\b", decision.text, re.I)
    if decision.action == "clarify" and not unsafe and "?" in decision.text:
        return GroundedAnswer(status="clarification_needed", answer=decision.text)
    if decision.action == "reply" and not unsafe and not _OFFICIAL.search(question):
        if not (_CAMPUS.search(question) and "?" in question):
            return decision.text

    # Keep standalone questions verbatim. Only use rewrites to resolve follow-ups.
    query = question
    if decision.action == "search" and len(messages) > 2:
        query = _follow_up(question, decision.text, messages)

    if _needs_tariff_category(query):
        return GroundedAnswer(
            status="clarification_needed",
            answer="Quel barème de l’IIT te concerne (standard, étudiant étranger ou diplômé NAU) ?",
        )
    return grounded_answers.answer_question(conn, question, resolved_query=query)
