"""Candidate-only, bounded consultation for guided SA-76 workflows."""

from collections.abc import Mapping, Sequence
from time import monotonic

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from psycopg import Connection
from tokenizers import Tokenizer

from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import require_idle_connection
from app.schemas.agent_actions import PreparedAction
from app.schemas.guided_actions import GuidedAnswer, GuidedStep
from app.services import agent_security, catalogue_agent
from app.services.catalog_tools import TOOLS as PUBLIC_TOOLS
from app.services.conversation_context import build_chat_messages

_READS = (
    "list_my_applications", "get_pre_registration_options", "get_my_application",
    "list_available_appointment_slots", "list_my_appointments", "get_current_interview_question",
)
_SYSTEM = (
    "You guide an authenticated SmartCampus candidate through pre-registration or appointment booking. "
    "Select the available read tools to check real applications, missing field names, programmes, campaigns and slots. "
    "Ask one specific clarification when a programme or application is ambiguous. "
    "Never ask for a name, email, credentials, consent or private academic values in chat; direct the candidate to the secure form. "
    "Never claim that any draft, submission or booking was saved. Only a separate confirmed server receipt proves that. "
    "Do not invent programme codes, campaign dates, slots or application IDs. "
    "Do not include links or document citation markers. Keep the answer short in the user's language. "
    "For interview questions, show only the verified current question and choices; direct the candidate to the interview page to submit an answer. "
    "Never collect interview answers in chat or claim that interview progress changed."
)


def _answer(name: str, data: dict, intent: str, step: GuidedStep | None) -> str:
    """Only verified projections can become business claims in the chat reply."""
    if name == "list_my_applications":
        items = data["items"]
        if not items:
            answer = "Vous n'avez pas encore de candidature. Choisissez une formation pour préparer un brouillon."
        elif len(items) > 1 and step is None:
            choices = ", ".join(f"n°{item['id']} ({item['program_name']}, {item['status']})" for item in items)
            answer = f"Plusieurs candidatures sont disponibles : {choices}. Laquelle souhaitez-vous utiliser ?"
        else:
            selected = next((item for item in items if step and item["id"] == step.application_id), items[0])
            answer = f"J'ai vérifié votre candidature n°{selected['id']} ({selected['program_name']})."
    elif name == "get_pre_registration_options":
        answer = f"La formation {data['program_name']} ({data['program_code']}) est vérifiée."
        if data["campaign_required"] and not data["open_campaign_years"]:
            answer += " Aucune campagne n'est actuellement ouverte ; un brouillon reste possible, mais pas sa soumission."
        elif data["open_campaign_years"]:
            answer += " Campagne(s) actuellement ouverte(s) : " + ", ".join(data["open_campaign_years"]) + "."
        if data["required_fields"]:
            answer += " Champs à compléter dans le formulaire : " + ", ".join(data["required_fields"]) + "."
    elif name == "get_my_application":
        answer = f"La candidature n°{data['id']} est au statut {data['status']}."
        if data["missing_fields"]:
            answer += " Champs à compléter : " + ", ".join(data["missing_fields"]) + "."
    elif name == "list_available_appointment_slots":
        answer = ("Des créneaux sont disponibles. Choisissez-en un dans le sélecteur sécurisé."
                  if data["items"] else "Aucun créneau n'est actuellement disponible pour cette candidature.")
    elif name == "list_my_appointments":
        answer = (f"{len(data['items'])} rendez-vous trouvé(s) dans cette page."
                  if data["items"] else "Aucun rendez-vous n'est enregistré dans cette page.")
    elif name == "get_current_interview_question":
        if data["status"] == "completed":
            answer = "Votre entretien est terminé. Aucun score ni rapport n'est disponible ici."
        elif data["current_question"] is None:
            answer = "Aucune question actuelle n'est disponible. Ouvrez l'entretien depuis votre espace candidat."
        else:
            current = data["current_question"]
            answer = f"Question {data['current_turn_number']} sur {data['total_questions']} : {current['prompt']}"
            if current.get("options"):
                answer += "\n" + "\n".join(
                    f"{option['id']} — {option['text']}" for option in current["options"]
                )
            answer += "\nRépondez depuis la page de l'entretien dans votre espace candidat."
    elif name == "search_programs":
        items = data.get("items", [])
        answer = (f"J'ai trouvé {items[0]['name']} ({items[0]['code']}) dans le catalogue."
                  if len(items) == 1 else "Plusieurs formations correspondent. Précisez celle qui vous intéresse.")
    elif name == "get_program":
        answer = f"La formation {data['name']} ({data['code']}) figure dans le catalogue."
    else:
        answer = "Les conditions publiées ont été consultées. Vérifiez votre candidature avant toute soumission."
    if step:
        answer += " Utilisez le formulaire sécurisé ci-dessous pour préparer l'opération."
    return answer


def _guide(intent: str, verified: list[tuple[str, dict, dict]]) -> GuidedStep | None:
    for name, args, data in reversed(verified):
        if intent == "pre_register" and name == "get_pre_registration_options":
            return GuidedStep(kind="create_draft", program_code=data["program_code"])
        if intent == "pre_register" and name == "get_program":
            return GuidedStep(kind="create_draft", program_code=data["code"])
        if intent == "pre_register" and name == "search_programs" and len(data.get("items", [])) == 1:
            return GuidedStep(kind="create_draft", program_code=data["items"][0]["code"])
        if name == "list_my_applications" and intent in {"book", "update", "submit"}:
            eligible = [item for item in data["items"]
                        if item["status"] == ("submitted" if intent == "book" else "draft")]
            if len(eligible) == 1:
                kind = {"book": "reserve_appointment", "update": "update_draft", "submit": "submit_application"}[intent]
                return GuidedStep(kind=kind,
                                  application_id=eligible[0]["id"])
        if intent in {"update", "submit"} and name == "get_my_application" and data["status"] == "draft":
            if intent == "submit" and data["missing_fields"]:
                return GuidedStep(kind="update_draft", application_id=data["id"])
            return GuidedStep(kind="update_draft" if intent == "update" else "submit_application",
                              application_id=data["id"])
        if intent == "book" and name == "get_my_application" and data["bookable"]:
            return GuidedStep(kind="reserve_appointment", application_id=data["id"])
        if intent == "book" and name == "list_available_appointment_slots":
            return GuidedStep(kind="reserve_appointment", application_id=args["application_id"])
    return None


def respond(conn: Connection, question: str, history: Sequence[Mapping[str, str]], settings: Settings,
            tokenizer: Tokenizer | None, context: agent_security.TurnContext, intent: str) -> GuidedAnswer:
    if not settings.guided_actions_enabled or context.actor.role != "candidate":
        raise AppError("TOOL_DENIED", "Candidate actions are unavailable.", 403)
    available_tools = agent_security.enabled_tool_names(conn)
    enabled = set(_READS).intersection(available_tools)
    if settings.catalogue_tools_enabled:
        enabled.update({"search_programs", "get_program", "get_admission_requirements"}
                       & available_tools)
    if not enabled:
        return GuidedAnswer("Les démarches guidées sont temporairement indisponibles.")
    definitions = [{"type": "function", "function": {
        "name": name, "description": {
            "list_my_applications": "List the candidate's owned applications and statuses.",
            "get_pre_registration_options": "Check a verified programme and currently usable campaigns.",
            "get_my_application": "Check one owned application, status and missing fields.",
            "get_current_interview_question": "Read only the current question for the candidate's owned interview application.",
            "list_available_appointment_slots": "List available slots for one eligible owned application.",
            "list_my_appointments": "List the candidate's existing appointments.",
        }[name], "parameters": agent_security.SCOPED_TOOLS[name].args_model.model_json_schema(),
    }} for name in _READS if name in enabled]
    definitions.extend(PUBLIC_TOOLS[name].json_schema() for name in
                       ("search_programs", "get_program", "get_admission_requirements") if name in enabled)
    roles = {"system": SystemMessage, "user": HumanMessage, "assistant": AIMessage}
    messages = [roles[item["role"]](content=item["content"]) for item in build_chat_messages(
        system_prompt=_SYSTEM, content=question, history=history, settings=settings, tokenizer=tokenizer,
    )]
    while len(messages) > 2 and not catalogue_agent._supports_input(messages, definitions, settings, tokenizer):
        del messages[1:2]
    deadline = monotonic() + settings.llm_timeout_seconds
    seen_ids: set[str] = set()
    seen_calls: set[tuple[str, str]] = set()
    verified: list[tuple[str, dict, dict]] = []
    count = 0
    for _ in range(catalogue_agent._MAX_ROUNDS):
        if not catalogue_agent._supports_input(messages, definitions, settings, tokenizer):
            raise AppError("LLM_INPUT_TOO_LONG", "Shorten your request and try again.", 422)
        require_idle_connection(conn)
        reply = catalogue_agent._invoke(settings, deadline, messages, definitions)
        if not reply.tool_calls:
            break
        if count + len(reply.tool_calls) > catalogue_agent._MAX_CALLS:
            raise AppError("CATALOGUE_TOOL_LIMIT", "Try a narrower request.", 422)
        safe_calls = []
        results = []
        for call in reply.tool_calls:
            name, arguments, call_id = call["name"], call["args"], call.get("id")
            if not call_id or call_id in seen_ids:
                raise AppError("LLM_INVALID_RESPONSE", "Invalid tool reply.", 502)
            seen_ids.add(call_id)
            result = agent_security.dispatch(conn, context, name, arguments, call_id, enabled, seen_calls)
            if isinstance(result, PreparedAction):
                raise AppError("TOOL_DENIED", "Consultation only.", 403)
            count += 1
            safe_name = name if name in enabled else "unavailable_tool"
            safe_calls.append({"name": safe_name, "args": arguments if result.status == "ok" else {}, "id": call_id})
            results.append(ToolMessage(content=result.model_copy(update={"tool_name": safe_name}).model_dump_json(
                exclude={"sources"}), tool_call_id=call_id, name=safe_name))
            if result.status == "ok":
                verified.append((name, arguments, result.data))
        messages.append(AIMessage(content="", tool_calls=safe_calls))
        messages.extend(results)
        if count == catalogue_agent._MAX_CALLS or verified:
            break
    if not verified:
        return GuidedAnswer("Précisez la formation ou la candidature concernée pour que je vérifie les démarches possibles.")
    step = _guide(intent, verified)
    if step is not None:
        step_tool = {"create_draft": "create_or_resume_draft", "update_draft": "update_application_draft"}.get(
            step.kind, step.kind,
        )
        if step_tool not in available_tools:
            step = None
    name, _args, data = verified[-1]
    return GuidedAnswer(_answer(name, data, intent, step), step)
