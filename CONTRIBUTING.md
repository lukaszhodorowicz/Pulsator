# Contributing to Pulsator

Thanks for helping. Bug reports, ideas and pull requests are all welcome.

## Reporting a bug

Open an issue and include:

- what you did, what you expected and what happened;
- your system (Linux distribution, macOS or Windows version);
- the output of `pulsator --version`;
- for a job that shows up wrong: its crontab line, systemd unit, launchd plist or Task Scheduler entry, with private paths and names replaced.

Security problems go through [SECURITY.md](SECURITY.md), not public issues.

## Development setup

```sh
git clone https://github.com/lukaszhodorowicz/Pulsator.git
cd Pulsator
sh skrypty/sprawdz.sh
.venv/bin/python -m playwright install chromium   # browser tests, once
```

`sh skrypty/sprawdz.sh` creates `.venv`, installs the package with its dev extras and runs the privacy check, ruff, pyright and pytest. A change is ready when it exits with code 0.

## Conventions

The full list with the command that checks each rule is in [AGENTS.md](AGENTS.md). In short:

- **Polish identifiers.** Modules, classes, functions, variables and data keys are named in Polish without diacritics (`zbieracz`, `przebieg`, `sledzony`). Keep new code consistent with that.
- **Small files.** A file with logic has at most 300 lines and starts with a one-sentence docstring.
- **System access in one place.** Everything that touches the system (crontab, systemctl, launchctl, schtasks, claude) goes through `pulsator/system`. Tests use `UdawanePolecenia` and never run real commands.
- **Time in one place.** The current time comes only from `pulsator/zegar.py`.
- **Interface text in two files.** Every visible string has a key in both `pulsator/napisy/pl.json` and `pulsator/napisy/en.json`.
- **Hands off other people's jobs.** Pulsator never changes a job it did not create unless the user clicks a button for it.
- **A test for every behavior.** Behaviors are listed in [docs/wymagania.md](docs/wymagania.md) (in Polish) as S1, S2 and so on; a test names the number it covers.
- **No private data.** No real IP addresses, home paths, account names or e-mail addresses in code, tests or docs. Use `jan@192.0.2.10`, `/home/jan` and `example.com`. The privacy check in `skrypty/sprawdz.sh` enforces this.

## Pull requests

1. Open an issue first for anything bigger than a small fix, so we can agree on the approach.
2. Keep one change per pull request and stay within its scope.
3. Make sure `sh skrypty/sprawdz.sh` passes.
4. Describe what changes for the user and why.
