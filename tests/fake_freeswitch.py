"""A fake FreeSWITCH event socket that answers api commands from tests/data."""

import pathlib
import socket
import threading

DATA = pathlib.Path(__file__).resolve().parent / "data"

STATUS_COMMAND = 'json {"command":"status","data":""}'


def recorded_answers():
    return {
        STATUS_COMMAND: (DATA / "status.json").read_text(),
        "show calls count": "\n2 total.\n",
        "show channels count": "\n4 total.\n",
        "show registrations count": "\n8 total.\n",
        "sofia xmlstatus": (DATA / "sofia_xmlstatus.xml").read_text(),
        "sofia xmlstatus gateway": (DATA / "sofia_xmlstatus_gateway.xml").read_text(),
        "sofia xmlstatus profile internal": (DATA / "sofia_xmlstatus_profile_internal.xml").read_text(),
        "sofia xmlstatus profile external": (DATA / "sofia_xmlstatus_profile_external.xml").read_text(),
    }


class FakeEsl:
    """Inbound event socket server on 127.0.0.1, one connection at a time."""

    def __init__(self, password="ClueCon", answers=None):
        self.password = password
        self.answers = recorded_answers() if answers is None else answers
        self.commands = []
        # Set when a connection has been served to its end. The agent sends
        # "exit" and closes without reading the reply, so a test that checks
        # the last command must wait for this first.
        self.served = threading.Event()
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.port = self.server.getsockname()[1]
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            with conn:
                self._handle(conn)
            self.served.set()

    @staticmethod
    def _send(conn, headers, body=""):
        raw = body.encode()
        head = "".join(f"{k}: {v}\n" for k, v in headers.items())
        if raw:
            head += f"Content-Length: {len(raw)}\n"
        conn.sendall(head.encode() + b"\n" + raw)

    def _handle(self, conn):
        reader = conn.makefile("rb")
        self._send(conn, {"Content-Type": "auth/request"})
        authed = False
        while True:
            lines = []
            while True:
                raw = reader.readline()
                if not raw:
                    return
                line = raw.decode().rstrip("\n")
                if not line:
                    break
                lines.append(line)
            if not lines:
                continue
            command = lines[0]
            self.commands.append(command)
            if command.startswith("auth "):
                if command[5:] == self.password:
                    authed = True
                    self._send(conn, {"Content-Type": "command/reply", "Reply-Text": "+OK accepted"})
                else:
                    self._send(conn, {"Content-Type": "command/reply", "Reply-Text": "-ERR invalid"})
                    self._send(conn, {"Content-Type": "text/disconnect-notice"}, "Disconnected.\n")
                    return
            elif command == "exit":
                self._send(conn, {"Content-Type": "command/reply", "Reply-Text": "+OK bye"})
                return
            elif command.startswith("api ") and authed:
                api = command[4:]
                answer = self.answers.get(api, f"-ERR {api.split()[0]} Command not found!\n")
                self._send(conn, {"Content-Type": "api/response"}, answer)

    def close(self):
        self.server.close()
