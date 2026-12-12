#!/usr/bin/env python3
"""shell-wrapped: a "Wrapped"-style card for your local shell history.

Single file, Python 3 standard library only. Reads history files on this
machine, computes a few stats, writes a self-contained HTML card and opens it.
No network calls are made.
"""

import argparse
import html
import os
import pathlib
import re
import sys
import webbrowser
from collections import Counter
from datetime import datetime, timedelta

__version__ = "0.1.0"

SHELLS = ("bash", "zsh", "fish", "powershell")

# Typos that are common enough to always count, mapped to what was meant.
KNOWN_TYPOS = {
    "gti": "git", "gut": "git", "got": "git", "gi": "git", "igt": "git", "tig": "git",
    "sl": "ls", "sls": "ls", "lls": "ls",
    "cd..": "cd", "cd-": "cd",
    "pythno": "python", "pyhton": "python", "pytohn": "python", "ptyhon": "python",
    "pyton": "python", "pythn": "python",
    "dokcer": "docker", "docekr": "docker", "dcoker": "docker",
    "nmp": "npm", "npn": "npm", "mpn": "npm",
    "claer": "clear", "clera": "clear", "cler": "clear",
    "suod": "sudo", "sduo": "sudo",
    "grpe": "grep", "gerp": "grep",
    "mkdri": "mkdir", "mkidr": "mkdir",
    "exti": "exit", "eixt": "exit",
    "vim.": "vim", "ivm": "vim",
    "kubeclt": "kubectl", "kubctl": "kubectl",
}

# Short real commands that look like typos of each other (cp/cd, ps/ls ...).
REAL_COMMANDS = {
    "ls", "cd", "cp", "mv", "rm", "ps", "df", "du", "go", "gh", "sh", "vi", "nl",
    "tr", "wc", "ln", "id", "su", "dd", "bc", "ip", "at", "nc", "ss", "fg", "bg",
    "top", "git", "pip", "npm", "npx", "cat", "tar", "zip", "bat", "fzf", "jq",
    "make", "cmake", "node", "deno", "bun", "yarn", "pnpm", "code", "less", "more",
    "head", "tail", "find", "grep", "sed", "awk", "ssh", "scp", "vim", "nvim",
    "curl", "wget", "pwd", "env", "echo", "exit", "clear", "cls", "dir", "set",
    "man", "kill", "time", "test", "true", "sort", "uniq", "diff", "tee", "xargs",
    "python", "python3", "py", "pytest", "ruby", "rails", "cargo", "rustc", "java",
    "docker", "podman", "kubectl", "helm", "terraform", "brew", "apt", "yum",
    "dnf", "pacman", "sudo", "mkdir", "rmdir", "touch", "chmod", "chown", "open",
    "start", "explorer", "tmux", "screen", "htop", "btop", "history", "alias",
    "source", "export", "which", "where", "type", "ping", "nano", "emacs", "lsd",
    "exa", "eza", "rg", "fd", "z", "gs", "gp", "ga", "gc", "gd", "gl", "k",
}

ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


# ---------------------------------------------------------------- parsing ---

def parse_bash(text):
    """Plain lines; '#<epoch>' lines (HISTTIMEFORMAT) set the next timestamp."""
    entries, ts = [], None
    for line in text.splitlines():
        if line.startswith("#") and line[1:].strip().isdigit():
            ts = int(line[1:].strip())
            continue
        line = line.strip()
        if line:
            entries.append((ts, line))
            ts = None
    return entries


ZSH_EXT = re.compile(r"^: (\d+):\d+;(.*)$")


def parse_zsh(text):
    """Extended format ': <epoch>:<duration>;<cmd>', with '\\' continuations."""
    entries, cur_ts, cur = [], None, None
    for line in text.splitlines():
        m = ZSH_EXT.match(line)
        if m and cur is None:
            cur_ts, cur = int(m.group(1)), m.group(2)
        elif cur is not None:
            cur += "\n" + line
        else:
            cur_ts, cur = None, line
        if cur.endswith("\\"):
            cur = cur[:-1]
            continue
        cur = cur.strip()
        if cur:
            entries.append((cur_ts, cur))
        cur_ts, cur = None, None
    if cur and cur.strip():
        entries.append((cur_ts, cur.strip()))
    return entries


def parse_fish(text):
    """fish_history is YAML-like: '- cmd: ...' followed by '  when: <epoch>'."""
    entries = []
    for line in text.splitlines():
        if line.startswith("- cmd: "):
            cmd = line[7:].replace("\\n", "\n").replace("\\\\", "\\").strip()
            entries.append([None, cmd])
        elif line.startswith("  when: ") and entries:
            val = line[8:].strip()
            if val.isdigit():
                entries[-1][0] = int(val)
    return [tuple(e) for e in entries if e[1]]


def parse_powershell(text):
    """PSReadLine history: one command per line, '`' at end continues it."""
    entries, cur = [], None
    for line in text.splitlines():
        cur = line if cur is None else cur + "\n" + line
        if cur.endswith("`"):
            cur = cur[:-1]
            continue
        cur = cur.strip()
        if cur:
            entries.append((None, cur))
        cur = None
    if cur and cur.strip():
        entries.append((None, cur.strip()))
    return entries


PARSERS = {
    "bash": parse_bash,
    "zsh": parse_zsh,
    "fish": parse_fish,
    "powershell": parse_powershell,
}


def default_paths():
    """Candidate history files per shell for this machine."""
    home = os.path.expanduser("~")
    paths = {
        "bash": [os.path.join(home, ".bash_history")],
        "zsh": [os.environ.get("HISTFILE") or "", os.path.join(home, ".zsh_history"),
                os.path.join(home, ".zhistory")],
        "fish": [os.path.join(os.environ.get("XDG_DATA_HOME")
                              or os.path.join(home, ".local", "share"),
                              "fish", "fish_history")],
        "powershell": [],
    }
    appdata = os.environ.get("APPDATA")
    if appdata:
        paths["powershell"].append(os.path.join(
            appdata, "Microsoft", "Windows", "PowerShell", "PSReadLine",
            "ConsoleHost_history.txt"))
    paths["powershell"].append(os.path.join(
        home, ".local", "share", "powershell", "PSReadLine", "ConsoleHost_history.txt"))
    # HISTFILE usually points at zsh; drop it when it is really bash history.
    paths["zsh"] = [p for p in paths["zsh"] if p and not p.endswith(".bash_history")]
    return paths


def read_text(path):
    with open(path, "rb") as f:
        data = f.read()
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    return data.decode("utf-8", errors="replace")


def load_history(shells=None, files=None):
    """Return (entries, sources). entries are (timestamp_or_None, command)."""
    entries, sources = [], []
    if files:
        for shell, path in files:
            entries += PARSERS[shell](read_text(path))
            sources.append((shell, path))
        return entries, sources
    for shell, candidates in default_paths().items():
        if shells and shell not in shells:
            continue
        for path in candidates:
            if os.path.isfile(path):
                entries += PARSERS[shell](read_text(path))
                sources.append((shell, path))
                break
    return entries, sources


# ------------------------------------------------------------------ stats ---

def command_name(cmd):
    """First word of a command, skipping 'VAR=value' prefixes."""
    for tok in cmd.split():
        if not ENV_ASSIGN.match(tok):
            return tok.lower()
    return cmd.strip().lower()


def redact(cmd):
    """Keep only the command name."""
    name = command_name(cmd)
    return name if name == cmd.strip().lower() else name + " …"


def osa_distance(a, b):
    """Optimal string alignment distance (Levenshtein plus transpositions)."""
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return 2
    prev2, prev = None, list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if (i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]):
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[lb]


def is_transposition(a, b):
    if len(a) != len(b) or a == b:
        return False
    diff = [i for i in range(len(a)) if a[i] != b[i]]
    return (len(diff) == 2 and diff[1] == diff[0] + 1
            and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])


def find_typos(names, top_n=20):
    """Return [(typo, meant, count)] sorted by count."""
    top = [n for n, _ in names.most_common(top_n)]
    found = {}
    for name, count in names.items():
        if name in KNOWN_TYPOS:
            found[name] = (KNOWN_TYPOS[name], count)
            continue
        if name in REAL_COMMANDS or not name.isascii() or not name.replace("-", "").isalnum():
            continue
        for target in top:
            if target == name or names[target] < count * 5:
                continue
            # Short names collide too easily; only trust swapped letters there.
            if len(name) < 4 and not is_transposition(name, target):
                continue
            if osa_distance(name, target) == 1:
                found[name] = (target, count)
                break
    return sorted(((t, m, c) for t, (m, c) in found.items()), key=lambda x: -x[2])


def longest_streak(days):
    """Longest run of consecutive calendar days. days: iterable of date."""
    best, run, last = 0, 0, None
    for d in sorted(set(days)):
        run = run + 1 if last is not None and d - last == timedelta(days=1) else 1
        best = max(best, run)
        last = d
    return best


def latest_night(stamps):
    """The command typed latest into the night (00:00-04:59 local)."""
    best = None
    for ts in stamps:
        dt = datetime.fromtimestamp(ts)
        if dt.hour < 5:
            key = (dt.hour, dt.minute, dt.second)
            if best is None or key > best[0]:
                best = (key, dt)
    return best[1] if best else None


def verdict(s):
    """One funny line, picked from the stats."""
    top = s["top"][0][0] if s["top"] else ""
    typo_count = sum(c for _, _, c in s["typos"])
    night = s["night"]
    if s["total"] < 50:
        return "Barely touched the terminal. Mouse loyalist detected."
    if night is not None and night.hour >= 3:
        return "Still typing at %s. The bugs are scared of you." % night.strftime("%H:%M")
    if typo_count and typo_count / s["total"] > 0.02:
        return "Your fingers type faster than your brain can spell."
    if top == "git":
        return "Git is your love language. Commit issues are not."
    if top in ("ls", "dir", "ll", "la", "eza", "exa", "lsd"):
        return "You list files like they might have moved since last time."
    if top == "cd":
        return "Always on the move. Never quite where you need to be."
    if top in ("clear", "cls"):
        return "You clear the screen like it owes you money."
    if top in ("python", "python3", "py", "pytest"):
        return "Half developer, half snake charmer."
    if top in ("docker", "podman", "kubectl"):
        return "It works on your machine. And in 14 containers."
    if top in ("vim", "nvim", "vi"):
        return "You know how to exit vim. You just choose not to."
    if top in ("npm", "npx", "yarn", "pnpm", "bun"):
        return "Your node_modules folder has its own weather system."
    if (s["streak"] or 0) >= 30:
        return "%d days in a row. The terminal is your home now." % s["streak"]
    return "A shell with a person attached. Respect."


def compute_stats(entries, full=False):
    names = Counter()
    fulls = Counter()
    stamps = []
    shown = {}  # lowercase name -> spelling as first typed, for display
    for ts, cmd in entries:
        name = command_name(cmd)
        names[name] += 1
        if name not in shown:
            shown[name] = next((t for t in cmd.split() if not ENV_ASSIGN.match(t)), name)
        fulls[cmd] += 1
        if ts:
            stamps.append(ts)
    top = names.most_common(5)
    s = {
        "total": len(entries),
        "unique": len(names),
        "top": top,
        "top_display": [(shown[n], c) for n, c in top],
        "typos": find_typos(names)[:3],
        "streak": longest_streak(datetime.fromtimestamp(t).date() for t in stamps)
        if stamps else None,
        "night": latest_night(stamps) if stamps else None,
        "has_time": bool(stamps),
    }
    if fulls:
        cmd, count = fulls.most_common(1)[0]
        s["most_typed"] = (cmd if full else redact(cmd), count)
    else:
        s["most_typed"] = None
    s["verdict"] = verdict(s)
    return s


# ----------------------------------------------------------------- output ---

def text_report(s, sources):
    lines = ["", "  SHELL WRAPPED", "  " + "-" * 34]
    lines.append("  Total commands:   {:,}".format(s["total"]))
    lines.append("  Top commands:")
    for i, (name, count) in enumerate(s["top"], 1):
        lines.append("    {}. {:<18} {:>7,}".format(i, name, count))
    if s["most_typed"]:
        lines.append("  Most-typed:       {} ({:,}x)".format(*s["most_typed"]))
    if s["typos"]:
        lines.append("  Top typos:        " + ", ".join(
            "{} -> {} ({}x)".format(t, m, c) for t, m, c in s["typos"]))
    else:
        lines.append("  Top typos:        none found. Suspicious.")
    if s["has_time"]:
        lines.append("  Longest streak:   {} day{}".format(
            s["streak"], "" if s["streak"] == 1 else "s"))
        lines.append("  Latest night:     " + (
            s["night"].strftime("%H:%M on %b %d, %Y") if s["night"] else "none, you sleep"))
    else:
        lines.append("  Streak / night:   no timestamps in this history")
    lines.append("")
    lines.append('  "{}"'.format(s["verdict"]))
    lines.append("")
    lines.append("  Read from: " + ", ".join(shell for shell, _ in sources))
    return "\n".join(lines)


CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100%;background:#09080d}
body{display:grid;place-items:center;padding:16px;color:#f5f2ec;
font-family:"Segoe UI Variable Display","Segoe UI",system-ui,-apple-system,Helvetica,Arial,sans-serif}
.card{container-type:inline-size;position:relative;overflow:hidden;aspect-ratio:16/9;
width:min(1200px,calc(100vw - 32px),calc((100vh - 32px) * 16 / 9));
border-radius:2.4cqw;background:#121019;box-shadow:0 30px 80px rgba(0,0,0,.55);
outline:1px solid rgba(255,255,255,.07);outline-offset:-1px}
.glow{position:absolute;inset:0;pointer-events:none;
background:radial-gradient(60% 80% at 100% 0%,rgba(255,94,58,.42),transparent 60%),
radial-gradient(55% 75% at 0% 100%,rgba(64,105,255,.38),transparent 60%)}
.in{position:relative;height:100%;padding:3.6cqw 4.2cqw 3cqw;display:grid;
grid-template-columns:1.05fr 1fr;grid-template-rows:auto 1fr auto;column-gap:3.6cqw;row-gap:2.6cqw}
.mono{font-family:ui-monospace,"Cascadia Mono",Consolas,Menlo,monospace}
.head{grid-column:1/-1;display:flex;justify-content:space-between;align-items:flex-end}
.kicker{font-size:1.3cqw;color:#ffab94;margin-bottom:.8cqw}
h1{font-size:5.4cqw;line-height:.95;font-weight:900;letter-spacing:-.035em}
h1 span{color:#ff7a59}
.total{text-align:right}
.total b{display:block;font-size:6.4cqw;line-height:.9;font-weight:900;letter-spacing:-.03em}
.total small{font-size:1.45cqw;color:#bdb6c8}
.label{font-size:1.05cqw;letter-spacing:.06em;text-transform:uppercase;color:#9a93a8;margin-bottom:1.2cqw}
.bars{display:flex;flex-direction:column;gap:1.25cqw}
.row .t{display:flex;align-items:baseline;gap:1cqw;font-size:1.85cqw;font-weight:700;margin-bottom:.45cqw}
.row .i{color:#ff7a59;font-size:1.3cqw;width:1.4cqw}
.row .n{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.row .c{font-size:1.35cqw;color:#bdb6c8;font-weight:600}
.track{height:.75cqw;border-radius:1cqw;background:rgba(255,255,255,.07);margin-left:2.4cqw}
.fill{height:100%;border-radius:1cqw;background:linear-gradient(90deg,#ff5a36,#ff9a6b)}
.row:not(:first-child) .fill{background:linear-gradient(90deg,#5b7cff,#8fa6ff)}
.tiles{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1fr 1fr;gap:1.3cqw}
.tile{border-radius:1.5cqw;padding:1.5cqw 1.7cqw;background:rgba(255,255,255,.045);
border:1px solid rgba(255,255,255,.08);display:flex;flex-direction:column;justify-content:space-between;min-width:0}
.tile .label{margin:0}
.tile .v{font-size:2.6cqw;font-weight:800;line-height:1.05;letter-spacing:-.02em;
overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tile .v.sm{font-size:1.8cqw;white-space:normal}
.tile .s{font-size:1.15cqw;color:#9a93a8;margin-top:.3cqw}
.foot{grid-column:1/-1;display:flex;justify-content:space-between;align-items:flex-end;gap:3cqw;
border-top:2px solid rgba(255,122,89,.55);padding-top:1.8cqw}
.verdict{font-size:2.3cqw;font-weight:800;line-height:1.15;letter-spacing:-.01em}
.brand{font-size:1.05cqw;color:#8a8398;white-space:nowrap;text-align:right;line-height:1.5}
"""


def _tiles(s):
    """Four (label, value, sub, small) tiles; fall back to count stats without timestamps."""
    e = html.escape
    tiles = []
    if s["most_typed"]:
        cmd, n = s["most_typed"]
        tiles.append(("Most-typed", '<span class="mono">%s</span>' % e(cmd), "%sx" % format(n, ","),
                      len(cmd) > 14))
    if s["typos"]:
        t, m, c = s["typos"][0]
        more = len(s["typos"]) - 1
        tiles.append(("Top typo", '<span class="mono">%s &rarr; %s</span>' % (e(t), e(m)),
                      "%dx" % c + (" &middot; +%d more" % more if more else ""), False))
    else:
        tiles.append(("Typos", "None", "suspiciously clean", False))
    if s["has_time"]:
        tiles.append(("Longest streak", "%d day%s" % (s["streak"], "" if s["streak"] == 1 else "s"),
                      "in a row", False))
        n = s["night"]
        tiles.append(("Latest night", n.strftime("%H:%M") if n else "None",
                      e(n.strftime("%b %d, %Y")) if n else "you sleep. nice.", False))
    else:
        tiles.append(("Different tools", format(s["unique"], ","), "commands you reached for", False))
        share = round(100 * s["top"][0][1] / s["total"]) if s["top"] else 0
        tiles.append(("#1 share", "%d%%" % share,
                      "of everything was <span class=\"mono\">%s</span>" % e(s["top_display"][0][0])
                      if s["top"] else "", False))
    return tiles[:4]


def html_card(s):
    e = html.escape
    peak = s["top"][0][1] if s["top"] else 1
    rows = "".join(
        '<div class="row"><div class="t"><span class="i mono">{i}</span>'
        '<span class="n mono">{n}</span><span class="c">{c:,}</span></div>'
        '<div class="track"><div class="fill" style="width:{w:.1f}%"></div></div></div>'
        .format(i=i, n=e(name), c=count, w=max(4.0, 100.0 * count / peak))
        for i, (name, count) in enumerate(s["top_display"], 1))
    tiles = "".join(
        '<div class="tile"><div class="label">{}</div><div><div class="v{}">{}</div>'
        '<div class="s">{}</div></div></div>'.format(e(label), " sm" if small else "", value, sub)
        for label, value, sub, small in _tiles(s))
    return """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Shell Wrapped</title><style>{css}</style></head>
<body><main class="card"><div class="glow"></div><div class="in">
<header class="head"><div><div class="kicker mono">$ shell-wrapped</div>
<h1>Your terminal,<br><span>wrapped.</span></h1></div>
<div class="total"><b>{total:,}</b><small>commands &middot; {unique:,} tools</small></div></header>
<section><div class="label">Top 5 commands</div><div class="bars">{rows}</div></section>
<section class="tiles">{tiles}</section>
<footer class="foot"><div class="verdict">&ldquo;{verdict}&rdquo;</div>
<div class="brand mono">made locally<br>nothing uploaded</div></footer>
</div></main></body></html>
""".format(css=CSS, total=s["total"], unique=s["unique"], rows=rows,
           tiles=tiles, verdict=e(s["verdict"]))


# -------------------------------------------------------------------- cli ---

def main(argv=None):
    p = argparse.ArgumentParser(
        prog="shell_wrapped.py",
        description="Turn your local shell history into a shareable 'Wrapped' card. "
                    "Nothing leaves your machine.")
    p.add_argument("--shell", choices=SHELLS, action="append",
                   help="only read this shell's history (repeatable)")
    p.add_argument("--file", metavar="PATH",
                   help="read this history file instead (use with --shell)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--redact", action="store_true", default=True,
                   help="show only command names, no arguments (default)")
    g.add_argument("--full", action="store_true",
                   help="show full commands with arguments")
    p.add_argument("-o", "--out", default="shell-wrapped.html",
                   help="output HTML path (default: shell-wrapped.html)")
    p.add_argument("--no-open", action="store_true", help="don't open the browser")
    p.add_argument("--version", action="version", version="%(prog)s " + __version__)
    a = p.parse_args(argv)

    if a.file:
        if not a.shell or len(a.shell) != 1:
            p.error("--file needs exactly one --shell to know the format")
        if not os.path.isfile(a.file):
            p.error("file not found: " + a.file)
        entries, sources = load_history(files=[(a.shell[0], a.file)])
    else:
        entries, sources = load_history(shells=a.shell)

    if not entries:
        print("No shell history found. Looked for bash, zsh, fish and PowerShell "
              "history files.\nPoint at one with: --shell bash --file PATH", file=sys.stderr)
        return 1

    s = compute_stats(entries, full=a.full)
    print(text_report(s, sources))
    out = os.path.abspath(a.out)
    with open(out, "w", encoding="utf-8") as f:
        f.write(html_card(s))
    print("\n  Card saved to " + out + "\n")
    if not a.no_open:
        webbrowser.open(pathlib.Path(out).as_uri())
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass
    sys.exit(main())
