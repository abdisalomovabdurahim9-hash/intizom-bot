#!/usr/bin/env python3
"""90 KUN INTIZOM - Telegram bot.

Kundalik daftar-kitobchaning bot versiyasi: 9 odat, uyg'onish/yotish jadvali,
kechki belgilash, qizil kun = 1-kundan qaytadan, hisobot beruvchi, sharhlar.
"""
import html
import json
import logging
import os
import random
import re
import sqlite3
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from telegram import BotCommand, InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb, Update
from telegram.constants import ParseMode
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          ContextTypes, MessageHandler, filters)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("intizom")

TOKEN = os.getenv("BOT_TOKEN", "")
DB_PATH = os.getenv("DB_PATH", "intizom.db")
TZ = ZoneInfo(os.getenv("TZ_NAME", "Asia/Tashkent"))
ROLL = 4  # kun soat 04:00 da almashadi (01:30 da yotadigan kunlar uchun)

esc = html.escape

# ----------------------------------------------------------------- ma'lumotlar
HABITS = [
    "Erta turish", "Ibodat", "Telefon", "Ish", "Moliya",
    "Kitob", "Dori", "Kechki sayr", "Chekish",
]


def minimums(u):
    prayer = u["prayer_min"] or "o'zim belgilagan minimum"
    limit = u["smoke_limit"] if u["smoke_limit"] is not None else "?"
    return [
        "Budilnikda turish, snooze yo'q",
        prayer,
        "Uyg'ongach 30 daq telefonsiz + kechqurun telefon zaryadga, yotoqdan tashqarida",
        "Ertangi 1 vazifani yozish + 45 daq fokus blok (telefon boshqa xonada)",
        "Kun oxirida barcha xarajatni yozish",
        "10 daqiqa kitob",
        "Belgilangan vaqtda ichish",
        "Kechqurun ko'chada yolg'iz 15 daq yurish",
        f"Kunlik limitdan oshirmaslik ({limit} dona)",
    ]


# (dan, gacha, uyg'onish, telefon zaryadga, yotish)
SCHEDULE = [
    (1, 10, "09:30", "01:00", "01:30"),
    (11, 20, "08:45", "00:15", "00:45"),
    (21, 30, "08:00", "23:30", "00:00"),
    (31, 45, "07:15", "22:45", "23:15"),
    (46, 60, "06:30", "22:00", "22:30"),
    (61, 90, "06:00", "21:30", "22:00"),
]
PHASES = [(1, 30, "1-BOSQICH: MOSLASHISH"), (31, 60, "2-BOSQICH: MUSTAHKAMLASH"),
          (61, 90, "3-BOSQICH: BARQARORLIK")]

IFTHEN = [
    "Agar budilnik jiringlasa, unda darhol turaman.",
    "Agar ertalab telefonga qo'l cho'zsam, unda avval suv ichaman, ibodatni boshlayman.",
    "Agar \"keyin qilaman\" desam, unda faqat 2 daqiqa boshlayman.",
    "Agar chekish istagi kelsa, unda 10 daq yurib, suv ichaman.",
]

REVIEWS = {
    "week": ["Bu hafta eng yaxshi ishlagan narsa nima?",
             "Qaysi odat qiyin bo'ldi va nima to'sqinlik qildi?",
             "Keyingi hafta faqat BITTA o'zgartirish nima?"],
    "month": ["Nima o'zgardi (uyg'onish, ish, pul, kayfiyat)?",
              "Qaysi odat eng mustahkam bo'ldi?",
              "Nimani soddalashtirish kerak?",
              "Keyingi 30 kun uchun bitta asosiy maqsad?"],
    "final": ["Eng katta o'zgarish?", "Eng mustahkam odat?", "Hali qiyin bo'layotgan odat?",
              "Uyg'onish vaqti boshida / oxirida?", "Jami jamg'arma (uy uchun)?",
              "Kitoblar (nomi, qancha)?", "Keyingi 90 kun uchun yangi tizim?",
              "Uy maqsadi: keyingi aniq qadam?"],
}
HOME_STEP = {
    30: "Jamg'arma summasini sanang, maqsad summani yozing.",
    60: "3 ta variantni narx va hudud bo'yicha solishtiring.",
    90: "Birinchi aniq harakat: ko'rik, bank hisob-kitobi, badal rejasi.",
}
MONTHS = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust",
          "sentabr", "oktabr", "noyabr", "dekabr"]

# -------------------------------------------------------------------- baza
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
conn.row_factory = sqlite3.Row


def init_db():
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users(
        chat_id INTEGER PRIMARY KEY, name TEXT, active INTEGER DEFAULT 0,
        start_date TEXT, attempt INTEGER DEFAULT 1, partner_chat INTEGER,
        penalty_amount TEXT, penalty_to TEXT, prayer_min TEXT, med_time TEXT,
        smoke_limit INTEGER, state TEXT, tmp TEXT, signed_at TEXT);
    CREATE TABLE IF NOT EXISTS days(
        chat_id INTEGER, d TEXT, day_no INTEGER, habits TEXT, status TEXT DEFAULT 'open',
        main_task TEXT, small_tasks TEXT, smoked INTEGER, med_actual TEXT, rating INTEGER,
        PRIMARY KEY(chat_id, d));
    CREATE TABLE IF NOT EXISTS expenses(
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, d TEXT, amount INTEGER, note TEXT);
    CREATE TABLE IF NOT EXISTS savings(
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, d TEXT, amount INTEGER);
    CREATE TABLE IF NOT EXISTS attempts(
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, attempt INTEGER,
        started TEXT, ended TEXT, days INTEGER, reason TEXT);
    CREATE TABLE IF NOT EXISTS reviews(
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, kind TEXT, day_no INTEGER,
        d TEXT, answers TEXT);
    CREATE TABLE IF NOT EXISTS later(
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, d TEXT, text TEXT);
    CREATE TABLE IF NOT EXISTS sent(
        chat_id INTEGER, d TEXT, k TEXT, PRIMARY KEY(chat_id, d, k));
    """)
    conn.commit()


def q(sql, args=(), one=False):
    rows = conn.execute(sql, args).fetchall()
    if one:
        return rows[0] if rows else None
    return rows


def ex(sql, args=()):
    conn.execute(sql, args)
    conn.commit()


def U(cid):
    return q("SELECT * FROM users WHERE chat_id=?", (cid,), one=True)


def setu(cid, **kw):
    cols = ", ".join(f"{k}=?" for k in kw)
    ex(f"UPDATE users SET {cols} WHERE chat_id=?", (*kw.values(), cid))


# ---------------------------------------------------------------- vaqt
def now():
    return datetime.now(TZ)


def ldate(n=None):
    n = n or now()
    return (n - timedelta(hours=ROLL)).date()


def iso(d):
    return d.isoformat()


def pdate(s):
    return date.fromisoformat(s)


def fdate(d):
    return f"{d.day}-{MONTHS[d.month - 1]} {d.year}"


def dayno(u, d):
    return (d - pdate(u["start_date"])).days + 1


def sched(dn):
    for a, b, w, c, s in SCHEDULE:
        if a <= dn <= b:
            return w, c, s
    return SCHEDULE[-1][2:]


def phase(dn):
    for a, b, name in PHASES:
        if a <= dn <= b:
            return name
    return PHASES[-1][2]


def evt(d, hhmm):
    h, m = map(int, hhmm.split(":"))
    dt = datetime(d.year, d.month, d.day, h, m, tzinfo=TZ)
    return dt + timedelta(days=1) if h < 5 else dt


def money(n):
    return f"{int(n):,}".replace(",", " ")


def is_sunday():
    return ldate().weekday() == 6


def can_change(u):
    if not u["active"]:
        return True
    if is_sunday():
        return True
    return q("SELECT 1 FROM reviews WHERE chat_id=? AND d=?",
             (u["chat_id"], iso(ldate())), one=True) is not None


# ---------------------------------------------------------------- kun yozuvi
def ensure_day(cid, d):
    ex("INSERT OR IGNORE INTO days(chat_id,d,habits) VALUES(?,?,?)",
       (cid, iso(d), json.dumps([0] * 9)))
    return q("SELECT * FROM days WHERE chat_id=? AND d=?", (cid, iso(d)), one=True)


def day_expense(cid, d):
    return q("SELECT COALESCE(SUM(amount),0) s FROM expenses WHERE chat_id=? AND d=?",
             (cid, iso(d)), one=True)["s"]


def total_savings(cid):
    return q("SELECT COALESCE(SUM(amount),0) s FROM savings WHERE chat_id=?", (cid,), one=True)["s"]


def greens_in_attempt(u):
    return q("SELECT COUNT(*) c FROM days WHERE chat_id=? AND status='green' AND d>=?",
             (u["chat_id"], u["start_date"]), one=True)["c"]


# ---------------------------------------------------------------- matnlar
def morning_text(u, d):
    dn = dayno(u, d)
    w, c, b = sched(dn)
    row = ensure_day(u["chat_id"], d)
    small = [s for s in (row["small_tasks"] or "").split("\n") if s]
    task = esc(row["main_task"]) if row["main_task"] else "yozilmagan (hozir /vazifa_bugun)"
    t = (f"🌅 <b>Kun {dn}/90</b> · {phase(dn)}\nUrinish #{u['attempt']}\n\n"
         f"⏰ Uyg'onish <b>{w}</b> · 📵 Telefon zaryadga <b>{c}</b> · 🛏 Yotish <b>{b}</b>\n\n"
         "Hozir: suv, yuz yuvish, 30 daqiqa telefonsiz, ibodat minimumi"
         + (", dori vaqtida" if u["med_time"] else "") + ".\n\n"
         f"🎯 <b>Asosiy vazifa:</b> {task}\n")
    if small:
        t += "Kichik: " + "; ".join(esc(s) for s in small) + "\n"
    t += "\n💡 " + random.choice(IFTHEN)
    return t


def checklist(u, d):
    row = ensure_day(u["chat_id"], d)
    h = json.loads(row["habits"])
    dn = dayno(u, d)
    mins = minimums(u)
    lines = "\n".join(f"{i + 1}. <b>{HABITS[i]}</b>: {esc(mins[i])}" for i in range(9))
    text = (f"🧾 <b>Kun {dn}/90</b> · belgilar <b>{sum(h)}/9</b>\n\n{lines}\n\n"
            "Faqat MINIMUM bajarilgan bo'lsa belgilang. Tasdiqlagandan keyin o'zgartirib bo'lmaydi.")
    kb = [[Btn(("✅ " if h[i] else "⬜ ") + f"{i + 1}. {HABITS[i]}", callback_data=f"t:{iso(d)}:{i}")]
          for i in range(9)]
    kb.append([Btn("🔒 Tasdiqlash", callback_data=f"c:{iso(d)}")])
    return text, Kb(kb)


def checkin_text(u, d):
    nxt = ensure_day(u["chat_id"], d + timedelta(days=1))
    extra = ""
    if not nxt["main_task"]:
        extra += "\n📝 Ertangi 1 ta asosiy vazifa hali yozilmagan: /vazifa"
    if day_expense(u["chat_id"], d) == 0:
        extra += "\n💸 Bugun xarajat yozilmadi: /xarajat 25000 tushlik (xarajat bo'lmasa ham 0 deb yozing)"
    return "🌙 <b>Kechki belgilash vaqti.</b>" + extra


# ---------------------------------------------------------------- yuborish
async def say(bot, cid, text, kb=None):
    try:
        return await bot.send_message(cid, text, parse_mode=ParseMode.HTML, reply_markup=kb,
                                      disable_web_page_preview=True)
    except Exception as e:  # noqa
        log.warning("send fail %s: %s", cid, e)


def penalty_text(u):
    amt = u["penalty_amount"] or "belgilanmagan"
    to = u["penalty_to"] or "belgilanmagan"
    return (f"💸 Garov: <b>{esc(str(amt))}</b> so'm → <b>{esc(to)}</b>.\n"
            "Garovni o'zingizga emas, do'stingizga yoki sadaqaga to'lang.")


# ---------------------------------------------------------------- kunni yopish
async def close_day(bot, cid, d, auto=False):
    u = U(cid)
    row = ensure_day(cid, d)
    if row["status"] != "open":
        return
    h = json.loads(row["habits"])
    notes = []
    if row["smoked"] is not None and u["smoke_limit"] is not None and row["smoked"] > u["smoke_limit"]:
        if h[8]:
            notes.append(f"Chekilgan {row['smoked']} ta, limit {u['smoke_limit']}: Chekish odati bajarilmagan deb hisoblandi.")
        h[8] = 0
    dn = dayno(u, d)
    green = all(h)
    missing = [HABITS[i] for i in range(9) if not h[i]]
    partner = u["partner_chat"]
    nm = esc(u["name"] or "")
    if green:
        ex("UPDATE days SET status='green', day_no=?, habits=? WHERE chat_id=? AND d=?",
           (dn, json.dumps(h), cid, iso(d)))
        rep = f"Kun {dn}: 9/9"
        txt = (("⏱ Kun avtomatik yopildi (04:00).\n" if auto else "") +
               f"🟢 <b>{rep}</b> — yashil kun!\n" + "\n".join(notes) +
               "\n\nHisobot beruvchiga yuboriladigan xabar:\n<code>" + rep + "</code>")
        await say(bot, cid, txt, Kb([[Btn(str(i), callback_data=f"r:{iso(d)}:{i}") for i in range(1, 6)],
                                    [Btn(str(i), callback_data=f"r:{iso(d)}:{i}") for i in range(6, 11)]]))
        await say(bot, cid, "Kun bahosi (1-10)? Yuqoridagi tugmalardan tanlang.")
        if partner:
            await say(bot, partner, f"✅ {nm}: <b>{rep}</b>")
        if dn == 90:
            await finish_challenge(bot, u)
        elif dn in (30, 60):
            await offer_review(bot, u, "month", dn)
        elif dn % 7 == 0:
            await offer_review(bot, u, "week", dn)
    else:
        ex("UPDATE days SET status='red', day_no=?, habits=? WHERE chat_id=? AND d=?",
           (dn, json.dumps(h), cid, iso(d)))
        ex("INSERT INTO attempts(chat_id,attempt,started,ended,days,reason) VALUES(?,?,?,?,?,NULL)",
           (cid, u["attempt"], u["start_date"], iso(d), dn - 1))
        newstart = d + timedelta(days=1)
        setu(cid, attempt=u["attempt"] + 1, start_date=iso(newstart), state="reason")
        txt = (("⏱ Kun avtomatik yopildi (04:00).\n" if auto else "") +
               f"🔴 <b>Qizil kun.</b> Bajarilmagan: {', '.join(missing)}.\n" + "\n".join(notes) +
               f"\n\nQoida: 1-kundan qaytadan. Urinish #{u['attempt'] + 1} — "
               f"1-kun {fdate(newstart)}.\n\n{penalty_text(u)}\n\n"
               "Hisobot xabari:\n<code>Qizil, qaytadan</code>\n\n"
               "✍️ Jurnalga yozing: <b>nima uchun qizil bo'ldi?</b> (bitta xabar bilan)")
        await say(bot, cid, txt)
        if partner:
            await say(bot, partner, f"🔴 {nm}: <b>Qizil, qaytadan</b> (kun {dn})")


async def offer_review(bot, u, kind, dn):
    label = {"week": f"{dn // 7}-hafta sharhi", "month": f"{dn}-kun: oylik sharh"}[kind]
    extra = ""
    if kind == "month":
        extra = (f"\n\n🎁 Kichik mukofot kuni! Jamg'arma: <b>{money(total_savings(u['chat_id']))}</b> so'm."
                 f"\n🏠 Uy uchun qadam: {HOME_STEP[dn]}")
    await say(bot, u["chat_id"], f"📋 <b>{label}</b> vaqti.{extra}",
              Kb([[Btn("Sharhni boshlash", callback_data=f"rv:{kind}:{dn}")]]))


async def finish_challenge(bot, u):
    cid = u["chat_id"]
    await say(bot, cid,
              "🏆 <b>90/90 — tabriklayman!</b>\n\nBu mukammallik emas, to'xtamaslik natijasi. "
              f"Jami jamg'arma: <b>{money(total_savings(cid))}</b> so'm.\n"
              f"🏠 Katta mukofot va uy uchun {HOME_STEP[90]}\n\nYakuniy sharh uchun /sharh",
              Kb([[Btn("Yakuniy sharhni boshlash", callback_data="rv:final:90")]]))
    if u["partner_chat"]:
        await say(bot, u["partner_chat"], f"🏆 {esc(u['name'] or '')}: 90/90 yakunlandi!")


# ---------------------------------------------------------------- scheduler
def once(cid, d, key):
    if q("SELECT 1 FROM sent WHERE chat_id=? AND d=? AND k=?", (cid, iso(d), key), one=True):
        return False
    ex("INSERT INTO sent VALUES(?,?,?)", (cid, iso(d), key))
    return True


async def process_user(bot, u, n):
    cid = u["chat_id"]
    lt = ldate(n)
    for r in q("SELECT d FROM days WHERE chat_id=? AND status='open' AND d<? AND d>=? ORDER BY d",
               (cid, iso(lt), u["start_date"])):
        await close_day(bot, cid, pdate(r["d"]), auto=True)
        u = U(cid)
    if lt < pdate(u["start_date"]):
        return
    dn = dayno(u, lt)
    if dn > 90:
        return
    w, c, _b = sched(dn)
    row = ensure_day(cid, lt)
    is_open = row["status"] == "open"

    events = [
        ("morning", evt(lt, w), 2),
        ("focus", evt(lt, w) + timedelta(hours=3), 2),
        ("walk", evt(lt, c) - timedelta(minutes=100), 2),
        ("checkin", evt(lt, c) - timedelta(minutes=40), 2),
        ("charge", evt(lt, c), 2),
        ("last", evt(lt, "03:00"), 1),
    ]
    if u["med_time"]:
        events.append(("med", evt(lt, u["med_time"]), 2))
    for key, dt, win in events:
        if n < dt or not once(cid, lt, key):
            continue
        if n - dt > timedelta(hours=win):
            continue
        if key == "morning":
            await say(bot, cid, morning_text(u, lt))
        elif key == "focus":
            await say(bot, cid, "🎯 Fokus bloki vaqti: 45 daqiqa, telefon boshqa xonada. Kitob uchun 10 daqiqani ham unutmang.")
        elif key == "med":
            await say(bot, cid, "💊 Dori vaqti. Ichgach haqiqiy vaqtni yozing: /dori")
        elif key == "walk":
            await say(bot, cid, "🚶 Kechki sayr vaqti: ko'chada yolg'iz 15 daqiqa. Chekish istagi kelsa: 10 daq yurib, suv iching.")
        elif key == "checkin" and is_open:
            t, kb = checklist(u, lt)
            await say(bot, cid, checkin_text(u, lt))
            await say(bot, cid, t, kb)
        elif key == "charge" and is_open:
            await say(bot, cid, "📵 Telefon zaryadga, yotoqdan tashqarida. Belgilar hali tasdiqlanmagan.",
                      Kb([[Btn("🧾 Belgilarni ochish", callback_data=f"open:{iso(lt)}")]]))
        elif key == "last" and is_open:
            await say(bot, cid, "⚠️ Soat 04:00 da kun yopiladi. 9/9 bo'lmasa kun qizil hisoblanadi. /belgi",
                      Kb([[Btn("🧾 Belgilarni ochish", callback_data=f"open:{iso(lt)}")]]))


async def tick(ctx: ContextTypes.DEFAULT_TYPE):
    n = now()
    for u in q("SELECT * FROM users WHERE active=1"):
        try:
            await process_user(ctx.bot, u, n)
        except Exception:
            log.exception("process_user %s", u["chat_id"])


# ---------------------------------------------------------------- yordamchilar
async def reply(update, text, kb=None):
    await update.effective_message.reply_html(text, reply_markup=kb, disable_web_page_preview=True)


async def need_active(update):
    u = U(update.effective_chat.id)
    if not u or not u["active"]:
        await reply(update, "Avval /start bilan shartnomani imzolang.")
        return None
    return u


def parse_amount(s):
    s = re.sub(r"[ ,._]", "", s)
    return int(s) if s.isdigit() else None


# ---------------------------------------------------------------- komandalar
async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cid = update.effective_chat.id
    name = update.effective_user.first_name or ""
    if ctx.args and ctx.args[0].startswith("p_"):
        owner = ctx.args[0][2:]
        if owner.isdigit() and int(owner) != cid and U(int(owner)):
            setu(int(owner), partner_chat=cid)
            o = U(int(owner))
            await reply(update, f"🤝 Siz <b>{esc(o['name'] or '')}</b> ning hisobot beruvchisisiz. "
                                "Har kecha \"Kun N: 9/9\" yoki \"Qizil, qaytadan\" xabari keladi.")
            await say(ctx.bot, int(owner), "✅ Hisobot beruvchi ulandi. Hisobotlar unga avtomatik boradi.")
            return
    u = U(cid)
    if u and u["active"]:
        await reply(update, "Siz allaqachon boshlagansiz. /bugun, /belgi, /holat, /yordam")
        return
    if not u:
        ex("INSERT INTO users(chat_id,name,smoke_limit) VALUES(?,?,NULL)", (cid, name))
    today, tomorrow = ldate(), ldate() + timedelta(days=1)
    await reply(update,
                f"Salom, <b>{esc(name)}</b>! Bu <b>90 KUN INTIZOM</b> boti.\n\n"
                "Har kun 9 ta odat, har birining kichik MINIMUMI bor. Bittasi bajarilmasa kun qizil "
                "va 1-kundan qaytadan. Tizim kayfiyatdan emas, qoidadan keladi.\n\n"
                "Qachon boshlaymiz? (soat 04:00 gacha hozirgi kun kechagi kun hisoblanadi)",
                Kb([[Btn(f"Ertaga ({fdate(tomorrow)}) ⭐", callback_data=f"sd:{iso(tomorrow)}")],
                    [Btn(f"Bugun ({fdate(today)})", callback_data=f"sd:{iso(today)}")]]))


async def cmd_help(update, ctx):
    await reply(update,
                "<b>Buyruqlar</b>\n"
                "/bugun — bugungi karta\n/belgi — kechki belgilash\n"
                "/vazifa — ertangi vazifa (1 asosiy + 3 kichik)\n/vazifa_bugun — bugungi vazifa\n"
                "/xarajat 25000 tushlik\n/xarajatlar — bugungi xarajatlar\n/jamgarma 50000\n"
                "/chekish 3 — chekilgan son\n/dori 08:30 — dori haqiqiy vaqti\n"
                "/keyinga fikr — \"Keyinga\" ro'yxati\n/holat — statistika\n/jadval — uyg'onish jadvali\n"
                "/qoidalar — qoidalar va shartnoma\n/jurnal — urinishlar jurnali\n"
                "/hisobot — hisobot beruvchini ulash\n/sharh — haftalik/oylik sharh\n"
                "/limit 5 — chekish limiti (sharh kunida)\n/sozlamalar — shartnomani o'zgartirish (sharh kunida)")


async def cmd_today(update, ctx):
    u = await need_active(update)
    if not u:
        return
    lt = ldate()
    if lt < pdate(u["start_date"]):
        await reply(update, f"1-kun: <b>{fdate(pdate(u['start_date']))}</b>. Shu kuni ertalab xabar keladi.")
        return
    dn = dayno(u, lt)
    if dn > 90:
        await reply(update, "90 kun yakunlangan. /sharh")
        return
    row = ensure_day(u["chat_id"], lt)
    h = json.loads(row["habits"])
    extra = (f"\n\n📊 Belgilar: {sum(h)}/9 ({row['status']})\n💸 Xarajat: {money(day_expense(u['chat_id'], lt))} so'm"
             f"\n🚬 Chekilgan: {row['smoked'] if row['smoked'] is not None else '—'}"
             f" (limit {u['smoke_limit']})")
    await reply(update, morning_text(u, lt) + extra)


async def cmd_mark(update, ctx):
    u = await need_active(update)
    if not u:
        return
    lt = ldate()
    if lt < pdate(u["start_date"]) or dayno(u, lt) > 90:
        await reply(update, "Hozir faol kun yo'q.")
        return
    if ensure_day(u["chat_id"], lt)["status"] != "open":
        await reply(update, "Bugungi kun allaqachon yopilgan. O'zgartirib bo'lmaydi.")
        return
    t, kb = checklist(u, lt)
    await reply(update, t, kb)


async def _set_tasks(update, ctx, target_offset):
    u = await need_active(update)
    if not u:
        return
    text = update.effective_message.text.split(None, 1)
    target = ldate() + timedelta(days=target_offset)
    if len(text) < 2:
        setu(u["chat_id"], state=f"task:{iso(target)}")
        await reply(update, "Vazifani yozing. 1-qator: <b>asosiy vazifa</b>, keyingi qatorlar (maks. 3): kichik vazifalar.\n"
                            "Yangi g'oya bo'lsa /keyinga ga yozing.")
        return
    await _save_tasks(update, u, target, text[1])


async def _save_tasks(update, u, target, raw):
    lines = [x.strip() for x in raw.split("\n") if x.strip()]
    main, small = lines[0], lines[1:4]
    ensure_day(u["chat_id"], target)
    ex("UPDATE days SET main_task=?, small_tasks=? WHERE chat_id=? AND d=?",
       (main, "\n".join(small), u["chat_id"], iso(target)))
    setu(u["chat_id"], state=None)
    note = "\n⚠️ Maksimum 1 + 3. Ortiqchasi qabul qilinmadi." if len(lines) > 4 else ""
    await reply(update, f"🎯 {fdate(target)} uchun asosiy vazifa: <b>{esc(main)}</b>" +
                (("\nKichik: " + "; ".join(esc(s) for s in small)) if small else "") + note)


async def cmd_task(update, ctx):
    await _set_tasks(update, ctx, 1)


async def cmd_task_today(update, ctx):
    await _set_tasks(update, ctx, 0)


async def cmd_expense(update, ctx):
    u = await need_active(update)
    if not u:
        return
    if not ctx.args or parse_amount(ctx.args[0]) is None:
        await reply(update, "Format: <code>/xarajat 25000 tushlik</code> (xarajat bo'lmasa: <code>/xarajat 0</code>)")
        return
    amt = parse_amount(ctx.args[0])
    note = " ".join(ctx.args[1:])
    d = ldate()
    ex("INSERT INTO expenses(chat_id,d,amount,note) VALUES(?,?,?,?)", (u["chat_id"], iso(d), amt, note))
    await reply(update, f"💸 Yozildi: {money(amt)} so'm. Bugun jami: <b>{money(day_expense(u['chat_id'], d))}</b> so'm.")


async def cmd_expenses(update, ctx):
    u = await need_active(update)
    if not u:
        return
    d = ldate()
    rows = q("SELECT amount,note FROM expenses WHERE chat_id=? AND d=?", (u["chat_id"], iso(d)))
    if not rows:
        await reply(update, "Bugun xarajat yozilmagan.")
        return
    lines = "\n".join(f"• {money(r['amount'])} {esc(r['note'] or '')}" for r in rows)
    await reply(update, f"{lines}\n\nJami: <b>{money(day_expense(u['chat_id'], d))}</b> so'm")


async def cmd_savings(update, ctx):
    u = await need_active(update)
    if not u:
        return
    if not ctx.args or parse_amount(ctx.args[0]) is None:
        await reply(update, f"Format: <code>/jamgarma 50000</code>\nHozirgi jamg'arma: <b>{money(total_savings(u['chat_id']))}</b> so'm")
        return
    amt = parse_amount(ctx.args[0])
    ex("INSERT INTO savings(chat_id,d,amount) VALUES(?,?,?)", (u["chat_id"], iso(ldate()), amt))
    await reply(update, f"🏠 +{money(amt)} so'm. Uy uchun jami: <b>{money(total_savings(u['chat_id']))}</b> so'm.")


async def cmd_smoke(update, ctx):
    u = await need_active(update)
    if not u:
        return
    if not ctx.args or not ctx.args[0].isdigit():
        await reply(update, "Format: <code>/chekish 3</code> (bugun chekilgan son)")
        return
    n = int(ctx.args[0])
    d = ldate()
    ensure_day(u["chat_id"], d)
    ex("UPDATE days SET smoked=? WHERE chat_id=? AND d=?", (n, u["chat_id"], iso(d)))
    lim = u["smoke_limit"]
    if lim is not None and n > lim:
        await reply(update, f"🚬 {n} ta yozildi. Limit {lim} dan oshdi: bugun Chekish odati bajarilmagan hisoblanadi.")
    else:
        await reply(update, f"🚬 {n} ta yozildi (limit {lim}). Qolgan: {max((lim or 0) - n, 0)}.")


async def cmd_med(update, ctx):
    u = await need_active(update)
    if not u:
        return
    t = ctx.args[0] if ctx.args else now().strftime("%H:%M")
    if not re.fullmatch(r"\d{1,2}:\d{2}", t):
        await reply(update, "Format: <code>/dori 08:30</code>")
        return
    d = ldate()
    ensure_day(u["chat_id"], d)
    ex("UPDATE days SET med_actual=? WHERE chat_id=? AND d=?", (t, u["chat_id"], iso(d)))
    await reply(update, f"💊 Haqiqiy vaqt yozildi: {t}")


async def cmd_later(update, ctx):
    u = await need_active(update)
    if not u:
        return
    text = update.effective_message.text.split(None, 1)
    if len(text) < 2:
        rows = q("SELECT text FROM later WHERE chat_id=? ORDER BY id", (u["chat_id"],))
        body = "\n".join(f"• {esc(r['text'])}" for r in rows) or "Bo'sh."
        await reply(update, f"📥 <b>Keyinga ro'yxati</b>\n{body}\n\nQo'shish: <code>/keyinga g'oya matni</code>\nQarorni yakshanba sharhida qabul qilasiz.")
        return
    ex("INSERT INTO later(chat_id,d,text) VALUES(?,?,?)", (u["chat_id"], iso(ldate()), text[1]))
    await reply(update, "📥 \"Keyinga\" ro'yxatiga yozildi. Hozir asosiy vazifaga qayting.")


async def cmd_status(update, ctx):
    u = await need_active(update)
    if not u:
        return
    cid = u["chat_id"]
    lt = ldate()
    g = greens_in_attempt(u)
    total_g = q("SELECT COUNT(*) c FROM days WHERE chat_id=? AND status='green'", (cid,), one=True)["c"]
    best = max([r["days"] for r in q("SELECT days FROM attempts WHERE chat_id=?", (cid,))] + [g])
    dn = dayno(u, lt)
    cur = f"{dn}-kun" if 1 <= dn <= 90 else ("boshlanmagan" if dn < 1 else "yakunlangan")
    await reply(update,
                f"📊 <b>Holat</b>\nUrinish: #{u['attempt']}\nJoriy: {cur} (yashil ketma-ket: {g})\n"
                f"Eng uzun seriya: {best}\nJami yashil kunlar: {total_g}\n"
                f"Jamg'arma: {money(total_savings(cid))} so'm\n"
                f"Hisobot beruvchi: {'ulangan' if u['partner_chat'] else 'ulanmagan (/hisobot)'}")


async def cmd_schedule(update, ctx):
    u = U(update.effective_chat.id)
    cur = None
    if u and u["active"] and u["start_date"]:
        dn = dayno(u, ldate())
        cur = dn if 1 <= dn <= 90 else None
    lines = []
    for a, b, w, c, s in SCHEDULE:
        mark = " ◀️" if cur and a <= cur <= b else ""
        lines.append(f"<b>{a}-{b} kun</b>: tur {w} · zaryad {c} · yot {s}{mark}")
    await reply(update, "⏰ <b>Uyg'onish va yotish jadvali</b>\n\n" + "\n".join(lines) +
                "\n\nUxlay olmasangiz ham budilnikda turasiz: uyqu bir necha kunda moslashadi.")


async def cmd_rules(update, ctx):
    u = U(update.effective_chat.id)
    c = ""
    if u and u["active"]:
        c = (f"\n\n<b>Shartnoma</b>\nHisobot beruvchi: {'ulangan' if u['partner_chat'] else '—'}\n"
             f"Garov: {esc(str(u['penalty_amount']))} so'm → {esc(u['penalty_to'] or '')}\n"
             f"Ibodat minimumi: {esc(u['prayer_min'] or '')}\nDori vaqti: {u['med_time'] or '—'}\n"
             f"Chekish limiti: {u['smoke_limit']}")
    await reply(update,
                "📜 <b>6 ta qoida</b>\n"
                "1. Kun faqat 9 ta odatning MINIMUMI to'liq bajarilsa yashil. Bittasi bajarilmasa qizil.\n"
                "2. Qizil kun = 1-kundan qaytadan. Urinish raqami va sabab jurnalga yoziladi.\n"
                "3. Belgi kechqurun, yotishdan oldin, bir marta qo'yiladi. Ertasiga o'zgartirib bo'lmaydi.\n"
                "4. Har kecha hisobot beruvchiga xabar: \"Kun N: 9/9\" yoki \"Qizil, qaytadan\".\n"
                "5. Qizil kunda garov to'lanadi.\n"
                "6. Tizimni faqat sharh kunida (yakshanba) o'zgartirish mumkin." + c)


async def cmd_journal(update, ctx):
    u = await need_active(update)
    if not u:
        return
    rows = q("SELECT * FROM attempts WHERE chat_id=? ORDER BY id", (u["chat_id"],))
    if not rows:
        await reply(update, "Hali qizil kun yo'q. Jurnal bo'sh.")
        return
    lines = "\n".join(f"#{r['attempt']}: {fdate(pdate(r['started']))} → {fdate(pdate(r['ended']))}, "
                      f"{r['days']} kun. Sabab: {esc(r['reason'] or '—')}" for r in rows)
    await reply(update, "📓 <b>Urinishlar jurnali</b>\nQizil kun halokat emas, ma'lumot.\n\n" + lines)


async def cmd_partner(update, ctx):
    u = await need_active(update)
    if not u:
        return
    link = f"https://t.me/{ctx.bot.username}?start=p_{u['chat_id']}"
    st = "✅ ulangan" if u["partner_chat"] else "❌ ulanmagan"
    await reply(update, f"🤝 Hisobot beruvchi: {st}\n\nShu havolani hisobot beruvchiga yuboring, u bosib ulanadi:\n{link}")


async def cmd_limit(update, ctx):
    u = await need_active(update)
    if not u:
        return
    if not ctx.args or not ctx.args[0].isdigit():
        await reply(update, f"Hozirgi limit: {u['smoke_limit']}. O'zgartirish: <code>/limit 4</code> (sharh kunida)")
        return
    if not can_change(u):
        await reply(update, "Tizimni faqat sharh kunida o'zgartirish mumkin (qoida 6). Yakshanba yoki sharhdan keyin.")
        return
    setu(u["chat_id"], smoke_limit=int(ctx.args[0]))
    await reply(update, f"Chekish limiti: {ctx.args[0]} 📉 Limitni har hafta pasaytirib boring.")


async def cmd_settings(update, ctx):
    u = await need_active(update)
    if not u:
        return
    if not can_change(u):
        await reply(update, "Tizimni faqat sharh kunida o'zgartirish mumkin (qoida 6). Yakshanba yoki haftalik sharhdan keyin.")
        return
    setu(u["chat_id"], state="ob_penalty", tmp=json.dumps({"resign": True}))
    await reply(update, "Yangilaymiz. Qizil kun garovi summasi (so'mda)? Hozir: " + esc(str(u["penalty_amount"])))


async def cmd_review(update, ctx):
    u = await need_active(update)
    if not u:
        return
    g = greens_in_attempt(u)
    kind = "final" if g >= 90 else ("month" if g in (30, 60) else "week")
    await start_review(ctx.bot, u, kind, g)


# ---------------------------------------------------------------- sharh
async def start_review(bot, u, kind, dn):
    setu(u["chat_id"], state="review", tmp=json.dumps({"kind": kind, "dn": dn, "i": 0, "a": []}))
    await say(bot, u["chat_id"], f"1/{len(REVIEWS[kind])}. {REVIEWS[kind][0]}")


async def handle_review(update, u, text):
    t = json.loads(u["tmp"])
    t["a"].append(text)
    t["i"] += 1
    kind = t["kind"]
    if t["i"] < len(REVIEWS[kind]):
        setu(u["chat_id"], tmp=json.dumps(t))
        await reply(update, f"{t['i'] + 1}/{len(REVIEWS[kind])}. {REVIEWS[kind][t['i']]}")
        return
    answers = {REVIEWS[kind][i]: t["a"][i] for i in range(len(t["a"]))}
    ex("INSERT INTO reviews(chat_id,kind,day_no,d,answers) VALUES(?,?,?,?,?)",
       (u["chat_id"], kind, t["dn"], iso(ldate()), json.dumps(answers, ensure_ascii=False)))
    setu(u["chat_id"], state=None, tmp=None)
    msg = "✅ Sharh saqlandi."
    if kind == "week":
        nxt = sched(min(t["dn"] + 1, 90))[0]
        msg += (f"\nKeyingi hafta uyg'onish vaqti: <b>{nxt}</b>. Faqat BITTA o'zgartirish."
                f"\nSharh kuni tizimni o'zgartirish mumkin: /limit (chekishni pasaytiring), /sozlamalar.")
    elif kind == "month":
        msg += f"\n🏠 {HOME_STEP.get(t['dn'], '')}"
    await reply(update, msg)


# ---------------------------------------------------------------- matn
async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cid = update.effective_chat.id
    u = U(cid)
    text = (update.effective_message.text or "").strip()
    if not u or not u["state"]:
        await reply(update, "Buyruqlar ro'yxati: /yordam")
        return
    st = u["state"]
    tmp = json.loads(u["tmp"]) if u["tmp"] else {}

    if st == "reason":
        ex("UPDATE attempts SET reason=? WHERE id=(SELECT MAX(id) FROM attempts WHERE chat_id=?)", (text, cid))
        setu(cid, state=None)
        await reply(update, "📓 Jurnalga yozildi. Keyingi urinishda shu tuzoqni oldindan yoping. "
                            "Eslatma: \"Agar ... unda ...\" rejasini mustahkamlang.")
    elif st.startswith("task:"):
        await _save_tasks(update, u, pdate(st[5:]), text)
    elif st == "review":
        await handle_review(update, u, text)
    elif st == "ob_penalty":
        setu(cid, penalty_amount=text, state="ob_to")
        await reply(update, "Garov kimga yoki qayerga to'lanadi? (do'st ismi yoki sadaqa)")
    elif st == "ob_to":
        setu(cid, penalty_to=text, state="ob_prayer")
        await reply(update, "Ibodat MINIMUMIngiz nima? (har qanday kunda bajariladigan kichik qism)")
    elif st == "ob_prayer":
        setu(cid, prayer_min=text, state="ob_med")
        await reply(update, "Dori ichish vaqti (masalan 08:30). Kerak bo'lmasa \"yo'q\" deb yozing.")
    elif st == "ob_med":
        if text.lower() in ("yo'q", "yoq", "-", "yo‘q"):
            setu(cid, med_time=None, state="ob_smoke")
        elif re.fullmatch(r"\d{1,2}:\d{2}", text):
            setu(cid, med_time=text.zfill(5), state="ob_smoke")
        else:
            await reply(update, "Format: 08:30 yoki \"yo'q\"")
            return
        await reply(update, "Kunlik chekish limiti (dona)? Limit har hafta pasayadi.")
    elif st == "ob_smoke":
        if not text.isdigit():
            await reply(update, "Raqam yozing, masalan 10.")
            return
        setu(cid, smoke_limit=int(text), state=None)
        u = U(cid)
        if tmp.get("resign"):
            setu(cid, tmp=None)
            await reply(update, "✅ Shartnoma yangilandi. /qoidalar")
            return
        await reply(update,
                    "📝 <b>SHARTNOMA</b>\n"
                    f"Garov: {esc(str(u['penalty_amount']))} so'm → {esc(u['penalty_to'])}\n"
                    f"Ibodat minimumi: {esc(u['prayer_min'])}\nDori vaqti: {u['med_time'] or '—'}\n"
                    f"Chekish limiti: {u['smoke_limit']}\n1-kun: {fdate(pdate(u['start_date']))}\n\n"
                    "Men 9 ta odatning minimumini har kuni bajarishga va'da beraman. Hech qanday uzr yo'q.",
                    Kb([[Btn("✍️ Imzolayman", callback_data="sign")]]))


# ---------------------------------------------------------------- tugmalar
async def on_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    qy = update.callback_query
    data = qy.data
    cid = qy.message.chat_id
    u = U(cid)
    if not u:
        await qy.answer()
        return

    if data.startswith("sd:"):
        setu(cid, start_date=data[3:], state="ob_penalty", tmp=json.dumps({"resign": False}))
        await qy.answer()
        await qy.message.reply_html(f"1-kun: <b>{fdate(pdate(data[3:]))}</b>.\n\nQizil kun garovi summasi (so'mda)? "
                                    "Masalan: 50000")
        return

    if data == "sign":
        if u["active"]:
            await qy.answer("Allaqachon imzolangan")
            return
        setu(cid, active=1, signed_at=now().isoformat(), state=None, tmp=None)
        await qy.answer("Imzolandi ✍️")
        link = f"https://t.me/{ctx.bot.username}?start=p_{cid}"
        d0 = pdate(u["start_date"])
        w = sched(1)[0]
        await qy.message.reply_html(
            f"✍️ Shartnoma imzolandi. 1-kun: <b>{fdate(d0)}</b>, ertalab {w} da birinchi xabar keladi.\n\n"
            f"🤝 Hisobot beruvchiga shu havolani yuboring:\n{link}\n\n"
            "Hisobotlar unga avtomatik boradi. Endi bir narsa: ertangi asosiy vazifani yozing /vazifa.\n\n"
            "<i>Mukammallik emas, to'xtamaslik.</i>")
        return

    if data.startswith("open:"):
        d = pdate(data[5:])
        await qy.answer()
        if ensure_day(cid, d)["status"] != "open":
            await qy.message.reply_text("Bu kun yopilgan.")
            return
        t, kb = checklist(u, d)
        await qy.message.reply_html(t, kb)
        return

    if data.startswith("t:"):
        _, ds, i = data.split(":")
        d = pdate(ds)
        row = ensure_day(cid, d)
        if row["status"] != "open" or d != ldate():
            await qy.answer("Bu kun yopilgan, o'zgartirib bo'lmaydi.", show_alert=True)
            return
        h = json.loads(row["habits"])
        h[int(i)] ^= 1
        ex("UPDATE days SET habits=? WHERE chat_id=? AND d=?", (json.dumps(h), cid, ds))
        t, kb = checklist(u, d)
        try:
            await qy.edit_message_text(t, parse_mode=ParseMode.HTML, reply_markup=kb)
        except Exception:
            pass
        await qy.answer()
        return

    if data.startswith("c:"):
        d = pdate(data[2:])
        row = ensure_day(cid, d)
        if row["status"] != "open":
            await qy.answer("Allaqachon yopilgan.", show_alert=True)
            return
        h = json.loads(row["habits"])
        missing = [HABITS[i] for i in range(9) if not h[i]]
        if row["smoked"] is not None and row["smoked"] > (u["smoke_limit"] or 0) and h[8]:
            missing.append("Chekish (limitdan oshgan)")
        if missing:
            txt = (f"🔴 Bajarilmagan: <b>{', '.join(missing)}</b>.\nBu kun QIZIL bo'ladi, 1-kundan qaytadan boshlanadi "
                   f"va garov to'lanadi.\nTasdiqlaysizmi? Ertaga o'zgartirib bo'lmaydi.")
        else:
            txt = "🟢 9/9. Yashil kun. Tasdiqlaysizmi? Ertaga o'zgartirib bo'lmaydi."
        await qy.answer()
        await qy.message.reply_html(txt, Kb([[Btn("Ha, tasdiqlayman", callback_data=f"cy:{iso(d)}"),
                                              Btn("↩️ Orqaga", callback_data=f"cn:{iso(d)}")]]))
        return

    if data.startswith("cn:"):
        await qy.answer()
        await qy.message.delete()
        return

    if data.startswith("cy:"):
        d = pdate(data[3:])
        await qy.answer()
        try:
            await qy.message.edit_reply_markup(None)
        except Exception:
            pass
        await close_day(ctx.bot, cid, d, auto=False)
        return

    if data.startswith("r:"):
        _, ds, n = data.split(":")
        ex("UPDATE days SET rating=? WHERE chat_id=? AND d=?", (int(n), cid, ds))
        await qy.answer(f"Baho: {n}/10")
        try:
            await qy.message.edit_reply_markup(None)
        except Exception:
            pass
        return

    if data.startswith("rv:"):
        _, kind, dn = data.split(":")
        await qy.answer()
        await start_review(ctx.bot, u, kind, int(dn))
        return

    await qy.answer()


# ---------------------------------------------------------------- ishga tushirish
async def post_init(app: Application):
    await app.bot.set_my_commands([
        BotCommand("bugun", "Bugungi karta"), BotCommand("belgi", "Kechki belgilash"),
        BotCommand("vazifa", "Ertangi vazifa"), BotCommand("vazifa_bugun", "Bugungi vazifa"),
        BotCommand("xarajat", "Xarajat yozish"), BotCommand("jamgarma", "Uy uchun jamg'arma"),
        BotCommand("chekish", "Chekilgan son"), BotCommand("dori", "Dori vaqti"),
        BotCommand("keyinga", "Keyinga ro'yxati"), BotCommand("holat", "Statistika"),
        BotCommand("jadval", "Uyg'onish jadvali"), BotCommand("qoidalar", "Qoidalar"),
        BotCommand("jurnal", "Urinishlar jurnali"), BotCommand("hisobot", "Hisobot beruvchi"),
        BotCommand("sharh", "Sharh"), BotCommand("yordam", "Yordam"),
    ])


def main():
    if not TOKEN:
        raise SystemExit("BOT_TOKEN topilmadi. .env yoki muhit o'zgaruvchisiga qo'ying.")
    init_db()
    app = Application.builder().token(TOKEN).post_init(post_init).build()
    for name, fn in [
        ("start", cmd_start), ("yordam", cmd_help), ("help", cmd_help), ("bugun", cmd_today),
        ("belgi", cmd_mark), ("vazifa", cmd_task), ("vazifa_bugun", cmd_task_today),
        ("xarajat", cmd_expense), ("xarajatlar", cmd_expenses), ("jamgarma", cmd_savings),
        ("chekish", cmd_smoke), ("dori", cmd_med), ("keyinga", cmd_later), ("holat", cmd_status),
        ("jadval", cmd_schedule), ("qoidalar", cmd_rules), ("jurnal", cmd_journal),
        ("hisobot", cmd_partner), ("limit", cmd_limit), ("sozlamalar", cmd_settings),
        ("sharh", cmd_review),
    ]:
        app.add_handler(CommandHandler(name, fn))
    app.add_handler(CallbackQueryHandler(on_cb))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.job_queue.run_repeating(tick, interval=60, first=5)
    log.info("Bot ishga tushdi")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
