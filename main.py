import os
import time
import random
import re
import logging
from pathlib import Path
from database import Database
from audio_engine import google_search_music, download_audio

logging.basicConfig(level=logging.INFO)

db = Database()
BOT_OWNER_GUID = os.getenv("CREATOR_GUID", os.getenv("OWNER_GUID", "U0HZiTa0fea1fad0451d56141e797be9")).strip() or "U0HZiTa0fea1fad0451d56141e797be9"

def is_owner(user_guid):
    if not user_guid:
        return False
    if BOT_OWNER_GUID and user_guid == BOT_OWNER_GUID:
        return True
    try:
        return is_owner(user_guid)
    except Exception:
        return False

class PlayerState:
    def __init__(self):
        self.queue = []
        self.history = []
        self.current = None
        self.paused = False
        self.repeat = "off"  # off | track | list
        self.shuffle = False
        self.volume = 100
        self.speed = 1.0
        self.bass = 0
        self.treble = 0
        self.position = 0
        self.voice_chat_id = None
        self.vc_conn = None
        self.last_search = {}  # {user_guid: [results]}
        self.game = {"active": False, "rounds": 0, "answer": None, "hint": None}

player = PlayerState()

HELP_TEXT = """🎵 پخش و جست‌وجو
━━━━━━━━
┊سرچ + نام آهنگ
┊سرچ موزیک + عبارت
┊خواننده + نام خواننده
┊پخش + نام آهنگ
┊پخش (ریپلای روی فایل)
┊موزیک رندوم
┊دانلود آهنگ
┊ارسال شماره نتیجه

⏯ کنترل آهنگ
━━━━━━━━
┊مکث | ادامه | توقف
┊بعدی | قبلی | از اول
┊جلو / عقب + ثانیه
┊پرش + زمان
┊صف پخش | تاریخچه پخش
┊حذف از صف + شماره
┊پاک کردن صف
┊پخش تصادفی
┊تکرار آهنگ | تکرار لیست
┊لغو تکرار | اتمام
┊عنوان + متن

🔊 تنظیمات صدا
━━━━━━━━
┊ولوم + عدد (۱ تا ۲۰۰)
┊سرعت + عدد (۱ تا ۵)
┊بیس / تریبل + عدد (۰ تا ۱۰۰)
┊ریست صدا

📁 لیست شخصی
━━━━━━━━
┊لیست ۱ تا ۳ (ریپلای روی آهنگ)
┊نمایش لیست
┊پخش لیست + شماره
┊پاک لیست + شماره

🎤 ویس‌چت
━━━━━━━━
┊کال | جوین | جوین کال | خروج
┊قطع کال | لغو کال
┊میوت همه | آنمیوت همه
┊میوت / آنمیوت + کاربر

🏆 مسابقه حدس آهنگ
━━━━━━━━
┊شروع مسابقه + تعداد
┊راهنمایی | امتیاز مسابقه
┊پایان مسابقه

ℹ️ اطلاعات
━━━━━━━━
┊وضعیت | اشتراک | پینگ
┊مقام من | سازنده | راهنما

👑 دستورات مالک
━━━━━━━━
┊فعال | روشن | غیرفعال | خاموش
┊تغییر وضعیت
┊تنظیم تارگت | تارگت من
┊لیست ویژه | لیست ادمین"""

def fa_to_en_digits(text):
    return text.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))

def to_plain_dict(obj):
    """تبدیل خروجی rubpy به dict بدون خطای callable بودن to_dict"""
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "to_dict"):
        td = getattr(obj, "to_dict")
        return td() if callable(td) else td
    if hasattr(obj, "original_update") and isinstance(obj.original_update, dict):
        return obj.original_update
    return None

def find_key_recursive(data, target_keys):
    """جست‌وجوی بازگشتی برای پیدا کردن آیدی ویس‌چت در هر لایه‌ای از دیکشنری"""
    if isinstance(data, dict):
        for k in target_keys:
            val = data.get(k)
            if isinstance(val, str) and val.strip():
                return val.strip()
        for v in data.values():
            found = find_key_recursive(v, target_keys)
            if found:
                return found
    elif isinstance(data, list):
        for item in data:
            found = find_key_recursive(item, target_keys)
            if found:
                return found
    return None

def extract_voice_chat_id(res, is_group_info=False):
    """استخراج آیدی ویس‌چت از خروجی dict یا object در rubpy"""
    if not res:
        return None

    target_keys = ("group_voice_chat_id", "voice_chat_id")
    data = to_plain_dict(res)
    if isinstance(data, dict):
        found = find_key_recursive(data, target_keys)
        if found:
            return found

    for attr in ("group_voice_chat_id", "voice_chat_id"):
        val = getattr(res, attr, None)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None

async def handle_command(reply, text, user_guid, replied_msg=None, chat_guid=None, client=None):
    t = fa_to_en_digits(text.strip())
    start_time = time.time()

    # اگر ربات خاموش است فقط مالک می‌تواند آن را روشن کند
    if not db.data.get("active", True) and not (is_owner(user_guid) and t in ["فعال", "روشن", "تغییر وضعیت"]):
        return

    # ---------- اطلاعات ----------
    if t == "راهنما":
        await reply(HELP_TEXT)
    elif t == "پینگ":
        ms = int((time.time() - start_time) * 1000)
        await reply(f"🏓 پینگ: {ms} میلی‌ثانیه")
    elif t == "وضعیت":
        status = "روشن ✅" if db.data["active"] else "خاموش ❌"
        await reply(
            f"وضعیت ربات: {status}\n"
            f"آهنگ در حال پخش: {player.current['title'] if player.current else 'ندارد'}\n"
            f"تعداد در صف: {len(player.queue)}"
        )
    elif t == "مقام من":
        role = (
            "مالک 👑" if is_owner(user_guid)
            else "ادمین 🛡" if db.is_admin(user_guid)
            else "ویژه ⭐" if db.is_vip(user_guid)
            else "کاربر عادی"
        )
        await reply(f"مقام شما: {role}")
    elif t == "سازنده":
        await reply("ساخته‌شده برای مدیریت موزیک و ویس‌چت روبیکا.")
    elif t == "اشتراک":
        await reply("وضعیت اشتراک: فعال")

    # ---------- پخش و جست‌وجو ----------
    elif t.startswith("سرچ موزیک ") or t.startswith("سرچ ") or t.startswith("خواننده "):
        query = re.sub(r"^(سرچ موزیک|سرچ|خواننده)\s+", "", t)
        results = google_search_music(query)
        if not results:
            return await reply("❌ نتیجه‌ای پیدا نشد.")
        player.last_search[user_guid] = results
        msg = "\n".join([f"{r['id']}. {r['title']}\n{r['url']}" for r in results])
        await reply(f"🔎 نتایج جست‌وجو:\n{msg}\n\nبرای پخش، شماره نتیجه را بفرستید.")

    elif t.isdigit() and user_guid in player.last_search:
        idx = int(t) - 1
        results = player.last_search[user_guid]
        if 0 <= idx < len(results):
            item = results[idx]
            player.queue.append(item)
            await reply(f"✅ به صف اضافه شد:\n{item['title']}")

    elif t.startswith("پخش "):
        query = t.replace("پخش ", "", 1).strip()
        await reply(f"⏳ در حال جست‌وجو و دانلود: {query}")
        try:
            track = download_audio(query)
            player.queue.append(track)
            player.current = player.queue.pop(0)
            file_path = track.get("file")
            if client and file_path and os.path.exists(file_path):
                try:
                    player.vc_conn = await client.voice_chat_player(chat_guid, Path(file_path))
                    await reply(f"▶️ در حال پخش در ویس‌چت: {player.current['title']}")
                except Exception as vc_err:
                    await reply(f"دانلود شد ولی خطا در پخش ویس‌چت: {vc_err}")
            else:
                await reply(f"▶️ آماده پخش: {player.current['title']}")
        except Exception as e:
            await reply(f"❌ خطا در دانلود: {e}")

    elif t == "موزیک رندوم":
        sample_queries = ["آهنگ شاد ایرانی", "موزیک جدید پاپ", "آهنگ بی‌کلام"]
        q = random.choice(sample_queries)
        await reply(f"🎲 انتخاب تصادفی: {q}")

    # ---------- کنترل آهنگ ----------
    elif t == "مکث":
        player.paused = True
        await reply("⏸ پخش متوقف شد (مکث).")
    elif t == "ادامه":
        player.paused = False
        await reply("▶️ پخش ادامه یافت.")
    elif t in ["توقف", "اتمام"]:
        player.current = None
        player.paused = False
        await reply("⏹ پخش متوقف شد.")
    elif t == "بعدی":
        if player.queue:
            if player.current:
                player.history.append(player.current)
            player.current = player.queue.pop(0)
            await reply(f"⏭ آهنگ بعدی: {player.current['title']}")
        else:
            await reply("صف پخش خالی است.")
    elif t == "قبلی":
        if player.history:
            player.current = player.history.pop()
            await reply(f"⏮ برگشت به: {player.current['title']}")
        else:
            await reply("تاریخچه خالی است.")
    elif t == "از اول":
        player.position = 0
        await reply("🔄 آهنگ از ابتدا پخش می‌شود.")
    elif t.startswith("جلو "):
        nums = re.findall(r"\d+", t)
        sec = int(nums[0]) if nums else 10
        player.position += sec
        await reply(f"⏩ {sec} ثانیه جلو رفت.")
    elif t.startswith("عقب "):
        nums = re.findall(r"\d+", t)
        sec = int(nums[0]) if nums else 10
        player.position = max(0, player.position - sec)
        await reply(f"⏪ {sec} ثانیه عقب رفت.")
    elif t == "صف پخش":
        if not player.queue:
            return await reply("صف پخش خالی است.")
        msg = "\n".join([f"{i+1}. {x['title']}" for i, x in enumerate(player.queue)])
        await reply(f"📜 صف پخش:\n{msg}")
    elif t == "تاریخچه پخش":
        if not player.history:
            return await reply("تاریخچه خالی است.")
        msg = "\n".join([f"{i+1}. {x['title']}" for i, x in enumerate(player.history[-10:])])
        await reply(f"🕒 تاریخچه:\n{msg}")
    elif t.startswith("حذف از صف "):
        nums = re.findall(r"\d+", t)
        if nums:
            num = int(nums[0]) - 1
            if 0 <= num < len(player.queue):
                removed = player.queue.pop(num)
                await reply(f"🗑 حذف شد: {removed['title']}")
    elif t == "پاک کردن صف":
        player.queue.clear()
        await reply("🧹 صف پخش پاک شد.")
    elif t == "پخش تصادفی":
        player.shuffle = not player.shuffle
        random.shuffle(player.queue)
        await reply(f"🔀 پخش تصادفی: {'روشن' if player.shuffle else 'خاموش'}")
    elif t == "تکرار آهنگ":
        player.repeat = "track"
        await reply("🔂 تکرار تک آهنگ فعال شد.")
    elif t == "تکرار لیست":
        player.repeat = "list"
        await reply("🔁 تکرار لیست فعال شد.")
    elif t == "لغو تکرار":
        player.repeat = "off"
        await reply("تکرار لغو شد.")

    # ---------- تنظیمات صدا ----------
    elif t.startswith("ولوم "):
        nums = re.findall(r"\d+", t)
        if nums:
            player.volume = max(1, min(200, int(nums[0])))
            await reply(f"🔊 ولوم روی {player.volume}% تنظیم شد.")
    elif t.startswith("سرعت "):
        nums = re.findall(r"\d+(?:\.\d+)?", t)
        if nums:
            player.speed = max(1.0, min(5.0, float(nums[0])))
            await reply(f"⏩ سرعت پخش روی {player.speed}x تنظیم شد.")
    elif t.startswith("بیس "):
        nums = re.findall(r"\d+", t)
        if nums:
            player.bass = max(0, min(100, int(nums[0])))
            await reply(f"🎚 بیس روی {player.bass} تنظیم شد.")
    elif t.startswith("تریبل "):
        nums = re.findall(r"\d+", t)
        if nums:
            player.treble = max(0, min(100, int(nums[0])))
            await reply(f"🎚 تریبل روی {player.treble} تنظیم شد.")
    elif t == "ریست صدا":
        player.volume, player.speed, player.bass, player.treble = 100, 1.0, 0, 0
        await reply("♻️ تنظیمات صدا به حالت پیش‌فرض بازگشت.")

    # ---------- لیست شخصی ----------
    elif t in ["لیست 1", "لیست 2", "لیست 3"] and replied_msg:
        slot = t.split()[1]
        user_pl = db.data["playlists"].setdefault(user_guid, {"1": [], "2": [], "3": []})
        user_pl[slot].append(str(replied_msg))
        db.save()
        await reply(f"📁 به لیست {slot} اضافه شد.")
    elif t == "نمایش لیست":
        user_pl = db.data["playlists"].get(user_guid, {"1": [], "2": [], "3": []})
        msg = "\n".join([f"لیست {k}: {len(v)} آهنگ" for k, v in user_pl.items()])
        await reply(f"📂 لیست‌های شما:\n{msg}")
    elif t.startswith("پاک لیست "):
        slot = t.split()[-1]
        if slot in ["1", "2", "3"]:
            db.data["playlists"].setdefault(user_guid, {"1": [], "2": [], "3": []})[slot] = []
            db.save()
            await reply(f"🗑 لیست {slot} پاک شد.")

    # ---------- مسابقه حدس آهنگ ----------
    elif t.startswith("شروع مسابقه"):
        nums = re.findall(r"\d+", t)
        rounds = int(nums[0]) if nums else 5
        player.game = {"active": True, "rounds": rounds, "answer": "نمونه", "hint": "شروع با حرف ن"}
        await reply(f"🏆 مسابقه حدس آهنگ با {rounds} راند شروع شد!\nاولین پاسخ صحیح: ۳ امتیاز")
    elif t == "راهنمایی" and player.game["active"]:
        await reply(f"💡 راهنمایی: {player.game['hint']}")
    elif t == "امتیاز مسابقه":
        scores = sorted(db.data["game_scores"].items(), key=lambda x: x[1], reverse=True)
        msg = "\n".join([f"{k}: {v} امتیاز" for k, v in scores[:10]]) or "هنوز امتیازی ثبت نشده."
        await reply(f"🏅 جدول امتیازات:\n{msg}")
    elif t == "پایان مسابقه":
        player.game["active"] = False
        await reply("🏁 مسابقه به پایان رسید.")
    elif player.game["active"] and player.game["answer"] and player.game["answer"] in t:
        db.data["game_scores"][user_guid] = db.data["game_scores"].get(user_guid, 0) + 3
        db.save()
        player.game["active"] = False
        await reply("🎉 درست گفتی! +۳ امتیاز")

    # ---------- ویس‌چت ----------
    elif t == "کال":
        try:
            res = await client.create_group_voice_chat(chat_guid)
            vc_id = extract_voice_chat_id(res, is_group_info=False)
            player.voice_chat_id = vc_id
            print("create_group_voice_chat response:", res)
            await reply(f"🎤 ویس‌چت ایجاد شد. (ID: {vc_id})")
        except Exception as e:
            await reply(f"❌ خطا در ایجاد کال: {e}")

    elif t in ["جوین", "جوین کال"]:
        try:
            vc_id = player.voice_chat_id
            if not vc_id:
                info = await client.get_group_info(chat_guid)
                vc_id = extract_voice_chat_id(info, is_group_info=True)
                player.voice_chat_id = vc_id

            if not vc_id:
                return await reply("❌ ویس‌چت فعالی پیدا نشد. اول دستور «کال» را بزنید.")

            if player.current and player.current.get("file") and os.path.exists(player.current["file"]):
                player.vc_conn = await client.voice_chat_player(chat_guid, Path(player.current["file"]))
                await reply("✅ با پلیر وارد ویس‌چت شدم و پخش شروع شد.")
            else:
                await reply("ℹ️ آیدی ویس‌چت آماده است. برای اتصال و پخش واقعی، دستور «پخش + نام آهنگ» را بفرستید.")
        except Exception as e:
            await reply(f"❌ خطا در جوین کال: {e}")

    elif t == "خروج":
        try:
            if player.voice_chat_id:
                await client.leave_group_voice_chat(chat_guid, player.voice_chat_id)
                await reply("👋 از ویس‌چت خارج شدم.")
            else:
                await reply("در حال حاضر در ویس‌چت نیستم.")
        except Exception as e:
            await reply(f"❌ خطا در خروج از کال: {e}")

    elif t in ["قطع کال", "لغو کال"]:
        try:
            if player.voice_chat_id:
                await client.discard_voice_chat(chat_guid, player.voice_chat_id)
                player.voice_chat_id = None
                await reply("🛑 ویس‌چت بسته شد.")
            else:
                await reply("ویس‌چت فعالی ثبت نشده.")
        except Exception as e:
            await reply(f"❌ خطا در قطع کال: {e}")

    elif t in ["میوت همه", "آنمیوت همه"]:
        await reply(f"🎤 دستور «{t}» دریافت شد.")

    # ---------- دستورات مالک و ادمین ----------
    elif t == "تغییر وضعیت" and is_owner(user_guid):
        db.data["active"] = not db.data["active"]
        db.save()
        await reply(f"وضعیت ربات تغییر کرد: {'فعال' if db.data['active'] else 'غیرفعال'}")
    elif t in ["فعال", "روشن"] and is_owner(user_guid):
        db.data["active"] = True
        db.save()
        await reply("ربات فعال (روشن) شد ✅")
    elif t in ["غیرفعال", "خاموش"] and is_owner(user_guid):
        db.data["active"] = False
        db.save()
        await reply("ربات غیرفعال (خاموش) شد ❌")
    elif t == "تنظیم تارگت" and is_owner(user_guid):
        db.data["target_group"] = chat_guid
        db.save()
        await reply("🎯 این گروه به عنوان تارگت تنظیم شد.")
    elif t == "تارگت من" and is_owner(user_guid):
        await reply(f"تارگت فعلی: {db.data['target_group']}")
    elif t == "لیست ادمین" and db.is_admin(user_guid):
        await reply("🛡 ادمین‌ها:\n" + ("\n".join(db.data["admins"]) or "خالی"))
    elif t == "لیست ویژه" and is_owner(user_guid):
        await reply("⭐ ویژه:\n" + ("\n".join(db.data["vips"]) or "خالی"))
    elif t == "ویس روشن" and is_owner(user_guid):
        db.data["owner_voice"]["enabled"] = True
        db.save()
        await reply("ویس مالک روشن شد.")
    elif t == "ویس خاموش" and is_owner(user_guid):
        db.data["owner_voice"]["enabled"] = False
        db.save()
        await reply("ویس مالک خاموش شد.")

if __name__ == "__main__":
    import asyncio
    from rubpy import Client

    session_name = os.getenv("SESSION_NAME", "music_bot")
    TARGET_GROUP_GUID = os.getenv("TARGET_GROUP_GUID", "").strip()

    async def poll_loop(client):
        last_ids = {}
        print("Bot is running in HTTP Polling mode (no WebSocket)...", flush=True)
        while True:
            try:
                chats_to_check = []
                if TARGET_GROUP_GUID:
                    chats_to_check.append(TARGET_GROUP_GUID)
                elif db.data.get("target_group"):
                    chats_to_check.append(db.data["target_group"])
                else:
                    # خودکار گروه‌های اخیر را پیدا می‌کند
                    chats_res = await client.get_chats()
                    chats_data = to_plain_dict(chats_res) or {}
                    chat_list = chats_data.get("chats") or chats_data.get("data", {}).get("chats") or []
                    for ch in chat_list[:5]:
                        if isinstance(ch, dict):
                            og = ch.get("object_guid")
                            if og and str(og).startswith("g0"):
                                chats_to_check.append(og)

                for chat_guid in chats_to_check:
                    try:
                        res = await client.get_messages(chat_guid, limit=5)
                        data = to_plain_dict(res) or {}
                        msgs = data.get("messages") or data.get("data", {}).get("messages") or []
                        if not msgs:
                            continue

                        if chat_guid not in last_ids:
                            # فقط آخرین آیدی را ذخیره می‌کنیم تا به پیام‌های قدیمی جواب ندهد
                            mids = [str(m.get("message_id")) for m in msgs if isinstance(m, dict) and m.get("message_id")]
                            if mids:
                                last_ids[chat_guid] = max(mids, key=lambda x: int(x) if x.isdigit() else 0)
                            continue

                        for msg in reversed(msgs):
                            if not isinstance(msg, dict):
                                continue
                            mid = str(msg.get("message_id", ""))
                            if not mid:
                                continue
                            prev = last_ids[chat_guid]
                            is_newer = (int(mid) > int(prev)) if (mid.isdigit() and prev.isdigit()) else (mid != prev)
                            if is_newer:
                                last_ids[chat_guid] = mid
                                text = msg.get("text")
                                author = msg.get("author_object_guid") or msg.get("author_guid")
                                print(f"MSG | chat={chat_guid} | author={author} | text={text}", flush=True)
                                if text:
                                    async def make_reply(cg, reply_to):
                                        async def _reply(content):
                                            return await client.send_message(cg, content, reply_to_message_id=reply_to)
                                        return _reply
                                    reply_fn = await make_reply(chat_guid, mid)
                                    await handle_command(
                                        reply=reply_fn,
    ‌
