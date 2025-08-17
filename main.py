import asyncio
import logging
import sqlite3
import os
from typing import Optional, Tuple, List

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiohttp import web

from config import BOT_TOKEN, ADMIN_IDS, REF_BONUS_COUNT, BONUS_TEXT

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

DB_PATH = "bot.db"

WEBHOOK_PATH = f"/webhook/{BOT_TOKEN}"
BASE_URL = os.getenv("BASE_URL")  # Render environment variable
WEBHOOK_URL = f"{BASE_URL}{WEBHOOK_PATH}"
PORT = int(os.getenv("PORT", 8080))



# ----------------------- DB -----------------------
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            telegram_id INTEGER UNIQUE,
            username TEXT,
            referral_from INTEGER,
            count INTEGER DEFAULT 0
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER,
            title TEXT,
            link TEXT
        )
    """)
    conn.commit()
    conn.close()


def insert_user_if_new(tg_id: int, username: Optional[str], ref_from: Optional[int]) -> bool:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    try:
        c.execute("INSERT INTO users (telegram_id, username, referral_from) VALUES (?, ?, ?)",
                  (tg_id, username, ref_from))
        inserted = True
        if ref_from and ref_from != tg_id:
            c.execute("UPDATE users SET count = count + 1 WHERE telegram_id = ?", (ref_from,))
    except sqlite3.IntegrityError:
        inserted = False
    conn.commit()
    conn.close()
    return inserted


def add_channel(chat_id: int, title: str, link: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO channels (chat_id, title, link) VALUES (?, ?, ?)", (chat_id, title, link))
    conn.commit()
    conn.close()


def del_channel_by_chat_id(chat_id: int) -> bool:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("DELETE FROM channels WHERE chat_id = ?", (chat_id,))
    changed = c.rowcount > 0
    conn.commit()
    conn.close()
    return changed


def get_channels() -> List[Tuple[int, str, str]]:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT chat_id, title, link FROM channels")
    rows = c.fetchall()
    conn.close()
    return rows


def get_top_users(limit: int = 10) -> List[Tuple[Optional[str], int]]:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT username, count FROM users ORDER BY count DESC LIMIT ?", (limit,))
    rows = c.fetchall()
    conn.close()
    return rows


def get_user_count(tg_id: int) -> int:
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT count FROM users WHERE telegram_id = ?", (tg_id,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else 0


def reset_all_counts():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("UPDATE users SET count = 0")
    conn.commit()
    conn.close()


# ----------------------- UI -----------------------
def build_sub_keyboard() -> InlineKeyboardMarkup:
    channels = get_channels()
    buttons = []
    for _, title, link in channels:
        if link:
            buttons.append([InlineKeyboardButton(text=f"🔹 {title}", url=link)])
    buttons.append([InlineKeyboardButton(text="✅ Tekshirish", callback_data="check_sub")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def user_menu(is_admin: bool = False) -> types.ReplyKeyboardMarkup:
    buttons = [
        [types.KeyboardButton(text="🏆 Top foydalanuvchilar")],
        [types.KeyboardButton(text="👥 Guruhlar ro‘yxati")],
        [types.KeyboardButton(text="🔗 Referal havolam")],
        [types.KeyboardButton(text="📊 Mening statistikam")]
    ]

    if is_admin:
        buttons.append([
            types.KeyboardButton(text="➕ Guruh qo‘shish"),
            types.KeyboardButton(text="➖ Guruh o‘chirish")
        ])
        buttons.append([types.KeyboardButton(text="📃 Guruhlar ro‘yxati")])
        buttons.append([types.KeyboardButton(text="🗑 Statistikani tozalash")])

    return types.ReplyKeyboardMarkup(
        keyboard=buttons,
        resize_keyboard=True
    )



async def check_all_subscriptions(user_id: int) -> bool:
    channels = get_channels()
    for chat_id, _, _ in channels:
        try:
            member = await bot.get_chat_member(chat_id, user_id)
            if member.status not in ("member", "administrator", "creator"):
                return False
        except:
            return False
    return True


# ----------------------- Handlers -----------------------
@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    args = message.text.split()
    ref_id = None
    if len(args) > 1:
        try:
            ref_id = int(args[1])
        except:
            pass

    was_new = insert_user_if_new(message.from_user.id, message.from_user.username, ref_id)

    if was_new and ref_id and ref_id != message.from_user.id:
        cnt = get_user_count(ref_id)
        if cnt == REF_BONUS_COUNT:
            await bot.send_message(ref_id, BONUS_TEXT.format(count=cnt))

    channels = get_channels()
    if not channels:
        await message.answer("📭 Hozircha guruhlar yo‘q.", reply_markup=user_menu(message.from_user.id in ADMIN_IDS))
        return

    if await check_all_subscriptions(message.from_user.id):
        await message.answer("🎉 Tabriklaymiz! Siz kanal(lar)ga obuna bo‘ldingiz. Endi botdan to‘liq foydalanishingiz mumkin.",
                             reply_markup=user_menu(message.from_user.id in ADMIN_IDS))
    else:
        await message.answer("📌 Iltimos, quyidagi kanallarga a'zo bo‘ling:",
                             reply_markup=build_sub_keyboard())


@dp.callback_query(F.data == "check_sub")
async def cb_check_sub(callback: types.CallbackQuery):
    if await check_all_subscriptions(callback.from_user.id):
        try:
            await callback.message.delete()
        except:
            pass
        await callback.message.answer("🎉 Tabriklaymiz! Siz kanal(lar)ga obuna bo‘ldingiz. Endi botdan to‘liq foydalanishingiz mumkin.",
                                      reply_markup=user_menu(callback.from_user.id in ADMIN_IDS))
    else:
        await callback.answer("❌ Hali barcha kanallarga obuna bo‘lmadingiz!", show_alert=True)


@dp.message(F.text == "🏆 Top foydalanuvchilar")
async def handler_top(message: types.Message):
    if not await check_all_subscriptions(message.from_user.id):
        await message.answer("📌 Avval kanallarga obuna bo‘ling:", reply_markup=build_sub_keyboard())
        return
    rows = get_top_users()
    if not rows:
        await message.answer("📭 Hozircha top foydalanuvchilar yo‘q.")
        return
    text = "🏆 TOP foydalanuvchilar:\n\n"
    for i, (username, cnt) in enumerate(rows, start=1):
        text += f"{i}. @{username or 'N/A'} — {cnt} ta\n"
    await message.answer(text)


@dp.message(F.text == "👥 Guruhlar ro‘yxati")
@dp.message(F.text == "📃 Guruhlar ro‘yxati")
async def handler_groups(message: types.Message):
    if not await check_all_subscriptions(message.from_user.id):
        await message.answer("📌 Avval kanallarga obuna bo‘ling:", reply_markup=build_sub_keyboard())
        return
    rows = get_channels()
    if not rows:
        await message.answer("📭 Guruh/kanelar yo‘q.")
        return
    text = "📋 Guruhlar/kanelar:\n\n"
    for _, title, link in rows:
        text += f"🔹 {title} — {link}\n"
    await message.answer(text)


@dp.message(F.text == "🔗 Referal havolam")
async def handler_ref(message: types.Message):
    if not await check_all_subscriptions(message.from_user.id):
        await message.answer("📌 Avval kanallarga obuna bo‘ling:", reply_markup=build_sub_keyboard())
        return

    bot_user = await bot.get_me()
    link = f"https://t.me/{bot_user.username}?start={message.from_user.id}"

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📤 Havolani ulashish", url=f"https://t.me/share/url?url={link}")]
    ])

    await message.answer(
        f"📌 Sizning referal havolangiz:\n{link}\n\n"
        "Do‘stlaringizga yuboring va ball yig‘ing!",
        reply_markup=keyboard
    )


@dp.message(F.text == "📊 Mening statistikam")
async def handler_stats(message: types.Message):
    if not await check_all_subscriptions(message.from_user.id):
        await message.answer("📌 Avval kanallarga obuna bo‘ling:", reply_markup=build_sub_keyboard())
        return
    cnt = get_user_count(message.from_user.id)
    await message.answer(f"📊 Siz {cnt} ta odam taklif qildingiz.")


# ----------------------- Admin -----------------------
@dp.message(F.text == "➕ Guruh qo‘shish")
async def admin_add_start(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    await message.answer("📌 Kanal yoki guruh username (@username) yoki chat_id yuboring.")

    async def process_add(msg: types.Message):
        try:
            chat = await bot.get_chat(msg.text)
            link = getattr(chat, "invite_link", None) or (f"https://t.me/{chat.username}" if chat.username else "")
            add_channel(chat.id, chat.title or str(chat.id), link)
            await msg.answer(f"✅ Qo‘shildi: {chat.title or chat.id}")
        except Exception as e:
            await msg.answer(f"❌ Xatolik: {e}")

    dp.message.register(process_add, F.chat.id == message.chat.id)


@dp.message(F.text == "➖ Guruh o‘chirish")
async def admin_del_start(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    await message.answer("📌 O‘chirmoqchi bo‘lgan chat_id yuboring.")

    async def process_del(msg: types.Message):
        try:
            cid = int(msg.text.strip())
            if del_channel_by_chat_id(cid):
                await msg.answer("🗑 O‘chirildi.")
            else:
                await msg.answer("❗ Topilmadi.")
        except Exception as e:
            await msg.answer(f"❌ Xatolik: {e}")

    dp.message.register(process_del, F.chat.id == message.chat.id)


@dp.message(F.text == "🗑 Statistikani tozalash")
async def admin_reset(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    reset_all_counts()
    await message.answer("♻️ Statistikalar tozalandi.")


# ----------------------- Run -----------------------
async def on_startup(app):
    init_db()
    await bot.set_webhook(WEBHOOK_URL)
    logging.info(f"Webhook o‘rnatildi: {WEBHOOK_URL}")

async def on_shutdown(app):
    await bot.delete_webhook()
    await bot.session.close()
    logging.info("Bot to‘xtatildi")


async def handle_webhook(request: web.Request):
    data = await request.json()
    update = types.Update(**data)   # JSON’dan Update obyektiga aylantiramiz
    await dp.feed_update(bot, update)
    return web.Response()


def main():
    app = web.Application()
    app.router.add_post(WEBHOOK_PATH, handle_webhook)
    app.on_startup.append(on_startup)
    app.on_shutdown.append(on_shutdown)
    web.run_app(app, host="0.0.0.0", port=PORT)


if __name__ == "__main__":
    main()