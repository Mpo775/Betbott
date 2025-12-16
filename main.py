import asyncio
try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

import os
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, ContextTypes, CallbackQueryHandler

from db import init_db, insert_pick, set_pick_status, fetch_pick, stats
from providers import OddsProvider, prob_over_total

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHAT_ID_AUTORIZADO = int(os.getenv("CHAT_ID_AUTORIZADO", "0"))

MIN_ODD = float(os.getenv("MIN_ODD", "1.45"))
MIN_PROB = float(os.getenv("MIN_PROB", "0.60"))
MAX_LIVE_MINUTE = int(os.getenv("MAX_LIVE_MINUTE", "80"))
LOOKBACK_MATCHES = int(os.getenv("LOOKBACK_MATCHES", "10"))

DEFAULT_STAKE = float(os.getenv("DEFAULT_STAKE", "10.0"))
CURRENCY = os.getenv("CURRENCY", "R$")

provider = OddsProvider()

def autorizado(update: Update) -> bool:
    if CHAT_ID_AUTORIZADO == 0:
        return True
    chat_id = update.effective_chat.id if update.effective_chat else 0
    return chat_id == CHAT_ID_AUTORIZADO

def pick_keyboard(pick_id: int, event_url: str):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚽ Abrir na Bet365", url=event_url)],
        [
            InlineKeyboardButton("✅ Win", callback_data=f"settle:win:{pick_id}"),
            InlineKeyboardButton("❌ Loss", callback_data=f"settle:loss:{pick_id}"),
            InlineKeyboardButton("↩️ Void", callback_data=f"settle:void:{pick_id}"),
        ]
    ])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not autorizado(update):
        return
    await update.message.reply_text(
        "✅ Bot ligado.\n\n"
        "Mercados: Over 0,5 / 1,5 / 2,5 / 3,5 / 4,5 / 5,5 (FT)\n"
        f"Odd mínima: {MIN_ODD}\n"
        f"Prob mínima (modelo): {int(MIN_PROB*100)}%\n"
        f"Live até: {MAX_LIVE_MINUTE}'\n"
        f"Base: últimos {LOOKBACK_MATCHES} jogos\n\n"
        "Comandos:\n"
        "/stats  → desempenho\n"
        "/scan   → forçar varredura agora"
    )

async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not autorizado(update):
        return
    s = stats()
    hit = s["hit_rate"] * 100.0
    roi = s["roi"] * 100.0
    await update.message.reply_text(
        "📊 Estatísticas\n\n"
        f"Total de picks: {s['total']}\n"
        f"Resolvidas: {s['settled']} (W {s['wins']} / L {s['losses']} / V {s['voids']})\n"
        f"Taxa de acerto (W/(W+L)): {hit:.1f}%\n"
        f"Stake total (resolvidas): {CURRENCY} {s['staked']:.2f}\n"
        f"Lucro: {CURRENCY} {s['profit']:.2f}\n"
        f"ROI: {roi:.1f}%\n"
    )

async def scan_once(app: Application, chat_id: int):
    # PRÉ
    for c in provider.fetch_candidates_pregame():
        market_text = f"Over {str(c.point).replace('.', ',')} gols (FT)"
        prob = prob_over_total(c.lam, c.point)

        if c.odd < MIN_ODD or prob < MIN_PROB:
            continue
        if not c.bet365_event_url:
            continue

        pick_id = insert_pick(
            match_name=c.match_name,
            is_live=False,
            minute=None,
            market=market_text,
            odd=c.odd,
            prob=prob,
            stake=DEFAULT_STAKE,
            bet365_event_url=c.bet365_event_url
        )

        msg = (
            "✅ ENTRADA APROVADA (PRÉ)\n\n"
            f"Jogo: {c.match_name}\n"
            f"Mercado: {market_text}\n"
            f"Odd: {c.odd:.2f} (mín {MIN_ODD:.2f})\n"
            f"Prob (modelo): {prob*100:.0f}% (mín {MIN_PROB*100:.0f}%)\n"
            f"Stake: {CURRENCY} {DEFAULT_STAKE:.2f}\n"
            f"ID: {pick_id}"
        )
        await app.bot.send_message(chat_id=chat_id, text=msg, reply_markup=pick_keyboard(pick_id, c.bet365_event_url))

    # LIVE
    for c in provider.fetch_candidates_live():
        if c.minute is not None and c.minute > MAX_LIVE_MINUTE:
            continue

        market_text = f"Over {str(c.point).replace('.', ',')} gols (FT)"
        prob = prob_over_total(c.lam, c.point)

        if c.odd < MIN_ODD or prob < MIN_PROB:
            continue
        if not c.bet365_event_url:
            continue

        pick_id = insert_pick(
            match_name=c.match_name,
            is_live=True,
            minute=c.minute,
            market=market_text,
            odd=c.odd,
            prob=prob,
            stake=DEFAULT_STAKE,
            bet365_event_url=c.bet365_event_url
        )

        msg = (
            "✅ ENTRADA APROVADA (LIVE)\n\n"
            f"Jogo: {c.match_name}\n"
            f"Minuto: {c.minute}'\n"
            f"Mercado: {market_text}\n"
            f"Odd: {c.odd:.2f} (mín {MIN_ODD:.2f})\n"
            f"Prob (modelo): {prob*100:.0f}% (mín {MIN_PROB*100:.0f}%)\n"
            f"Stake: {CURRENCY} {DEFAULT_STAKE:.2f}\n"
            f"ID: {pick_id}"
        )
        await app.bot.send_message(chat_id=chat_id, text=msg, reply_markup=pick_keyboard(pick_id, c.bet365_event_url))

async def scan_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not autorizado(update):
        return
    chat_id = update.effective_chat.id
    await update.message.reply_text("🔎 Varredura iniciada…")
    await scan_once(context.application, chat_id)
    await update.message.reply_text("✅ Varredura finalizada.")

async def settle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if not autorizado(update):
        return

    data = query.data or ""
    try:
        _, status, pick_id_str = data.split(":")
        pick_id = int(pick_id_str)
    except:
        return

    pick = fetch_pick(pick_id)
    if not pick:
        await query.message.reply_text("⚠️ Pick não encontrado.")
        return

    if pick.status != "open":
        await query.message.reply_text(f"ℹ️ Pick já resolvido como: {pick.status}")
        return

    set_pick_status(pick_id, status)
    await query.message.reply_text(f"✅ Pick {pick_id} marcado como {status.upper()}.")

def main():
    if not BOT_TOKEN:
        raise RuntimeError("Defina BOT_TOKEN no .env (token do BotFather).")

    init_db()

    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CommandHandler("scan", scan_cmd))
    app.add_handler(CallbackQueryHandler(settle_callback))

    print("Bot rodando…")
    app.run_polling(close_loop=False)

if __name__ == "__main__":
    main()
