"""Phase 5 local assistance: on-demand interview preparation and the read-only Ask Nova panel.

Both run locally from stored records and cost nothing. Neither changes data except saving a prep sheet the owner
asked for. Interview prep uses only usable inventory facts and never writes results or metrics a fact does not state.
Ask Nova answers only from stored jobs, evaluations and applications, cites the records it used and says so when
it has no evidence. Writing actions stay on their own buttons.
"""
import re

from pydantic import BaseModel, Field

from .evaluation import Matching, evaluation_text
from .evidence import CONCERNS, find_topics
from .inventory import matching_facts, usable
from .screening import FLOOR
from .store import Job, Store
from .tailoring import ranked_facts
from .tracking import INTERVIEWS, PRE_SUBMISSION, Tracking, today


TARGET = (12_000_000, 14_000_000)   # Owner's target range in cents (PROJECT_SPECIFICATION.md).
TECHNICAL = {
    "python": "Python: implement an LRU cache, then discuss its time and space complexity.",
    "sql": "SQL: write a query with a window function, such as the latest event per user.",
    "apis": "APIs: design a paginated, idempotent REST endpoint and explain your error responses.",
    "fastapi": "FastAPI: add request validation and a dependency for authentication.",
    "data pipelines": "Data pipelines: make a batch job safe to rerun after it fails halfway.",
    "etl": "ETL: deduplicate records from two sources with different identifiers.",
    "machine learning": "Machine learning: explain how you would detect drift in a deployed model.",
    "ai workflows": "LLM workflows: evaluate prompt changes against a fixed test set before release.",
    "ai agents": "Agents: limit an agent's tools and handle a tool call that fails or returns bad data.",
    "langchain": "LangChain: build retrieval over documents and explain how you would measure answer quality.",
    "evaluation": "Evaluation: design an offline test set and the metrics you would track.",
    "typescript": "TypeScript: type a function that groups an array by a key.",
    "react": "React: find and fix an unnecessary re-render in a list component.",
    "aws": "Cloud: choose between a queue and a direct call for a slow downstream service.",
    "kubernetes": "Kubernetes: diagnose a pod stuck in CrashLoopBackOff.",
    "docker": "Docker: shrink an image and explain layer caching.",
}
DESIGN = {
    "ai workflows": "Design an LLM-backed document pipeline with retries, cost limits and human review.",
    "ai agents": "Design an agent that answers support questions safely, with escalation and audit logs.",
    "data pipelines": "Design an ingestion pipeline that handles late, duplicate and malformed records.",
    "apis": "Design a rate-limited public API with versioning and monitoring.",
    "automation": "Design a workflow automation service with scheduling, retries and alerting.",
    "integrations": "Design an integration between two systems that keeps data consistent when one is down.",
}
GENERAL_DSA = ["Arrays and hashing: find two numbers that add up to a target, in linear time.",
               "Graphs: detect a cycle in task dependencies and return a valid order."]
GENERAL_DESIGN = "Design a job-processing service with a queue, workers, retries and monitoring."


def money(cents: int) -> str:
    return f"${cents // 100_000}k" if cents % 100_000 == 0 else f"${cents / 100:,.0f}"


def interview_prep(job: Job, facts, evaluation) -> dict:
    """A preparation sheet built only from the posting, usable inventory facts and the stored evaluation."""
    eligible = [fact for fact in facts if usable(fact)]
    text = evaluation_text(job)
    topics = find_topics(text, {skill.lower() for fact in eligible for skill in fact.source.skills})
    required = [skill for skill in job.details.required_skills if skill.lower() not in topics]
    focus = [*topics, *(skill.lower() for skill in required)][:10]
    criteria = evaluation.criteria if evaluation else []
    gaps = list(dict.fromkeys([*(evaluation.gaps if evaluation else []),
                               *(item.topic for item in criteria if item.level == "gap")]))[:6]

    star, used = [], set()
    for fact in ranked_facts(job, eligible):
        if len(star) == 5:
            break
        if fact.source.id in used:
            continue
        used.add(fact.source.id)
        matched = [topic for topic in focus if topic in fact.source.text.lower()
                   or topic in {skill.lower() for skill in fact.source.skills}]
        star.append({
            "fact_id": fact.source.id, "fact": fact.source.text,
            "shows": ", ".join(matched) or "general fit for the role",
            "prompts": ["Situation: what was the context, and why did it matter?",
                        "Task: what were you responsible for?",
                        "Action: what did you personally do, and what did you decide?",
                        "Result: use only outcomes this fact or your records support."],
        })

    questions = [f"Tell me about a time you used {topic} in production. What would you do differently?"
                 for topic in focus[:5]]
    questions += [f"This role asks for {gap}. How would you get up to speed?" for gap in gaps[:3]]
    questions += ["Walk me through the project you are proudest of and your exact role in it.",
                  f"Why {job.company or 'this company'}, and why this role now?"]

    ask = ["What would success look like in the first 90 days?",
           "How is the team structured, and who would I work with most?",
           "How do you review code and decide what ships?"]
    details = job.details
    concern_labels = {label for label, pattern in CONCERNS.items() if re.search(pattern, text, re.I)}
    if details.on_call or "On-call" in concern_labels:
        ask.append("The posting mentions on-call work. How often is the rotation, and is it paid?")
    if details.travel or "Travel" in concern_labels:
        ask.append("The posting mentions travel. How often, and where?")
    if "Staffing" in concern_labels or "Overtime" in concern_labels:
        ask.append("What are typical working hours, and how is after-hours work handled?")
    ask.append("Can you confirm that this role is fully remote and open to someone in Texas?")

    low, high = job.salary_min, job.salary_max
    negotiation = [f"Your target is {money(TARGET[0])}–{money(TARGET[1])} or higher; your floor is {money(FLOOR)}."]
    if low is None and high is None:
        negotiation.append("The posting has no pay range. Ask the recruiter for it early, before investing in later rounds.")
    else:
        posted = f"{money(low) if low else '?'}–{money(high) if high else '?'}"
        if high is not None and high < TARGET[0]:
            negotiation.append(f"The posted range ({posted}) tops out below your target. Decide your minimum before the call.")
        elif low is not None and low >= TARGET[0]:
            negotiation.append(f"The posted range ({posted}) starts at or above your target. Anchor near the top.")
        else:
            negotiation.append(f"The posted range ({posted}) overlaps your target. Ask where the role is budgeted.")
    negotiation.append("Ask about bonus, equity, benefits and the review cycle before accepting a base figure.")

    return {
        "research": f"Nova has no verified research on {job.company or 'this company'}. Check the company's site, "
                    "recent news and the interviewers' profiles yourself before the interview.",
        "questions": questions, "star": star, "gaps": gaps,
        "technical": [TECHNICAL[topic] for topic in focus if topic in TECHNICAL][:4] or GENERAL_DSA,
        "system_design": [DESIGN[topic] for topic in focus if topic in DESIGN][:2] or [GENERAL_DESIGN],
        "ask": ask, "negotiation": negotiation,
        "evidence_note": "STAR outlines list only facts from your inventory. Fill in details from your own records."
        if star else "No usable inventory facts matched this posting. Review Professional Experience first.",
    }


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)


WORD = re.compile(r"[a-z0-9]+")
HELP = ("I answer from Nova's records: compare jobs, explain a ranking, show gaps, and summarize your applications, "
        "interviews and follow-ups. I can't change anything or write documents; use the buttons for that.")


class Assistant:
    def __init__(self, store: Store, matching: Matching, tracking: Tracking):
        self.store, self.matching, self.tracking = store, matching, tracking

    def prepare(self, application_id: str) -> dict:
        application = self.tracking.get(application_id)
        with self.store.connect() as db:
            job = self.store.get(db, application["job_id"])
            facts = matching_facts(db, job.synthetic)
        content = interview_prep(job, facts, self.matching.current(job.id))
        return self.tracking.save_prep(application_id, content, "local")

    # Ask Nova
    def ask(self, question: str) -> dict:
        text = question.lower()
        words = set(WORD.findall(text))
        jobs, _ = self.store.dashboard()
        summaries = self.matching.summaries(jobs)
        overview = self.tracking.overview()
        tracked = {app["job_id"]: app for app in overview["applications"]}
        named = self._named(jobs, text)

        if words & {"follow", "followup", "followups", "reminder", "reminders", "remind"}:
            return self._follow_ups(overview)
        if words & {"interview", "interviews", "interviewing"}:
            return self._interviews(overview)
        if words & {"applied", "application", "applications", "outcome", "outcomes", "pipeline", "status"} \
                or "how am i doing" in text:
            return self._outcomes(overview)
        ranked = self._ranked(jobs, summaries, tracked)
        if words & {"compare", "versus", "vs"}:
            return self._compare(named[:2] if len(named) >= 2 else ranked[:2], summaries)
        if words & {"gap", "gaps", "missing", "weak", "weakness", "weaknesses"}:
            return self._gaps((named or ranked)[:1])
        if words & {"why", "explain", "rank", "ranked", "ranking", "score"}:
            return self._explain((named or ranked)[:1], summaries)
        if words & {"first", "top", "best", "start", "next", "should"}:
            return self._explain(ranked[:1], summaries, lead="I'd start with")
        if named:
            return self._explain(named[:1], summaries)
        return {"answer": "I couldn't find records that answer that. " + HELP, "citations": []}

    @staticmethod
    def _named(jobs: list[Job], text: str) -> list[Job]:
        found = []
        for job in jobs:
            company = (job.company or "").lower()
            if company and len(company) > 2 and company in text:
                found.append(job)
        return found

    @staticmethod
    def _ranked(jobs, summaries, tracked) -> list[Job]:
        personal = any(not job.synthetic and job.id in summaries for job in jobs)
        candidates = [job for job in jobs if job.synthetic != personal and job.state != "dismissed"
                      and job.screening.status != "exclude" and not (
                          job.id in tracked and tracked[job.id]["submitted_on"])]

        def score(job):
            summary = summaries.get(job.id)
            value = summary.score if summary else job.score
            return (0 if summary and summary.placement == "recommended" else 1, -(value or -1), job.id)
        return sorted(candidates, key=score)

    @staticmethod
    def _cite(job: Job) -> dict:
        return {"kind": "job", "id": job.id, "label": f"{job.title or 'Untitled'} · {job.company or 'Company unknown'}"}

    def _explain(self, jobs: list[Job], summaries, lead="") -> dict:
        if not jobs:
            return {"answer": "No eligible jobs are ranked right now, so I have nothing to recommend.", "citations": []}
        job = jobs[0]
        evaluation = self.matching.current(job.id)
        name = f"{job.title or 'Untitled'} at {job.company or 'an unknown company'}"
        if evaluation is None:
            score = f" Its fixture score is {job.score}%." if job.score is not None else ""
            return {"answer": f"{(lead + ' ') if lead else ''}{name}. It has no stored evaluation yet, so I can't "
                              f"explain its ranking from evidence.{score}", "citations": [self._cite(job)]}
        parts = [f"{lead + ' ' if lead else ''}{name}: {evaluation.score if evaluation.score is not None else 'no'}"
                 f"{'%' if evaluation.score is not None else ''} match ({evaluation.band}, "
                 f"{evaluation.coverage}% of criteria covered{', provisional' if evaluation.provisional else ''})."]
        if evaluation.reason:
            parts.append(evaluation.reason)
        strong = [item.topic for item in evaluation.criteria if item.level == "direct"][:4]
        if strong:
            parts.append("Direct evidence: " + ", ".join(strong) + ".")
        if evaluation.gaps:
            parts.append("Gaps: " + ", ".join(evaluation.gaps[:4]) + ".")
        if evaluation.concerns:
            parts.append("Ask about: " + ", ".join(concern.label for concern in evaluation.concerns[:3]) + ".")
        return {"answer": " ".join(parts), "citations": [self._cite(job)]}

    def _gaps(self, jobs: list[Job]) -> dict:
        if not jobs:
            return {"answer": "No eligible jobs are ranked right now.", "citations": []}
        job = jobs[0]
        evaluation = self.matching.current(job.id)
        if evaluation is None:
            return {"answer": f"{job.title} has no stored evaluation, so I don't have evidence about gaps.",
                    "citations": [self._cite(job)]}
        gaps = evaluation.gaps or [item.topic for item in evaluation.criteria if item.level == "gap"]
        answer = (f"For {job.title} at {job.company}, the evaluation found these gaps: {', '.join(gaps[:6])}."
                  if gaps else f"The evaluation for {job.title} at {job.company} found no gaps in the stated requirements.")
        return {"answer": answer, "citations": [self._cite(job)]}

    def _compare(self, jobs: list[Job], summaries) -> dict:
        if len(jobs) < 2:
            return {"answer": "I need at least two eligible jobs to compare.", "citations": [self._cite(j) for j in jobs]}
        lines = []
        for job in jobs:
            summary = summaries.get(job.id)
            score = f"{summary.score}% ({summary.band})" if summary and summary.score is not None else \
                (f"{job.score}% fixture score" if job.score is not None else "no score")
            pay = (f"{money(job.salary_min) if job.salary_min else '?'}–{money(job.salary_max) if job.salary_max else '?'}"
                   if job.salary_min or job.salary_max else "pay unknown")
            evaluation = self.matching.current(job.id)
            gaps = f"; gaps: {', '.join(evaluation.gaps[:3])}" if evaluation and evaluation.gaps else ""
            lines.append(f"{job.title} at {job.company}: {score}, {pay}{gaps}.")
        return {"answer": " ".join(lines), "citations": [self._cite(job) for job in jobs]}

    @staticmethod
    def _outcomes(overview) -> dict:
        applications = overview["applications"]
        if not applications:
            return {"answer": "You aren't tracking any applications yet. Open a job and choose Track application.",
                    "citations": []}
        submitted = [app for app in applications if app["submitted_on"]]
        counts: dict[str, int] = {}
        for app in applications:
            counts[app["label"]] = counts.get(app["label"], 0) + 1
        drafts = sum(1 for app in applications if app["stage"] in PRE_SUBMISSION)
        responded = sum(1 for app in submitted if any(
            event["stage"] in {"recruiter_contacted", *INTERVIEWS, "offer_received", "rejected"}
            and not event["removed_at"] for event in app["events"]))
        breakdown = ", ".join(f"{label}: {count}" for label, count in sorted(counts.items()))
        answer = (f"You've submitted {len(submitted)} application{'s' if len(submitted) != 1 else ''}"
                  f" and have {drafts} not yet submitted. {responded} of {len(submitted)} submitted had an employer "
                  f"response. Current statuses: {breakdown}. Small numbers like these don't show trends yet.")
        return {"answer": answer, "citations": [{"kind": "application", "id": app["id"],
                                                 "label": f"{app['title']} · {app['label']}"} for app in applications[:6]]}

    @staticmethod
    def _interviews(overview) -> dict:
        now = today().isoformat()
        upcoming = [event for event in overview["interviews"] if event["occurred_on"] >= now]
        if not upcoming:
            return {"answer": "You have no upcoming interviews recorded.", "citations": []}
        lines = [f"{event['label']} for {event['title']} at {event['company']} on {event['occurred_on']}"
                 for event in upcoming[:5]]
        return {"answer": "Upcoming: " + "; ".join(lines) + ".",
                "citations": [{"kind": "application", "id": event["application_id"],
                               "label": f"{event['title']} · {event['label']}"} for event in upcoming[:5]]}

    @staticmethod
    def _follow_ups(overview) -> dict:
        due = overview["follow_ups"]
        if not due:
            return {"answer": "No follow-ups are due today.", "citations": []}
        lines = [f"{item['note']} ({item['title']} at {item['company']}, due {item['due_on']})" for item in due[:5]]
        return {"answer": f"{len(due)} follow-up{'s are' if len(due) != 1 else ' is'} due: " + "; ".join(lines) + ".",
                "citations": [{"kind": "application", "id": item["application_id"],
                               "label": f"{item['title']} · follow-up"} for item in due[:5]]}
