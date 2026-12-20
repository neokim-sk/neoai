"""Claude 호출: 문장 번역/핵심표현 추출, 영작 채점."""
import json
import os
import re

import anthropic

MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
client = anthropic.AsyncAnthropic()


class TutorError(Exception):
    pass


async def _ask_json(system: str, user: str, schema: dict, effort: str) -> dict:
    """구조화 출력(JSON) 요청. 거절 시 서버측 fallback 모델로 자동 재시도."""
    resp = await client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if resp.stop_reason == "refusal":
        raise TutorError("Claude가 이 요청을 처리하지 않았어요.")
    if resp.stop_reason == "max_tokens":
        raise TutorError("응답이 너무 길어 잘렸어요. 문장 수를 줄여 다시 시도하세요.")
    text = "".join(b.text for b in resp.content if b.type == "text")
    return json.loads(text)


# ---------- SRT / 텍스트 → 문장 ----------

def sentences_from_srt(raw: str) -> list[str]:
    """SRT 자막에서 타임코드/번호를 지우고, 큐 경계와 무관하게 문장 단위로 다시 자른다."""
    lines = []
    for line in raw.splitlines():
        line = line.strip().lstrip("\ufeff")
        if not line or line.isdigit() or "-->" in line:
            continue
        lines.append(line)
    return split_sentences(" ".join(lines))


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", text)
    # 너무 짧은(3단어 미만) 조각은 암기 가치가 낮아 제외
    return [p.strip() for p in parts if len(p.split()) >= 3]


# ---------- 카드 만들기 ----------

CARD_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "index": {"type": "integer"},
                    "korean": {"type": "string"},
                    "key_expression": {"type": "string"},
                    "note": {"type": "string"},
                },
                "required": ["index", "korean", "key_expression", "note"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}

CARD_SYSTEM = (
    "You help a Korean adult memorize English sentences from news listening material. "
    "For each numbered English sentence, give:\n"
    "- korean: a natural Korean translation that keeps the sentence structure recognizable, "
    "so the learner can reconstruct the English from it.\n"
    "- key_expression: the one phrase/collocation in the sentence most worth memorizing "
    "(copied exactly from the sentence).\n"
    "- note: one short Korean line explaining the expression's meaning or usage.\n"
    "Return one item per input sentence, using the same index."
)


async def make_cards(sentences: list[str]) -> list[dict]:
    out = []
    for start in range(0, len(sentences), 25):  # 25문장씩 나눠 요청
        chunk = sentences[start:start + 25]
        numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(chunk))
        data = await _ask_json(CARD_SYSTEM, numbered, CARD_SCHEMA, effort="medium")
        by_idx = {it["index"]: it for it in data["items"]}
        for i, s in enumerate(chunk):
            if i in by_idx:
                out.append({"english": s, **{k: by_idx[i][k] for k in ("korean", "key_expression", "note")}})
    return out


# ---------- 채점 ----------

GRADE_SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "integer"},
        "corrected": {"type": "string"},
        "feedback": {"type": "string"},
    },
    "required": ["score", "corrected", "feedback"],
    "additionalProperties": False,
}

GRADE_SYSTEM = (
    "You grade a Korean learner who is reciting an English sentence from memory, given only its "
    "Korean translation. Compare the learner's answer with the target sentence.\n"
    "score (0-100): 100 = identical or only punctuation/capitalization differences; "
    "85-99 = same meaning with minor word differences that are still natural and correct; "
    "60-84 = meaning mostly there but key expression missing or grammar errors; below 60 = largely wrong.\n"
    "corrected: the learner's answer minimally fixed to be correct English (or the target if hopeless).\n"
    "feedback: 1-3 short lines in Korean pointing out exactly what differed from the target "
    "(missed words, wrong preposition, tense, article). Be specific and encouraging, no filler."
)


async def grade(card, answer: str) -> dict:
    user = (
        f"Korean: {card['korean']}\n"
        f"Target: {card['english']}\n"
        f"Key expression: {card['key_expression']}\n"
        f"Learner answer: {answer}"
    )
    result = await _ask_json(GRADE_SYSTEM, user, GRADE_SCHEMA, effort="low")
    result["score"] = max(0, min(100, int(result["score"])))
    return result


def hint(english: str, level: int) -> str:
    """level 1: 단어 첫 글자, level 2: 단어 앞쪽 절반."""
    words = english.split()
    out = []
    for w in words:
        core = re.sub(r"[^\w']", "", w)
        keep = 1 if level == 1 else max(1, (len(core) + 1) // 2)
        tail = w[len(w.rstrip(".,!?;:\"")):]  # 문장부호 유지
        out.append(core[:keep] + "_" * max(0, len(core) - keep) + tail)
    return " ".join(out)
