"""Debug APK only. Serve exactly one generated silent test clip to our own worker."""

import os

if os.environ.get("REELINK_TEST") == "1" and os.environ.get("REELINK_TEST_ACTION") in ("inspect", "download"):
    import http.server
    import threading
    from pathlib import Path

    from backend import web_client

    data = Path(__file__).with_name("ink.mp4").read_bytes()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/ink.mp4":
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        do_HEAD = do_GET

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    real_route = web_client.route
    real_dial = web_client._dial

    def route(url, proxy):
        if url == "http://media.example.org/ink.mp4":
            return ("fixture",), None
        return real_route(url, proxy)

    def dial(addresses, proxy, destination, port, timeout, source):
        if addresses == ("fixture",):
            return real_dial(("127.0.0.1",), None, "127.0.0.1", server.server_port, timeout, source)
        return real_dial(addresses, proxy, destination, port, timeout, source)

    web_client.route = route
    web_client._dial = dial
