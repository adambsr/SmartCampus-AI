"""Route conversation turns to a direct reply, the catalogue, or official-document RAG."""

import re
from collections.abc import Mapping, Sequence
from typing import Literal

from psycopg import Connection
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import require_idle_connection
from app.schemas.agent_actions import PreparedAction
from app.schemas.guided_actions import GuidedAnswer
from app.schemas.grounded_answer import GroundedAnswer
from app.services import agent_security, grounded_answers, tariff_scope
from app.services.chat_model import get_system_prompt
from app.services.conversation_context import build_chat_messages, get_llm_tokenizer
from app.services.ollama import OllamaChatModel


class _Turn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    action: Literal["reply", "clarify", "search"]
    text: str = Field(min_length=1)


class _CatalogueTurn(_Turn):
    action: Literal["reply", "clarify", "search", "catalogue"]


class _BusinessTurn(_Turn):
    action: Literal["reply", "clarify", "search", "catalogue", "business"]
    business_intent: Literal["pre_register", "update", "submit", "book", "status"] = "status"


_CATALOGUE_ROUTING = """When catalogue is available, the following rules take precedence over the
general search rules. For programme lists, programme details, published admission requirements,
eligibility, and personalised orientation, choose catalogue. This includes replies to earlier
profile questions. Do not choose search just because IIT or ISB is mentioned.
Choose catalogue for fees only when the candidate explicitly asks for catalogue tariffs and
supplies one programme code. Use search for other fees, fee follow-ups, deadlines, published
documents, and facts outside the catalogue. Never pick catalogue for enrolment or booking.
For catalogue, put only a short description of the intent in text. Examples:
Quelles licences en informatique propose l'IIT ? → {"action":"catalogue","text":"Lister les licences IIT"}
Donne-moi la fiche IIT-LIC-INFO. → {"action":"catalogue","text":"Consulter la fiche IIT-LIC-INFO"}
J'ai un bac Math et je veux travailler en informatique. Que me conseilles-tu ? →
{"action":"catalogue","text":"Recommander des formations"}

"""
_BUSINESS_ROUTING = """For a candidate asking to create or edit their own pre-registration,
submit an existing draft, check their own application, or book an appointment, choose business.
Set business_intent to pre_register, update, submit, book or status. Use catalogue or search
for general admissions information, prices and published requirements. Business tools only
consult verified records; private fields, slot selection, consent and confirmation use the secure form.
Never claim a business operation has been completed from a chat message.

"""
_BUSINESS_REQUEST = re.compile(
    r"pr[ée]inscri|mon brouillon|soumettre ma|"
    r"prendre (?:un )?rendez-vous|r[ée]server (?:un |le )?cr[ée]neau|book (?:an? )?appointment",
    re.I,
)

_PROGRAM_CODE = re.compile(r"\b(?:IIT|ISB)(?:-[A-Z0-9]+)+\b", re.I)
_CATALOGUE_WORD = re.compile(r"\b(?:catalogue|catalog)\b", re.I)
_FEE_WORD = re.compile(r"\b(?:sou[mn]|9addech|9adech|kadech|flous)\b|مصاريف|رسوم|قداش", re.I)
_OFFICIAL_DATES = re.compile(r"\b(?:échéances?|dates? limites?|deadlines?)\b", re.I)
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


def _catalogue_tariff_args(question: str) -> dict[str, str] | None:
    codes = {match.upper() for match in _PROGRAM_CODE.findall(question)}
    years = tariff_scope.academic_periods(question)
    detailed = (
        tariff_scope.COMPARISON.search(question) or tariff_scope.INSTALLMENTS.search(question)
        or tariff_scope.categories(question) or tariff_scope.study_years(question)
        or tariff_scope.TRACK.search(question)
    )
    if not _CATALOGUE_WORD.search(question) or len(codes) != 1 or len(years) > 1 or detailed:
        return None
    args = {"program_code": codes.pop()}
    if years:
        args["academic_year"] = years[0]
    return args


def respond(conn: Connection, question: str, *, history: Sequence[Mapping[str, str]] = (),
            context: agent_security.TurnContext | None = None) -> str | GroundedAnswer | PreparedAction | GuidedAnswer:
    question = question.strip()
    if not question:
        raise AppError("INVALID_QUESTION", "Provide a non-empty question.", 422)
    settings = get_settings()
    if context is not None and context.actor.role == "visitor" and _BUSINESS_REQUEST.search(question):
        return "Pour préparer une candidature ou réserver un rendez-vous, connectez-vous comme candidat. Le transfert d'une conversation visiteur demande votre accord explicite."
    tokenizer = get_llm_tokenizer(settings)
    prompt = get_system_prompt()
    candidate_business = bool(settings.guided_actions_enabled and context is not None
                              and context.actor.role == "candidate")
    decision_type = _BusinessTurn if candidate_business else _CatalogueTurn if settings.catalogue_tools_enabled else _Turn
    if settings.catalogue_tools_enabled:
        prompt = _CATALOGUE_ROUTING + prompt
    if candidate_business:
        prompt = _BUSINESS_ROUTING + prompt
    messages = build_chat_messages(
        system_prompt=prompt, content=question, history=history, settings=settings, tokenizer=tokenizer,
    )
    try:
        require_idle_connection(conn)
        decision = decision_type.model_validate_json(
            OllamaChatModel(settings).generate_json(messages, decision_type.model_json_schema())
        )
    except ValidationError:
        raise AppError("LLM_INVALID_RESPONSE", "Invalid conversation decision.", 502) from None

    # Saved assistant replies can resolve a reference but cannot authorize an official claim.
    # Use all bounded user turns for the guard even if the router prompt dropped some for space.
    recent_history = history[-settings.llm_history_turns * 2:] if settings.llm_history_turns else ()
    explicit_business = (_BUSINESS_REQUEST.search(question) and not tariff_scope.TARIFF.search(question)
                         and not _OFFICIAL_DATES.search(question))
    if candidate_business and (decision.action == "business" or explicit_business):
        from app.services import business_agent

        intent = decision.business_intent
        if intent == "status" and _BUSINESS_REQUEST.search(question):
            if re.search(r"rendez-vous|cr[ée]neau|appointment", question, re.I):
                intent = "book"
            elif re.search(r"soumett|soumi|d[ée]pos", question, re.I):
                intent = "submit"
            elif re.search(r"brouillon|modifi|compl[ée]t", question, re.I):
                intent = "update"
            else:
                intent = "pre_register"
        return business_agent.respond(conn, question, recent_history, settings, tokenizer, context, intent)
    user_history = [message for message in recent_history if message["role"] == "user"]
    scoped_query = tariff_scope.contextual_query(question, recent_history)
    official_context = any(message.get("grounding_status") for message in recent_history) or any(
        _official_topic(message["content"]) for message in user_history
    )
    conversational = _SOCIAL.fullmatch(question) or _PERSONAL.search(question) or _ADVICE.search(question)
    needs_grounding = _official_topic(question) or bool(
        not conversational and (scoped_query or official_context)
    )
    if decision.action == "catalogue" and settings.catalogue_tools_enabled:
        fee_request = tariff_scope.TARIFF.search(question) or _FEE_WORD.search(question)
        catalogue_tariff = _catalogue_tariff_args(question) if fee_request else None
        if not scoped_query and not _OFFICIAL_DATES.search(question) and (not fee_request or catalogue_tariff):
            try:
                from app.services import catalogue_agent
            except ModuleNotFoundError as error:
                if error.name not in {"app.schemas.agent_tools", "app.services.catalog_tools"}:
                    raise
                raise AppError("CATALOGUE_TOOLS_DISABLED", "Catalogue tools are unavailable.", 503) from None
            try:
                return catalogue_agent.respond(conn, question, recent_history, settings, tokenizer,
                                               tariff_arguments=catalogue_tariff, context=context)
            except AppError as error:
                if error.code != "CATALOGUE_TOOLS_DISABLED":
                    raise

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
