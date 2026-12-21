"""No provider, service, network or real project required."""
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
scratch = tempfile.TemporaryDirectory(prefix="starter smoke ")
home = Path(scratch.name)
os.environ.update(HOME=str(home), T3CODE_HOME=str(home / ".t3"), GIT_CONFIG_NOSYSTEM="1")
sys.path.insert(0, str(ROOT))
from fleet import cli, supervisor as s, t3


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True, cwd=home).stdout


run(ROOT / "bin/install")
(s.HOME / "preferences.md").write_text("use plain language")
run(ROOT / "bin/install")
assert (s.HOME / "preferences.md").read_text() == "use plain language"
fleet = cli.APP / "bin/fleet"
run(fleet, "demo")
run(fleet, "demo")
run(fleet, "pause", "demo")
assert "paused" in run(fleet, "status")
assert plistlib.loads(plistlib.dumps(cli.service()))["StartInterval"] == 30
rows = {}
sequence = []


def start(folder, account, title, prompt):
    assert "use plain language" in prompt
    tid = str(len(sequence))
    sequence.append(title)
    rows.setdefault(folder, {})[tid] = dict(threadId=tid, title=title, status="running",
        createdAt="2099-01-01T00:00:00Z", latestRunId=tid, pendingRequestCount=0,
        pinned=False, settled=False)
    return tid


def find(tid):
    return next(group[tid] for group in rows.values() if tid in group)


def step():
    s.tick(json.loads(s.STATE.read_text()))


def organize(row, action):
    assert action in ("pin", "settle")
    find(row["threadId"])["pinned" if action == "pin" else "settled"] = True


with patch.multiple(t3, ready=lambda: None, threads=lambda path, name: [
                        {k: v for k, v in row.items() if k != "pendingRequestCount"}
                        for row in rows.get(str(path), {}).values()],
                    start=start, organize=organize, detail=find):
    step()
    find("0")["status"] = "completed"
    step()
    assert find("0")["pinned"] and len(sequence) == 1
    run(fleet, "resume", "demo")
    step()
    demo = s.HOME / "projects/demo"
    queue = demo / ".fleet/QUEUE.md"
    done = demo / ".fleet/DONE.md"
    queue.write_text("- [ ] Q-001 Say hello\n")
    step()
    assert len(sequence) == 2
    find("1")["status"] = "completed"
    step()
    assert find("1")["pinned"] and sequence[-1].endswith("Q-001")
    find("2")["status"] = "completed"
    step()
    assert len(sequence) == 3 and not find("2")["settled"]
    (demo / "hello.txt").write_text("Hello from Fleet!\n")
    done.write_text("- [x] Q-001 Say hello\n")
    queue.write_text("- [ ] Q-002 [draft] Hold\n- [ ] Q-003 [blocked] Hold\n")
    for reason in ("pinned", "pendingRequestCount", "pendingBackgroundTasks", "snoozed"):
        find("2")[reason] = 1
        step()
        assert not find("2")["settled"]
        find("2")[reason] = 0
    with patch.object(t3, "detail", return_value=dict(find("2"), latestRunId="new")):
        step()
        assert not find("2")["settled"]
    step()
    step()
    assert find("2")["settled"] and len(sequence) == 3
    cli.verify(json.loads(s.STATE.read_text()))
    queue.write_text("- [ ] Q-004 Test crash recovery\n")
    with patch.object(t3, "start", side_effect=lambda *args: (start(*args), 1 / 0)):
        try:
            step()
        except ZeroDivisionError:
            pass
    step()
    assert len(sequence) == 4 and "pending" not in json.loads(s.STATE.read_text())["projects"]["demo"]
    find("3")["status"] = "failed"
    with patch.object(t3, "failure", return_value="429 rate limit"):
        step()
    state = json.loads(s.STATE.read_text())
    cfg = s.config()
    assert s.pick(state, cfg) is None
    cfg["accounts"]["second"] = {}
    cfg["prefer"].append("second")
    assert s.pick(state, cfg) == "second"
    cfg["daily_starts"] = 4
    assert s.pick(state, cfg) is None

source = home / "original"
run("git", "init", "-q", str(source))
(source / "example").write_text("unchanged")
run("git", "-C", str(source), "add", "example")
run("git", "-C", str(source), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
    "commit", "-qm", "Example")
run(fleet, "new", "copy", str(source))
copy = s.HOME / "projects/copy"
assert not run("git", "-C", str(copy), "remote")
assert not run("git", "-C", str(source), "status", "--short")
assert (copy / "example").read_text() == "unchanged"
print("PASS: install, demo scheduling, pauses, pins, settlement, recovery, limits, local clone")
