# v0.1.0

First release.

- Reads bash, zsh (extended format), fish and PowerShell (PSReadLine) history, on Windows, Linux and macOS.
- Shows total commands, top 5 commands, most-typed full command, top typos, longest daily streak, latest night session and a one-line verdict.
- Writes a single self-contained HTML card (inline CSS, no scripts, no external requests) and prints a text summary.
- Arguments are hidden by default; `--full` shows full commands.
- Standard library only. Handles a 100k-line history well under 3 seconds.

Known limits: no timestamps for PowerShell and plain bash history, so streak and night session are skipped there. Typo detection is a heuristic.
