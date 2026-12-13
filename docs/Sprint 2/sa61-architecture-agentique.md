# SA-61 — Agentic architecture decision

**SmartCampus AI · Sprint 2 — Services et IA**  
Epic SA-59 · User Story SA-60 · Design decision, 13 December 2026

## 1. Objective and context

SA-61 requires comparing agent architectures by complexity, cost, performance and project needs, then defining which decisions belong to the agent, the backend and authorized humans.

SmartCampus AI combines official IIT/ISB information, academic orientation, candidate services and assessments, with multilingual conversation. Its four actors are visitor, candidate, interview and appointment officer, and administrator.

Reuse the existing React/Vite, FastAPI, PostgreSQL/Neon and pgvector stack: authentication, conversation history, catalogue, grounded answers (SA-53–55), equivalence (SA-70–72), pre-registration (SA-74) and appointments (SA-75). Configured models: `qwen3.5:9b` and `qwen3-embedding:0.6b`.

## 2. Architecture alternatives

### A. Single agent

One LLM-driven loop interprets requests, chooses tools and formulates responses. All tool execution remains subject to backend policy. It is simple to implement but increasingly relies on the model to manage multi-step workflows.

![Architecture à agent unique](diagrams/sa61/01-agent-unique.svg)

### B. Multi-agent

A supervisor delegates to specialized agents for RAG, orientation or candidate services. Specialization can help complex tasks, but introduces coordination, handoffs, additional model calls and a larger testing surface. All agents must use the same backend security boundary.

![Architecture multi-agent](diagrams/sa61/02-multi-agent.svg)

### C. Hybrid architecture

One conversational LLM selects tools and interprets results. Explicit Python/backend workflows control business steps, durable state, validation and confirmation. Existing RAG and business services remain reusable modules rather than autonomous agents.

![Architecture hybride](diagrams/sa61/03-hybride.svg)

## 3. Comparison and decision

| Criterion | Single agent | Multi-agent | Hybrid |
|---|---|---|---|
| Implementation complexity | Low | High | Moderate |
| Inference and hosting cost | Usually lower | Often higher due to delegation | Controlled; deterministic steps avoid unnecessary calls |
| Latency | Few coordination steps | More handoffs; parallelism may help | Bounded model loop; predictable business steps |
| Workflow reliability | Depends more on model sequencing | More coordination failure modes | Explicit states and backend-controlled transitions |
| Maintainability | Good initially; tool prompt grows | Multiple prompts and interfaces | Clear separation of conversation and business logic |
| SmartCampus fit | Suitable for simple consultation | Unnecessary complexity for the current team and scope | Best fit for RAG and sensitive candidate workflows |

**Decision: adopt the hybrid architecture with one conversational LLM orchestrator and deterministic backend workflows.** It retains natural conversation and genuine model-driven tool selection while reusing tested services and protecting academic decisions. It is more practical for a three-person team than several autonomous agents, and more predictable than letting a single model manage every workflow step.

These are qualitative estimates, not benchmarks. SA-62 must measure tool-selection accuracy, latency, model calls per turn and failures on representative scenarios.

## 4. Proposed implementation boundary

- **LangChain, not LangGraph:** use `langchain-core` message/tool interfaces and, if validated, `langchain-ollama` (`ChatOllama.bind_tools`) with a bounded Python orchestration loop. Avoid `langchain.agents.create_agent`, whose agent runtime is based on LangGraph. Check the dependency tree and model compatibility before adding packages. LangChain is not installed in the inspected baseline.
- Keep the existing Ollama adapter, grounded-answer API contract, conversation persistence and Pydantic schemas compatible. Reuse `grounded_answers.answer_question` for official-document questions and service-layer functions for business operations. Preserve citations and explicit insufficient-evidence/clarification responses; never manufacture successful actions.
- FastAPI resolves the authenticated actor and resource scope. The tool registry exposes only enabled, predefined and authorized tools; the backend validates every invocation again. No arbitrary SQL, shell or direct database access for the LLM.
- For a guided write, the backend owns the workflow state: collect missing fields → present exact recap → obtain explicit confirmation → revalidate and execute atomically. Bind confirmation to the actor, operation and arguments; expire it, prevent replay, bound repeated calls, and record redacted outcomes. A model suggestion is not authorization.
- Keep context server-side; return explicit clarification or errors for missing information, invalid tools, model failure or exhausted limits.

### Responsibility matrix

| Operation | Decision / execution owner |
|---|---|
| Interpret intent, choose an available tool, ask questions, explain | LLM |
| Search official documents, validate citations and return catalogue facts | Backend/RAG; LLM explains the evidence |
| Compare profile to admissions prerequisites, calculate equivalence and assessment scores | Backend with defined rules/rubrics; LLM may explain or assist within them |
| Authentication, ownership, tool policy, persistence and state transitions | Backend |
| Submit a pre-registration or reserve a slot via the agent | Candidate confirms; backend validates and commits |
| Final equivalence approval/refusal | Administrator only (SA-72) |
| Staff interview and appointment duties; other official decisions | Authorized human within the approved role; never the LLM |

## 5. Integration handoff

| Task | Required integration |
|---|---|
| SA-62 | Bounded tool-call loop; typed calls/results, model adapter and safe error handling |
| SA-67 | Admin-managed configuration of predefined tools and allowed sources |
| SA-63 | Server-side role/ownership checks, confirmation, replay protection, call limits and audit |
| SA-65/66 | Catalogue consultation tools and profile-based orientation |
| SA-76 | Guided pre-registration and appointments using protected existing services |
| SA-78–80 | Question bank and rubrics, persisted interview progress and traceable assessment |

**Proposed tool contract (SA-62/63/67):** `call_id`, `tool_name`, typed `arguments`; server-injected actor/session context; result `status` (`ok`, `clarification_needed`, `insufficient_evidence`, `confirmation_required`, `denied`, `error`), `data`, `sources` and safe errors as applicable. Agree tool IDs, schemas, limits and confirmation lifetime before implementation.

**Validation:** use mocked model responses to test routing, denied calls, missing inputs, confirmation and concurrent actions without Ollama. Validate real Qwen/Ollama tool calling, grounded answers and latency on the teammate's inference environment before accepting SA-62. No database migration or runtime installation is required for SA-61.

## References

- [Sprint 2 Source of Truth](../Source%20of%20Truth/SoT%20Sprint2/SMART_CAMPUS_AI_ADAM_SPRINT2_SOURCE_OF_TRUTH.md), sections 2, 6 and 8; [task distribution](../Source%20of%20Truth/SoT%20Sprint2/Sprint2_Task_Distribution.docx), sections 5 and 7; [project brief](../Source%20of%20Truth/Projet%20SmartCampus%20AI.pdf).
- Repository baseline `preprod` at `24c04fe`: [services](../../backend/app/services/README.md), [dependencies](../../backend/pyproject.toml), [model configuration](../../backend/app/core/config.py), [equivalence decision contract](sa70-sa71-sa72-equivalence-contract.md).
- LangChain documentation: [ChatOllama tool calling](https://docs.langchain.com/oss/python/integrations/chat/ollama), [agent framework overview](https://docs.langchain.com/oss/python/learn). LangChain is allowed per the professor's instruction; LangGraph is excluded.
