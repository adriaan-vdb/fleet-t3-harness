# Fleet T3 Harness

A small local supervisor for one Mac and one T3 Code server. Ask a governor to manage projects, talk to a planner about what to build, then watch a builder work through its queue. Each item gets a separate chat. All three roles share your existing T3 installation.

## Give this to your setup agent

> Read SETUP.md in this folder. Install Fleet T3 Harness for my Mac user, check T3 and my available providers, help me choose a signed-in account, and verify the local demo. Ask before installing missing software, enabling automatic starts, or using subscription quota. Keep my credentials private. Show me the governor, planner and verified result.

[Setup and removal](SETUP.md) · [Account settings](fleet.example.toml)

## How it works

The installer copies the runtime into ~/.fleet-starter/app. It never needs your GitHub account for the demo. The governor, planner and builder are ordinary T3 threads. A per-user macOS LaunchAgent checks every 30 seconds while you are logged in. It launches at most one thread per check and waits for running Fleet turns to finish. Reopening the app or restarting the supervisor preserves thread IDs. A paused project keeps its planner. Completed, unpinned builder threads settle after the queue records success. T3 history is preserved.

Projects live in ~/.fleet-starter/projects/NAME. Planner and builder share one local working directory per project. Changes stay there for review. Never import a repository you do not trust. The agent can use its normal T3 permissions and this directory is not a security sandbox.

## Commands

Run these after installation.

~~~sh
F="$HOME/.fleet-starter/app/bin/fleet"
"$F" doctor
"$F" status
"$F" new playground
"$F" new example https://github.com/OWNER/REPOSITORY
"$F" pause example
"$F" resume example
"$F" down
"$F" up
~~~

Use a different name for each project. The optional source can also be an absolute path to a local Git repository. Only committed files are cloned. The clone's origin is removed. A project containing a reserved .fleet directory needs manual review before use. New empty projects need no Git setup.

The planner writes tasks to .fleet/QUEUE.md in the project. A line like "- [ ] Q-001 Write a short README" is authorization to run it. Place [draft], [blocked] or [needs user] after the ID to hold a task. On success the builder moves the line into .fleet/DONE.md with [x]. Keep IDs unique. If a turn finishes without closing an item, continue that thread in T3. Fleet avoids looping on failures.

Personal preferences go in ~/.fleet-starter/preferences.md. New threads receive this text. Never store secrets there. Edit ~/.fleet-starter/fleet.toml to configure account order or start limits. Status reflects the last check. The limit counts attempted automatic thread starts per local calendar day, including failed attempts. It does not cap tokens, billable cost, manual messages or time inside an agent turn. Recognized quota failures put that profile on hold for one hour for new launches. A failed thread still needs attention in T3.

Test without accounts or services using Python 3.11 or later and Git.

~~~sh
python3 -B tests/smoke.py
~~~
