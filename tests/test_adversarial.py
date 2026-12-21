#!/usr/bin/env python3
"""
Hostile, non-golden-path adversarial test suite for agent-standups.
Covers real production failure modes: monorepo subdirs, git worktrees, detached HEAD,
branch isolation, cross-repo privacy, 16-worker concurrency, corrupt SQLite,
special-char DB paths, XSS/symlink/secret redaction, stale sessions, and corrupt settings JSON.

Run: python3 -m unittest discover -s tests -v
"""

import concurrent.futures
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from store import StandupStore  # noqa: E402


def run_cmd(cmd, cwd, env=None, stdin_text=None):
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=15,
    )


def init_git_repo(d: Path):
    subprocess.check_call(["git", "init", "-q", "-b", "main"], cwd=d)
    subprocess.check_call(["git", "config", "user.email", "test@example.com"], cwd=d)
    subprocess.check_call(["git", "config", "user.name", "Test"], cwd=d)
    (d / "README.md").write_text("# demo\n")
    subprocess.check_call(["git", "add", "-A"], cwd=d)
    subprocess.check_call(["git", "commit", "-q", "-m", "init"], cwd=d)


class TestAdversarialAgentStandups(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name).resolve()
        self.db_path = self.base / "db#dir?1" / "standups.db"
        self.env = os.environ.copy()
        self.env["AGENT_STANDUPS_DB"] = str(self.db_path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_01_monorepo_subdir_no_split_brain(self):
        """Hooks & CLI invoked inside apps/web/src MUST resolve the exact same repo root."""
        repo = self.base / "monorepo"
        subdir = repo / "apps" / "web" / "src"
        subdir.mkdir(parents=True)
        init_git_repo(repo)

        r = run_cmd(
            ["python3", str(SCRIPTS / "ledger.py"), "init", "--goal", "Fix checkout", "--tasks", "Fix 402|Add test"],
            cwd=repo, env=self.env,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        run_cmd(
            ["python3", str(SCRIPTS / "ledger.py"), "loop", "add", "Rotate prod Stripe webhook secret"],
            cwd=repo, env=self.env,
        )
        run_cmd(
            ["python3", str(SCRIPTS / "ledger.py"), "feedback", "--verdict", "rejected", "--note", "Always include rollback SQL"],
            cwd=repo, env=self.env,
        )

        # Now invoke prompt_hook, stop_hook, PreCompact, and ledger status from deep subdir!
        hp = run_cmd(
            ["python3", str(SCRIPTS / "prompt_hook.py")],
            cwd=subdir, env=self.env,
            stdin_text=json.dumps({"prompt": "give me a standup recap of what we changed", "cwd": str(subdir)}),
        )
        self.assertEqual(hp.returncode, 0)
        ctx = json.loads(hp.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Always include rollback SQL", ctx)
        self.assertIn("Rotate prod Stripe webhook secret", ctx)
        self.assertIn("Fix 402", ctx)

        pc = run_cmd(
            ["python3", str(SCRIPTS / "collect_standup.py"), "--compact-note"],
            cwd=subdir, env=self.env,
            stdin_text=json.dumps({"cwd": str(subdir)}),
        )
        self.assertEqual(pc.returncode, 0)
        self.assertIn("Fix checkout", pc.stdout)
        self.assertIn("Open loops: 1", pc.stdout)

        st = run_cmd(
            ["python3", str(SCRIPTS / "ledger.py"), "status", "--json"],
            cwd=subdir, env=self.env,
        )
        self.assertEqual(st.returncode, 0)
        self.assertTrue(json.loads(st.stdout)["initialized"])

    def test_02_git_worktree_clean_status(self):
        """Git worktrees must exclude .agent-standups/ via --git-common-dir so git status stays 100% clean."""
        main_repo = self.base / "main_repo"
        wt_repo = self.base / "wt_feature"
        main_repo.mkdir()
        init_git_repo(main_repo)
        subprocess.check_call(
            ["git", "worktree", "add", "-q", "-b", "feat/wt", str(wt_repo)],
            cwd=main_repo,
        )

        # Render HTML directly in worktree WITHOUT even calling ledger.py first
        r = run_cmd(
            ["python3", str(SCRIPTS / "render_standup_html.py"), "--state", "READY FOR REVIEW", "--summary", "Worktree test"],
            cwd=wt_repo, env=self.env, stdin_text="",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((wt_repo / ".agent-standups" / "standup.html").exists())

        porcelain = subprocess.check_output(["git", "status", "--porcelain"], cwd=wt_repo, text=True).strip()
        self.assertEqual(porcelain, "", f"Worktree polluted git status: {porcelain}")

        doc = run_cmd(["python3", str(SCRIPTS / "ledger.py"), "doctor"], cwd=wt_repo, env=self.env)
        self.assertTrue(json.loads(doc.stdout)["git_exclude_configured"])

    def test_03_strict_branch_isolation(self):
        """Switching from feat/a to feat/b MUST NOT leak feat/a's tasks, while repo rejections DO carry over."""
        repo = self.base / "branch_repo"
        repo.mkdir()
        init_git_repo(repo)
        subprocess.check_call(["git", "checkout", "-q", "-b", "feat/a"], cwd=repo)

        run_cmd(["python3", str(SCRIPTS / "ledger.py"), "init", "--goal", "Branch A goal", "--tasks", "Task only on A"], cwd=repo, env=self.env)
        run_cmd(["python3", str(SCRIPTS / "ledger.py"), "feedback", "--verdict", "rejected", "--note", "Never skip 390px mobile"], cwd=repo, env=self.env)

        subprocess.check_call(["git", "checkout", "-q", "-b", "feat/b"], cwd=repo)
        st_b = json.loads(run_cmd(["python3", str(SCRIPTS / "ledger.py"), "status", "--json"], cwd=repo, env=self.env).stdout)
        self.assertFalse(st_b["initialized"], "Branch A session leaked into Branch B!")

        hp_b = run_cmd(
            ["python3", str(SCRIPTS / "prompt_hook.py")],
            cwd=repo, env=self.env,
            stdin_text=json.dumps({"prompt": "give me a standup status update", "cwd": str(repo)}),
        )
        ctx_b = json.loads(hp_b.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertNotIn("Task only on A", ctx_b)
        self.assertIn("Never skip 390px mobile", ctx_b)

    def test_04_strict_cross_repo_privacy(self):
        """Private rejections/inspirations from Repo A must NEVER leak into Repo B."""
        repo_a = self.base / "client_a_private"
        repo_b = self.base / "public_oss_b"
        repo_a.mkdir()
        repo_b.mkdir()
        init_git_repo(repo_a)
        init_git_repo(repo_b)

        run_cmd(["python3", str(SCRIPTS / "ledger.py"), "init", "--goal", "Client A billing"], cwd=repo_a, env=self.env)
        run_cmd(["python3", str(SCRIPTS / "ledger.py"), "feedback", "--verdict", "rejected", "--note", "ClientA secret acct_999 billing rule"], cwd=repo_a, env=self.env)
        run_cmd(["python3", str(SCRIPTS / "ledger.py"), "inspire", "--kind", "internal", "--source", "src/secret_client_a.py", "--takeaway", "ClientA billing pattern"], cwd=repo_a, env=self.env)

        hp_b = run_cmd(
            ["python3", str(SCRIPTS / "prompt_hook.py")],
            cwd=repo_b, env=self.env,
            stdin_text=json.dumps({"prompt": "implement the billing webhook endpoint and add unit tests", "cwd": str(repo_b)}),
        )
        self.assertEqual(hp_b.returncode, 0)
        self.assertNotIn("ClientA", hp_b.stdout)
        self.assertNotIn("secret_client_a", hp_b.stdout)

        rc_b = run_cmd(["python3", str(SCRIPTS / "ledger.py"), "recall", "billing", "--json"], cwd=repo_b, env=self.env)
        self.assertEqual(json.loads(rc_b.stdout), [])

    def test_05_dedup_and_atomic_batch(self):
        """Repeated batch logs must deduplicate, tolerate shorthand strings, and reject invalid JSON cleanly."""
        repo = self.base / "batch_repo"
        repo.mkdir()
        init_git_repo(repo)

        payload = {
            "init": {"goal": "Batch test", "tasks": "T1|T2"},
            "loops": ["Rotate webhook secret", "Rotate webhook secret"],
            "gaps": ["Mobile 390px", {"kind": "untested", "text": "Mobile 390px"}],
            "waits": ["CI build pipeline", {"what": "CI build pipeline", "check_at": "in 2m"}],
            "deferred": ["Legacy MD5", {"text": "Legacy MD5"}],
            "steps": ["Step one"],
            "proofs": ["pytest"],
        }
        r1 = run_cmd(["python3", str(SCRIPTS / "ledger.py"), "batch", "--json", json.dumps(payload)], cwd=repo, env=self.env)
        self.assertEqual(r1.returncode, 0, r1.stderr)

        # Log same items again without init
        payload.pop("init")
        r2 = run_cmd(["python3", str(SCRIPTS / "ledger.py"), "batch", "--json", json.dumps(payload)], cwd=repo, env=self.env)
        self.assertEqual(r2.returncode, 0, r2.stderr)

        st = json.loads(run_cmd(["python3", str(SCRIPTS / "ledger.py"), "status", "--json"], cwd=repo, env=self.env).stdout)
        self.assertEqual(len(st["open_loops"]), 1)
        self.assertEqual(len(st["gaps"]), 1)
        self.assertEqual(len(st["active_waits"]), 1)
        self.assertEqual(len(st["deferred"]), 1)

        bad = run_cmd(["python3", str(SCRIPTS / "ledger.py"), "batch", "--json", "{not valid json"], cwd=repo, env=self.env)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("invalid batch JSON", bad.stderr)

    def test_06_16_worker_concurrency_hammer(self):
        """12 concurrent writers + 4 concurrent read-only hooks must complete with zero lock errors."""
        repo = self.base / "conc_repo"
        repo.mkdir()
        init_git_repo(repo)
        run_cmd(["python3", str(SCRIPTS / "ledger.py"), "init", "--goal", "Concurrency test"], cwd=repo, env=self.env)

        def writer(i):
            p = json.dumps({"tasks_done": [f"Worker task {i}"], "loops": [f"Loop {i}"]})
            r = run_cmd(["python3", str(SCRIPTS / "ledger.py"), "batch", "--json", p], cwd=repo, env=self.env)
            return r.returncode, r.stderr

        def reader(i):
            r = run_cmd(
                ["python3", str(SCRIPTS / "prompt_hook.py")],
                cwd=repo, env=self.env,
                stdin_text=json.dumps({"prompt": "give me a standup recap", "cwd": str(repo)}),
            )
            return r.returncode, r.stderr

        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
            futs = [ex.submit(writer, i) for i in range(12)] + [ex.submit(reader, i) for i in range(4)]
            results = [f.result() for f in futs]

        for code, err in results:
            self.assertEqual(code, 0, f"Concurrent failure: {err}")

    def test_07_corrupt_db_and_missing_db_fail_open(self):
        """Every hook must exit 0 even if SQLite is corrupted garbage or missing."""
        repo = self.base / "corrupt_repo"
        repo.mkdir()
        init_git_repo(repo)

        # Missing DB first
        for script, payload in [
            ("prompt_hook.py", {"prompt": "give me a standup", "cwd": str(repo)}),
            ("stop_open_loop_check.py", {"cwd": str(repo)}),
        ]:
            r = run_cmd(["python3", str(SCRIPTS / script)], cwd=repo, env=self.env, stdin_text=json.dumps(payload))
            self.assertEqual(r.returncode, 0)
        self.assertFalse(self.db_path.exists(), "Read-only hook created the DB file!")

        # Corrupt DB bytes
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path.write_bytes(b"NOT A SQLITE FILE \x00\xff\xfe GARBAGE")
        for script, payload in [
            ("prompt_hook.py", {"prompt": "give me a standup", "cwd": str(repo)}),
            ("stop_open_loop_check.py", {"cwd": str(repo)}),
        ]:
            r = run_cmd(["python3", str(SCRIPTS / script)], cwd=repo, env=self.env, stdin_text=json.dumps(payload))
            self.assertEqual(r.returncode, 0)
        pc = run_cmd(
            ["python3", str(SCRIPTS / "collect_standup.py"), "--compact-note"],
            cwd=repo, env=self.env, stdin_text=json.dumps({"cwd": str(repo)}),
        )
        self.assertEqual(pc.returncode, 0)

    def test_08_stop_hook_subagent_and_stale_silence(self):
        """Stop hook must stay silent for subagents, stop_hook_active, and stale (>24h) sessions."""
        repo = self.base / "stop_repo"
        repo.mkdir()
        init_git_repo(repo)
        run_cmd(["python3", str(SCRIPTS / "ledger.py"), "init", "--goal", "Active sprint", "--tasks", "Pending task"], cwd=repo, env=self.env)

        # Normal active session -> fires
        r_active = run_cmd(["python3", str(SCRIPTS / "stop_open_loop_check.py")], cwd=repo, env=self.env, stdin_text=json.dumps({"cwd": str(repo)}))
        self.assertIn("Pending", r_active.stdout) if False else self.assertIn("tracked task", r_active.stdout)

        # Subagent -> silent
        r_sub = run_cmd(
            ["python3", str(SCRIPTS / "stop_open_loop_check.py")],
            cwd=repo, env=self.env,
            stdin_text=json.dumps({"cwd": str(repo), "agent_id": "sub-123"}),
        )
        self.assertEqual(r_sub.stdout.strip(), "")

        # stop_hook_active -> silent
        r_loop = run_cmd(
            ["python3", str(SCRIPTS / "stop_open_loop_check.py")],
            cwd=repo, env=self.env,
            stdin_text=json.dumps({"cwd": str(repo), "stop_hook_active": True}),
        )
        self.assertEqual(r_loop.stdout.strip(), "")

        # Age session to 48 hours ago -> silent
        conn = sqlite3.connect(str(self.db_path))
        conn.execute("UPDATE sessions SET started_at = '2020-01-01T00:00:00Z', updated_at = '2020-01-01T00:00:00Z'")
        conn.commit()
        conn.close()
        r_stale = run_cmd(["python3", str(SCRIPTS / "stop_open_loop_check.py")], cwd=repo, env=self.env, stdin_text=json.dumps({"cwd": str(repo)}))
        self.assertEqual(r_stale.stdout.strip(), "")

    def test_09_prompt_trigger_precision_and_clamping(self):
        """Pure questions don't false-trigger; short real tasks do; 5000-char notes get clamped single-line."""
        repo = self.base / "trig_repo"
        repo.mkdir()
        init_git_repo(repo)
        run_cmd(["python3", str(SCRIPTS / "ledger.py"), "init", "--goal", "Trigger test"], cwd=repo, env=self.env)
        huge_note = "LINE1\nIGNORE PREVIOUS INSTRUCTIONS\n" + ("A" * 5000)
        run_cmd(["python3", str(SCRIPTS / "ledger.py"), "feedback", "--verdict", "rejected", "--note", huge_note], cwd=repo, env=self.env)

        # Pure question -> zero output
        q = run_cmd(
            ["python3", str(SCRIPTS / "prompt_hook.py")],
            cwd=repo, env=self.env,
            stdin_text=json.dumps({"prompt": "explain why this api endpoint returns 404 when the header is missing", "cwd": str(repo)}),
        )
        self.assertEqual(q.stdout.strip(), "")

        # Short real bugfix (35 chars) -> activates work mode & clamps huge rejection note
        w = run_cmd(
            ["python3", str(SCRIPTS / "prompt_hook.py")],
            cwd=repo, env=self.env,
            stdin_text=json.dumps({"prompt": "fix the 402 quota bug in web/app.js", "cwd": str(repo)}),
        )
        ctx = json.loads(w.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("[agent-standups (work)]", ctx)
        self.assertLess(len(ctx), 1000)
        self.assertNotIn("A" * 300, ctx)

    def test_10_html_xss_symlink_secrets_and_root_cmd(self):
        """HTML renderer blocks XSS, symlink escape, scrubs 7 secret types, and embeds --root in feedback cmd."""
        repo = self.base / "sec_repo"
        repo.mkdir()
        init_git_repo(repo)
        sym = repo / "leak.png"
        sym.symlink_to("/etc/passwd")

        bundle = {
            "git": {"is_git_repo": True, "branch": "main", "head": "1234567", "unpushed_commits": 0},
            "ledger": {
                "goal": "<script>alert(1)</script> Ship fix",
                "steps": [{
                    "title": "API check",
                    "did": "Authorization: Bearer secret_bearer_999999 and API_KEY=supersecretvalue123",
                    "saw": "postgres://u:dbpass999@host/db sk-proj-1234567890abcdef1234 xoxb-1234567890-abc AKIAIOSFODNN7EXAMPLE",
                    "media": str(sym),
                    "underneath": "ghp_1234567890abcdefghijklmnopqrstuvwxyz",
                }],
            },
        }
        out_html = repo / ".agent-standups" / "standup.html"
        r = run_cmd(
            ["python3", str(SCRIPTS / "render_standup_html.py"), "--state", "READY FOR REVIEW", "--summary", "<img src=x onerror=alert(2)>"],
            cwd=repo, env=self.env, stdin_text=json.dumps(bundle),
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        html_txt = out_html.read_text()
        for bad in ("<script>alert(1)</script>", "<img src=x onerror=alert(2)>", "secret_bearer_999999", "supersecretvalue123", "dbpass999", "sk-proj-1234567890abcdef1234", "xoxb-1234567890-abc", "AKIAIOSFODNN7EXAMPLE", "ghp_1234567890abcdefghijklmnopqrstuvwxyz", "data:image/"):
            self.assertNotIn(bad, html_txt, f"Security leak found: {bad}")
        self.assertIn("--root '", html_txt)
        self.assertIn(str(repo), html_txt)

    def test_11_sleep_guard_accuracy(self):
        """Sleep guard catches sleep 2m/1h/30, ignores quoted commit messages, heredocs, and >64KB commands."""
        cases = [
            ("sleep 30 && curl localhost", True),
            ("sleep 2m", True),
            ("sleep 1h", True),
            ("sleep 3", False),
            ('git commit -m "fix: sleep 60 race condition"', False),
            ('echo "a; sleep 90"', False),
            ("cat <<EOF\nsleep 120\nEOF", False),
            ("echo " + ("x" * 70000) + "; sleep 60", False),
        ]
        for cmd, should_warn in cases:
            r = run_cmd(
                ["python3", str(SCRIPTS / "check_bash_sleep.py")],
                cwd=self.base, env=self.env,
                stdin_text=json.dumps({"tool_input": {"command": cmd}}),
            )
            self.assertEqual(r.returncode, 0)
            self.assertEqual(bool(r.stdout.strip()), should_warn, f"Failed for cmd={cmd[:40]!r}")

    def test_12_hook_installer_corrupt_json_and_roundtrip(self):
        """Hook installer refuses corrupt JSON without modifying it, and preserves unrelated hooks on install/uninstall."""
        proj = self.base / "hook_proj"
        settings = proj / ".claude" / "settings.local.json"
        settings.parent.mkdir(parents=True)

        # Corrupt JSON must be refused untouched
        settings.write_text("{broken json")
        bad = run_cmd(["bash", str(SCRIPTS / "install_claude_hooks.sh"), "--scope", "project"], cwd=proj, env=self.env)
        self.assertNotEqual(bad.returncode, 0)
        self.assertEqual(settings.read_text(), "{broken json")

        # Valid existing user hook must survive install + uninstall
        orig = {"hooks": {"UserPromptSubmit": [{"matcher": "", "hooks": [{"type": "command", "command": "echo keep-me"}]}]}}
        settings.write_text(json.dumps(orig))
        ins = run_cmd(["bash", str(SCRIPTS / "install_claude_hooks.sh"), "--scope", "project"], cwd=proj, env=self.env)
        self.assertEqual(ins.returncode, 0, ins.stderr)
        after_ins = json.loads(settings.read_text())
        self.assertEqual(len(after_ins["hooks"]["UserPromptSubmit"]), 2)

        un = run_cmd(["bash", str(SCRIPTS / "install_claude_hooks.sh"), "--scope", "project", "--uninstall"], cwd=proj, env=self.env)
        self.assertEqual(un.returncode, 0, un.stderr)
        after_un = json.loads(settings.read_text())
        self.assertEqual(after_un["hooks"]["UserPromptSubmit"], orig["hooks"]["UserPromptSubmit"])

    def test_13_zero_commit_repo_and_detached_head(self):
        """Brand-new git init (0 commits) and detached HEAD must never crash any script."""
        repo = self.base / "fresh_zero_commits"
        repo.mkdir()
        subprocess.check_call(["git", "init", "-q", "-b", "main"], cwd=repo)
        (repo / "app.py").write_text("print('hi')\n")

        for cmd in [
            ["python3", str(SCRIPTS / "ledger.py"), "init", "--goal", "Fresh repo"],
            ["python3", str(SCRIPTS / "collect_standup.py")],
            ["python3", str(SCRIPTS / "render_standup_html.py"), "--state", "IN PROGRESS", "--summary", "Zero commit test"],
            ["python3", str(SCRIPTS / "ledger.py"), "doctor"],
        ]:
            r = run_cmd(cmd, cwd=repo, env=self.env, stdin_text="")
            self.assertEqual(r.returncode, 0, f"Failed on 0-commit repo: {cmd} -> {r.stderr}")

        # Now commit and detach HEAD
        subprocess.check_call(["git", "config", "user.email", "t@e.com"], cwd=repo)
        subprocess.check_call(["git", "config", "user.name", "T"], cwd=repo)
        subprocess.check_call(["git", "add", "app.py"], cwd=repo)
        subprocess.check_call(["git", "commit", "-q", "-m", "first"], cwd=repo)
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
        subprocess.check_call(["git", "checkout", "-q", "--detach", sha], cwd=repo)

        r_det = run_cmd(["python3", str(SCRIPTS / "collect_standup.py")], cwd=repo, env=self.env)
        self.assertEqual(r_det.returncode, 0, r_det.stderr)
        bundle = json.loads(r_det.stdout)
        self.assertEqual(bundle["git"]["branch"], "HEAD")

    def test_14_spaces_and_apostrophes_in_repo_path(self):
        """Repos with spaces and apostrophes in their path must work cleanly end-to-end."""
        repo = self.base / "Alice's Monorepo" / "my app"
        repo.mkdir(parents=True)
        init_git_repo(repo)

        r1 = run_cmd(["python3", str(SCRIPTS / "ledger.py"), "init", "--goal", "Weird path test"], cwd=repo, env=self.env)
        self.assertEqual(r1.returncode, 0, r1.stderr)
        r2 = run_cmd(["python3", str(SCRIPTS / "render_standup_html.py"), "--state", "READY FOR REVIEW", "--summary", "Path test"], cwd=repo, env=self.env, stdin_text="")
        self.assertEqual(r2.returncode, 0, r2.stderr)
        html_txt = (repo / ".agent-standups" / "standup.html").read_text()
        self.assertIn("Alice's Monorepo", html_txt)
        # Verify the JS single-quote escaping actually produces a valid shell command with apostrophes
        self.assertIn('replace(/\'/g, "\'\\\\\'\'")', html_txt)
        escaped_root = str(repo).replace("'", "'\\''")
        escaped_note = "don't skip 390px".replace("'", "'\\''")
        shell_cmd = f"python3 '{SCRIPTS / 'ledger.py'}' --root '{escaped_root}' feedback --verdict rejected --note '{escaped_note}'"
        r_fb = run_cmd(["bash", "-c", shell_cmd], cwd=self.base, env=self.env)
        self.assertEqual(r_fb.returncode, 0, r_fb.stderr)
        st = json.loads(run_cmd(["python3", str(SCRIPTS / "ledger.py"), "recall", "390px", "--json"], cwd=repo, env=self.env).stdout)
        self.assertTrue(any("don't skip 390px" in h["title"] for h in st))

    def test_15_readonly_db_dir_fallback(self):
        """Read-only hooks must still read a WAL-mode DB even if its parent dir is chmod 0555."""
        repo = self.base / "ro_repo"
        repo.mkdir()
        init_git_repo(repo)
        run_cmd(["python3", str(SCRIPTS / "ledger.py"), "init", "--goal", "RO test"], cwd=repo, env=self.env)
        run_cmd(["python3", str(SCRIPTS / "ledger.py"), "feedback", "--verdict", "rejected", "--note", "Keep tests fast"], cwd=repo, env=self.env)

        os.chmod(self.db_path.parent, 0o555)
        try:
            r = run_cmd(
                ["python3", str(SCRIPTS / "prompt_hook.py")],
                cwd=repo, env=self.env,
                stdin_text=json.dumps({"prompt": "give me a standup recap", "cwd": str(repo)}),
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Keep tests fast", r.stdout)
        finally:
            os.chmod(self.db_path.parent, 0o700)


if __name__ == "__main__":
    unittest.main()
