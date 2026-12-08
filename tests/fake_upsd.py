"""A tiny fake NUT `upsd` for the tests: speaks just enough of the network
protocol (LIST UPS / LIST VAR / ERR codes) over TCP on an ephemeral port."""

import os
import socketserver
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "upsc_nhs.txt")


def load_fixture(path=FIXTURE):
    """Parses `upsc` output ('name: value' per line, '#' comments) into a dict."""
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            key, _, val = line.partition(": ")
            out[key] = val
    return out


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        srv = self.server
        srv.connections.add(self.request)
        try:
            for raw in self.rfile:
                cmd = raw.decode().strip()
                w = lambda s: self.wfile.write((s + "\n").encode())   # noqa: E731
                if cmd == "LIST UPS":
                    w("BEGIN LIST UPS")
                    w(f'UPS {srv.ups_name} "Fake UPS"')
                    w("END LIST UPS")
                elif cmd.startswith("LIST VAR "):
                    name = cmd.split()[2]
                    if name != srv.ups_name:
                        w("ERR UNKNOWN-UPS")
                    elif srv.stale:
                        w("ERR DATA-STALE")
                    else:
                        w(f"BEGIN LIST VAR {name}")
                        for k, v in srv.vars.items():
                            esc = v.replace("\\", "\\\\").replace('"', '\\"')
                            w(f'VAR {name} {k} "{esc}"')
                        w(f"END LIST VAR {name}")
                elif cmd == "LOGOUT":
                    w("OK Goodbye")
                    return
                else:
                    w("ERR UNKNOWN-COMMAND")
        except OSError:
            pass


class FakeUpsd(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, ups_name="nhs", variables=None, port=0):
        super().__init__(("127.0.0.1", port), _Handler)
        self.ups_name = ups_name
        self.vars = dict(variables if variables is not None else load_fixture())
        self.stale = False
        self.connections = set()
        self.port = self.server_address[1]
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def kill(self):
        """Stops like a crashed upsd: closes the listener AND open connections."""
        self.shutdown()
        self.server_close()
        for c in list(self.connections):
            try:
                c.shutdown(2)
                c.close()
            except OSError:
                pass
        self.connections.clear()
