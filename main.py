# -*- coding: utf-8 -*-
"""ربات موزیک ویس‌کال روبیکا (بدون WebSocket برای دریافت پیام)"""
import asyncio, json, os, random, shutil, time, traceback
from pathlib import Path
from rubpy import Client

CREATOR = "u0HZiTa0fea1fad0451d56141e797be9"  # سازنده
DB_FILE = "music_data.json"
os.makedirs("downloads", exist_ok=True)

client = Client(name="music_bot")

DB = {"owner": None, "admins": [], "playlists": {"1": [], "2": [], "3": []}}
if os.path.exists(DB_FILE):
    with open(DB_FILE, encoding="utf-8") as f:
        DB.update(json.load(f))

queue, history = [], []
current = None
player_task = None
call = {"chat": None}

HELP = """🎵 ربات موزیک
سازنده: تنظیم مالک (ریپلای) | حذف مالک
مالک: ادمین | حذف ادمین (ریپلای) | لیست ادمین

کال | قطع کال
پخش (ریپلای روی آهنگ) | پخش + نام آهنگ
بعدی | قبلی | توقف | صف | پاک صف
لیست 1 (ریپلای روی آهنگ) | پخش لیست 1
نمایش لیست | پاک لیست 1"""


def save():
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(DB, f, ensure_ascii=False, indent=2)


def raw(x):
    return x if isinstance(x, dict) else x.original_update


def level(uid):
    if uid == CREATOR:
        return 3
    if uid == DB["owner"]:
        return 2
    return 1 if uid in DB["admins"] else 0


def duration(path):
    try:
        import av
        with av.open(path) as c:
            return c.duration / 1_000_000
    except Exception:
        traceback.print_exc()
        return 300


# ---------- پخش ----------
async def voice_chat_id(chat):
    info = raw(await client.get_group_info(chat))
    return (info.get("chat") or {}).get("group_voice_chat_id") or \
           (info.get("group") or {}).get("group_voice_chat_id")


async def stop():
    global player_task
    if player_task and player_task is not asyncio.current_task():
        player_task.cancel()
    player_task = None
    if call["chat"]:
        try:
            vc = await voice_chat_id(call["chat"])
            if vc:
                await client.leave_group_voice_chat(call["chat"], vc)
        except Exception:
            traceback.print_exc()


async def run_queue(chat):
    global current
    try:
        while queue:
            current = queue.pop(0)
            await client.send_message(chat, f"▶️ در حال پخش: {current['title']}")
            start = time.time()
            await client.voice_chat_player(chat, Path(current["file"]))
            # تا پایان آهنگ صبر می‌کند، چه متد بالا فوری برگردد چه نه
            left = duration(current["file"]) - (time.time() - start)
            await asyncio.sleep(max(0, left) + 2)
            history.append(current)
            current = None
            if queue:
                await client.leave_group_voice_chat(chat, await voice_chat_id(chat))
        await client.send_message(chat, "⏹ صف تمام شد.")
    except asyncio.CancelledError:
        raise
    except Exception as e:
        traceback.print_exc()
        current = None
        await client.send_message(chat, f"❌ خطای پخش: {e}")


def playing():
    return player_task is not None and not player_task.done()


def start(chat):
    global player_task
    call["chat"] = chat
    player_task = asyncio.create_task(run_queue(chat))


# ---------- فایل ریپلای‌شده ----------
async def get_message(chat, mid):
    res = await client.get_messages_by_id(chat, [mid])
    return res.messages[0]


async def track_from_reply(chat, mid):
    msg = await get_message(chat, mid)
    info = msg.file_inline
    if not info:
        return None
    data = raw(info)
    name = data.get("file_name") or "music.mp3"
    ext = os.path.splitext(name)[1] or ".mp3"
    path = f"downloads/{data.get('file_id', int(time.time()))}{ext}"
    if not os.path.exists(path):
        content = await client.download(info)
        with open(path, "wb") as f:
            f.write(content)
    return {"title": os.path.splitext(name)[0], "file": path}


# ---------- دستورات ----------
async def command(chat, uid, text, reply_id):
    global current
    t = (text or "").replace("ي", "ی").replace("ك", "ک").strip()
    t = t.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    lv = level(uid)

    if t == "راهنما":
        return HELP
    if t == "مقام من":
        return ["کاربر عادی", "ادمین 🛡", "مالک 👑", "سازنده ⭐"][lv]
    if lv == 0:
        return None

    if t in ("تنظیم مالک", "ادمین", "حذف ادمین"):
        need = 3 if t == "تنظیم مالک" else 2
        if lv < need:
            return "اجازه این کار را ندارید."
        if not reply_id:
            return "روی پیام کاربر ریپلای کنید."
        target = (await get_message(chat, reply_id)).author_object_guid
        if t == "تنظیم مالک":
            DB["owner"] = target
        elif t == "ادمین" and target not in DB["admins"]:
            DB["admins"].append(target)
        elif t == "حذف ادمین" and target in DB["admins"]:
            DB["admins"].remove(target)
        save()
        return "✅ انجام شد."
    if t == "حذف مالک" and lv == 3:
        DB["owner"] = None
        save()
        return "✅ مالک حذف شد."
    if t == "لیست ادمین":
        return "\n".join(DB["admins"]) or "خالی"

    if t == "کال":
        await client.create_group_voice_chat(chat)
        return "🎤 ویس‌کال باز شد."
    if t == "قطع کال":
        await stop()
        vc = await voice_chat_id(chat)
        if vc:
            await client.discard_group_voice_chat(chat, vc)
        queue.clear()
        current = None
        return "🛑 ویس‌کال بسته شد."

    if t == "پخش" or t.startswith("پخش "):
        if t.startswith("پخش لیست "):
            items = DB["playlists"].get(t.split()[-1])
            if not items:
                return "این لیست خالی است."
            queue.extend(x for x in items if os.path.exists(x["file"]))
        elif t == "پخش":
            track = reply_id and await track_from_reply(chat, reply_id)
            if not track:
                return "روی یک فایل آهنگ ریپلای کنید."
            queue.append(track)
        else:
            await client.send_message(chat, "⏳ در حال دانلود...")
            from audio_engine import download_audio
            queue.append(await asyncio.to_thread(download_audio, t[4:].strip()))
        if playing():
            return f"➕ به صف اضافه شد ({len(queue)} در انتظار)."
        start(chat)
        return None

    if t == "بعدی":
        if not queue:
            return "صف خالی است."
        if current:
            history.append(current)
        await stop()
        start(chat)
        return None
    if t == "قبلی":
        if not history:
            return "تاریخچه خالی است."
        if current:
            queue.insert(0, current)
        queue.insert(0, history.pop())
        await stop()
        start(chat)
        return None
    if t == "توقف":
        await stop()
        current = None
        return "⏹ متوقف شد."
    if t == "صف":
        rows = [f"{i}. {x['title']}" for i, x in enumerate(queue, 1)]
        now = current["title"] if current else "ندارد"
        return f"▶️ {now}\n" + "\n".join(rows)
    if t == "پاک صف":
        queue.clear()
        return "🧹 صف پاک شد."
    if t == "پخش تصادفی":
        random.shuffle(queue)
        return "🔀 صف به‌هم ریخت."

    if t in ("لیست 1", "لیست 2", "لیست 3"):
        track = reply_id and await track_from_reply(chat, reply_id)
        if not track:
            return "روی یک فایل آهنگ ریپلای کنید."
        DB["playlists"][t[-1]].append(track)
        save()
        return f"📁 به لیست {t[-1]} اضافه شد."
    if t == "نمایش لیست":
        return "\n".join(f"لیست {k}:\n" + "\n".join("• " + x["title"] for x in v)
                         for k, v in DB["playlists"].items())
    if t in ("پاک لیست 1", "پاک لیست 2", "پاک لیست 3"):
        DB["playlists"][t[-1]] = []
        save()
        return "🗑 پاک شد."
    return None


async def main():
    last_ids, first = {}, True
    async with client:
        print("ربات موزیک روشن شد")
        while True:
            try:
                for c in raw(await client.get_chats()).get("chats") or []:
                    chat = c["object_guid"]
                    mid = int(c.get("last_message_id") or 0)
                    old = last_ids.get(chat)
                    last_ids[chat] = mid
                    if first or not mid or mid == old or not chat.startswith("g0"):
                        continue
                    r = raw(await client.get_messages_interval(chat, str(mid)))
                    new = [m for m in r.get("messages") or []
                           if (old or mid - 1) < int(m["message_id"]) <= mid]
                    for m in sorted(new, key=lambda m: int(m["message_id"])):
                        print("MSG:", m.get("text"))
                        try:
                            answer = await command(chat, m.get("author_object_guid"),
                                                   m.get("text"), m.get("reply_to_message_id"))
                            if answer:
                                await client.send_message(chat, answer,
                                                          reply_to_message_id=str(m["message_id"]))
                        except Exception as e:
                            traceback.print_exc()
                            await client.send_message(chat, f"❌ خطا: {e}")
                first = False
            except Exception:
                traceback.print_exc()
                await asyncio.sleep(5)
            await asyncio.sleep(3)


if __name__ == "__main__":
    asyncio.run(main())
