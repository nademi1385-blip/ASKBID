import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
import requests
import threading
import os
import json
import io
import time

# ==================== تنظیمات ====================
TELEGRAM_TOKEN = "7531366876:AAGdEoO09RBObQT7mvQijVsc4MBECjwhVIc"
BALE_TOKEN     = "1254512111:nxFqde9QdAEr7NJLQbwTNCq9o-uTUwGr5R4"
WEBSITE_URL    = "https://panel.askbid.ir/login"

# ==================== ادمین ====================
ADMIN_IDS_TELEGRAM = {6301482440,8523163361}
ADMIN_IDS_BALE     = {"202311662"}
ADMIN_PASSWORD     = "AskBid@Admin2025"

BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
IMAGE_PATH = os.path.join(BASE_DIR, "welcome.png")
DB_PATH    = os.path.join(BASE_DIR, "users.json")

WELCOME_TEXT = (
    "به ask bid خوش آمدید\n"
    "─────────────────────\n"
    "کارشناسان ما آماده پاسخگویی به سوالات شما هستند.\n"
    "─────────────────────\n"
    "وارد سایت شوید و از آیکون گفتگو در گوشه پایین راست صفحه استفاده کنید.\n"
    "─────────────────────\n"
    "🌐 askbid.net"
)

with open(IMAGE_PATH, "rb") as f:
    IMAGE_BYTES = f.read()

# ==================== دیتابیس مشترک ====================
_db_lock = threading.Lock()

def load_db():
    if not os.path.exists(DB_PATH):
        return {"telegram": [], "bale": []}
    with open(DB_PATH, "r") as f:
        return json.load(f)

def save_db(db):
    with open(DB_PATH, "w") as f:
        json.dump(db, f, indent=2)

def register_user(platform, chat_id):
    chat_id = str(chat_id)
    with _db_lock:
        db = load_db()
        if chat_id not in db[platform]:
            db[platform].append(chat_id)
            save_db(db)

def get_users(platform):
    with _db_lock:
        db = load_db()
        return db.get(platform, []).copy()

def get_stats():
    with _db_lock:
        db = load_db()
        return len(db.get("telegram", [])), len(db.get("bale", []))

# ==================== تلگرام ====================
tg_bot = telebot.TeleBot(TELEGRAM_TOKEN)
_tg_file_id = None
_tg_admin_session = {}
_tg_admin_state = {}

def tg_send_welcome(chat_id):
    global _tg_file_id
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("💬 ارتباط با پشتیبانی", url=WEBSITE_URL))
    markup.add(InlineKeyboardButton("🌐 ورود به سایت AskBid", url=WEBSITE_URL))

    if _tg_file_id:
        tg_bot.send_photo(chat_id, _tg_file_id, caption=WELCOME_TEXT, reply_markup=markup)
    else:
        msg = tg_bot.send_photo(chat_id, io.BytesIO(IMAGE_BYTES), caption=WELCOME_TEXT, reply_markup=markup)
        if msg.photo:
            _tg_file_id = msg.photo[-1].file_id

@tg_bot.message_handler(commands=['start'])
def tg_start_cmd(message):
    register_user("telegram", message.chat.id)
    tg_send_welcome(message.chat.id)

@tg_bot.message_handler(commands=['admin'])
def tg_admin_cmd(message):
    chat_id = message.chat.id
    if chat_id not in ADMIN_IDS_TELEGRAM:
        tg_bot.send_message(chat_id, "⛔ دسترسی ندارید")
        return
    if _tg_admin_session.get(chat_id):
        tg_show_admin_panel(chat_id)
    else:
        tg_bot.send_message(chat_id, "🔑 پسورد ادمین را وارد کنید:")
        _tg_admin_state[chat_id] = "awaiting_password"

@tg_bot.message_handler(func=lambda m: True, content_types=['text', 'photo'])
def tg_handle_all(message):
    chat_id = message.chat.id

    if chat_id in ADMIN_IDS_TELEGRAM:
        if not _tg_admin_session.get(chat_id):
            if _tg_admin_state.get(chat_id) == "awaiting_password" and message.text == ADMIN_PASSWORD:
                _tg_admin_session[chat_id] = True
                _tg_admin_state[chat_id] = None
                tg_bot.send_message(chat_id, "✅ خوش آمدید")
                tg_show_admin_panel(chat_id)
            else:
                if message.text and message.text != "/admin":
                    tg_bot.send_message(chat_id, "❌ پسورد اشتباه است. /admin را بزنید.")
            return

        state = _tg_admin_state.get(chat_id)
        if state == "awaiting_text" and message.text:
            _tg_admin_state[chat_id] = None
            tg_bot.send_message(chat_id, "⏳ در حال ارسال همگانی...")
            threading.Thread(target=tg_broadcast_text, args=(chat_id, message.text)).start()
            return
        elif state == "awaiting_photo" and message.photo:
            _tg_admin_state[chat_id] = None
            file_id = message.photo[-1].file_id
            caption = message.caption or ""
            tg_bot.send_message(chat_id, "⏳ در حال ارسال همگانی...")
            threading.Thread(target=tg_broadcast_photo, args=(chat_id, file_id, caption)).start()
            return
        elif state in ("awaiting_text", "awaiting_photo"):
            tg_bot.send_message(chat_id, "⚠️ نوع محتوا اشتباه است. عملیات لغو شد.")
            _tg_admin_state[chat_id] = None
            tg_show_admin_panel(chat_id)
            return

    register_user("telegram", chat_id)
    tg_send_welcome(chat_id)

def tg_show_admin_panel(chat_id):
    tg_c, bale_c = get_stats()
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("📢 ارسال متن همگانی", callback_data="bc_text"))
    markup.add(InlineKeyboardButton("🖼 ارسال عکس همگانی", callback_data="bc_photo"))
    markup.add(InlineKeyboardButton("📊 آمار کاربران", callback_data="stats"))
    markup.add(InlineKeyboardButton("🚪 خروج از پنل", callback_data="logout"))
    tg_bot.send_message(chat_id,
                        f"🔐 پنل مدیریت AskBid\n\n👥 تلگرام: {tg_c}\n👥 بله: {bale_c}",
                        reply_markup=markup)

@tg_bot.callback_query_handler(func=lambda call: True)
def tg_callback(call):
    chat_id = call.message.chat.id
    if chat_id not in ADMIN_IDS_TELEGRAM or not _tg_admin_session.get(chat_id):
        tg_bot.answer_callback_query(call.id, "دسترسی ندارید")
        return
    tg_bot.answer_callback_query(call.id)

    if call.data == "bc_text":
        _tg_admin_state[chat_id] = "awaiting_text"
        tg_bot.send_message(chat_id, "✏️ متن پیام همگانی را بنویسید:")
    elif call.data == "bc_photo":
        _tg_admin_state[chat_id] = "awaiting_photo"
        tg_bot.send_message(chat_id, "🖼 عکس را ارسال کنید (می‌توانید کپشن هم بدهید):")
    elif call.data == "stats":
        tg_c, bale_c = get_stats()
        tg_bot.send_message(chat_id, f"📊 آمار کاربران\nتلگرام: {tg_c}\nبله: {bale_c}")
    elif call.data == "logout":
        _tg_admin_session[chat_id] = False
        _tg_admin_state[chat_id] = None
        tg_bot.send_message(chat_id, "🚪 از پنل خارج شدید.")

def tg_broadcast_text(admin_id, text):
    ok = fail = 0
    for uid in get_users("telegram"):
        try:
            tg_bot.send_message(int(uid), text)
            ok += 1
        except:
            fail += 1
        time.sleep(0.05)
    tg_bot.send_message(admin_id, f"✅ ارسال شد\nموفق: {ok}\nناموفق: {fail}")
    tg_show_admin_panel(admin_id)

def tg_broadcast_photo(admin_id, file_id, caption):
    ok = fail = 0
    for uid in get_users("telegram"):
        try:
            tg_bot.send_photo(int(uid), file_id, caption=caption)
            ok += 1
        except:
            fail += 1
        time.sleep(0.05)
    tg_bot.send_message(admin_id, f"✅ ارسال شد\nموفق: {ok}\nناموفق: {fail}")
    tg_show_admin_panel(admin_id)

def run_telegram():
    print("✅ تلگرام روشن شد")
    while True:
        try:
            tg_bot.infinity_polling(timeout=60)
        except Exception as e:
            print(f"تلگرام خطا: {e} - ریستارت...")
            time.sleep(5)

# ==================== بله ====================
_bale_file_id = None
_bale_admin_session = {}
_bale_admin_state = {}

def bale_api(method, payload=None, files=None):
    url = f"https://tapi.bale.ai/bot{BALE_TOKEN}/{method}"
    for _ in range(2):
        try:
            if files:
                r = requests.post(url, data=payload, files=files, timeout=10)
            else:
                r = requests.post(url, json=payload, timeout=10)
            if r.status_code == 200:
                return r.json()
        except:
            time.sleep(1)
    return None

def bale_send_welcome(chat_id):
    global _bale_file_id
    keyboard = {
        "inline_keyboard": [
            [{"text": "💬 ارتباط با پشتیبانی", "url": WEBSITE_URL}],
            [{"text": "🌐 ورود به سایت AskBid", "url": WEBSITE_URL}]
        ]
    }

    if _bale_file_id:
        bale_api("sendPhoto", {
            "chat_id": chat_id,
            "photo": _bale_file_id,
            "caption": WELCOME_TEXT,
            "reply_markup": keyboard
        })
    else:
        res = bale_api("sendPhoto",
            payload={"chat_id": chat_id, "caption": WELCOME_TEXT, "reply_markup": json.dumps(keyboard)},
            files={"photo": ("welcome.png", io.BytesIO(IMAGE_BYTES), "image/png")}
        )
        if res and res.get("ok"):
            photo = res.get("result", {}).get("photo")
            if photo:
                _bale_file_id = photo[-1]["file_id"]

def bale_show_admin_panel(chat_id):
    tg_c, bale_c = get_stats()
    keyboard = {
        "inline_keyboard": [
            [{"text": "📢 ارسال متن همگانی", "callback_data": "bc_text"}],
            [{"text": "🖼 ارسال عکس همگانی", "callback_data": "bc_photo"}],
            [{"text": "📊 آمار کاربران",       "callback_data": "stats"}],
            [{"text": "🚪 خروج از پنل",        "callback_data": "logout"}]
        ]
    }
    bale_api("sendMessage", {
        "chat_id": chat_id,
        "text": f"🔐 پنل مدیریت AskBid\n\n👥 تلگرام: {tg_c}\n👥 بله: {bale_c}",
        "reply_markup": keyboard
    })

def bale_answer_callback(callback_id):
    bale_api("answerCallbackQuery", {"callback_query_id": callback_id})

def bale_broadcast_text(admin_id, text):
    ok = fail = 0
    for uid in get_users("bale"):
        res = bale_api("sendMessage", {"chat_id": uid, "text": text})
        if res and res.get("ok"):
            ok += 1
        else:
            fail += 1
        time.sleep(0.05)
    bale_api("sendMessage", {"chat_id": admin_id, "text": f"✅ ارسال شد\nموفق: {ok}\nناموفق: {fail}"})
    bale_show_admin_panel(admin_id)

def bale_broadcast_photo(admin_id, file_id, caption):
    ok = fail = 0
    for uid in get_users("bale"):
        res = bale_api("sendPhoto", {"chat_id": uid, "photo": file_id, "caption": caption})
        if res and res.get("ok"):
            ok += 1
        else:
            fail += 1
        time.sleep(0.05)
    bale_api("sendMessage", {"chat_id": admin_id, "text": f"✅ ارسال شد\nموفق: {ok}\nناموفق: {fail}"})
    bale_show_admin_panel(admin_id)

def bale_handle_admin(chat_id, text, photo, caption, callback_id=None, callback_data=None):
    """
    منطق ادمین بله — فتوکپی دقیق تلگرام
    callback_id/callback_data وقتی از دکمه می‌آد پر هستن، وگرنه None
    """
    # --- لاگین نشده ---
    if not _bale_admin_session.get(chat_id):
        if text == "/admin":
            bale_api("sendMessage", {"chat_id": chat_id, "text": "🔑 پسورد ادمین را وارد کنید:"})
            _bale_admin_state[chat_id] = "awaiting_password"
        elif _bale_admin_state.get(chat_id) == "awaiting_password" and text:
            if text == ADMIN_PASSWORD:
                _bale_admin_session[chat_id] = True
                _bale_admin_state[chat_id] = None
                bale_api("sendMessage", {"chat_id": chat_id, "text": "✅ خوش آمدید"})
                bale_show_admin_panel(chat_id)
            else:
                _bale_admin_state[chat_id] = None
                bale_api("sendMessage", {"chat_id": chat_id, "text": "❌ پسورد اشتباه است. /admin را بزنید."})
        else:
            # هر پیام دیگه (مثل /start) بعد از خروج از پنل → رفتار کاربر عادی
            register_user("bale", chat_id)
            bale_send_welcome(chat_id)
        return

    # --- ادمین لاگین شده: callback از دکمه ---
    if callback_data is not None:
        if callback_id:
            bale_answer_callback(callback_id)
        if callback_data == "bc_text":
            _bale_admin_state[chat_id] = "awaiting_text"
            bale_api("sendMessage", {"chat_id": chat_id, "text": "✏️ متن پیام همگانی را بنویسید:"})
        elif callback_data == "bc_photo":
            _bale_admin_state[chat_id] = "awaiting_photo"
            bale_api("sendMessage", {"chat_id": chat_id, "text": "🖼 عکس را ارسال کنید (می‌توانید کپشن هم بدهید):"})
        elif callback_data == "stats":
            tg_c, bale_c = get_stats()
            bale_api("sendMessage", {"chat_id": chat_id, "text": f"📊 آمار کاربران\nتلگرام: {tg_c}\nبله: {bale_c}"})
        elif callback_data == "logout":
            _bale_admin_session[chat_id] = False
            _bale_admin_state[chat_id] = None
            bale_api("sendMessage", {"chat_id": chat_id, "text": "🚪 از پنل خارج شدید."})
        return

    # --- ادمین لاگین شده: پیام متنی/عکس ---
    state = _bale_admin_state.get(chat_id)

    if text == "/admin":
        bale_show_admin_panel(chat_id)
        return

    if state == "awaiting_text" and text:
        _bale_admin_state[chat_id] = None
        bale_api("sendMessage", {"chat_id": chat_id, "text": "⏳ در حال ارسال همگانی..."})
        threading.Thread(target=bale_broadcast_text, args=(chat_id, text)).start()
    elif state == "awaiting_photo" and photo:
        _bale_admin_state[chat_id] = None
        file_id = photo[-1]["file_id"]
        bale_api("sendMessage", {"chat_id": chat_id, "text": "⏳ در حال ارسال همگانی..."})
        threading.Thread(target=bale_broadcast_photo, args=(chat_id, file_id, caption)).start()
    elif state in ("awaiting_text", "awaiting_photo"):
        _bale_admin_state[chat_id] = None
        bale_api("sendMessage", {"chat_id": chat_id, "text": "⚠️ نوع محتوا اشتباه است. عملیات لغو شد."})
        bale_show_admin_panel(chat_id)
    else:
        # پیام بلا‌ربط از ادمین لاگین‌شده → پنل رو نشون بده
        bale_show_admin_panel(chat_id)

def run_bale():
    print("✅ بله روشن شد")
    last_id = 0
    while True:
        try:
            params = {"timeout": 30, "limit": 100}
            if last_id:
                params["offset"] = last_id + 1
            r = requests.get(
                f"https://tapi.bale.ai/bot{BALE_TOKEN}/getUpdates",
                params=params, timeout=35
            )
            if r.status_code == 200:
                data = r.json()
                if data.get("ok") and data.get("result"):
                    for upd in data["result"]:
                        last_id = upd["update_id"]

                        # پردازش callback_query (دکمه‌های اینلاین)
                        if "callback_query" in upd:
                            cb = upd["callback_query"]
                            chat_id = str(cb["from"]["id"])
                            cb_id   = cb["id"]
                            cb_data = cb.get("data", "")
                            if chat_id in ADMIN_IDS_BALE:
                                bale_handle_admin(
                                    chat_id,
                                    text=None, photo=None, caption="",
                                    callback_id=cb_id, callback_data=cb_data
                                )
                            else:
                                bale_answer_callback(cb_id)
                            continue

                        msg = upd.get("message")
                        if not msg:
                            continue

                        chat_id = str(msg["chat"]["id"])
                        text    = msg.get("text", "").strip()
                        photo   = msg.get("photo")
                        caption = msg.get("caption", "")

                        # ادمین بله
                        if chat_id in ADMIN_IDS_BALE:
                            bale_handle_admin(chat_id, text, photo, caption)
                            continue

                        # کاربر معمولی
                        register_user("bale", chat_id)
                        bale_send_welcome(chat_id)

            time.sleep(0.5)
        except Exception as e:
            print(f"بله خطا: {e}")
            time.sleep(3)

# ==================== اجرا ====================
if __name__ == "__main__":
    print("=" * 40)
    print("  AskBid Bot - تلگرام + بله (رفتار یکسان)")
    print("=" * 40)
    threading.Thread(target=run_telegram, daemon=True).start()
    run_bale()