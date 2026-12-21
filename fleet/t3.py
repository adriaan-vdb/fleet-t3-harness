"""T3 CLI adapter. Sidebar actions use the local T3 protocol."""
import json
import os
from pathlib import Path
import subprocess


class T3Error(RuntimeError):
    pass


def _run(*args, stdin=None, timeout=30):
    try:
        r = subprocess.run(["t3", *args], input=stdin, text=True, capture_output=True,
                           timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise T3Error("T3 timed out. Check t3 service status.") from exc
    if r.returncode:
        raise T3Error((r.stderr or r.stdout or "T3 command failed").strip().splitlines()[0][:250])
    return r.stdout


def ready():
    home = Path(os.environ.get("T3CODE_HOME", Path.home() / ".t3"))
    if not (home / "userdata/server-runtime.json").exists():
        raise T3Error("Start the local T3 server first. See SETUP.md.")
    try:
        _run("thread", "list", "--json", timeout=8)
    except T3Error as exc:
        if "No T3 Code project matches" not in str(exc):
            raise


def threads(folder, name):
    def listing():
        return json.loads(_run("thread", "list", "--project", str(folder), "--json"))
    try:
        return listing()
    except T3Error as exc:
        if "No T3 Code project matches" not in str(exc):
            raise
        _run("project", "add", str(folder), "--title", name)
        return listing()


def start(folder, profile, title, prompt):
    options = ["--provider", profile["provider"], "--model", profile["model"]] if profile.get("provider") else []
    return json.loads(_run("thread", "start", str(folder), "-", "--title", title,
                           *options, "--json", stdin=prompt, timeout=90))["threadId"]


def detail(thread):
    return json.loads(_run("thread", "show", thread, "--messages", "1", "--json", timeout=8))["thread"]


def organize(thread, action):
    """T3 0.1.15 lacks sidebar verbs. Use T3's own protocol-2 commands with a short local session."""
    import uuid

    if action not in ("pin", "unpin", "settle", "unsettle"):
        raise ValueError(action)
    cmd = dict(type="thread." + action, threadId=thread["threadId"], commandId=str(uuid.uuid4()))
    if action == "settle":
        cmd["expectedLatestRunId"] = thread["latestRunId"]
    if action == "unsettle":
        cmd["reason"] = "user"
    session = json.loads(_run("auth", "session", "issue", "--scope", "orchestration:read",
                              "--scope", "orchestration:operate", "--ttl", "1m", "--label", "Fleet sidebar",
                              "--json", timeout=5))
    try:
        _dispatch(session["token"], cmd)
    finally:
        _run("auth", "session", "revoke", session["sessionId"], timeout=5)


def _dispatch(token, command):
    """One small JSON request and one bounded reply on the local T3 WebSocket."""
    import base64
    import hashlib
    import http.client
    from urllib.parse import urlsplit

    home = os.path.expanduser(os.environ.get("T3CODE_HOME", "~/.t3"))
    with open(os.path.join(home, "userdata", "server-runtime.json")) as f:
        origin = urlsplit(json.load(f)["origin"])
    if origin.scheme != "http" or origin.hostname not in ("127.0.0.1", "::1", "localhost"):
        raise T3Error("unexpected local T3 origin")
    key = base64.b64encode(os.urandom(16)).decode()
    accept = hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
    conn = http.client.HTTPConnection(origin.hostname, origin.port, timeout=5)
    try:
        conn.request("GET", "/ws?orchestrationProtocol=2", headers={
            "Authorization": "Bearer " + token, "Connection": "Upgrade", "Upgrade": "websocket",
            "Sec-WebSocket-Key": key, "Sec-WebSocket-Version": "13"})
        sock = conn.sock
        with conn.getresponse() as response:
            if response.status != 101 or response.getheader("Sec-WebSocket-Accept") != base64.b64encode(accept).decode():
                raise T3Error(f"T3 sidebar handshake failed ({response.status})")
            msg = json.dumps(dict(_tag="Request", id="1", tag="orchestration.dispatchCommand",
                                  payload=command, headers=[])).encode()
            # RFC 6455: a final masked text frame. These commands always use a 16-bit length.
            mask = os.urandom(4)
            frame = bytes([0x81, 0xfe]) + len(msg).to_bytes(2, "big") + mask
            sock.sendall(frame + bytes(b ^ mask[i % 4] for i, b in enumerate(msg)))
            stream = response.fp
            header = stream.read(2)
            if len(header) != 2 or header[0] != 0x81 or header[1] > 126:
                raise T3Error("unexpected T3 sidebar reply")
            size = header[1] if header[1] < 126 else int.from_bytes(stream.read(2), "big")
            result = json.loads(stream.read(size))
            if result.get("requestId") != "1" or result.get("exit", {}).get("_tag") != "Success":
                raise T3Error(f"T3 declined {command['type']}")
    finally:
        conn.close()


def failure(tid):
    d = json.loads(_run("thread", "show", tid, "--messages", "1", "--json"))
    return str(d.get("error", "")) + str(d.get("messages", []))[-500:]
