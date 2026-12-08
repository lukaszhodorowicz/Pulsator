# Security policy

## Reporting a vulnerability

Please do not open a public issue. Report it privately on GitHub: **Security → Report a vulnerability** in this repository ([direct link](https://github.com/lukaszhodorowicz/Pulsator/security/advisories/new)).

Describe what an attacker can do, how to reproduce it and which version (`pulsator --version`) you tested. You will get an answer within 7 days. A fix lands on `main` as soon as it is ready, and the advisory is published after that.

## Supported versions

Pulsator is installed from `main`. Only the latest commit on `main` gets security fixes, so update before reporting.

## What to keep in mind

- The dashboard listens on all network interfaces by default and can run commands on the computer (**Run now**). Use it on a trusted network or install with `--host 127.0.0.1`.
- The dashboard is protected by a password set during `pulsator install`.
- Remote computers are managed only over the SSH keys of the user running Pulsator.
