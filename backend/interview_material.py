"""Offline interview coaching. Personal claims are rendered from approved evidence, never generated prose."""
import re
from dataclasses import dataclass

from .assistant import money
from .roles import has_term
from .screening import FLOOR


SECTIONS = ("overview", "technical", "system", "experience", "behavioral", "gaps", "salary")
MODES = ("python", "backend", "system", "applied_ai", "behavioral", "experience", "mixed")
TECH_PARTS = ("Why it comes up", "Concept", "Interview-ready answer", "Example", "Follow-ups", "Common mistakes", "Memory anchors")
DESIGN_PARTS = ("Clarifying questions", "Functional requirements", "Nonfunctional requirements", "Architecture",
                "Components and data flow", "Database and APIs", "Failure and scale", "Security and observability",
                "Trade-offs and alternatives", "Follow-ups")
OUTCOME = re.compile(r"\b(reduc\w*|improv\w*|increas\w*|decreas\w*|sav\w*|cut|achiev\w*|eliminat\w*)\b", re.I)


@dataclass(frozen=True)
class Topic:
    terms: tuple[str, ...]
    mode: str
    question: str
    concept: str
    answer: str
    example: str
    follow: str
    mistakes: str
    anchors: str


TOPICS = (
    Topic(("python", "algorithms", "data structures"), "python",
          "Find the first repeated identifier in an input stream. Explain time and space complexity.",
          "A hash set gives average constant-time membership checks. Streaming avoids materializing the input.",
          "Clarify whether the first repeated occurrence or first repeated value by original position is wanted. "
          "Check before inserting, return on a match, and report O(n) expected time and O(u) space for u distinct values.",
          "seen = set()\nfor key in identifiers:\n    if key in seen:\n        return key\n    seen.add(key)\nreturn None",
          "What changes with a strict memory limit or an unbounded stream?",
          "Claiming constant total space, or confusing average and worst-case hashing.", "Set membership · ordering · expected cost · bounded memory"),
    Topic(("async", "asyncio", "concurrency", "python"), "python",
          "How would you process many slow API responses concurrently in Python?",
          "Async I/O multiplexes waiting; it does not make CPU-heavy work parallel.",
          "Use an async client with bounded concurrency, a deadline and cancellation. Isolate CPU-heavy work in a process "
          "pool when profiling supports it. Make partial results and failures observable.",
          "Limit outstanding requests with an asyncio.Semaphore and apply a timeout per downstream call.",
          "How would you test cancellation and rate limiting without sleeping?",
          "Blocking the event loop or spawning unbounded tasks.", "I/O vs CPU · backpressure · deadlines · cancellation"),
    Topic(("python", "typing", "testing", "validation"), "python",
          "How would you make a Python integration easy to test and maintain?",
          "Type hints express contracts to tooling; validation checks external data at runtime.",
          "Separate parsing and business rules from I/O. Inject a small client interface. Use immutable typed values "
          "and runtime validation at the boundary; test decisions with fixtures and mock only the network.",
          "A generator can yield validated records lazily. A decorator can add timing while preserving the function signature.",
          "What goes in a contract test, and how would you avoid masking production failures with broad exception handling?",
          "Treating type hints as validation, or mocking the business rules themselves.", "Boundary validation · injection · generators · focused tests"),
    Topic(("api", "apis", "backend", "integration", "oauth", "fastapi"), "backend",
          "Design a retry-safe API endpoint when clients can time out after you commit.",
          "Idempotency means the same logical request has one effect even if delivered repeatedly.",
          "Bind an idempotency key to the caller and request fingerprint. Reserve it with a unique constraint, persist "
          "the result atomically, return it for equivalent retries, and reject conflicting payloads. Bound retries and respect rate limits.",
          "Use an outbox for downstream effects that cannot participate in your database transaction.",
          "What happens if two workers race, or if the same key carries a different body?",
          "An in-memory deduplication set or retrying permanent errors.", "Unique constraint · atomic result · outbox · retry budget"),
    Topic(("reliability", "distributed systems", "kubernetes", "backend", "caching"), "backend",
          "An external dependency is intermittently slow. How do you prevent a cascading failure?",
          "Timeouts, bounded work and backpressure contain failures at service boundaries.",
          "Measure tail latency and saturation. Allocate a deadline across calls, retry transient failures with jitter, "
          "cap concurrency, and make degraded responses explicit. Cache only when its consistency and expiry match the contract.",
          "Tag traces with request IDs and separate dependency latency from queue wait and local processing.",
          "How would you detect retry amplification and decide when to shed load?",
          "Retrying at every layer or keeping expired cache entries indefinitely.", "Tail latency · jitter · rate limits · observable degradation"),
    Topic(("oauth", "authentication", "graph", "microsoft graph", "security"), "backend",
          "How would you secure a service integration that uses OAuth credentials?",
          "Authentication identifies the caller. Authorization and token scopes constrain what that caller can do.",
          "Use the provider's supported client library, least-privilege scopes, a secure credential store and explicit "
          "token lifetime handling. Separate user-delegated and service identities. Validate authorization on each operation.",
          "Record permission failures without logging tokens and test expired-token and denied-scope cases.",
          "How do you rotate credentials without breaking processing?",
          "Overbroad scopes, credentials in logs, or treating a valid token as permission for every operation.",
          "Least privilege · token lifecycle · supported SDK · audit"),
    Topic(("rag", "retrieval", "embeddings", "vector", "langchain", "llm", "applied ai"), "applied_ai",
          "How would you diagnose wrong answers in a retrieval-augmented system?",
          "Retrieval and synthesis fail differently. Good grounding needs relevant, authorized source evidence.",
          "Use labeled queries with reference documents. Check retrieval recall at k and ranking separately from answer correctness, "
          "citation accuracy and abstention. Compare chunking, filters and reranking before changing the model.",
          "Use an evaluation set with missing answers and stale documents. Require citations and let the system abstain.",
          "How do permissions, index freshness and token budget change the design?",
          "Measuring fluency instead of grounding or retrieving content the user cannot access.", "Recall at k · grounded claims · access filters · abstention"),
    Topic(("llm", "structured outputs", "ai", "ai agents", "orchestration", "prompt", "generative ai"), "applied_ai",
          "Where would you draw the boundary between rules, an LLM and human review?",
          "A model proposes interpretations; deterministic code owns validation and high-impact decisions.",
          "Extract easy cases with rules, limit context and tools, parse into a typed schema, validate against source evidence, "
          "and route uncertain cases to a human. Evaluate changes on labeled cases and track costs, latency and review rates.",
          "Use a confidence-independent validation rule for required fields and reject any value absent from the source.",
          "How would you protect the workflow from instructions embedded in retrieved content?",
          "Treating schema validity as factual correctness or allowing model output to directly authorize actions.",
          "Rules first · structured output · evidence checks · bounded costs · human review"),
    Topic(("data engineering", "data pipeline", "etl", "warehouse", "sql"), "backend",
          "How would you make a data pipeline replayable and reconcile late or duplicate records?",
          "A durable checkpoint and stable event identity permit bounded replay without duplicate effects.",
          "Stage immutable input, validate and quarantine malformed rows, merge by stable identity, and advance the checkpoint "
          "only after successful writes. Reconcile counts and totals by source window.",
          "Test replays against late records and divergent versions using a small fixture dataset.",
          "When would you choose batch reconciliation over streaming?",
          "Assuming event order or silently discarding rejected records.", "Checkpoint · replay · merge keys · reconciliation"),
)


def card(question, mode, parts, facts=(), difficulty="Intermediate", keys=()):
    return {"question": question, "mode": mode, "difficulty": difficulty, "parts": dict(parts),
            "fact_ids": list(facts), "anchors": list(keys)}


def technical(topics, senior):
    cards = []
    for topic in topics:
        parts = (f"This tests how you reason through {topic.terms[0]} decisions relevant to the posting.",
                 topic.concept, topic.answer, topic.example, topic.follow, topic.mistakes, topic.anchors)
        cards.append(card(topic.question, topic.mode, zip(TECH_PARTS, parts),
                          difficulty="Advanced" if senior else "Intermediate", keys=topic.anchors.split(" · ")))
    return cards


def system_design(job, topics):
    ai = any(topic.mode == "applied_ai" for topic in topics)
    posting = f"{job.title} {job.description}"
    if ai and any(has_term(term, posting) for term in ("email", "mailbox", "outlook", "microsoft graph")):
        title = "Design an enterprise AI email automation system that validates extracted data before downstream updates."
    elif ai and any(has_term(term, posting) for term in ("document", "retrieval", "rag", "embeddings")):
        title = "Design a production document-intelligence workflow with grounded AI answers."
    elif ai:
        title = "Design a production AI workflow that reconciles model proposals with business rules and human review."
    elif any(has_term(term, posting) for term in ("pipeline", "warehouse", "etl")):
        title = "Design a replayable data ingestion pipeline that handles late records and reconciles its outputs."
    else:
        title = "Design a reliable backend service for external integrations and asynchronous processing."
    worker = ("Rules → retrieval → model proposal → evidence check → human review when needed" if ai else
              "Workers → validate → apply transaction → publish completion")
    parts = (
        "Ask about traffic, burst size, sources, service-level targets, retention, permissions and what counts as success.",
        "Accept requests, give them stable IDs, track status, expose results and replay recoverable failures.",
        "Agree on throughput, latency percentiles, error budget, isolation and recovery objectives before estimating capacity.",
        f"Client → API → database and durable queue → {worker} → persisted result",
        "The ingress owns authorization and validation. The queue absorbs bursts. Workers own processing and write outcomes and evidence.",
        "Use a request table with caller-scoped idempotency keys and indexed state. Offer POST to submit and GET by ID for status.",
        "Use bounded retries with jitter, a quarantine queue, per-tenant limits and horizontal workers sized by queue age.",
        "Enforce access at retrieval and reads, redact sensitive logs, and trace queue latency, failures and quality regressions.",
        "Start synchronous at low volume if deadlines allow. A queue gives isolation but introduces eventual consistency. "
        "For AI, compare deterministic baselines before adding model calls.",
        "How would you replay a failed request safely? What would you measure before adding workers?",
    )
    return [card(title, "system", zip(DESIGN_PARTS, parts), difficulty="Advanced",
                 keys=("Requirements", "Boundaries", "Failure isolation", "Trade-offs"))]


def personal_cards(job, evidence, concerns):
    professional = [item for item in evidence if item["kind"] == "professional"]
    alternatives = [item for item in evidence if item["kind"] == "portfolio"]
    ids = [item["id"] for item in professional[:5]]
    company = job.company or "this employer"
    overview = [
        card("Give a 60-second professional introduction.", "experience", {
            "Spoken structure": f"Open with your focus for the {job.title or 'target'} role. Connect two proven accomplishments "
            "to the work described, then close with what you want to contribute.", "Timing": "10 seconds for focus, 40 for evidence, 10 for fit.",
        }.items(), ids[:2]),
        card("Tell me about yourself.", "experience", {
            "Spoken structure": "Connect your current engineering focus to one evidence-backed decision and one business outcome. "
            "End with the kind of responsibility you want next.",
        }.items(), ids[:2]),
        card("Why should we hire you?", "experience", {
            "Selling points": "Use the verified examples below as your strongest role-relevant selling points. Explain what each proves.",
        }.items(), ids),
        card(f"Why are you interested in this opening at {company}?", "experience", {
            "Spoken structure": "Identify a concrete responsibility in the posting, explain why that work interests you and connect it "
            "to one relevant accomplishment. Ask about a detail the posting leaves open.",
            "Concerns to address truthfully": " · ".join(concerns) or "Ask which requirements are mandatory and which can be learned on the job.",
        }.items(), ids[:1]),
    ]
    experience, behavioral = [], []
    for item in (professional or alternatives or evidence)[:4]:
        source = item["label"] or item["id"]
        experience.append(card(f"Walk me through an engineering decision from {source} ({item['id']}).", "experience", {
            "What is evaluated": "Decision quality, personal ownership, validation and judgment under constraints.",
            "Answer structure": "State the requirement, explain your decision and show the verified outcome. Name your actual contribution.",
            "Alternatives and trade-offs": "Compare one realistic alternative against reliability, complexity, delivery time and cost. "
            "State which constraints actually applied and which comparisons are hypothetical.",
            "If redesigning today": "Identify a concrete improvement you would test first and how you would measure it.",
            "Deeper follow-ups": "Which failure mode mattered most? What did you measure? Which part did someone else own?",
            "Prepare missing details": "Confirm the original constraint, rejected alternatives and your exact decision before rehearsing.",
        }.items(), (item["id"],), "Advanced", ("Context", "Ownership", "Trade-offs", "Evidence")))
    scenarios = (
        ("Tell me about a time you took ownership of ambiguous work.", ("ownership", "independently", "owned", "architected")),
        ("Tell me about a time you improved reliability or handled a production problem.",
         ("reliability", "production", "failure", "retries", "reconciliation", "logging")),
        ("Tell me about a time you influenced a technical decision or helped another engineer.",
         ("leadership", "mentored", "delegated", "stakeholders", "reviewed", "engineers")),
        ("Tell me about a time you balanced competing priorities or learned unfamiliar technology.",
         ("priorities", "stakeholders", "deadline", "trade-offs", "learned", "constraints")),
        ("Tell me about a time you delivered measurable business value.",
         ("reduced", "improved", "increased", "saved", "measured")),
    )
    for prompt, signals in scenarios:
        # Prompts without a matching example remain practice prompts. A verified fact alone doesn't prove a scenario happened.
        match = next((item for item in professional if any(has_term(term, item["text"]) for term in signals)), None)
        facts = [match["id"]] if match else []
        behavioral.append(card(prompt, "behavioral", {
            "Situation": "Name the verified project context and explain who was affected." if match else
            "No suitable verified example was found for this scenario. Identify and verify one before rehearsing.",
            "Task": "State what you were personally responsible for and what others owned.",
            "Action": "Use only decisions and actions you can substantiate.",
            "Result": "Use a metric only if the evidence states it, including its scope and measurement window.",
            "Spoken version": "Give the context in one sentence, emphasize your decision and finish with the verified outcome.",
            "Follow-ups": "What did you learn? How did you align stakeholders? What would you change?",
        }.items(), facts, keys=("Context", "Your role", "Decision", "Outcome")))
    if not experience:
        experience.append(card("Which verified project best matches the role?", "experience",
                               {"Preparation": "Confirm relevant experience in Professional Experience before drafting a personal answer."}.items()))
    return overview, experience, behavioral


def negotiation(job, targets):
    low, high = job.salary_min, job.salary_max
    posted = "–".join(money(value) if value is not None else "unknown" for value in (low, high)) if low or high else "Not disclosed"
    floor, preferred = targets["floor"], targets["preferred"]
    return [card("How would you answer a recruiter asking for your salary expectations?", "experience", {
        "Employer posting": f"Advertised base range {posted}. Confirm the actual band with the recruiter.",
        "Your base targets": (f"Floor ${floor:,}, preferred target ${preferred:,}, range ${targets['low']:,}–${targets['high']:,}."
                              + (f" Stretch ${targets['stretch']:,} and up." if targets["stretch"] else "")),
        "Recruiter response": f"For this scope I’m targeting a base around ${preferred:,}. What range is budgeted for the role?",
        "Low offer": "Thank them, confirm the scope and base salary, and ask whether there is flexibility. Support a counter with "
        "relevant ownership, technical depth and measured outcomes from your verified evidence.",
        "Total compensation": "Ask separately about bonus targets, equity and vesting, benefits and the compensation review cycle.",
        "Remote work": "Confirm permitted work locations, travel frequency, hours or time zone, and any office or on-call expectations.",
    }.items())]


def salary_targets(job, positioning, override):
    if override:
        return override
    if not positioning.enabled:
        return {"floor": FLOOR // 100, "preferred": 130_000, "low": 125_000, "high": 140_000, "stretch": 150_000}
    band = positioning.salary(job.title)
    return {"floor": FLOOR // 100, "preferred": min(band.high, max(band.low, positioning.preferred)),
            "low": band.low, "high": band.high, "stretch": positioning.stretch}


def role_topics(job):
    text = f"{job.title} {job.description} {' '.join(job.details.required_skills)}"
    selected = [topic for topic in TOPICS if any(has_term(term, text) for term in topic.terms)]
    # Data engineering is a specialized topic. It enters only when the posting asks for it.
    selected.sort(key=lambda topic: (any(has_term(term, job.title) for term in topic.terms),
                                     any(has_term(term, " ".join(job.details.required_skills)) for term in topic.terms)),
                  reverse=True)
    return (selected or [TOPICS[0], TOPICS[3]])[:6]
