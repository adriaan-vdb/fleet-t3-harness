"""One idempotent local pass. launchd repeats it while logged in."""
import json
import os
import re
import time
import tomllib
from pathlib import Path

from . import t3

ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home() / ".fleet-starter"
STATE = HOME / "state.json"
ITEM = re.compile(r"^- \[([ xX~])\] (Q-\d+)\b(.*)$", re.M)
QUOTA = re.compile(r"rate.?limit|quota exceeded|usage limit|out of credits|\b429\b", re.I)


def save(state):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2))
    os.replace(tmp, STATE)


def config():
    cfg = tomllib.loads((HOME / "fleet.toml").read_text())
    if not isinstance(cfg["prefer"], list) or not cfg["prefer"]:
        raise ValueError("Choose at least one account in fleet.toml")
    for name in cfg["prefer"]:
        p = cfg["accounts"][name]
        if bool(p.get("provider")) != bool(p.get("model")):
            raise ValueError("Set provider and model together")
        for cap in (cfg["daily_starts"], p.get("daily_starts", 1)):
            if type(cap) is not int or cap < 0:
                raise ValueError("daily_starts must be a nonnegative integer")
    return cfg


def pick(state, cfg):
    if state.get("day") != time.strftime("%F"):
        state.update(day=time.strftime("%F"), counts={})
    counts = state["counts"]
    if sum(counts.values()) >= cfg["daily_starts"]:
        return None
    for name in cfg["prefer"]:
        p = cfg["accounts"][name]
        if (state.get("limits", {}).get(name, 0) <= time.time()
                and counts.get(name, 0) < p.get("daily_starts", cfg["daily_starts"])):
            return name


def items(folder):
    meta = folder / ".fleet"
    if meta.is_symlink():
        raise ValueError("Unsafe project metadata")
    files = [meta / name for name in ("QUEUE.md", "DONE.md")]
    if any(f.is_symlink() for f in files):
        raise ValueError("Unsafe project queue")
    queue, done = [ITEM.findall(f.read_text()) for f in files]
    closed = {i for mark, i, _ in done if mark.lower() == "x"}
    ids = [i for _, i, _ in queue]
    if len(ids) != len(set(ids)) or closed.intersection(ids):
        raise ValueError("Resolve duplicate IDs in QUEUE.md and DONE.md")
    todo = {i: text.strip() for mark, i, text in queue if mark in (" ", "~")
            and not re.search(r"\[(draft|blocked|needs user)\]", text, re.I)}
    return todo, closed


def safe(thread, *, summary=False):
    return (thread.get("status") == "completed" and thread.get("latestRunId")
            and not any(thread.get(k) for k in ("activeRunId", "blockedOnThreadWait",
                "pendingBackgroundTasks", "archived", "settled", "snoozed", "pinned"))
            and (summary or thread.get("pendingRequestCount") == 0))


def sidebar(project, rows, closed):
    for tid, job in project["jobs"].items():
        row = rows.get(tid)
        if not row or row.get("snoozed") or row.get("archived"):
            continue
        if job["role"] != "builder":
            if tid == project.get("chat") and not row["pinned"]:
                t3.organize(row, "pin")
        elif job["item"] in closed and safe(row, summary=True):
            fresh = t3.detail(tid)
            if safe(fresh) and fresh["latestRunId"] == row["latestRunId"]:
                t3.organize(fresh, "settle")


def adopt(project, tid):
    job = project.pop("pending")
    project["jobs"][tid] = job
    if job["role"] != "builder":
        project["chat"] = tid


def launch(state, cfg, key, role, item="", text=""):
    name = pick(state, cfg)
    if not name:
        print("No available profile or daily launch budget. Check fleet status.")
        return
    project = state["projects"][key]
    title = " · ".join(filter(None, [key, role, item]))
    prompt = (ROOT / "roles" / (role + ".md")).read_text()
    prompt += "\nUser preferences:\n" + (HOME / "preferences.md").read_text()
    if project.get("demo") and role == "planner":
        prompt += "\n" + (ROOT / "roles/demo.md").read_text()
    if item:
        prompt += f"\nWork only on {item} {text}"
    state["counts"][name] = state["counts"].get(name, 0) + 1
    project["pending"] = dict(role=role, title=title, account=name, item=item, since=time.time())
    save(state)  # A timeout after creation must never cause an automatic duplicate.
    tid = t3.start(project["folder"], cfg["accounts"][name], title, prompt)
    adopt(project, tid)
    save(state)
    print(f"Started {title} using {name}")


def tick(state):
    cfg = config()
    t3.ready()
    candidates = []
    busy = False
    for key, project in state["projects"].items():
        folder = Path(project["folder"])
        if not folder.is_dir() or folder.is_symlink():
            raise ValueError(f"Missing or unsafe workspace for {key}")
        rows = {t["threadId"]: t for t in t3.threads(folder, "Fleet / " + key)}
        if "pending" in project:
            job = project["pending"]
            since = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(job["since"] - 5))
            found = [tid for tid, t in rows.items() if t["title"] == job["title"]
                     and t["createdAt"] >= since and tid not in project["jobs"]
                     and not t.get("parentThreadId")]
            if len(found) != 1:
                busy = True
                print(f"{key}: uncertain start. Inspect T3 before using retry.")
                continue
            adopt(project, found[0])
            save(state)
        todo, closed = items(folder)
        try:
            sidebar(project, rows, closed)
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            print(f"Sidebar unavailable for {key}: {exc}")
        paused = project.get("paused")
        held = False
        used = set()
        for tid, job in project["jobs"].items():
            row = rows.get(tid)
            if not row:
                if job["item"] in closed:
                    continue
                held = True
                print(f"{key}: thread missing, inspect T3")
                continue
            status = row["status"]
            job["status"] = status
            if status == "failed" and not job.get("inspected"):
                error = t3.failure(tid)
                if QUOTA.search(error):
                    state.setdefault("limits", {})[job["account"]] = time.time() + 3600
                job["inspected"] = True
            if status in ("preparing", "starting", "queued", "running") or row.get("pendingBackgroundTasks"):
                busy = True
            elif status not in ("completed", "idle") or row.get("pendingRequestCount") or row.get("blockedOnThreadWait"):
                held = True
            used.add(job["item"])
        if paused or held:
            continue
        if not project.get("chat"):
            candidates.append((key, "governor" if key == "fleet" else "planner"))
        elif todo:
            item = next(iter(todo))
            if item not in used:
                candidates.append((key, "builder", item, todo[item]))
            else:
                print(f"{key}: {item} remains open. Continue the existing thread in T3.")
    save(state)
    if candidates and not busy:
        launch(state, cfg, *candidates[0])
