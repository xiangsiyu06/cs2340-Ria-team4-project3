"""US9: ask DegreeGuide the known questions and grade its replies.

A question is asked through the same ``answer()`` the chat page uses. The
reply is then graded in two ways:

* A separate model call compares it with the correct answer written for that
  question. A reply can be right in many wordings and languages, or right by
  saying "the catalog doesn't say", so a comparison of meaning is needed, not
  a keyword match.
* Code checks what can be checked exactly: that the expected document is
  cited and that the expected question type was chosen, where a question
  names one.
"""

import json
import os
import re
from time import perf_counter

from django.utils import timezone

from .known_questions import BY_KEY
from .llm import DEFAULT_MODEL, LLMUnavailable, complete
from .models import AccuracyResult, AccuracyRun
from .services import InvalidQuestion, answer

# The free model tier allows 15 calls a minute, so the page spaces questions
# this many seconds per model call they use.
SECONDS_PER_CALL = 4

GRADER_PROMPT = """You check replies from DegreeGuide, a chatbot that answers Georgia Tech students' questions from the course catalog.

You get the student's question, the correct answer (checked by hand against the catalog), and DegreeGuide's reply. Decide whether the reply is correct.

- Correct means the reply gives what the correct answer says. Wording, language, length, citation markers like [1], and extra true detail do not matter.
- It is wrong if it misses the key fact, gets a number or course wrong, or says something the correct answer contradicts.
- When the correct answer says the information is not in the catalog, the reply is correct only if it says it could not find it and does not make it up.
- Follow any condition written in the correct answer.

Reply with JSON only: {"correct": true or false, "reason": "one short sentence"}"""


class GradingFailed(RuntimeError):
    """The grader could not be reached or its verdict could not be read."""


def model_calls(case):
    """Model calls one question uses: planning and answering per message, plus grading."""
    return 2 * (len(case.before) + 1) + 1


def judge(case, reply_text):
    """Ask the model whether the reply matches the correct answer. Returns (correct, reason)."""
    earlier = "".join(f"Earlier in the conversation the student asked: {text}\n\n" for text in case.before)
    messages = [
        {"role": "system", "content": GRADER_PROMPT},
        {"role": "user", "content": (
            f"{earlier}Student's question: {case.question}\n\nCorrect answer: {case.expected}\n\n"
            f"DegreeGuide's reply:\n{reply_text}"
        )},
    ]
    try:
        text = complete(messages, temperature=0)
    except LLMUnavailable as exc:
        raise GradingFailed(f"The grader could not be reached: {str(exc)[:200]}") from exc
    try:
        verdict = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip()))
        correct = verdict["correct"]
        if not isinstance(correct, bool):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise GradingFailed(f"The grader's verdict could not be read: {text[:200]}")
    return correct, str(verdict.get("reason", "")).strip()


def grade(case, reply):
    """Return (passed, reasons) for ``reply`` (a services.Answer). Raises GradingFailed."""
    problems = []
    titles = [source.title for source in reply.sources]
    if case.source and not any(case.source.lower() in title.lower() for title in titles):
        problems.append(f'It does not cite a document named "{case.source}".')
    if case.question_type and (reply.intent or "") != case.question_type:
        problems.append(f'Question type was "{reply.intent}", expected "{case.question_type}".')
    correct, reason = judge(case, reply.text)
    return correct and not problems, " ".join([reason, *problems]).strip()


def start_run(cases, user=None):
    return AccuracyRun.objects.create(
        started_by=user if getattr(user, "is_authenticated", False) else None,
        model_name=os.getenv("LLM_MODEL", "").strip() or DEFAULT_MODEL,
        planned=len(cases),
    )


def run_case(run, case):
    """Ask one known question and save the graded result.

    ``answer()`` is called directly, not through the chat endpoint, so test
    questions stay out of the usage logs (US12). If the model cannot be
    reached, the question is saved as "not graded", never as a wrong answer.
    Running the same question again in a run replaces its earlier result.
    """
    started = perf_counter()
    fields = {"question": case.question, "expected": case.expected, "answer": "", "sources": [], "question_type": ""}
    try:
        history = []
        for earlier in case.before:
            history.append({"q": earlier, "a": answer(earlier, history).text})
        reply = answer(case.question, history)
        fields.update(
            answer=reply.text,
            sources=[f"{source.title}, p. {source.page}" if source.page else source.title for source in reply.sources],
            question_type=reply.intent or "",
        )
        passed, reasons = grade(case, reply)
    except (LLMUnavailable, GradingFailed) as exc:
        message = str(exc) if isinstance(exc, GradingFailed) else f"DegreeGuide could not reach the model: {str(exc)[:200]}"
        fields.update(outcome=AccuracyResult.ERROR, reasons=message)
    except InvalidQuestion as exc:
        fields.update(outcome=AccuracyResult.FAILED, reasons=f"The question was rejected: {exc}")
    else:
        fields.update(outcome=AccuracyResult.PASSED if passed else AccuracyResult.FAILED, reasons=reasons)
    fields["duration_ms"] = round((perf_counter() - started) * 1000)
    result, _ = AccuracyResult.objects.update_or_create(run=run, key=case.key, defaults=fields)
    return result


def finish_run(run):
    run.finished_at = timezone.now()
    run.save(update_fields=["finished_at"])
    return run


def latest_results():
    """The most recent result for each known question, by key."""
    latest = {}
    for result in AccuracyResult.objects.filter(key__in=BY_KEY).select_related("run").order_by("-id"):
        latest.setdefault(result.key, result)
    return latest
