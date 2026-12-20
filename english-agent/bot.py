"""영어 문장 암기 텔레그램 봇 (맥미니 상주용)."""
import html
import logging
import os
from datetime import time
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update  # noqa: E402
from telegram.ext import (  # noqa: E402
    Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters,
)

import tutor  # noqa: E402
from db import Store  # noqa: E402

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
log = logging.getLogger("english-agent")

ALLOWED = int(os.environ["ALLOWED_USER_ID"])
TZ = ZoneInfo(os.getenv("TIMEZONE", "Asia/Seoul"))
DAILY_GOAL = int(os.getenv("DAILY_GOAL", "10"))
store = Store(os.getenv("DB_PATH", "study.db"))

only_me = filters.User(user_id=ALLOWED)
e = html.escape


def quiz_buttons():
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("💡 힌트", callback_data="hint"),
        InlineKeyboardButton("👀 정답 보기", callback_data="show"),
        InlineKeyboardButton("⏭ 건너뛰기", callback_data="skip"),
    ]])


async def send_next(chat, context: ContextTypes.DEFAULT_TYPE):
    card = store.next_due()
    if not card:
        context.user_data.pop("card", None)
        s = store.stats()
        await chat.send_message(
            f"🎉 지금 복습할 문장이 없어요. (오늘 {s['today']}개 / 전체 {s['total']}개)\n"
            "SRT 파일을 보내거나 /add 로 문장을 추가하세요."
        )
        return
    context.user_data["card"] = card["id"]
    context.user_data["hint"] = 0
    await chat.send_message(
        f"🇰🇷 <b>{e(card['korean'])}</b>\n\n"
        f"<i>영어로 말하듯 입력하세요.</i>  (박스 {card['box']})",
        parse_mode="HTML",
        reply_markup=quiz_buttons(),
    )


# ---------- 명령어 ----------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "영어 문장 암기 봇입니다.\n\n"
        "📄 .srt 파일 보내기 → 문장 카드 자동 생성\n"
        "/add 영어문장 → 직접 추가 (여러 문장 가능)\n"
        "/quiz → 복습 시작 (한국어 보고 영어로 입력)\n"
        "/stats → 진도 확인\n\n"
        f"매일 {os.getenv('REMIND_HOUR', '8')}시에 복습 알림을 보내드려요."
    )


async def quiz(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_next(update.effective_chat, context)


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    s = store.stats()
    await update.message.reply_text(
        f"📊 전체 문장: {s['total']}\n"
        f"⏰ 복습 대기: {s['due']}\n"
        f"🏆 완전 암기(박스5+): {s['mastered']}\n"
        f"✍️ 오늘: {s['today']}회 시도, {s['today_ok']}회 정답 (목표 {DAILY_GOAL})"
    )


async def import_sentences(chat, sentences: list[str], source: str):
    new = [s for s in dict.fromkeys(sentences) if not store.exists(s)]
    if not new:
        await chat.send_message("새로 추가할 문장이 없어요 (모두 이미 등록됨).")
        return
    msg = await chat.send_message(f"⏳ {len(new)}개 문장 번역/정리 중...")
    try:
        cards = await tutor.make_cards(new)
    except Exception as ex:  # noqa: BLE001
        log.exception("make_cards failed")
        await msg.edit_text(f"❌ 카드 생성 실패: {ex}")
        return
    added = sum(store.add_card(source=source, **c) for c in cards)
    preview = "\n".join(f"• {e(c['key_expression'])} — {e(c['note'])}" for c in cards[:5])
    await msg.edit_text(
        f"✅ {added}개 문장 추가!\n\n<b>핵심 표현 미리보기</b>\n{preview}\n\n/quiz 로 시작하세요.",
        parse_mode="HTML",
    )


async def add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = " ".join(context.args)
    if not text:
        await update.message.reply_text("사용법: /add The acquisition reflects the growing importance of AI.")
        return
    sentences = tutor.split_sentences(text) or [text.strip()]
    await import_sentences(update.effective_chat, sentences, "manual")


async def on_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    doc = update.message.document
    if not doc.file_name.lower().endswith((".srt", ".txt")):
        await update.message.reply_text(".srt 또는 .txt 파일만 받아요.")
        return
    raw = (await (await doc.get_file()).download_as_bytearray()).decode("utf-8", errors="ignore")
    sentences = tutor.sentences_from_srt(raw) if doc.file_name.lower().endswith(".srt") \
        else tutor.split_sentences(raw)
    await import_sentences(update.effective_chat, sentences, doc.file_name)


# ---------- 답 입력 / 버튼 ----------

async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    card_id = context.user_data.get("card")
    if not card_id:
        await update.message.reply_text("/quiz 로 복습을 시작하세요. (문장 추가는 /add)")
        return
    card = store.get(card_id)
    answer = update.message.text.strip()
    await update.effective_chat.send_action("typing")
    try:
        r = await tutor.grade(card, answer)
    except Exception as ex:  # noqa: BLE001
        log.exception("grade failed")
        await update.message.reply_text(f"❌ 채점 실패: {ex}\n다시 입력해 보세요.")
        return
    score = r["score"]
    if context.user_data.get("hint"):  # 힌트를 봤으면 승급하지 않음
        score = min(score, 84)
    box = store.record(card_id, answer, score)
    icon = "✅" if score >= 85 else "🟡" if score >= 60 else "❌"
    await update.message.reply_text(
        f"{icon} <b>{score}점</b>  → 박스 {box}  <i>({'Claude' if r['engine'] == 'claude' else '로컬'})</i>\n\n"
        f"🎯 {e(card['english'])}\n"
        + (f"✏️ {e(r['corrected'])}\n" if score < 100 else "")
        + f"\n{e(r['feedback'])}\n\n"
        f"🔑 <b>{e(card['key_expression'])}</b> — {e(card['note'])}",
        parse_mode="HTML",
    )
    await send_next(update.effective_chat, context)


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != ALLOWED:
        return
    card_id = context.user_data.get("card")
    if not card_id:
        return
    card = store.get(card_id)
    if q.data == "hint":
        level = min(context.user_data.get("hint", 0) + 1, 2)
        context.user_data["hint"] = level
        await q.message.reply_text(f"💡 {tutor.hint(card['english'], level)}")
    elif q.data == "show":
        store.record(card_id, "(정답 보기)", 0)
        await q.message.reply_text(
            f"🎯 {card['english']}\n🔑 {card['key_expression']} — {card['note']}\n\n"
            "10분 뒤 다시 나와요. 소리 내어 3번 읽어보세요!"
        )
        await send_next(update.effective_chat, context)
    elif q.data == "skip":
        store.postpone(card_id)
        await send_next(update.effective_chat, context)


# ---------- 매일 알림 ----------

async def daily_reminder(context: ContextTypes.DEFAULT_TYPE):
    s = store.stats()
    if s["due"] == 0:
        return
    await context.bot.send_message(
        ALLOWED, f"☀️ 오늘 복습할 문장 {s['due']}개! 목표 {DAILY_GOAL}개. /quiz 로 시작하세요."
    )


def main():
    app = Application.builder().token(os.environ["TELEGRAM_BOT_TOKEN"]).build()
    app.add_handler(CommandHandler("start", start, filters=only_me))
    app.add_handler(CommandHandler("quiz", quiz, filters=only_me))
    app.add_handler(CommandHandler("stats", stats, filters=only_me))
    app.add_handler(CommandHandler("add", add, filters=only_me))
    app.add_handler(MessageHandler(only_me & filters.Document.ALL, on_document))
    app.add_handler(MessageHandler(only_me & filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(CallbackQueryHandler(on_button))
    app.job_queue.run_daily(
        daily_reminder, time(hour=int(os.getenv("REMIND_HOUR", "8")), tzinfo=TZ)
    )
    log.info("bot started")
    app.run_polling()


if __name__ == "__main__":
    main()
