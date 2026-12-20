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

## 비용
기본 모델 `claude-opus-5-5`. 채점 1회 약 1~2센트(15~30원) 정도 → 하루 30문장이면 대략 500원 안팎. SRT 1개 카드 생성은 수십 원. 더 아끼려면 `.env` 에 `CLAUDE_MODEL=claude-haiku-5-5`.

## 파일
- `bot.py` 텔레그램 핸들러 · `tutor.py` Claude 호출(카드 생성/채점) · `db.py` SQLite + 간격 반복
