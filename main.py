"""
HITMAN-MD Downloader API
Powered by yt-dlp | Hosted on Render
"""

import os
import json
import time
import uuid
import threading
import subprocess
import tempfile
import re
import requests
from pathlib import Path
from flask import Flask, jsonify, request, send_file
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

DOWNLOAD_DIR = Path(tempfile.gettempdir()) / "hitman_downloads"
DOWNLOAD_DIR.mkdir(exist_ok=True)

API_KEY = os.environ.get("HITMAN_API_KEY", "hitman-md-secret-2024")

# ── Helpers ───────────────────────────────────────────────────────────────────

def check_key():
    key = request.headers.get("x-api-key") or request.args.get("apikey")
    return key == API_KEY

def cleanup(path):
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except:
        pass

def run_ytdlp(args: list, timeout=120) -> dict:
    cmd = ["yt-dlp"] + args
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return {"stdout": result.stdout, "stderr": result.stderr, "code": result.returncode}

def get_info(url: str) -> dict:
    result = run_ytdlp([
        "--dump-json", "--no-playlist",
        "--quiet", "--no-warnings",
        "--extractor-retries", "3",
        url
    ], timeout=30)
    if result["code"] == 0:
        try:
            return json.loads(result["stdout"].strip().split("\n")[0])
        except:
            pass
    return {}

def search_youtube(query: str) -> dict:
    """Search YouTube using multiple methods."""
    
    # Method 1: yt-dlp ytsearch with different extractors
    for extractor in [f"ytsearch1:{query}", f"ytsearch3:{query}"]:
        result = run_ytdlp([
            extractor,
            "--dump-json", "--no-playlist",
            "--quiet", "--no-warnings",
            "--extractor-retries", "3",
            "--socket-timeout", "30",
        ], timeout=30)
        if result["code"] == 0 and result["stdout"].strip():
            try:
                info = json.loads(result["stdout"].strip().split("\n")[0])
                url = info.get("webpage_url") or info.get("url")
                if url:
                    return {"url": url, "title": info.get("title"), "thumbnail": info.get("thumbnail"), "duration": info.get("duration")}
            except:
                pass

    # Method 2: Search via YouTube API (no key needed for basic search)
    try:
        enc = requests.utils.quote(query)
        r = requests.get(
            f"https://www.youtube.com/results?search_query={enc}",
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            timeout=15
        )
        # Extract video IDs from HTML
        video_ids = re.findall(r'"videoId":"([a-zA-Z0-9_-]{11})"', r.text)
        if video_ids:
            vid_id = video_ids[0]
            return {
                "url": f"https://www.youtube.com/watch?v={vid_id}",
                "title": query,
                "thumbnail": f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg",
                "duration": None
            }
    except:
        pass

    # Method 3: Invidious API (YouTube proxy)
    invidious_instances = [
        "https://inv.nadeko.net",
        "https://invidious.nerdvpn.de",
        "https://invidious.privacyredirect.com",
        "https://yt.cdaut.de",
    ]
    for instance in invidious_instances:
        try:
            r = requests.get(
                f"{instance}/api/v1/search",
                params={"q": query, "type": "video", "page": 1},
                timeout=10
            )
            if r.status_code == 200:
                data = r.json()
                if data and len(data) > 0:
                    v = data[0]
                    vid_id = v.get("videoId")
                    if vid_id:
                        return {
                            "url": f"https://www.youtube.com/watch?v={vid_id}",
                            "title": v.get("title", query),
                            "thumbnail": f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg",
                            "duration": v.get("lengthSeconds")
                        }
        except:
            pass

    return None

def download_media(url: str, fmt: str = "bestaudio", extra_args: list = None) -> dict:
    out_id = str(uuid.uuid4())[:8]
    out_template = str(DOWNLOAD_DIR / f"{out_id}.%(ext)s")

    args = [
        "--no-playlist", "--quiet", "--no-warnings", "--no-part",
        "-o", out_template, "-f", fmt,
        "--extractor-retries", "3",
        "--socket-timeout", "30",
        "--retries", "3",
    ]

    if extra_args:
        args += extra_args

    args.append(url)
    result = run_ytdlp(args, timeout=300)

    files = list(DOWNLOAD_DIR.glob(f"{out_id}.*"))
    if files:
        return {"path": str(files[0]), "ext": files[0].suffix.lstrip("."), "ok": True}

    # Check if mp3 was created separately
    mp3_files = list(DOWNLOAD_DIR.glob(f"{out_id}*.mp3"))
    if mp3_files:
        return {"path": str(mp3_files[0]), "ext": "mp3", "ok": True}

    return {"ok": False, "error": result["stderr"][:300]}

def download_via_alternatives(url: str, audio_only: bool = False) -> dict:
    """Try alternative download methods when yt-dlp fails."""
    
    # Extract video ID
    vid_match = re.search(r'(?:v=|youtu\.be\/|shorts\/)([a-zA-Z0-9_-]{11})', url)
    if not vid_match:
        return {"ok": False, "error": "Invalid YouTube URL"}
    
    vid_id = vid_match.group(1)
    
    if audio_only:
        # Try cobalt.tools API
        try:
            r = requests.post(
                "https://co.wuk.sh/api/json",
                json={"url": url, "aFormat": "mp3", "isAudioOnly": True},
                headers={"Accept": "application/json", "Content-Type": "application/json"},
                timeout=30
            )
            if r.status_code == 200 and r.json().get("url"):
                audio_url = r.json()["url"]
                out_id = str(uuid.uuid4())[:8]
                out_path = str(DOWNLOAD_DIR / f"{out_id}.mp3")
                dl = requests.get(audio_url, timeout=120, stream=True)
                with open(out_path, 'wb') as f:
                    for chunk in dl.iter_content(chunk_size=8192):
                        f.write(chunk)
                if os.path.getsize(out_path) > 1000:
                    return {"path": out_path, "ext": "mp3", "ok": True}
        except:
            pass

        # Try y2mate-like services
        try:
            r = requests.get(
                f"https://api.vevioz.com/api/button/mp3/{vid_id}",
                timeout=20
            )
            if r.status_code == 200:
                data = r.json()
                dl_url = data.get("url") or data.get("dlink")
                if dl_url:
                    out_id = str(uuid.uuid4())[:8]
                    out_path = str(DOWNLOAD_DIR / f"{out_id}.mp3")
                    dl = requests.get(dl_url, timeout=120, stream=True)
                    with open(out_path, 'wb') as f:
                        for chunk in dl.iter_content(chunk_size=8192):
                            f.write(chunk)
                    if os.path.getsize(out_path) > 1000:
                        return {"path": out_path, "ext": "mp3", "ok": True}
        except:
            pass

    else:
        # Try cobalt for video
        try:
            r = requests.post(
                "https://co.wuk.sh/api/json",
                json={"url": url, "vQuality": "720", "vCodec": "h264"},
                headers={"Accept": "application/json", "Content-Type": "application/json"},
                timeout=30
            )
            if r.status_code == 200 and r.json().get("url"):
                video_url = r.json()["url"]
                out_id = str(uuid.uuid4())[:8]
                out_path = str(DOWNLOAD_DIR / f"{out_id}.mp4")
                dl = requests.get(video_url, timeout=300, stream=True)
                with open(out_path, 'wb') as f:
                    for chunk in dl.iter_content(chunk_size=8192):
                        f.write(chunk)
                if os.path.getsize(out_path) > 1000:
                    return {"path": out_path, "ext": "mp4", "ok": True}
        except:
            pass

    return {"ok": False, "error": "All alternative methods failed"}

# ── Keep-alive ─────────────────────────────────────────────────────────────────

def keep_alive():
    while True:
        time.sleep(280)
        try:
            render_url = os.environ.get("RENDER_EXTERNAL_URL", "https://hitman-md-api.onrender.com")
            requests.get(f"{render_url}/ping", timeout=10)
        except:
            pass

# ── Routes ─────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return jsonify({
        "name": "HITMAN-MD Downloader API",
        "version": "2.0.0",
        "status": "online",
        "endpoints": ["/api/ytmp3", "/api/ytmp4", "/api/instagram",
                      "/api/tiktok", "/api/facebook", "/api/twitter",
                      "/api/spotify", "/api/info", "/api/search"]
    })

@app.route("/ping")
def ping():
    return jsonify({"status": "ok", "time": time.time()})

@app.route("/api/search")
def search():
    if not check_key():
        return jsonify({"success": False, "error": "Unauthorized"}), 401
    q = request.args.get("q")
    if not q:
        return jsonify({"success": False, "error": "q required"}), 400
    result = search_youtube(q)
    if not result:
        return jsonify({"success": False, "error": "No results found"}), 404
    return jsonify({"success": True, **result})

@app.route("/api/info")
def info():
    if not check_key():
        return jsonify({"success": False, "error": "Unauthorized"}), 401
    url = request.args.get("url")
    if not url:
        return jsonify({"success": False, "error": "url required"}), 400
    data = get_info(url)
    if not data:
        return jsonify({"success": False, "error": "Could not fetch info"}), 404
    return jsonify({
        "success": True,
        "title": data.get("title"),
        "thumbnail": data.get("thumbnail"),
        "duration": data.get("duration"),
        "uploader": data.get("uploader"),
    })

@app.route("/api/ytmp3")
def ytmp3():
    if not check_key():
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    url = request.args.get("url")
    q = request.args.get("q")

    if not url and q:
        found = search_youtube(q)
        if not found:
            return jsonify({"success": False, "error": "No results found"}), 404
        url = found["url"]

    if not url:
        return jsonify({"success": False, "error": "url or q required"}), 400

    info = get_info(url)

    # Try yt-dlp first
    dl = download_media(url, fmt="bestaudio[ext=m4a]/bestaudio/best", extra_args=[
        "--extract-audio", "--audio-format", "mp3", "--audio-quality", "0",
    ])

    # Try alternatives if yt-dlp fails
    if not dl["ok"]:
        dl = download_via_alternatives(url, audio_only=True)

    if not dl["ok"]:
        return jsonify({"success": False, "error": "Download failed"}), 500

    filepath = dl["path"]
    mp3_path = filepath.rsplit(".", 1)[0] + ".mp3"
    if os.path.exists(mp3_path):
        filepath = mp3_path

    resp = send_file(filepath, mimetype="audio/mpeg", as_attachment=True,
                     download_name=f"{info.get('title', 'audio')[:50]}.mp3")
    @resp.call_on_close
    def _(): cleanup(filepath)
    return resp

@app.route("/api/ytmp4")
def ytmp4():
    if not check_key():
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    url = request.args.get("url")
    q = request.args.get("q")
    quality = request.args.get("quality", "720")

    if not url and q:
        found = search_youtube(q)
        if not found:
            return jsonify({"success": False, "error": "No results found"}), 404
        url = found["url"]

    if not url:
        return jsonify({"success": False, "error": "url or q required"}), 400

    info = get_info(url)
    fmt = f"bestvideo[height<={quality}][ext=mp4]+bestaudio[ext=m4a]/best[height<={quality}][ext=mp4]/best[height<={quality}]/best"

    dl = download_media(url, fmt=fmt, extra_args=["--merge-output-format", "mp4"])

    if not dl["ok"]:
        dl = download_via_alternatives(url, audio_only=False)

    if not dl["ok"]:
        return jsonify({"success": False, "error": "Download failed"}), 500

    resp = send_file(dl["path"], mimetype="video/mp4", as_attachment=True,
                     download_name=f"{info.get('title', 'video')[:50]}.mp4")
    @resp.call_on_close
    def _(): cleanup(dl["path"])
    return resp

@app.route("/api/instagram")
def instagram():
    if not check_key():
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    url = request.args.get("url")
    if not url:
        return jsonify({"success": False, "error": "url required"}), 400

    dl = download_media(url, fmt="best", extra_args=["--merge-output-format", "mp4"])

    if not dl["ok"]:
        return jsonify({"success": False, "error": "Download failed"}), 500

    ext = dl["ext"]
    mime = "video/mp4" if ext in ["mp4", "mkv", "webm"] else "image/jpeg"
    resp = send_file(dl["path"], mimetype=mime, as_attachment=True,
                     download_name=f"instagram_{int(time.time())}.{ext}")
    @resp.call_on_close
    def _(): cleanup(dl["path"])
    return resp

@app.route("/api/tiktok")
def tiktok():
    if not check_key():
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    url = request.args.get("url")
    if not url:
        return jsonify({"success": False, "error": "url required"}), 400

    dl = download_media(url, fmt="best", extra_args=["--merge-output-format", "mp4"])

    if not dl["ok"]:
        return jsonify({"success": False, "error": "Download failed"}), 500

    resp = send_file(dl["path"], mimetype="video/mp4", as_attachment=True,
                     download_name=f"tiktok_{int(time.time())}.mp4")
    @resp.call_on_close
    def _(): cleanup(dl["path"])
    return resp

@app.route("/api/facebook")
def facebook():
    if not check_key():
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    url = request.args.get("url")
    if not url:
        return jsonify({"success": False, "error": "url required"}), 400

    dl = download_media(url, fmt="best[ext=mp4]/best", extra_args=["--merge-output-format", "mp4"])

    if not dl["ok"]:
        return jsonify({"success": False, "error": "Download failed"}), 500

    resp = send_file(dl["path"], mimetype="video/mp4", as_attachment=True,
                     download_name=f"facebook_{int(time.time())}.mp4")
    @resp.call_on_close
    def _(): cleanup(dl["path"])
    return resp

@app.route("/api/twitter")
def twitter():
    if not check_key():
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    url = request.args.get("url")
    if not url:
        return jsonify({"success": False, "error": "url required"}), 400

    dl = download_media(url, fmt="best[ext=mp4]/best")

    if not dl["ok"]:
        return jsonify({"success": False, "error": "Download failed"}), 500

    resp = send_file(dl["path"], mimetype="video/mp4", as_attachment=True,
                     download_name=f"twitter_{int(time.time())}.mp4")
    @resp.call_on_close
    def _(): cleanup(dl["path"])
    return resp

@app.route("/api/spotify")
def spotify():
    if not check_key():
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    q = request.args.get("q") or request.args.get("url", "")
    if not q:
        return jsonify({"success": False, "error": "q required"}), 400

    # If Spotify URL extract track name
    search_q = q
    if "spotify.com" in q:
        info = get_info(q)
        if info.get("title"):
            search_q = f"{info['title']} {info.get('artist', '')}"
        else:
            # Extract from URL slug
            slug = q.split("/")[-1].split("?")[0]
            search_q = slug.replace("-", " ")

    # Search YouTube
    found = search_youtube(f"{search_q} audio")
    if not found:
        return jsonify({"success": False, "error": "Track not found"}), 404

    dl = download_media(found["url"], fmt="bestaudio[ext=m4a]/bestaudio/best", extra_args=[
        "--extract-audio", "--audio-format", "mp3", "--audio-quality", "0",
    ])

    if not dl["ok"]:
        dl = download_via_alternatives(found["url"], audio_only=True)

    if not dl["ok"]:
        return jsonify({"success": False, "error": "Download failed"}), 500

    filepath = dl["path"]
    mp3_path = filepath.rsplit(".", 1)[0] + ".mp3"
    if os.path.exists(mp3_path):
        filepath = mp3_path

    resp = send_file(filepath, mimetype="audio/mpeg", as_attachment=True,
                     download_name=f"{search_q[:50]}.mp3")
    @resp.call_on_close
    def _(): cleanup(filepath)
    return resp

@app.route("/api/anime")
def anime():
    if not check_key():
        return jsonify({"success": False, "error": "Unauthorized"}), 401

    title = request.args.get("title")
    season = request.args.get("season", "1")
    episode = request.args.get("episode")

    if not title or not episode:
        return jsonify({"success": False, "error": "title and episode required"}), 400

    # Try AniWatch API directly
    aniwatch_instances = [
        "https://aniwatch-api-production-26cf.up.railway.app",
        "https://aniwatch-api.vercel.app",
    ]

    stream_url = None
    for instance in aniwatch_instances:
        try:
            # Search
            r = requests.get(f"{instance}/api/v2/hianime/search?q={requests.utils.quote(title)}&page=1", timeout=10)
            animes = r.json().get("data", {}).get("animes", [])
            if not animes:
                continue

            anime_id = animes[0]["id"]
            anime_name = animes[0].get("name", title)

            # Get episodes
            r2 = requests.get(f"{instance}/api/v2/hianime/anime/{anime_id}/episodes", timeout=10)
            episodes = r2.json().get("data", {}).get("episodes", [])

            ep_num = int(episode)
            target = next((e for e in episodes if e.get("number") == ep_num), None)
            if not target and len(episodes) >= ep_num:
                target = episodes[ep_num - 1]
            if not target:
                continue

            # Get sources
            ep_id = target.get("episodeId") or f"{anime_id}?ep={target.get('number')}"
            r3 = requests.get(f"{instance}/api/v2/hianime/episode/sources?animeEpisodeId={ep_id}&server=vidstreaming&category=sub", timeout=15)
            sources = r3.json().get("data", {}).get("sources", [])

            if sources:
                mp4 = next((s for s in sources if s.get("url", "").endswith(".mp4")), None)
                stream_url = (mp4 or sources[0]).get("url")
                if stream_url:
                    break
        except Exception as e:
            print(f"AniWatch {instance} failed: {e}")
            continue

    if not stream_url:
        # Fallback: search YouTube for the episode
        found = search_youtube(f"{title} season {season} episode {episode} english sub")
        if found:
            stream_url = found["url"]

    if not stream_url:
        return jsonify({"success": False, "error": f"No stream found for {title} S{season}E{episode}"}), 404

    dl = download_media(stream_url, fmt="best[height<=720][ext=mp4]/best[height<=720]/best",
                        extra_args=["--merge-output-format", "mp4"])

    if not dl["ok"]:
        return jsonify({"success": False, "error": "Download failed"}), 500

    resp = send_file(dl["path"], mimetype="video/mp4", as_attachment=True,
                     download_name=f"{title}_S{season}E{episode}.mp4")
    @resp.call_on_close
    def _(): cleanup(dl["path"])
    return resp

# ── Main ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    threading.Thread(target=keep_alive, daemon=True).start()
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
