# shell-wrapped

Turn your local shell history into a shareable "Wrapped"-style card, with nothing leaving your machine.

```
git clone https://github.com/onewebwave-dev/shell-wrapped && cd shell-wrapped
python shell_wrapped.py
```

That's it: it prints a short summary in the terminal, writes `shell-wrapped.html` and opens it in your browser.

![shell-wrapped terminal output](docs/screenshot.jpg)

## What it shows

- Total commands and your top 5
- The full command you typed most often
- Your top typos (`gti`, `sl`, `cd..`, `pythno` ...), found with a small known list plus edit distance against your top commands
- Longest streak of consecutive days and your latest night session (only if your history has timestamps)
- A one-line verdict based on the stats

## Supported shells

| Shell | File | Timestamps |
|---|---|---|
| bash | `~/.bash_history` | only with `HISTTIMEFORMAT` set |
| zsh | `~/.zsh_history` (or `$HISTFILE`) | with `EXTENDED_HISTORY` |
| fish | `~/.local/share/fish/fish_history` | yes |
| PowerShell | PSReadLine `ConsoleHost_history.txt` (Windows, Linux, macOS) | no |

All found histories are combined. Pick one with `--shell zsh`, or point at any file with `--shell bash --file path/to/history`.

## Privacy

- No network calls. The HTML card is a single file with inline CSS and no scripts.
- By default the card and terminal output show only command names, never arguments (`git …`, not `git commit -m "..."`). Pass `--full` to show full commands. Check the card before you share it.

## Options

```
--shell {bash,zsh,fish,powershell}   only read this shell (repeatable)
--file PATH                          read this history file (needs --shell)
--redact                             command names only (default)
--full                               show full commands with arguments
-o, --out PATH                       output file (default: shell-wrapped.html)
--no-open                            don't open the browser
```

## Limits

- PowerShell and plain bash history have no timestamps, so streak and night session are skipped for them.
- Typo detection is a heuristic. It can miss typos and occasionally flag a real command.
- zsh history with non-ASCII "metafied" bytes may show a few garbled characters.

## Tests

```
python -m unittest -v test_shell_wrapped
```

Requires Python 3.8+. No dependencies.

Built by Freetl Studio with Claude Code.

## License

MIT, see [LICENSE](LICENSE).
