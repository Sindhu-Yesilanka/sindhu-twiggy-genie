import socket
import threading
import time
from contextlib import contextmanager

import uvicorn


@contextmanager
def live_server(app):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(
            app, proxy_headers=False, lifespan="on", log_level="warning"
        ))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 20
            while thread.is_alive() and not server.started and time.monotonic() < deadline:
                time.sleep(0.02)
            if not server.started:
                raise RuntimeError("Local server failed to start")
            yield url
        finally:
            server.should_exit = True
            thread.join(10)
            if thread.is_alive() or hasattr(app.state, "manager") or hasattr(app.state, "catalog"):
                raise AssertionError("Incomplete server shutdown")
