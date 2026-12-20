"""AI 호출: 문장 번역/핵심표현 추출(카드 생성), 영작 채점."""
import json
import os
import re

import httpx

# LLM_MODE
#   hybrid (기본): 카드 생성=Claude, 채점=맥미니 로컬. 애매한 점수(60~84)나 로컬 오류일 때만 Claude 재채점
#   claude: 전부 Claude      local: 전부 맥미니 로컬 (무료/오프라인)
MODE = os.getenv("LLM_MODE", "hybrid").lower()
CARD_ENGINE = "ollama" if MODE == "local" else "claude"
GRADE_ENGINE = "claude" if MODE == "claude" else "ollama"
GRAY_ZONE = range(60, 85)  # 로컬 모델이 가장 자주 틀리는 구간

MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma3:27b")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
CHUNK = 25 if CARD_ENGINE == "claude" else 8  # 로컬 모델은 작게 나눠야 정확함

client = None
if MODE != "local":
    import anthropic
    client = anthropic.AsyncAnthropic()


class TutorError(Exception):
    pass


async def _ask_json(system: str, user: str, schema: dict, effort: str, engine: str) -> dict:
    if engine == "ollama":
        return await _ask_ollama(system, user, schema)
    return await _ask_claude(system, user, schema, effort)


async def _ask_ollama(system: str, user: str, schema: dict) -> dict:
    """Ollama 로컬 모델. format 에 JSON 스키마를 줘서 구조화 출력을 강제."""
    async with httpx.AsyncClient(timeout=600) as http:
        try:
            r = await http.post(f"{OLLAMA_URL}/api/chat", json={
                "model": OLLAMA_MODEL,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "format": schema,
                "stream": False,
                "options": {"temperature": 0, "num_ctx": 4096},
            })
        except httpx.ConnectError as ex:
            raise TutorError("Ollama가 실행 중이 아니에요. 맥미니에서 Ollama 앱을 켜세요.") from ex
    if r.status_code != 200:
        raise TutorError(f"Ollama 오류: {r.text[:200]}")
    try:
        return json.loads(r.json()["message"]["content"])
    except (json.JSONDecodeError, KeyError) as ex:
        raise TutorError("로컬 모델 응답을 해석하지 못했어요. 다시 시도해 주세요.") from ex


async def _ask_claude(system: str, user: str, schema: dict, effort: str) -> dict:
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
    for start in range(0, len(sentences), CHUNK):
        chunk = sentences[start:start + CHUNK]
        numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(chunk))
        data = await _ask_json(CARD_SYSTEM, numbered, CARD_SCHEMA, effort="medium", engine=CARD_ENGINE)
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
    result, engine = None, GRADE_ENGINE
    if GRADE_ENGINE == "ollama":
        try:
            result = await _ask_json(GRADE_SYSTEM, user, GRADE_SCHEMA, "low", "ollama")
        except TutorError:
            if MODE != "hybrid":
                raise
        # hybrid: 로컬 실패 또는 애매한 점수면 Claude에게 다시 물어봄
        if MODE == "hybrid" and (result is None or int(result["score"]) in GRAY_ZONE):
            engine = "claude"
            result = None
    if result is None:
        engine = "claude"
        result = await _ask_json(GRADE_SYSTEM, user, GRADE_SCHEMA, "low", "claude")
    result["score"] = max(0, min(100, int(result["score"])))
    result["engine"] = engine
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
