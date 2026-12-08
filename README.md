# Pulsator

**See what your scheduled jobs and AI agents did, what is running now and what runs next.**
Pulsator reads cron, systemd timers, launchd and Windows Task Scheduler without changing your jobs, and shows which runs succeeded or failed (for cron, once you turn on *Track result*). It can also run Claude Code skills on a schedule.

[![CI](https://github.com/lukaszhodorowicz/Pulsator/actions/workflows/ci.yml/badge.svg)](https://github.com/lukaszhodorowicz/Pulsator/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Linux · macOS · Windows](https://img.shields.io/badge/platform-Linux%20%C2%B7%20macOS%20%C2%B7%20Windows-555?style=flat-square)
[![License](https://img.shields.io/github/license/lukaszhodorowicz/Pulsator?style=flat-square)](LICENSE)

[English](README.md) · [Polski](README.pl.md)

![Pulsator dashboard: status tiles, a 24-hour timeline per group and the run history of every job](docs/zrzuty/panel.png)

## Why

More and more work on a computer runs unattended: a cron job backs up files, a timer sends a report, an AI agent tidies notes every night. When one of them fails, you often don't find out. Cron records that a job started, not whether it worked, so you usually notice a broken backup or a failed agent run days later, by chance. Monitoring services fix this only after you edit every job to ping them.

Pulsator works with the jobs you already have. Install it and open the dashboard: it lists your crontab entries, systemd timers, launchd agents and Task Scheduler tasks, groups them and draws them on a timeline. It changes a job only when you tell it to, for example with Track result.

## Features

- **Finds your jobs by itself.** Reads crontab, systemd user timers and services, launchd agents and Windows Task Scheduler. A job you add later in a terminal shows up on its own; you don't register it. System jobs such as package timers and log rotation are left out.
- **Status at a glance.** Four tiles count jobs that are fine, failed, late and without a known result. A timeline per group shows the last 24 hours and the runs planned for the next 12. Each job shows its recent runs as colored bars, its last and next run and its 7-day success rate.
- **Real results for cron jobs.** Cron logs only when a run starts. *Track result* wraps the crontab line so every run stores its exit code, duration and the last lines of output; *Track all* does it for every untracked job in one click. The crontab is backed up before each change, and *Stop tracking* puts the original line back.
- **Running now.** A bar at the top lists the jobs and skill sessions that are still running and how long each has been running.
- **Claude Code skills on a schedule.** Pick an installed skill, a time, a group and a permission mode (`auto`, `dontAsk`, `acceptEdits`, or `bypassPermissions` with a warning). Pulsator starts a headless `claude -p` session at that time, also when the dashboard is closed. Pulsator asks the session to end with a line that reports success; a session without it counts as failed. A step blocked by the permission mode shows up in the run with the reason. In Pulsator, an AI agent is such a skill session; a cron line that starts an agent shows up as a regular job.
- **Many computers, one dashboard.** Add a Linux or macOS machine by its SSH address: Pulsator installs itself there, and a switcher in the header shows that machine's jobs in the same dashboard. Remote machines run only a collector, with no web server and no open port.
- **Actions.** Run now, pause and resume, delete a job, drag it to another group.
- **Starts with the computer.** A systemd user service (with linger, so it runs before anyone logs in), a launchd agent or a Task Scheduler task. The dashboard is protected by a password.
- **Local only.** History lives in a SQLite file on your computer. Pulsator sends no telemetry, and the dashboard loads no third-party scripts or fonts.
- **English and Polish.** The language follows your system; switch it in the footer.

## How it differs

- **[Healthchecks](https://github.com/healthchecks/healthchecks) and similar services** wait for each job to ping them, so you edit every job first, and they alert you when a ping is late. Pulsator reads the schedulers you already use and needs no change to your jobs.
- **[Cronicle](https://github.com/jhuckaby/Cronicle), [crontab-ui](https://github.com/alseambusher/crontab-ui) and similar tools** replace cron with their own scheduler or edit the crontab for you. Pulsator works on top of cron, systemd, launchd and Task Scheduler and changes a crontab line only when you turn on Track result for it.

Not there yet: alerts outside the dashboard (email, chat). Failures show in the dashboard tiles and in the Events list under the bell in the header.

## Requirements

- Linux, macOS or Windows. Windows support is newer and has seen less real-world use than Linux and macOS.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) or [pipx](https://pipx.pypa.io/stable/). uv downloads Python 3.12 if you don't have it.
- For skills on a schedule: [Claude Code](https://code.claude.com/docs/en/overview), signed in on that computer.
- For remote computers: `ssh <address>` from the main computer (the one with the dashboard) connects with a key, without asking for a password.

## Install

```sh
uv tool install git+https://github.com/lukaszhodorowicz/Pulsator && pulsator install
```

With pipx: `pipx install git+https://github.com/lukaszhodorowicz/Pulsator && pulsator install`.

`pulsator install` asks for a dashboard password, makes Pulsator start with the computer and waits until the first scan is done. Then open `http://<computer address>:8790` on any device in your network and sign in.

- `--port 9000` picks another port. If the port is taken, the install stops and names the program that holds it.
- `--host 127.0.0.1` keeps the dashboard on this computer only.
- `--lang en` or `--lang pl` sets the language.
- On Windows, run the command in a terminal opened as administrator.

Running `pulsator install` again replaces the service and keeps your password and history. `pulsator password` changes the password.

## First steps

1. Open the dashboard. Pulsator lists the jobs it found and puts them in groups by name and command (Mail, Backups, Sync and so on). Drag a job to move it to another group.
2. Cron jobs show when they started, not how they ended. Click **Track all** in the header, or **Track result** on a single job, to record results from the next run on.
3. Click a job to see its runs, their output and the action buttons.
4. **+ New job from skill** schedules a Claude Code skill.

## Several computers

```sh
pulsator computer add <address> [--name NAME]
pulsator computer list
pulsator computer update <name>
pulsator computer remove <name> [--uninstall]
```

`add` checks the connection and the system, installs uv there if it is missing, builds a package from the same commit the main computer runs, installs it as a collector service and adds the computer to the list. Each step prints one line, and an error says what to do next. The dashboard does the same: click the machine name in the header, then **+ Add machine**, and watch the steps live. A computer on an older version gets an **Update** button.

The main computer reaches a remote one with an SSH key, without a password prompt. A remote computer opens no port and has no dashboard of its own: you see its jobs on the main computer. It keeps collecting while the main one is off. It needs internet access (uv downloads Python and dependencies) but no access to this repository. Pulsator on the main computer has to be installed from this repository, as above, or run from a clone.

## Update

```sh
uv tool upgrade pulsator && pulsator install
```

With pipx: `pipx upgrade pulsator && pulsator install`. The version in the bar at the bottom of the dashboard and `pulsator --version` show the new commit. Remote computers get an **Update** button in the switcher.

## Uninstall

```sh
pulsator uninstall
uv tool uninstall pulsator
```

`pulsator uninstall` puts the original crontab lines of tracked jobs back, removes the schedules of skills it runs on a schedule, stops the dashboard and removes the autostart. History and password stay in the data folder (`~/.local/share/pulsator`, on Windows `%APPDATA%\pulsator`); delete it to remove everything.

## Security

- The dashboard listens on all network interfaces by default, and **Run now** executes commands on your computer. Keep it on a network you trust, or install with `--host 127.0.0.1`.
- Remote computers are reached only over your own SSH keys and open no ports.
- A skill session with `bypassPermissions` can do anything your user can, including sending messages and deleting files. The dashboard shows a warning before you save that mode.

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## How it works

A collector reads the schedulers every minute and stores jobs and runs in SQLite. A tracked cron line calls `pulsator uruchom <id>`, which runs the original command with a time limit and records its result; the original command stays in Pulsator's database and comes back when you stop tracking. A scheduled skill runs `claude -p` with the chosen skill and permission mode. The dashboard is a small Starlette app with plain HTML, CSS and JavaScript, no build step.

## Contributing

Issues and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Identifiers in the code are in Polish (without diacritics), a project convention described there.

## License

[LICENSE](LICENSE)
