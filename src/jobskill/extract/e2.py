"""E2: LLM extractor (zero-shot) with the verbatim-evidence guard and one repair retry."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from jobskill.extract.e0 import Mention
from jobskill.extract.evidence import check_evidence, normalize_for_match
from jobskill.extract.normalize import Dictionary
from jobskill.extract.schema import EXTRACTION_SCHEMA, ExtractionResult, validate_payload
from jobskill.llm.client import BudgetExhausted, LlmClient, LlmError

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


@dataclass
class E2Outcome:
    posting_id: str
    status: str  # ok | invalid | error
    result: ExtractionResult | None = None
    mentions: list[Mention] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    latency_s: float = 0.0
    strict_used: bool | None = None
    truncated: bool = False
    raw_response: str = ""
    problems: list[str] = field(default_factory=list)


SOFT_ON = ("- Also extract soft skills (communication, collaboration, leadership...) with category "
           '"soft".\n')
SOFT_OFF = ('- Do NOT extract soft skills (communication, teamwork, leadership, problem solving, ...): '
            'the "soft" category is never used.\n')


def build_prompt(path: Path, extract_soft_skills: bool) -> tuple[str, str]:
    """Return (system prompt, version label). The label includes the soft-skill switch, so toggling it
    is a different cache key and never mixes with earlier extractions."""
    text = path.read_text(encoding="utf-8")
    prompt = text.replace("{{SOFT_SKILLS_RULE}}", SOFT_ON if extract_soft_skills else SOFT_OFF).strip()
    return prompt, f"{path.stem}{'+soft' if extract_soft_skills else ''}"


def load_prompt(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def parse_json(text: str) -> object:
    return json.loads(_FENCE.sub("", text.strip()))


def build_user_message(title: str, text: str) -> str:
    return f"JOB TITLE: {title}\n\nJOB POSTING:\n{text}"


def extract_posting(
    client: LlmClient, posting_id: str, title: str, text: str, prompt: str, dictionary: Dictionary,
    max_chars: int = 12000, examples: list[tuple[str, str]] | None = None,
) -> E2Outcome:
    sent = text[:max_chars]
    out = E2Outcome(posting_id=posting_id, status="error", truncated=len(text) > max_chars)
    user = build_user_message(title, sent)
    payload: ExtractionResult | None = None
    for attempt in range(2):  # first try + one repair retry
        try:
            res = (client.complete_json(prompt, user, EXTRACTION_SCHEMA, "job_extraction", examples=examples)
                   if examples else client.complete_json(prompt, user, EXTRACTION_SCHEMA, "job_extraction"))
        except BudgetExhausted:
            raise  # the run loop stops cleanly and resumes later
        except LlmError as exc:
            out.problems.append(str(exc))
            return out
        out.prompt_tokens += res.prompt_tokens
        out.completion_tokens += res.completion_tokens
        out.cached_tokens += res.cached_tokens
        out.latency_s += res.latency_s
        out.strict_used, out.raw_response = res.strict_used, res.text
        try:
            payload, problems = validate_payload(parse_json(res.text))
        except ValueError as exc:
            payload, problems = None, [f"invalid JSON: {exc}"]
        if payload is not None:
            break
        out.problems = problems
        user = (build_user_message(title, sent)
                + f"\n\nYour previous reply was rejected: {'; '.join(problems)[:300]}. "
                  "Return corrected JSON that follows the schema exactly.")
    if payload is None:
        out.status = "invalid"
        return out
    text_norm = normalize_for_match(sent)
    for item in payload.skills:
        ok, reason = check_evidence(item.evidence_quote, item.surface, text_norm)
        canonical = dictionary.normalize(item.surface) or dictionary.normalize(item.canonical_guess)
        out.mentions.append(Mention(
            surface=item.surface, canonical=canonical,
            category=dictionary.category(canonical) if canonical else item.category,
            requirement=item.requirement, evidence_quote=item.evidence_quote[:300],
            evidence_ok=ok, canonical_guess=item.canonical_guess, reject_reason=reason))
    out.status, out.result, out.problems = "ok", payload, []
    return out
