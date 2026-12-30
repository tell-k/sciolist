import io

import pytest


class BrokenFile(io.BytesIO):
    """途中で切れた接続"""

    def write(self, data):
        raise BrokenPipeError


@pytest.fixture
def out(tmp_path):
    (tmp_path / "index.html").write_text("0123456789", encoding="utf-8")
    (tmp_path / "memo.txt").write_text("x", encoding="utf-8")
    return tmp_path


class TestLanIp:
    @pytest.fixture
    def target(self):
        from sciolib.serve import lan_ip

        return lan_ip

    def test_returns_own_address(self, target, monkeypatch):
        # arrange
        class Sock:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def connect(self, addr):
                self.addr = addr

            def getsockname(self):
                return ("192.168.0.5", 1234)

        monkeypatch.setattr("sciolib.serve.socket.socket", lambda *a: Sock())

        # act
        actual = target()

        # assert
        assert actual == "192.168.0.5"


class TestHandler:
    @pytest.fixture
    def target(self, out):
        """通信をせずに 1 回の要求を処理し、返した内容を出す"""
        from sciolib.serve import Handler

        def request(path, method="GET", range_=None, wfile=None):
            h = object.__new__(Handler)
            h.out, h.prefix, h.path, h.command = out, "/tok/", path, method
            h.headers = {"Range": range_} if range_ else {}
            h.wfile, h.close_connection, sent = wfile or io.BytesIO(), False, {}
            h.send_response = h.send_error = lambda code: sent.update(status=code)
            h.send_header = sent.__setitem__
            h.end_headers = lambda: None
            getattr(h, f"do_{method}")()
            return {**sent, "body": h.wfile.getvalue().decode(), "closed": h.close_connection}

        return request

    @pytest.mark.parametrize(
        ("path", "range_", "expected"),
        [
            ("/tok/", None, (200, "10", None, "0123456789")),
            ("/tok/index.html", "bytes=-", (200, "10", None, "0123456789")),
            ("/tok/index.html", "bytes=2-5", (206, "4", "bytes 2-5/10", "2345")),
            ("/tok/index.html", "bytes=7-", (206, "3", "bytes 7-9/10", "789")),
            ("/tok/index.html", "bytes=-3", (206, "3", "bytes 7-9/10", "789")),
            ("/tok/index.html", "bytes=20-", (416, "0", "bytes */10", "")),
            ("/other/index.html", None, (404, None, None, "")),
            ("/tok/memo.txt", None, (404, None, None, "")),
        ],
    )
    def test_get(self, target, path, range_, expected):
        # act
        res = target(path, range_=range_)

        # assert
        actual = (
            res["status"],
            res.get("Content-Length"),
            res.get("Content-Range"),
            res["body"],
        )
        assert expected == actual

    def test_head(self, target):
        # act
        res = target("/tok/index.html", method="HEAD")

        # assert
        expected = {
            "status": 200,
            "Content-Type": "text/html; charset=utf-8",
            "Accept-Ranges": "bytes",
            "Content-Length": "10",
            "Cache-Control": "no-cache",
            "body": "",
            "closed": False,
        }
        assert expected == res

    def test_connection_closed_by_client(self, target):
        # act
        res = target("/tok/index.html", wfile=BrokenFile())

        # assert
        assert res["closed"] is True


class TestServe:
    @pytest.fixture
    def target(self, monkeypatch):
        from sciolib import serve

        monkeypatch.setattr(serve.Handler, "out", None)
        monkeypatch.setattr(serve.Handler, "prefix", "")
        monkeypatch.setattr(serve, "lan_ip", lambda: "192.168.0.5")
        monkeypatch.setattr(serve.secrets, "token_hex", lambda n: "abcd1234")
        return serve.serve

    @pytest.fixture
    def server(self, monkeypatch):
        """待ち受けを始めずに、渡されたアドレスを覚える。stop なら Ctrl+C を起こす"""
        started = []

        def fake(stop):
            class Server:
                def __init__(self, addr, handler):
                    started.append(addr)

                def serve_forever(self):
                    if stop:
                        raise KeyboardInterrupt

            monkeypatch.setattr("sciolib.serve.ThreadingHTTPServer", Server)
            return started

        return fake

    def test_makes_token(self, target, server, tmp_path, capsys):
        # arrange
        started = server(stop=True)

        # act
        target(tmp_path, 8765)

        # assert
        expected = {
            "started": [("192.168.0.5", 8765)],
            "token": "abcd1234",
            "url": "http://192.168.0.5:8765/abcd1234/\n",
        }
        actual = {
            "started": started,
            "token": (tmp_path / "work/serve_token").read_text(),
            "url": capsys.readouterr().out,
        }
        assert expected == actual

    def test_keeps_token(self, target, server, tmp_path, capsys):
        # arrange
        from sciolib.serve import Handler

        started = server(stop=False)
        (tmp_path / "work").mkdir()
        (tmp_path / "work/serve_token").write_text("old\n")

        # act
        target(tmp_path, 9000, "127.0.0.1")

        # assert
        expected = {
            "started": [("127.0.0.1", 9000)],
            "handler": (tmp_path / "output", "/old/"),
            "url": "http://127.0.0.1:9000/old/\n",
        }
        actual = {
            "started": started,
            "handler": (Handler.out, Handler.prefix),
            "url": capsys.readouterr().out,
        }
        assert expected == actual
