# 영어 문장 암기 에이전트 (맥미니 + 텔레그램 + Claude)

영한청취 SRT 자막을 보내면 문장 카드를 만들고, 한국어를 보여주면 영어로 떠올려 입력 → Claude가 채점·교정 → 간격 반복으로 다시 출제합니다.

## 흐름
1. 텔레그램에 `.srt` 파일 전송 → 문장 분리, 한국어 번역·핵심 표현 자동 생성
2. `/quiz` → 🇰🇷 한국어 문장 제시 → 영어로 입력
3. 채점(0~100) + 틀린 부분 피드백 + 핵심 표현
4. 85점↑ 다음 박스로 (1→2→4→7→15→30일 뒤 복습), 60점↓ 10분 뒤 재출제
5. 매일 아침 복습 알림

버튼: 💡힌트(첫 글자 → 절반) · 👀정답 보기 · ⏭건너뛰기. 힌트를 쓰면 승급하지 않음.

## 맥미니 설치
1. 텔레그램 `@BotFather` → `/newbot` → 토큰 복사
2. `@userinfobot` 에게 말 걸어 내 user id 확인
3. Claude API 키: `ant auth login` (브라우저 로그인) 또는 console.anthropic.com 에서 API 키 발급
4. 설치:
   ```bash
   git clone <이 저장소> && cd neoai/english-agent
   ./setup_mac.sh          # 처음엔 .env 생성 후 종료됨 → .env 채우고 다시 실행
   ```
   로그인 시 자동 실행 + 죽으면 재시작(launchd). 맥미니 **시스템 설정 → 에너지 → 잠자기 방지** 켜두기.

수동 실행: `.venv/bin/python bot.py`
중지: `launchctl bootout gui/$(id -u)/com.neoai.english-agent`

## AI 조합 (`.env` 의 `LLM_MODE`)
| 모드 | 카드 생성 (번역·핵심표현) | 매일 채점 | 비용 |
|---|---|---|---|
| `hybrid` (기본·추천) | Claude | 맥미니 로컬 → 60~84점(애매)이거나 로컬 오류면 Claude가 재채점 | 월 수백~천원대 |
| `claude` | Claude | Claude | 하루 ~500원 |
| `local` | 맥미니 | 맥미니 | 무료·오프라인 |

카드는 한 번 만들면 계속 쓰므로 품질이 중요한 번역은 Claude, 매일 반복되는 채점은 무료 로컬, 로컬이 약한 "뜻은 맞는데 표현이 다른" 애매한 답만 Claude가 판정합니다. 채점 결과 옆에 `(로컬)` / `(Claude)` 가 표시됩니다.

## 맥미니 로컬 모델 설치 (hybrid·local 모드)
맥미니에서 [Ollama](https://ollama.com)로 모델을 직접 돌릴 수 있습니다.
```bash
brew install ollama && brew services start ollama   # 또는 ollama.com 에서 앱 설치
ollama pull gemma3:27b
```
설치 후 `./setup_mac.sh` 다시 실행.

| 맥미니 메모리 | 추천 모델 (`OLLAMA_MODEL`) |
|---|---|
| 16GB | `gemma3:12b` |
| 24GB 이상 | `gemma3:27b` (기본, 한국어·채점 더 정확) |
| 8GB | `gemma3:4b` (채점 정확도 낮음) |

**24GB 맥미니 + 27b 팁:** 모델이 약 17GB라 기본 GPU 메모리 한도에 빠듯합니다. 느리면 `sudo sysctl iogpu.wired_limit_mb=20480` 으로 한도를 올리거나(재부팅 시 초기화), `gemma3:12b` 로 바꾸세요. 크롬 등 무거운 앱을 같이 띄워두면 느려집니다.

로컬 모델은 Claude보다 채점이 덜 정확하고 한국어 번역이 어색할 수 있어요.

## 비용
기본 모델 `claude-opus-5-5`. 채점 1회 약 1~2센트(15~30원) 정도 → 하루 30문장이면 대략 500원 안팎. SRT 1개 카드 생성은 수십 원. 더 아끼려면 `.env` 에 `CLAUDE_MODEL=claude-haiku-5-5`.

## 파일
- `bot.py` 텔레그램 핸들러 · `tutor.py` Claude 호출(카드 생성/채점) · `db.py` SQLite + 간격 반복
