"""視聴ページを同じ Wi-Fi のスマホに配信する。止めるときは Ctrl+C

output/ のファイルだけを、合言葉入りの URL で返す(合言葉は work/serve_token に残し、次回も同じ URL にする)。
macOS では付属の /usr/bin/python3 で動かす(標準ライブラリだけを使う)。つながらないときは、システム設定のファイアウォールで Python の受信がブロックされていないかを見る。
標準の http.server は途中からの読み込み(Range)に対応せず、iPhone で動画を再生できないので自前で返す。
"""

import mimetypes
import re
import secrets
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit


def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))  # 経路を調べるだけで、何も送らない
        return s.getsockname()[0]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    out, prefix = None, ""

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        files = {p.name: p for p in self.out.iterdir() if p.suffix in (".html", ".mp4", ".pdf")}  # pyright: ignore[reportAttributeAccessIssue] serve() が先に out を入れる
        # 後ろは 0.4.2 までの名前
        name = path[len(self.prefix) :] or (
            "index.html" if "index.html" in files else "視聴と感想.html"
        )
        if not path.startswith(self.prefix) or name not in files:
            return self.send_error(404)
        size = files[name].stat().st_size
        start, end, status = 0, size - 1, 200
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if m and (m[1] or m[2]):
            if m[1]:
                start, end = int(m[1]), min(int(m[2] or end), end)
            else:
                start = max(size - int(m[2]), 0)
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                return self.end_headers()
            status = 206
        kind = mimetypes.guess_type(name)[0]
        self.send_response(status)
        self.send_header("Content-Type", kind + ("; charset=utf-8" if kind == "text/html" else ""))  # pyright: ignore[reportOperatorIssue] 配るのは html / mp4 / pdf だけで、種類は必ず分かる
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "no-cache")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        left = end - start + 1
        with files[name].open("rb") as f:
            f.seek(start)
            try:
                while left:
                    chunk = f.read(min(left, 1 << 18))
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True  # 再生位置を動かすと、スマホ側が途中で切る


def serve(root, port, ip=None):
    token = root / "work/serve_token"
    if not token.exists():
        token.parent.mkdir(exist_ok=True)
        token.write_text(secrets.token_hex(4))
    Handler.out, Handler.prefix = root / "output", f"/{token.read_text().strip()}/"
    ip = ip or lan_ip()
    print(f"http://{ip}:{port}{Handler.prefix}", flush=True)
    try:
        ThreadingHTTPServer((ip, port), Handler).serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    import sys
    from pathlib import Path

    serve(Path(sys.argv[1]), int(sys.argv[2]), *sys.argv[3:])
