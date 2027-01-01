"""MediaDL: chạy `python server.py` rồi mở http://127.0.0.1:8000"""
import base64, hmac, json, os, shutil, subprocess, tempfile, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs, quote

import yt_dlp

PORT = int(os.environ.get("PORT", 8000))
PASSWORD = os.environ.get("PASSWORD", "")  # đặt khi đưa lên mạng
HERE = Path(__file__).parent
HOSTS = ("youtube.com", "youtu.be", "tiktok.com")


def find_ffmpeg():
    if shutil.which("ffmpeg"):
        return shutil.which("ffmpeg")
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return None


FFMPEG = find_ffmpeg()


def base_opts():
    opts = {"noplaylist": True, "quiet": True, "no_warnings": True}
    if FFMPEG:
        opts["ffmpeg_location"] = FFMPEG
    try:  # YouTube cần Deno để giải mã
        import deno
        opts["js_runtimes"] = {"deno": {"path": deno.find_deno_bin()}}
    except ImportError:
        pass
    return opts


def check_url(url):
    p = urlparse(url)
    host = (p.hostname or "").lower()
    if p.scheme not in ("http", "https") or not any(host == h or host.endswith("." + h) for h in HOSTS):
        raise ValueError("Chỉ hỗ trợ liên kết YouTube hoặc TikTok")
    return url


def download(q, folder):
    url = check_url(q.get("url", ""))
    mode = q.get("mode", "auto")
    opts = base_opts()
    opts["outtmpl"] = os.path.join(folder, "%(title).80s [%(id)s].%(ext)s")

    if mode == "audio":
        codec = {"MP3": "mp3", "OGG": "vorbis", "WAV": "wav", "OPUS": "opus"}.get(q.get("audio"), "mp3")
        opts["format"] = "ba/b"
        opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": codec}]
    else:
        res = {"4K": 2160, "1080p": 1080, "720p": 720, "480p": 480}.get(q.get("quality"), 1080)
        opts["format_sort"] = [f"res:{res}", "vcodec:h264", "acodec:m4a"]
        opts["merge_output_format"] = "mp4"
        opts["format"] = "bv*+ba/b"
        if "tiktok.com" in url:
            if q.get("nowm", "1") == "1":
                opts["format"] = "bv*[format_note!*=?watermarked]+ba/b[format_note!*=?watermarked]"
            else:
                opts["format"] = "download/b"

    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])

    files = [f for f in Path(folder).iterdir() if f.is_file()]
    if not files:
        raise RuntimeError("Không tải được tệp")
    result = max(files, key=lambda f: f.stat().st_size)

    if mode == "mute":
        muted = result.with_name(result.stem + " mute" + result.suffix)
        subprocess.run([FFMPEG, "-y", "-i", str(result), "-an", "-c:v", "copy", str(muted)],
                       check=True, capture_output=True)
        result = muted
    return result


class Handler(BaseHTTPRequestHandler):
    def send_json(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if PASSWORD:  # trên mạng: bắt buộc mật khẩu
            try:
                auth = base64.b64decode(self.headers.get("Authorization", "")[6:]).decode()
            except Exception:
                auth = ""
            if not hmac.compare_digest(auth.partition(":")[2].encode(), PASSWORD.encode()):
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="MediaDL", charset="UTF-8"')
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        # trên máy riêng: chỉ nhận yêu cầu từ chính máy này
        elif self.headers.get("Host") not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            return self.send_error(403)
        parsed = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        if parsed.path in ("/", "/index.html"):
            body = (HERE / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)

        if parsed.path not in ("/info", "/download"):
            return self.send_error(404)
        if self.headers.get("X-MediaDL") != "1":
            return self.send_error(403)

        try:
            if parsed.path == "/info":
                with yt_dlp.YoutubeDL(base_opts()) as ydl:
                    i = ydl.extract_info(check_url(q.get("url", "")), download=False)
                return self.send_json(200, {k: i.get(k) for k in ("title", "duration", "thumbnail", "uploader")})

            if not FFMPEG:
                raise RuntimeError("Chưa cài ffmpeg (chạy: pip install imageio-ffmpeg)")
            with tempfile.TemporaryDirectory() as folder:
                f = download(q, folder)
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(f.stat().st_size))
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(f.name))
                self.end_headers()
                with f.open("rb") as src:
                    shutil.copyfileobj(src, self.wfile)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            print("Lỗi:", e)
            self.send_json(400, {"error": str(e)[:300]})


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0" if PASSWORD else "127.0.0.1", PORT), Handler)
    print(f"Đang chạy: http://127.0.0.1:{PORT}  (Ctrl+C để tắt)")
    if not PASSWORD:
        webbrowser.open(f"http://127.0.0.1:{PORT}")
    server.serve_forever()
