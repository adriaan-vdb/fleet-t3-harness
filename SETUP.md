# Single-Mac setup

Work as the signed-in desktop user. No root permissions, network exposure, cloud server, remote push, account copying or changes to global agent hooks are needed. Do not run the installer inside a shared system directory. Use one installation per user.

## 1. Check the machine

Run from the extracted folder or clone.

~~~sh
uname -s
command -v git
git --version
command -v t3
./bin/fleet doctor
~~~

If an archive lost executable permissions, run chmod +x bin/install bin/fleet. The launcher looks for Python 3.11 or later on PATH and in common Homebrew locations. With permission use brew install python@3.13 if needed. Install Apple command line tools if Git is missing. The initial doctor check can fail until T3 is running.

## 2. Set up T3

Use the [official T3 Code CLI installation instructions](https://github.com/pingdotgg/t3code#install). If t3 is missing, with permission download the official macOS script to a temporary file, inspect it and run it as this user. Do not downgrade an existing installation. Use the CLI server on loopback. Fleet was tested against the CLI interface of v0.1.15.

~~~sh
export PATH="$HOME/.local/bin:$PATH"
t3 --version
t3 service status
~~~

Reuse a working local server. For a new installation get permission to run "t3 service install" to keep T3 running after login. Alternatively run "t3" in a separate terminal for a temporary server. Open the T3 web interface using the URL shown by T3. If using a custom T3CODE_HOME, export its absolute path in the same shell before startup and installation. Do not print pairing material or credentials into chat.

Use T3's provider settings to choose an installed provider and supported model. Have the user sign in directly if necessary. An installed executable alone proves nothing about login or plan type. Verify the selected provider can answer a short prompt with user approval. Do not assume that an API key is billed to a subscription.

## 3. Install locally

~~~sh
./bin/install
F="$HOME/.fleet-starter/app/bin/fleet"
"$F" doctor
"$F" status
~~~

The installer preserves an existing install. No model is contacted by installation or doctor. The default profile asks T3 to choose its default model. To require a specific account, use the exact T3 provider instance ID and model slug in ~/.fleet-starter/fleet.toml as shown in fleet.example.toml. Set prefer to only the approved profile names. Recheck doctor. It validates configuration and connectivity, while the demo verifies actual model access.

## 4. Verify the demo

Explain that the next step starts three agent turns and enables automatic work at login. Confirm the user approves. Use a small local demo before adding any real projects.

~~~sh
"$F" demo
"$F" up
"$F" status
tail -n 30 ~/.fleet-starter/log
~~~

Look in T3 for Fleet / fleet and Fleet / demo. Expect a governor greeting, then a demo planner that queues Q-001 and a builder that completes it. Each stage can take several checks. Inspect T3 for pending permission requests. Verify the actual result before reporting success.

~~~sh
"$F" verify\nD="$HOME/.fleet-starter/projects/demo"
printf 'Hello from Fleet!\n' | cmp - "$D/hello.txt" &&
grep -F -- '- [x] Q-001 ' "$D/.fleet/DONE.md" &&
! grep -q Q-001 "$D/.fleet/QUEUE.md"
~~~

Check that the governor and planner are visible and the builder settles after the next check. The sidebar adapter uses a short-lived local T3 session with read and operate permissions. It supports loopback HTTP origins only. Sidebar errors are logged without stopping queue processing. A different T3 protocol may require updating fleet/t3.py.

## Troubleshooting and stopping

- To step through manually with automatic scheduling off, run "$F" tick once per check. This can launch work and consume quota.
- A failed or waiting thread requires attention in T3. Resolve the problem there, then continue that thread. A start with an uncertain outcome is held. Inspect T3 first. Only if no corresponding thread exists use "$F" retry NAME to clear the pending start. A subsequent check may use quota.
- If the server is offline, restore T3 and the next scheduled check reconnects. Check the macOS job with "launchctl print gui/$(id -u)/local.fleet-starter.supervisor". After changing PATH or T3CODE_HOME, run down then up.
- Run "$F" down to unload the scheduler and remove its login entry. It leaves T3 and running turns alone. Stop those turns in T3 if necessary. Back up project edits and preferences before removing ~/.fleet-starter. Removing that folder erases local work. Do not uninstall shared provider tools or T3.
