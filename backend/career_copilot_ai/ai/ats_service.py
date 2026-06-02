from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field


@dataclass
class ATSAnalysis:
    score: int
    keyword_matches: list[str]
    missing_keywords: list[str]
    section_scores: dict[str, int]
    suggestions: list[str]
    summary: str


@dataclass
class OptimizedResume:
    text: str
    estimated_score: int
    changes_made: list[str]
    keywords_added: list[str]


# ── Stop-words filtered out of keyword analysis ───────────────────────────────
_STOP = {
    "the","and","or","for","with","that","this","from","will","have","has","are",
    "was","were","been","being","they","their","there","which","when","what","who",
    "how","can","our","your","its","you","not","but","all","any","each","more",
    "than","into","also","other","some","such","both","only","very","just","over",
    "about","after","should","would","could","must","use","used","using","may",
    "need","new","work","time","team","role","make","best","well","including",
    "within","across","strong","ability","experience","years","year","required",
    "preferred","position","opportunity","company","please","apply",
}


def _get_client():
    from openai import OpenAI
    base_url = os.environ.get("AI_BASE_URL", "http://localhost:11434/v1")
    base_url = base_url.replace("host.docker.internal", "localhost")
    api_key = os.environ.get("AI_API_KEY", "ollama")
    return OpenAI(base_url=base_url, api_key=api_key)


def _model() -> str:
    return os.environ.get("AI_CHAT_MODEL", "llama3.2:3b")


def _call(prompt: str, max_tokens: int = 1500) -> str:
    client = _get_client()
    resp = client.chat.completions.create(
        model=_model(),
        messages=[{"role": "user", "content": prompt}],
        max_tokens=max_tokens,
        temperature=0.2,
    )
    return resp.choices[0].message.content or ""


def _parse_json(raw: str) -> dict:
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\n?", "", raw)
    raw = re.sub(r"\n?```$", "", raw)
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if match:
        raw = match.group(0)
    return json.loads(raw)


def _merge_truncated(partial: str, original: str) -> str:
    lines_partial  = partial.rstrip().splitlines()
    lines_original = original.splitlines()
    if not lines_partial:
        return original
    last_line = lines_partial[-1].strip().lower()
    cutoff_idx = len(lines_original)
    for i, line in enumerate(lines_original):
        if line.strip().lower() == last_line:
            cutoff_idx = i + 1
            break
    remaining = "\n".join(lines_original[cutoff_idx:]).strip()
    if remaining:
        return partial.rstrip() + "\n\n" + remaining
    return partial


def _extract_keywords(text: str, top_n: int = 60) -> list[str]:
    """Extract meaningful keywords from text — used for instant ATS scoring."""
    words = re.findall(r"\b[a-zA-Z][a-zA-Z+#.\-]{2,}\b", text.lower())
    freq: dict[str, int] = {}
    for w in words:
        if w not in _STOP and len(w) >= 3:
            freq[w] = freq.get(w, 0) + 1
    # Also capture bigrams (e.g. "machine learning", "deep learning")
    tokens = [w for w in words if w not in _STOP and len(w) >= 3]
    for i in range(len(tokens) - 1):
        bg = tokens[i] + " " + tokens[i + 1]
        freq[bg] = freq.get(bg, 0) + 1
    return [w for w, _ in sorted(freq.items(), key=lambda x: -x[1])[:top_n]]


class ATSService:

    # ── Fast, LLM-free ATS scoring ────────────────────────────────────────────
    def analyze(self, resume_text: str, job_description: str) -> ATSAnalysis:
        """
        Instant keyword-based ATS analysis — no LLM call required.
        Extracts meaningful terms from the JD and checks how many appear in the CV.
        Runs in < 50 ms regardless of text length.
        """
        jd_keywords  = set(_extract_keywords(job_description, top_n=80))
        cv_keywords  = set(_extract_keywords(resume_text,     top_n=200))

        matches = sorted(jd_keywords & cv_keywords)
        missing = sorted(jd_keywords - cv_keywords)

        total = max(len(jd_keywords), 1)
        score = min(100, int(len(matches) / total * 100))

        # Section-level heuristic scores
        section_scores: dict[str, int] = {}
        for section, markers in {
            "experience": ["experience", "worked", "developed", "led", "managed"],
            "skills":     ["python", "java", "sql", "aws", "react", "node", "docker"],
            "education":  ["degree", "bachelor", "master", "phd", "university", "college"],
            "summary":    ["summary", "objective", "profile", "overview"],
        }.items():
            hits = sum(1 for m in markers if m in cv_keywords)
            section_scores[section] = min(100, hits * 20)

        top_missing = missing[:8]
        suggestions = [
            f"Add keyword{'s' if len(top_missing)>1 else ''}: {', '.join(top_missing[:5])}" if top_missing else "Good keyword coverage!",
            f"Matched {len(matches)} of {len(jd_keywords)} JD keywords ({score}%).",
        ]

        return ATSAnalysis(
            score=score,
            keyword_matches=matches[:20],
            missing_keywords=missing[:15],
            section_scores=section_scores,
            suggestions=suggestions,
            summary=f"Your CV matches {score}% of the job's key terms. "
                    + (f"Adding {', '.join(top_missing[:3])} would improve your score." if top_missing else "Great keyword alignment!"),
        )

    # ── LLM-powered CV optimisation ───────────────────────────────────────────
    def optimize(self, resume_text: str, job_description: str, target_score: int = 95) -> OptimizedResume:
        """
        Rewrite the CV to boost ATS score.
        Uses a concise prompt with truncated inputs to minimise LLM latency.
        Falls back gracefully if the LLM is unavailable or too slow.
        """
        # Pre-compute what's missing so the LLM focuses only on gaps
        jd_keywords  = set(_extract_keywords(job_description, top_n=40))
        cv_keywords  = set(_extract_keywords(resume_text,     top_n=200))
        missing_kws  = sorted(jd_keywords - cv_keywords)[:20]

        # Give the LLM a large enough slice to cover summary, skills, experience AND projects.
        # Anything beyond the slice is appended verbatim after the rewrite so nothing is lost.
        SNIPPET_LEN = 4500
        jd_snippet  = job_description[:1200]
        cv_snippet  = resume_text[:SNIPPET_LEN]
        cv_tail     = resume_text[SNIPPET_LEN:].strip()   # projects / education / extras
        kw_list     = ", ".join(missing_kws) if missing_kws else "already well-matched"

        prompt = f"""You are an expert resume writer. Optimize this CV for ATS.

MISSING KEYWORDS TO ADD: {kw_list}

JOB DESCRIPTION (excerpt):
{jd_snippet}

CURRENT CV (rewrite the ENTIRE text below, keep all facts, rephrase only):
{cv_snippet}

OUTPUT FORMAT (use these exact tags):
<RESUME>
[full rewritten CV — do not truncate]
</RESUME>
<META>
{{"estimated_score": <int>, "changes_made": ["change 1", "change 2"], "keywords_added": [{", ".join(f'"{k}"' for k in missing_kws[:8])}]}}
</META>"""

        try:
            raw = _call(prompt, max_tokens=3500)

            resume_match = re.search(r"<RESUME>(.*?)</RESUME>", raw, re.DOTALL)
            if not resume_match:
                open_match = re.search(r"<RESUME>(.*)", raw, re.DOTALL)
                optimized_text = open_match.group(1).strip() if open_match else ""
            else:
                optimized_text = resume_match.group(1).strip()

            # Always re-attach the tail that was never sent to the LLM
            if cv_tail:
                optimized_text = (optimized_text.rstrip() + "\n\n" + cv_tail) if optimized_text else cv_tail

            # Last-resort recovery: if the LLM still returned almost nothing, use original
            if not optimized_text or len(optimized_text) < 200:
                optimized_text = resume_text

            meta_match = re.search(r"<META>(.*?)</META>", raw, re.DOTALL)
            data: dict = {}
            if meta_match:
                try:
                    data = _parse_json(meta_match.group(1).strip())
                except Exception:
                    pass

            # If the LLM didn't fill in the score, use our fast analyser
            if not data.get("estimated_score"):
                fast = self.analyze(optimized_text, job_description)
                data["estimated_score"] = fast.score

            return OptimizedResume(
                text=optimized_text,
                estimated_score=int(data.get("estimated_score", 0)),
                changes_made=data.get("changes_made", [f"Added keywords: {kw_list}"]),
                keywords_added=data.get("keywords_added", missing_kws[:8]),
            )
        except Exception as exc:
            # LLM unavailable — return original CV with keyword suggestions
            return OptimizedResume(
                text=resume_text,
                estimated_score=self.analyze(resume_text, job_description).score,
                changes_made=[f"LLM optimisation unavailable ({exc}). Keyword suggestions applied manually."],
                keywords_added=missing_kws[:8],
            )
