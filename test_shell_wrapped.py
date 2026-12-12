"""Tests for shell_wrapped.py. Run: python -m unittest -v test_shell_wrapped"""

import os
import tempfile
import time
import unittest
from datetime import date, datetime

import shell_wrapped as sw

# Made-up sample histories, one per shell format.
BASH = """git status
#1700000000
gti status
ls -la
sl
cd ..
"""

ZSH = """: 1700000000:0;git commit -m "first"
: 1700086400:0;docker ps
: 1700172800:0;echo one \\
two
: 1700259200:0;pythno app.py
"""

FISH = """- cmd: git push
  when: 1700000000
- cmd: ls
  when: 1700003600
  paths:
    - foo
- cmd: echo a\\nb
  when: 1700007200
"""

POWERSHELL = """Get-ChildItem
git status
Write-Host `
  "hello"
cd..
"""


class ParserTests(unittest.TestCase):
    def test_bash(self):
        e = sw.parse_bash(BASH)
        self.assertEqual([c for _, c in e], ["git status", "gti status", "ls -la", "sl", "cd .."])
        self.assertEqual(e[1][0], 1700000000)
        self.assertIsNone(e[0][0])

    def test_zsh_extended_and_multiline(self):
        e = sw.parse_zsh(ZSH)
        self.assertEqual(len(e), 4)
        self.assertEqual(e[0], (1700000000, 'git commit -m "first"'))
        self.assertEqual(e[2][1], "echo one \ntwo")

    def test_fish(self):
        e = sw.parse_fish(FISH)
        self.assertEqual(e[0], (1700000000, "git push"))
        self.assertEqual(e[2][1], "echo a\nb")
        self.assertEqual(len(e), 3)

    def test_powershell(self):
        e = sw.parse_powershell(POWERSHELL)
        self.assertEqual(len(e), 4)
        self.assertEqual(e[2][1], 'Write-Host \n  "hello"')
        self.assertEqual(e[3][1], "cd..")


class StatsTests(unittest.TestCase):
    def test_command_name_skips_env(self):
        self.assertEqual(sw.command_name("FOO=1 BAR=2 make test"), "make")

    def test_redact(self):
        self.assertEqual(sw.redact("git commit -m secret"), "git …")
        self.assertEqual(sw.redact("ls"), "ls")

    def test_typos(self):
        names = sw.Counter({"git": 100, "ls": 50, "gti": 3, "sl": 2, "cd..": 1,
                            "cp": 10, "pythno": 1, "python": 30, "dockr": 1, "docker": 20})
        typos = {t: m for t, m, _ in sw.find_typos(names)}
        self.assertEqual(typos["gti"], "git")
        self.assertEqual(typos["sl"], "ls")
        self.assertEqual(typos["cd.."], "cd")
        self.assertEqual(typos["pythno"], "python")
        self.assertEqual(typos["dockr"], "docker")
        self.assertNotIn("cp", typos)

    def test_streak(self):
        days = [date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3),
                date(2026, 1, 5), date(2026, 1, 6)]
        self.assertEqual(sw.longest_streak(days), 3)

    def test_latest_night(self):
        base = datetime(2026, 3, 1, 1, 15).timestamp()
        late = datetime(2026, 3, 2, 3, 40).timestamp()
        day = datetime(2026, 3, 2, 14, 0).timestamp()
        self.assertEqual(sw.latest_night([base, late, day]).hour, 3)

    def test_card_is_redacted_and_offline(self):
        entries = [(None, "curl -H 'token: abc123' example.org")] * 60
        s = sw.compute_stats(entries)
        page = sw.html_card(s)
        self.assertNotIn("abc123", page)
        self.assertNotIn("http", page.lower().replace("http-equiv", ""))
        self.assertNotIn("<script", page)
        full = sw.html_card(sw.compute_stats(entries, full=True))
        self.assertIn("abc123", full)

    def test_html_escapes(self):
        s = sw.compute_stats([(None, "<b>x</b>")] * 60, full=True)
        self.assertIn("&lt;b&gt;", sw.html_card(s))

    def test_cli_with_file(self):
        with tempfile.TemporaryDirectory() as d:
            hist = os.path.join(d, "h")
            with open(hist, "w", encoding="utf-8") as f:
                f.write(ZSH)
            out = os.path.join(d, "card.html")
            code = sw.main(["--shell", "zsh", "--file", hist, "-o", out, "--no-open"])
            self.assertEqual(code, 0)
            self.assertTrue(os.path.getsize(out) > 1000)

    def test_100k_lines_under_3_seconds(self):
        cmds = ["git status", "ls -la", "cd src", "python app.py", "gti push",
                "docker ps", "npm run build", "vim notes.txt", "clear", "sl"]
        start_ts = 1700000000
        text = "".join(": %d:0;%s %d\n" % (start_ts + i * 60, cmds[i % 10], i)
                       for i in range(100000))
        t0 = time.perf_counter()
        s = sw.compute_stats(sw.parse_zsh(text))
        sw.html_card(s)
        elapsed = time.perf_counter() - t0
        self.assertEqual(s["total"], 100000)
        self.assertLess(elapsed, 3.0)


if __name__ == "__main__":
    unittest.main()
