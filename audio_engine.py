import os
import re
import subprocess
import urllib.parse
import requests

os.makedirs("downloads", exist_ok=True)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7"
}

def search_duckduckgo(query, max_results=5):
    """جست‌وجوی جایگزین از طریق نسخه HTML داک‌داک‌گو (بدون نیاز به گوگل)"""
    results = []
    q = urllib.parse.quote(f"دانلود آهنگ {query} mp3")
    url = f"https://html.duckduckgo.com/html/?q={q}"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        matches = re.findall(
            r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
            resp.text,
            flags=re.IGNORECASE | re.DOTALL
        )
        for i, (raw_url, raw_title) in enumerate(matches[:max_results], start=1):
            title = re.sub(r"<[^>]+>", "", raw_title).strip() or query
            # باز کردن لینک ریدایرکت داک‌داک‌گو در صورت وجود
            parsed = urllib.parse.urlparse(raw_url)
            if "duckduckgo.com" in parsed.netloc:
                qs = urllib.parse.parse_qs(parsed.query)
                if "uddg" in qs:
                    raw_url = urllib.parse.unquote(qs["uddg"][0])
            results.append({"id": i, "title": title, "url": raw_url})
    except Exception as e:
        print("DuckDuckGo Search Error:", e)
    return results

def search_direct_music_sites(query, max_results=5):
    """جست‌وجوی مستقیم در سایت‌های موزیک ایرانی (معمولاً بدون نیاز به فیلترشکن)"""
    results = []
    q = urllib.parse.quote(query)
    sites = [
        f"https://music-fa.com/?s={q}",
        f"https://rozmusic.com/?s={q}",
        f"https://upmusics.com/?s={q}",
    ]
    for site_url in sites:
        if len(results) >= max_results:
            break
        try:
            resp = requests.get(site_url, headers=HEADERS, timeout=10)
            resp.raise_for_status()
            # پیدا کردن لینک مستقیم mp3 در همان صفحه نتایج در صورت وجود
            mp3s = re.findall(r'''https?://[^\s"'<>]+\.mp3(?:\?[^\s"'<>]*)?''', resp.text, flags=re.IGNORECASE)
            if mp3s:
                for u in list(dict.fromkeys(mp3s))[:2]:
                    results.append({
                        "id": len(results) + 1,
                        "title": urllib.parse.unquote(u.split("/")[-1].replace(".mp3", "")) or query,
                        "url": u
                    })
                    if len(results) >= max_results:
                        break
            else:
                # در غیر این صورت لینک صفحه مطلب را برای استخراج بعدی برمی‌گرداند
                domain = urllib.parse.urlparse(site_url).netloc
                post_links = re.findall(
                    rf'''href="(https?://(?:www\.)?{re.escape(domain)}/download-song/[^"]+)"''',
                    resp.text,
                    flags=re.IGNORECASE
                )
                for u in list(dict.fromkeys(post_links))[:2]:
                    results.append({
                        "id": len(results) + 1,
                        "title": urllib.parse.unquote(u.rstrip("/").split("/")[-1]).replace("-", " ") or query,
                        "url": u
                    })
                    if len(results) >= max_results:
                        break
        except Exception as e:
            print(f"Site Search Error ({site_url}):", e)
            continue
    return results

def google_search_music(query, max_results=5):
    """جست‌وجوی آهنگ: اول سایت‌های مستقیم ایرانی، در صورت نبودن نتیجه داک‌داک‌گو"""
    results = search_direct_music_sites(query, max_results=max_results)
    if results:
        return results
    return search_duckduckgo(query, max_results=max_results)

def extract_mp3_links(page_url, timeout=10):
    """استخراج لینک‌های مستقیم mp3 از صفحه وب"""
    if page_url.lower().split("?")[0].endswith(".mp3"):
        return [page_url]
    try:
        resp = requests.get(page_url, headers=HEADERS, timeout=timeout)
        resp.raise_for_status()
        html = resp.text
        links = re.findall(r'''https?://[^\s"'<>]+\.mp3(?:\?[^\s"'<>]*)?''', html, flags=re.IGNORECASE)
        unique_links = list(dict.fromkeys(links))
        unique_links.sort(key=lambda u: ("320" not in u, "128" not in u))
        return unique_links
    except Exception as e:
        print(f"Extract Error ({page_url}):", e)
        return []

def download_mp3_file(mp3_url, title="music", out_dir="downloads", timeout=25):
    """دانلود مستقیم فایل mp3"""
    safe_title = re.sub(r'[\\/*?:"<>|]+', "_", title).strip()[:60] or "music"
    out_path = os.path.join(out_dir, f"{safe_title}.mp3")
    with requests.get(mp3_url, headers=HEADERS, stream=True, timeout=timeout) as r:
        r.raise_for_status()
        with open(out_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 64):
                if chunk:
                    f.write(chunk)
    return out_path

def download_audio(query_or_url, out_path=None):
    """جست‌وجو، پیدا کردن لینک مستقیم mp3 و دانلود بدون نیاز به گوگل و یوتیوب"""
    if query_or_url.startswith(("http://", "https://")):
        candidate_urls = [query_or_url]
        title = query_or_url.split("/")[-1].replace(".mp3", "") or "music"
    else:
        results = google_search_music(query_or_url, max_results=5)
        if not results:
            raise RuntimeError("نتیجه‌ای در جست‌وجوی مستقیم پیدا نشد.")
        candidate_urls = [r["url"] for r in results]
        title = query_or_url

    last_error = None
    for page_url in candidate_urls:
        mp3_links = extract_mp3_links(page_url)
        for mp3_url in mp3_links:
            try:
                file_path = download_mp3_file(mp3_url, title=title)
                return {
                    "title": title,
                    "file": file_path,
                    "url": mp3_url,
                    "duration": 0
                }
            except Exception as e:
                last_error = e
                continue

    raise RuntimeError(f"لینک مستقیم mp3 قابل دانلود پیدا نشد. خطا: {last_error}")

def build_ffmpeg_filter(volume=100, speed=1.0, bass=0, treble=0):
    """ساخت فیلتر FFmpeg برای کنترل ولوم، سرعت، بیس و تریبل"""
    vol = max(1, min(200, volume)) / 100.0
    spd = max(0.5, min(5.0, speed))
    bass_db = (max(0, min(100, bass)) / 100.0) * 15
    treble_db = (max(0, min(100, treble)) / 100.0) * 15

    filters = [f"volume={vol}"]
    if spd != 1.0:
        rem = spd
        while rem > 2.0:
            filters.append("atempo=2.0")
            rem /= 2.0
        filters.append(f"atempo={rem:.2f}")
    if bass_db > 0:
        filters.append(f"bass=g={bass_db:.1f}")
    if treble_db > 0:
        filters.append(f"treble=g={treble_db:.1f}")
    return ",".join(filters)

def apply_audio_effects(input_file, output_file, volume=100, speed=1.0, bass=0, treble=0, seek_sec=0):
    """خروجی گرفتن از فایل صوتی با افکت‌های انتخاب‌شده"""
    af = build_ffmpeg_filter(volume, speed, bass, treble)
    cmd = ["ffmpeg", "-y"]
    if seek_sec > 0:
        cmd += ["-ss", str(seek_sec)]
    cmd += ["-i", input_file, "-af", af, output_file]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return output_file
