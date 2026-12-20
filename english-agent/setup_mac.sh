#!/bin/bash
# 맥미니에서 한 번 실행: 가상환경 설치 + 로그인 시 자동 실행(launchd) 등록
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
[ -f .env ] || { cp .env.example .env; echo ".env 를 먼저 채운 뒤 다시 실행하세요: $DIR/.env"; exit 1; }
python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
mkdir -p logs
PLIST="$HOME/Library/LaunchAgents/com.neoai.english-agent.plist"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.neoai.english-agent</string>
  <key>ProgramArguments</key><array>
    <string>$DIR/.venv/bin/python</string><string>$DIR/bot.py</string>
  </array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$DIR/logs/bot.log</string>
  <key>StandardErrorPath</key><string>$DIR/logs/bot.log</string>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/com.neoai.english-agent" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "✅ 실행됨. 로그: tail -f $DIR/logs/bot.log"
