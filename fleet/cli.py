"""Install, register local workspaces and control the per-user supervisor."""
import argparse
import fcntl
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import t3
from .supervisor import HOME, ROOT, STATE, config, items, pick, save, tick

LABEL = "local.fleet-starter.supervisor"
PLIST = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
DOMAIN = f"gui/{os.getuid()}"
APP = HOME / "app"


def register(state, key, source=None):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}", key):
        raise ValueError("Choose a simple project name")
    if key.lower() in (k.lower() for k in state["projects"]):
        raise ValueError("Already registered")
    folder = HOME / "projects" / key
    folder.parent.mkdir(exist_ok=True)
    if folder.exists():
        raise ValueError(f"Workspace already exists at {folder}")
    if source:
        if not (re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/?", source)
                or Path(source).is_absolute() and Path(source).is_dir()):
            raise ValueError("Use an HTTPS GitHub URL or absolute local Git directory")
        subprocess.run(["git", "clone", "--quiet", "--no-local", "--", source, str(folder)], check=True)
        subprocess.run(["git", "-C", str(folder), "remote", "remove", "origin"], check=True)
        with (folder / ".git/info/exclude").open("a") as exclude:
            exclude.write("\n/.fleet/\n")
    else:
        folder.mkdir()
    meta = folder / ".fleet"
    if meta.exists() or meta.is_symlink():
        raise ValueError("Reserved .fleet directory in clone. Inspect it manually before proceeding.")
    meta.mkdir()
    for name in ("QUEUE", "DONE"):
        (meta / (name + ".md")).write_text("# " + name.title() + "\n")
    state["projects"][key] = dict(folder=str(folder), jobs={}, demo=key == "demo")
    save(state)


def install():
    if ROOT != APP:
        if APP.exists():
            print(f"Already installed. Existing settings and code preserved at {HOME}")
        else:
            APP.mkdir()
            for folder in ("bin", "fleet", "roles"):
                shutil.copytree(ROOT / folder, APP / folder, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            for f in ("fleet.example.toml", "SETUP.md", "README.md"):
                shutil.copy2(ROOT / f, APP / f)
    if not (HOME / "fleet.toml").exists():
        shutil.copyfile(APP / "fleet.example.toml", HOME / "fleet.toml")
    (HOME / "preferences.md").touch(exist_ok=True)
    if not STATE.exists():
        register({"projects": {}}, "fleet")
    config()
    print(f"Installed locally. Next run {APP}/bin/fleet doctor")


def service():
    env = {"PATH": os.environ["PATH"], "HOME": str(Path.home())}
    if "T3CODE_HOME" in os.environ:
        env["T3CODE_HOME"] = str(Path(os.environ["T3CODE_HOME"]).resolve())
    return dict(Label=LABEL, RunAtLoad=True, StartInterval=30,
                ProgramArguments=[sys.executable, "-IB", str(APP / "bin/main.py"), "tick"],
                WorkingDirectory=str(HOME), EnvironmentVariables=env,
                StandardOutPath=str(HOME / "log"), StandardErrorPath=str(HOME / "log"))


def control(up):
    if sys.platform != "darwin":
        raise ValueError("Requires a logged-in macOS desktop")
    loaded = subprocess.run(["launchctl", "print", DOMAIN + "/" + LABEL], capture_output=True).returncode == 0
    if not up:
        if loaded:
            subprocess.run(["launchctl", "bootout", DOMAIN + "/" + LABEL], check=True)
        PLIST.unlink(missing_ok=True)
        print("Automatic starts stopped. Existing T3 turns can still finish.")
    elif not loaded:
        config()
        t3.ready()
        PLIST.parent.mkdir(parents=True, exist_ok=True)
        PLIST.write_bytes(plistlib.dumps(service()))
        subprocess.run(["launchctl", "bootstrap", DOMAIN, str(PLIST)], check=True)
        print("Supervisor installed. Check status and ~/.fleet-starter/log.")
    else:
        print("Supervisor already loaded.")


def status(state):
    cfg = config()
    next_profile = pick(state, cfg)
    print(f"Next profile: {next_profile or 'on hold'} | starts today {sum(state['counts'].values())}/{cfg['daily_starts']}")
    for key, p in state["projects"].items():
        print(key, "paused" if p.get("paused") else "enabled", p["folder"])
        if "pending" in p:
            print("  uncertain start", p["pending"]["title"])
        for tid, j in p["jobs"].items():
            print(" ", j["title"], j["account"], j.get("status", "starting"), tid)
        todo, _ = items(Path(p["folder"]))
        if todo:
            print("  open:", ", ".join(todo))


def verify(state):
    demo = state["projects"].get("demo")
    if not demo:
        raise ValueError("Register the demo first")
    folder = Path(demo["folder"])
    todo, done = items(folder)
    if "Q-001" in todo or "Q-001" not in done or (folder / "hello.txt").read_bytes() != b"Hello from Fleet!\n":
        raise ValueError("Demo result incomplete. Check status and T3.")
    for key, role in (("fleet", "governor"), ("demo", "planner"), ("demo", "builder")):
        project = state["projects"][key]
        ids = [tid for tid, job in project["jobs"].items() if job["role"] == role
               and (role != "builder" or job["item"] == "Q-001")]
        if not ids:
            raise ValueError(f"No {role} yet")
        row = t3.detail(ids[-1])
        if row["status"] != "completed" or not row["settled" if role == "builder" else "pinned"]:
            raise ValueError(f"Check {role} in T3 and allow one more supervisor check")
    print(f"PASS: governor and planner pinned, demo verified, builder settled. See {folder}")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="fleet")
    sub = parser.add_subparsers(dest="action", required=True)
    for k in ("install", "doctor", "up", "down", "tick", "status", "demo", "verify"):
        sub.add_parser(k)
    new = sub.add_parser("new")
    new.add_argument("name")
    new.add_argument("source", nargs="?")
    for k in ("pause", "resume", "retry"):
        sub.add_parser(k).add_argument("name")
    args = parser.parse_args()
    action = args.action
    if action == "doctor":
        print("Python", sys.version.split()[0], "Git", shutil.which("git") or "absent")
        for binary in ("claude", "codex", "agy", "opencode"):
            if shutil.which(binary):
                print(binary, "found, verify login in T3")
        print(t3._run("--version").strip())
        t3.ready()
        print("T3 accessible. Confirm a working default model in its web UI.")
        if STATE.exists():
            config()
            print("Configuration valid.")
        return
    if HOME.is_symlink():
        raise ValueError("The installation directory must not be a symlink")
    HOME.mkdir(mode=0o700, exist_ok=True)
    if action == "down":
        return control(False)
    if action != "install" and not STATE.exists():
        raise ValueError("Run bin/install first")
    if action == "up":
        return control(True)
    with (HOME / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if action == "install":
            return install()
        state = json.loads(STATE.read_text())
        if action == "tick":
            return tick(state)
        if action == "status":
            return status(state)
        if action == "verify":
            return verify(state)
        if action == "demo":
            if "demo" not in state["projects"]:
                register(state, "demo")
            print("Demo registered. Run fleet up or fleet tick.")
            return
        if action == "new":
            if args.name.lower() in ("fleet", "demo"):
                raise ValueError("Reserved project name")
            return register(state, args.name, args.source)
        p = state["projects"][args.name]
        if action == "retry":
            if "pending" not in p:
                raise ValueError("No uncertain start to clear. Continue existing threads in T3.")
            del p["pending"]
        else:
            p["paused"] = action == "pause"
        save(state)
