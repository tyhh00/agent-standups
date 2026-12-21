#!/usr/bin/env python3
"""
Local SQLite + FTS5 + zero-dependency hashed-ngram cosine vector store for agent-standups v2.5.
Hardened for real multi-repo, multi-branch, multi-agent engineering:
- True read-only path (never creates dirs or chmods in readonly=True; URI-encoded paths)
- Strict (repo_root, branch) session isolation (NEVER silently falls back to another branch)
- Strict single-repo recall by default (zero cross-repo data leaks between unrelated repos)
- Atomic transaction context for multi-item batches + automatic deduplication of repeated items
- 7-day TTL on carried-over open loops so stale loops never become permanent zombies
- Zero external dependencies, zero API keys, zero network calls.
"""

import hashlib
import json
import math
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple
from urllib.parse import quote

VEC_DIM = 128
SCHEMA_VERSION = 2
TOKEN_RX = re.compile(r"[a-z0-9_]{2,}")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_days_ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_db_path(explicit: Optional[str] = None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("AGENT_STANDUPS_DB")
    if env:
        return Path(env).expanduser().resolve()
    return (Path.home() / ".agent-standups" / "standups.db").resolve()


def _sqlite_ro_uri(p: Path, immutable: bool = False) -> str:
    encoded = quote(str(p), safe="/:")
    suffix = "mode=ro&immutable=1" if immutable else "mode=ro"
    return f"file:{encoded}?{suffix}"


def compute_local_vector(text: str, dim: int = VEC_DIM) -> List[float]:
    t = (text or "").lower().strip()
    if not t:
        return [0.0] * dim
    words = TOKEN_RX.findall(t)
    features: List[Tuple[str, float]] = []
    for w in words:
        features.append((f"w:{w}", 2.0))
        if len(w) >= 4:
            padded = f"<{w}>"
            for i in range(len(padded) - 2):
                features.append((f"c:{padded[i:i+3]}", 0.7))
    for i in range(len(words) - 1):
        features.append((f"b:{words[i]}_{words[i+1]}", 1.5))

    vec = [0.0] * dim
    for feat, weight in features:
        h = hashlib.blake2b(feat.encode("utf-8"), digest_size=4).digest()
        val = int.from_bytes(h, "little")
        idx = val % dim
        sign = 1.0 if ((val >> 15) & 1) else -1.0
        vec[idx] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 1e-9:
        vec = [round(v / norm, 5) for v in vec]
    return vec


def cosine_sim(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


class StandupStore:
    def __init__(self, db_path: Optional[Path] = None, readonly: bool = False):
        self.db_path = db_path or default_db_path()
        self.readonly = readonly
        self.has_fts5 = False
        self._in_tx = False
        if readonly:
            if not self.db_path.exists():
                self.conn = None
                return
            try:
                self.conn = sqlite3.connect(_sqlite_ro_uri(self.db_path), uri=True, timeout=10.0)
                self.conn.execute("PRAGMA busy_timeout = 8000;")
                self.conn.row_factory = sqlite3.Row
                self.has_fts5 = self._check_fts5_exists()
            except sqlite3.OperationalError:
                # Fallback for read-only directories holding a WAL DB without -shm write access
                self.conn = sqlite3.connect(_sqlite_ro_uri(self.db_path, immutable=True), uri=True, timeout=10.0)
                self.conn.row_factory = sqlite3.Row
                self.has_fts5 = self._check_fts5_exists()
            return

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.db_path.parent, 0o700)
        except OSError:
            pass
        self.conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        if self.db_path.exists():
            try:
                os.chmod(self.db_path, 0o600)
            except OSError:
                pass
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA busy_timeout = 8000;")
        self._ensure_schema()

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Group multiple write calls into one atomic SQLite transaction."""
        if self.conn is None or self.readonly:
            yield
            return
        if self._in_tx:
            yield
            return
        self._in_tx = True
        try:
            self.conn.execute("BEGIN IMMEDIATE;")
            yield
            self.conn.commit()
        except Exception:
            try:
                self.conn.rollback()
            except Exception:
                pass
            raise
        finally:
            self._in_tx = False

    def _maybe_commit(self) -> None:
        if self.conn is not None and not self._in_tx:
            self.conn.commit()

    def _check_fts5_exists(self) -> bool:
        if self.conn is None:
            return False
        row = self.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='items_fts'"
        ).fetchone()
        return row is not None

    def _ensure_schema(self) -> None:
        assert self.conn is not None
        ver = self.conn.execute("PRAGMA user_version;").fetchone()[0]
        if ver >= SCHEMA_VERSION:
            self.has_fts5 = self._check_fts5_exists()
            return
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA synchronous=NORMAL;")
        cur = self.conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                repo_root TEXT NOT NULL,
                branch TEXT DEFAULT '',
                started_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                goal TEXT NOT NULL,
                scope TEXT DEFAULT '',
                state TEXT DEFAULT 'IN PROGRESS',
                standup_html_path TEXT DEFAULT '',
                verdict_summary TEXT DEFAULT '',
                decision_needed TEXT DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_sessions_repo ON sessions(repo_root, branch, id DESC);

            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                repo_root TEXT NOT NULL,
                kind TEXT NOT NULL,
                ref_id TEXT DEFAULT '',
                status TEXT DEFAULT 'open',
                level TEXT DEFAULT '',
                title TEXT DEFAULT '',
                body TEXT DEFAULT '',
                source TEXT DEFAULT '',
                meta_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(id)
            );
            CREATE INDEX IF NOT EXISTS idx_items_session_kind ON items(session_id, kind);
            CREATE INDEX IF NOT EXISTS idx_items_repo_kind ON items(repo_root, kind, status);

            CREATE TABLE IF NOT EXISTS item_vectors (
                item_id INTEGER PRIMARY KEY,
                vec_json TEXT NOT NULL,
                FOREIGN KEY(item_id) REFERENCES items(id) ON DELETE CASCADE
            );
            """
        )
        cols = {r[1] for r in cur.execute("PRAGMA table_info(sessions)").fetchall()}
        if "branch" not in cols:
            cur.execute("ALTER TABLE sessions ADD COLUMN branch TEXT DEFAULT ''")

        try:
            cur.executescript(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
                    title, body, source, kind,
                    content='items',
                    content_rowid='id',
                    tokenize='porter unicode61'
                );
                CREATE TRIGGER IF NOT EXISTS items_ai AFTER INSERT ON items BEGIN
                    INSERT INTO items_fts(rowid, title, body, source, kind)
                    VALUES (new.id, new.title, new.body, new.source, new.kind);
                END;
                CREATE TRIGGER IF NOT EXISTS items_ad AFTER DELETE ON items BEGIN
                    INSERT INTO items_fts(items_fts, rowid, title, body, source, kind)
                    VALUES ('delete', old.id, old.title, old.body, old.source, old.kind);
                END;
                CREATE TRIGGER IF NOT EXISTS items_au AFTER UPDATE ON items BEGIN
                    INSERT INTO items_fts(items_fts, rowid, title, body, source, kind)
                    VALUES ('delete', old.id, old.title, old.body, old.source, old.kind);
                    INSERT INTO items_fts(rowid, title, body, source, kind)
                    VALUES (new.id, new.title, new.body, new.source, new.kind);
                END;
                """
            )
            self.has_fts5 = True
        except sqlite3.OperationalError:
            self.has_fts5 = False
        cur.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")
        self.conn.commit()

    def start_session(self, repo_root: str, goal: str, scope: str = "", tasks: Optional[List[str]] = None, branch: str = "") -> int:
        now = utc_now()
        cur = self.conn.cursor()
        cur.execute(
            "INSERT INTO sessions(repo_root, branch, started_at, updated_at, goal, scope) VALUES (?, ?, ?, ?, ?, ?)",
            (repo_root, branch, now, now, goal, scope),
        )
        sid = int(cur.lastrowid)
        for idx, t in enumerate(tasks or [], 1):
            t_clean = str(t).strip()
            if t_clean:
                self._insert_item(sid, repo_root, "task", f"T{idx}", "pending", "", t_clean, "", "", {})
        self._maybe_commit()
        return sid

    def latest_session(self, repo_root: str, branch: str = "") -> Optional[sqlite3.Row]:
        """Strictly branch-scoped when branch is non-empty (never leaks another named branch)."""
        if self.conn is None:
            return None
        if branch:
            row = self.conn.execute(
                "SELECT * FROM sessions WHERE repo_root = ? AND branch = ? ORDER BY id DESC LIMIT 1",
                (repo_root, branch),
            ).fetchone()
            if row:
                return row
            # Allow legacy branch='' sessions ONLY if no branch-tagged session exists yet in this repo
            has_branch_sessions = self.conn.execute(
                "SELECT 1 FROM sessions WHERE repo_root = ? AND branch != '' LIMIT 1",
                (repo_root,),
            ).fetchone()
            if not has_branch_sessions:
                return self.conn.execute(
                    "SELECT * FROM sessions WHERE repo_root = ? AND branch = '' ORDER BY id DESC LIMIT 1",
                    (repo_root,),
                ).fetchone()
            return None
        return self.conn.execute(
            "SELECT * FROM sessions WHERE repo_root = ? ORDER BY id DESC LIMIT 1",
            (repo_root,),
        ).fetchone()

    def ensure_session(self, repo_root: str, fallback_goal: str = "Active session", branch: str = "") -> int:
        row = self.latest_session(repo_root, branch)
        if row:
            return int(row["id"])
        return self.start_session(repo_root, fallback_goal, branch=branch)

    def _next_ref(self, session_id: int, kind: str, prefix: str) -> str:
        n = self.conn.execute(
            "SELECT COUNT(*) FROM items WHERE session_id = ? AND kind = ?",
            (session_id, kind),
        ).fetchone()[0]
        return f"{prefix}{n + 1}"

    def _insert_item(
        self,
        session_id: int,
        repo_root: str,
        kind: str,
        ref_id: str,
        status: str,
        level: str,
        title: str,
        body: str,
        source: str,
        meta: Dict[str, Any],
    ) -> int:
        now = utc_now()
        cur = self.conn.cursor()
        cur.execute(
            """
            INSERT INTO items(session_id, repo_root, kind, ref_id, status, level, title, body, source, meta_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (session_id, repo_root, kind, ref_id, status, level, title, body, source, json.dumps(meta, ensure_ascii=False), now, now),
        )
        item_id = int(cur.lastrowid)
        vec = compute_local_vector(f"{kind} {title} {body} {source}")
        cur.execute(
            "INSERT OR REPLACE INTO item_vectors(item_id, vec_json) VALUES (?, ?)",
            (item_id, json.dumps(vec)),
        )
        cur.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id))
        return item_id

    def add_task(self, repo_root: str, title: str, branch: str = "") -> str:
        title = title.strip()
        if not title:
            return ""
        sid = self.ensure_session(repo_root, branch=branch)
        existing = self.conn.execute(
            "SELECT ref_id FROM items WHERE session_id = ? AND kind = 'task' AND lower(trim(title)) = lower(?)",
            (sid, title),
        ).fetchone()
        if existing:
            return existing["ref_id"]
        ref = self._next_ref(sid, "task", "T")
        self._insert_item(sid, repo_root, "task", ref, "pending", "", title, "", "", {})
        self._maybe_commit()
        return ref

    def update_task(self, repo_root: str, ref_or_sub: str, status: str, note: str = "", branch: str = "") -> str:
        ref_or_sub = ref_or_sub.strip()
        if not ref_or_sub:
            return ""
        sid = self.ensure_session(repo_root, branch=branch)
        rows = self.conn.execute(
            "SELECT * FROM items WHERE session_id = ? AND kind = 'task' ORDER BY id ASC",
            (sid,),
        ).fetchall()
        key = ref_or_sub.lower()
        target = next((r for r in rows if r["ref_id"].lower() == key), None) or next(
            (r for r in rows if key in r["title"].lower()), None
        )
        now = utc_now()
        if target:
            new_body = note if note else target["body"]
            self.conn.execute(
                "UPDATE items SET status = ?, body = ?, updated_at = ? WHERE id = ?",
                (status, new_body, now, target["id"]),
            )
            vec = compute_local_vector(f"task {target['title']} {new_body}")
            self.conn.execute("INSERT OR REPLACE INTO item_vectors(item_id, vec_json) VALUES (?, ?)", (target["id"], json.dumps(vec)))
            self.conn.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, sid))
            self._maybe_commit()
            return target["ref_id"]
        ref = self._next_ref(sid, "task", "T")
        self._insert_item(sid, repo_root, "task", ref, status, "", ref_or_sub, note, "", {})
        self._maybe_commit()
        return ref

    def add_inspire(self, repo_root: str, kind: str, source: str, takeaway: str, branch: str = "") -> int:
        source, takeaway = source.strip(), takeaway.strip()
        if not source and not takeaway:
            return 0
        sid = self.ensure_session(repo_root, branch=branch)
        existing = self.conn.execute(
            "SELECT id FROM items WHERE session_id = ? AND kind = 'inspire' AND lower(trim(source)) = lower(?) AND lower(trim(title)) = lower(?)",
            (sid, source, takeaway),
        ).fetchone()
        if existing:
            return int(existing["id"])
        iid = self._insert_item(sid, repo_root, "inspire", "", "recorded", kind, takeaway, "", source, {"kind": kind})
        self._maybe_commit()
        return iid

    def upsert_step(
        self,
        repo_root: str,
        title: str,
        did: str = "",
        saw: str = "",
        media: str = "",
        underneath: str = "",
        choice: str = "",
        wait_ms: Optional[int] = None,
        status: str = "pass",
        branch: str = "",
    ) -> str:
        sid = self.ensure_session(repo_root, branch=branch)
        meta = {"did": did, "saw": saw, "media": media, "underneath": underneath, "choice": choice, "wait_ms": wait_ms}
        body = " | ".join(x for x in (did, saw, choice) if x)
        existing = self.conn.execute(
            "SELECT * FROM items WHERE session_id = ? AND kind = 'step' AND lower(trim(title)) = lower(?)",
            (sid, title.strip()),
        ).fetchone()
        now = utc_now()
        if existing:
            self.conn.execute(
                "UPDATE items SET status = ?, body = ?, source = ?, meta_json = ?, updated_at = ? WHERE id = ?",
                (status, body, media, json.dumps(meta, ensure_ascii=False), now, existing["id"]),
            )
            vec = compute_local_vector(f"step {title} {body} {underneath}")
            self.conn.execute("INSERT OR REPLACE INTO item_vectors(item_id, vec_json) VALUES (?, ?)", (existing["id"], json.dumps(vec)))
            self.conn.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, sid))
            self._maybe_commit()
            return existing["ref_id"]
        ref = self._next_ref(sid, "step", "S")
        self._insert_item(sid, repo_root, "step", ref, status, "", title.strip(), body, media, meta)
        self._maybe_commit()
        return ref

    def add_proof(self, repo_root: str, kind: str, ref: str, result: str = "pass", level: str = "", note: str = "", branch: str = "") -> int:
        ref, note = ref.strip(), note.strip()
        if not ref and not note:
            return 0
        sid = self.ensure_session(repo_root, branch=branch)
        lvl = level or ("verified-ui" if kind == "visual" else "wired")
        existing = self.conn.execute(
            "SELECT id FROM items WHERE session_id = ? AND kind = 'proof' AND lower(trim(source)) = lower(?) AND level = ?",
            (sid, ref, lvl),
        ).fetchone()
        if existing:
            now = utc_now()
            self.conn.execute(
                "UPDATE items SET status = ?, title = ?, body = ?, updated_at = ? WHERE id = ?",
                (result, note or ref, note, now, existing["id"]),
            )
            self.conn.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, sid))
            self._maybe_commit()
            return int(existing["id"])
        iid = self._insert_item(sid, repo_root, "proof", "", result, lvl, note or ref, note, ref, {"kind": kind})
        self._maybe_commit()
        return iid

    def add_gap(self, repo_root: str, kind: str, text: str, branch: str = "") -> str:
        text = text.strip()
        if not text:
            return ""
        sid = self.ensure_session(repo_root, branch=branch)
        existing = self.conn.execute(
            "SELECT ref_id FROM items WHERE session_id = ? AND kind = 'gap' AND lower(trim(title)) = lower(?)",
            (sid, text),
        ).fetchone()
        if existing:
            return existing["ref_id"]
        ref = self._next_ref(sid, "gap", "G")
        self._insert_item(sid, repo_root, "gap", ref, "open", kind, text, "", "", {"kind": kind})
        self._maybe_commit()
        return ref

    def add_loop(self, repo_root: str, text: str, branch: str = "") -> str:
        text = text.strip()
        if not text:
            return ""
        sid = self.ensure_session(repo_root, branch=branch)
        # Deduplicate against any currently open loop in this repo
        existing = self.conn.execute(
            "SELECT id, ref_id FROM items WHERE repo_root = ? AND kind = 'loop' AND status = 'open' AND lower(trim(title)) = lower(?) ORDER BY id DESC LIMIT 1",
            (repo_root, text),
        ).fetchone()
        if existing:
            self.conn.execute("UPDATE items SET updated_at = ? WHERE id = ?", (utc_now(), existing["id"]))
            self._maybe_commit()
            return existing["ref_id"]
        ref = self._next_ref(sid, "loop", "L")
        self._insert_item(sid, repo_root, "loop", ref, "open", "", text, "", "", {})
        self._maybe_commit()
        return ref

    def close_loop(self, repo_root: str, ref_or_sub: str, note: str = "") -> Optional[str]:
        rows = self.conn.execute(
            "SELECT * FROM items WHERE repo_root = ? AND kind = 'loop' AND status = 'open' ORDER BY id DESC",
            (repo_root,),
        ).fetchall()
        key = ref_or_sub.strip().lower()
        target = next((r for r in rows if r["ref_id"].lower() == key), None) or next(
            (r for r in rows if key in r["title"].lower()), None
        )
        if not target:
            return None
        self.conn.execute(
            "UPDATE items SET status = 'closed', body = ?, updated_at = ? WHERE id = ?",
            (note, utc_now(), target["id"]),
        )
        self._maybe_commit()
        return target["ref_id"]

    def clear_stale_loops(self, repo_root: str, older_than_days: int = 0) -> int:
        cutoff = utc_days_ago(older_than_days) if older_than_days > 0 else "9999-12-31T23:59:59Z"
        cur = self.conn.execute(
            "UPDATE items SET status = 'closed', body = 'cleared', updated_at = ? WHERE repo_root = ? AND kind IN ('loop', 'wait') AND status = 'open' AND created_at <= ?",
            (utc_now(), repo_root, cutoff),
        )
        self._maybe_commit()
        return cur.rowcount

    def add_defer(self, repo_root: str, text: str, reason: str = "Out of current scope", branch: str = "") -> int:
        text = text.strip()
        if not text:
            return 0
        sid = self.ensure_session(repo_root, branch=branch)
        existing = self.conn.execute(
            "SELECT id FROM items WHERE session_id = ? AND kind = 'defer' AND lower(trim(title)) = lower(?)",
            (sid, text),
        ).fetchone()
        if existing:
            return int(existing["id"])
        iid = self._insert_item(sid, repo_root, "defer", "", "deferred", "", text, reason, "", {"reason": reason})
        self._maybe_commit()
        return iid

    def add_wait(self, repo_root: str, what: str, check_at: str = "", mechanism: str = "wakeup", branch: str = "") -> str:
        what = what.strip()
        if not what:
            return ""
        sid = self.ensure_session(repo_root, branch=branch)
        existing = self.conn.execute(
            "SELECT id, ref_id FROM items WHERE repo_root = ? AND kind = 'wait' AND status = 'open' AND lower(trim(title)) = lower(?) ORDER BY id DESC LIMIT 1",
            (repo_root, what),
        ).fetchone()
        if existing:
            self.conn.execute("UPDATE items SET body = ?, updated_at = ? WHERE id = ?", (check_at, utc_now(), existing["id"]))
            self._maybe_commit()
            return existing["ref_id"]
        ref = self._next_ref(sid, "wait", "W")
        self._insert_item(sid, repo_root, "wait", ref, "open", mechanism, what, check_at, "", {"check_at": check_at, "mechanism": mechanism})
        self._maybe_commit()
        return ref

    def close_wait(self, repo_root: str, ref_or_sub: str, note: str = "") -> Optional[str]:
        rows = self.conn.execute(
            "SELECT * FROM items WHERE repo_root = ? AND kind = 'wait' AND status = 'open' ORDER BY id DESC",
            (repo_root,),
        ).fetchall()
        key = ref_or_sub.strip().lower()
        target = next((r for r in rows if r["ref_id"].lower() == key), None) or next(
            (r for r in rows if key in r["title"].lower()), None
        )
        if not target:
            return None
        self.conn.execute(
            "UPDATE items SET status = 'closed', body = ?, updated_at = ? WHERE id = ?",
            (note, utc_now(), target["id"]),
        )
        self._maybe_commit()
        return target["ref_id"]

    def add_feedback(self, repo_root: str, verdict: str, note: str, branch: str = "") -> int:
        note = note.strip()
        if not note:
            return 0
        sid = self.ensure_session(repo_root, branch=branch)
        existing = self.conn.execute(
            "SELECT id FROM items WHERE repo_root = ? AND kind = 'feedback' AND status = ? AND lower(trim(title)) = lower(?) ORDER BY id DESC LIMIT 1",
            (repo_root, verdict, note),
        ).fetchone()
        if existing:
            self.conn.execute("UPDATE items SET updated_at = ? WHERE id = ?", (utc_now(), existing["id"]))
            self._maybe_commit()
            return int(existing["id"])
        iid = self._insert_item(sid, repo_root, "feedback", "", verdict, "", note, "", "", {"verdict": verdict})
        self._maybe_commit()
        return iid

    def record_standup_meta(self, repo_root: str, state: str, summary: str, decision: str, html_path: str, branch: str = "") -> None:
        row = self.latest_session(repo_root, branch)
        if not row:
            return
        self.conn.execute(
            "UPDATE sessions SET state = ?, verdict_summary = ?, decision_needed = ?, standup_html_path = ?, updated_at = ? WHERE id = ?",
            (state, summary, decision, html_path, utc_now(), row["id"]),
        )
        self._maybe_commit()

    def recall(
        self,
        repo_root: str,
        query: str,
        limit: int = 5,
        kinds: Optional[List[str]] = None,
        include_global: bool = False,
    ) -> List[Dict[str, Any]]:
        """Hybrid FTS5 + local vector recall, strictly scoped to repo_root unless include_global=True."""
        if self.conn is None:
            return []
        kinds = kinds or ["feedback", "loop", "wait", "inspire", "gap", "defer"]
        q_vec = compute_local_vector(query)

        fts_scores: Dict[int, float] = {}
        if self.has_fts5 and query.strip():
            terms = TOKEN_RX.findall(query.lower())[:12]
            if terms:
                fts_q = " OR ".join(f'"{t}"' for t in terms)
                try:
                    rows = self.conn.execute(
                        "SELECT rowid, bm25(items_fts) AS score FROM items_fts WHERE items_fts MATCH ? LIMIT 80",
                        (fts_q,),
                    ).fetchall()
                    for r in rows:
                        fts_scores[int(r["rowid"])] = max(0.0, -float(r["score"]))
                except sqlite3.OperationalError:
                    pass

        max_fts = max(fts_scores.values()) if fts_scores else 1.0
        placeholders = ",".join("?" for _ in kinds)
        scope_clause = "(i.repo_root = ? OR i.kind IN ('feedback', 'inspire'))" if include_global else "i.repo_root = ?"
        candidates = self.conn.execute(
            f"""
            SELECT i.*, v.vec_json
            FROM items i
            LEFT JOIN item_vectors v ON v.item_id = i.id
            WHERE i.kind IN ({placeholders})
              AND {scope_clause}
            ORDER BY i.id DESC
            LIMIT 400
            """,
            (*kinds, repo_root),
        ).fetchall()

        scored: List[Tuple[float, sqlite3.Row]] = []
        for r in candidates:
            iid = int(r["id"])
            vec_sim = 0.0
            if r["vec_json"]:
                try:
                    vec_sim = cosine_sim(q_vec, json.loads(r["vec_json"]))
                except Exception:
                    vec_sim = 0.0
            lex_sim = (fts_scores.get(iid, 0.0) / max_fts) if iid in fts_scores else 0.0
            score = 0.55 * lex_sim + 0.45 * max(0.0, vec_sim)

            if r["repo_root"] == repo_root:
                score += 0.18
            if r["kind"] == "feedback" and r["status"] == "rejected":
                score += 0.22
            elif r["kind"] in ("loop", "wait") and r["status"] == "open":
                score += 0.15

            if score >= 0.20:
                scored.append((round(score, 4), r))

        scored.sort(key=lambda x: x[0], reverse=True)
        out: List[Dict[str, Any]] = []
        seen_keys = set()
        for sc, r in scored:
            dedup = (r["kind"], r["title"].strip().lower())
            if dedup in seen_keys:
                continue
            seen_keys.add(dedup)
            out.append({
                "score": sc,
                "kind": r["kind"],
                "status": r["status"],
                "same_repo": r["repo_root"] == repo_root,
                "title": r["title"],
                "body": r["body"],
                "source": r["source"],
                "created_at": r["created_at"],
            })
            if len(out) >= limit:
                break
        return out

    def active_context(self, repo_root: str, branch: str = "", ttl_days: int = 7) -> Dict[str, Any]:
        """Fast read-only fetch of current branch session, recent open loops (7d TTL), waits, and repo rejections."""
        if self.conn is None:
            return {"has_session": False, "session_id": None, "session_updated_at": None, "goal": None, "tasks": [], "session_open_loops": [], "open_loops": [], "active_waits": [], "repo_rejections": []}
        sess = self.latest_session(repo_root, branch)
        cutoff = utc_days_ago(ttl_days)
        open_loops = [
            {"ref": r["ref_id"], "text": r["title"], "session_id": r["session_id"], "created_at": r["created_at"]}
            for r in self.conn.execute(
                "SELECT ref_id, title, session_id, created_at FROM items WHERE repo_root = ? AND kind = 'loop' AND status = 'open' AND created_at >= ? ORDER BY id ASC LIMIT 8",
                (repo_root, cutoff),
            ).fetchall()
        ]
        active_waits = [
            {"ref": r["ref_id"], "what": r["title"], "check_at": r["body"]}
            for r in self.conn.execute(
                "SELECT ref_id, title, body FROM items WHERE repo_root = ? AND kind = 'wait' AND status = 'open' AND created_at >= ? ORDER BY id ASC LIMIT 6",
                (repo_root, cutoff),
            ).fetchall()
        ]
        repo_rejections = [
            r["title"]
            for r in self.conn.execute(
                "SELECT title FROM items WHERE repo_root = ? AND kind = 'feedback' AND status = 'rejected' ORDER BY id DESC LIMIT 5",
                (repo_root,),
            ).fetchall()
        ]
        tasks = []
        session_open_loops = []
        if sess:
            sid = int(sess["id"])
            tasks = [
                {"ref": r["ref_id"], "status": r["status"], "title": r["title"]}
                for r in self.conn.execute(
                    "SELECT ref_id, status, title FROM items WHERE session_id = ? AND kind = 'task' ORDER BY id ASC LIMIT 15",
                    (sid,),
                ).fetchall()
            ]
            session_open_loops = [lp for lp in open_loops if lp["session_id"] == sid]
        return {
            "has_session": sess is not None,
            "session_id": int(sess["id"]) if sess else None,
            "session_updated_at": sess["updated_at"] if sess else None,
            "goal": sess["goal"] if sess else None,
            "tasks": tasks,
            "session_open_loops": session_open_loops,
            "open_loops": open_loops,
            "active_waits": active_waits,
            "repo_rejections": repo_rejections,
        }

    def materialize_state(self, repo_root: str, branch: str = "") -> Dict[str, Any]:
        sess = self.latest_session(repo_root, branch)
        if not sess:
            return {
                "initialized": False,
                "session_id": None,
                "session_started_at": None,
                "session_updated_at": None,
                "goal": None,
                "scope": None,
                "tasks": [],
                "inspirations": [],
                "steps": [],
                "proofs": [],
                "gaps": [],
                "open_loops": [],
                "closed_loops": [],
                "deferred": [],
                "active_waits": [],
                "closed_waits": [],
                "history": [],
                "telemetry": self.telemetry(repo_root),
                "event_count": 0,
            }

        sid = int(sess["id"])
        rows = self.conn.execute(
            "SELECT * FROM items WHERE session_id = ? ORDER BY id ASC",
            (sid,),
        ).fetchall()

        tasks, inspirations, steps, proofs, gaps = [], [], [], [], []
        open_loops, closed_loops, deferred, active_waits, closed_waits = [], [], [], [], []

        for r in rows:
            k = r["kind"]
            meta = json.loads(r["meta_json"] or "{}")
            if k == "task":
                tasks.append({
                    "id": r["ref_id"], "title": r["title"], "status": r["status"],
                    "note": r["body"], "created_at": r["created_at"], "updated_at": r["updated_at"],
                })
            elif k == "inspire":
                inspirations.append({
                    "ts": r["created_at"], "kind": meta.get("kind") or r["level"] or "external",
                    "source": r["source"], "takeaway": r["title"],
                })
            elif k == "step":
                steps.append({
                    "id": r["ref_id"], "ts": r["updated_at"], "title": r["title"],
                    "did": meta.get("did", ""), "saw": meta.get("saw", ""), "media": meta.get("media", r["source"]),
                    "underneath": meta.get("underneath", ""), "choice": meta.get("choice", ""),
                    "wait_ms": meta.get("wait_ms"), "status": r["status"],
                })
            elif k == "proof":
                proofs.append({
                    "ts": r["created_at"], "kind": meta.get("kind", "eng"), "level": r["level"] or "wired",
                    "ref": r["source"], "result": r["status"], "note": r["body"],
                })
            elif k == "gap":
                gaps.append({"id": r["ref_id"], "ts": r["created_at"], "kind": meta.get("kind") or r["level"] or "untested", "text": r["title"]})
            elif k == "loop":
                entry = {"id": r["ref_id"], "text": r["title"], "opened_at": r["created_at"]}
                if r["status"] == "open":
                    open_loops.append(entry)
                else:
                    entry["closed_at"] = r["updated_at"]
                    entry["note"] = r["body"]
                    closed_loops.append(entry)
            elif k == "defer":
                deferred.append({"ts": r["created_at"], "text": r["title"], "reason": meta.get("reason") or r["body"]})
            elif k == "wait":
                entry = {
                    "id": r["ref_id"], "what": r["title"],
                    "check_at": meta.get("check_at", r["body"]),
                    "mechanism": meta.get("mechanism", r["level"] or "wakeup"),
                    "opened_at": r["created_at"],
                }
                if r["status"] == "open":
                    active_waits.append(entry)
                else:
                    entry["closed_at"] = r["updated_at"]
                    entry["note"] = r["body"]
                    closed_waits.append(entry)

        # Carry over open loops from earlier sessions in this repo within 7-day TTL (deduped)
        cutoff = utc_days_ago(7)
        seen_loops = {lp["text"].strip().lower() for lp in open_loops}
        prior_open_loops = self.conn.execute(
            "SELECT * FROM items WHERE repo_root = ? AND session_id != ? AND kind = 'loop' AND status = 'open' AND created_at >= ? ORDER BY id DESC LIMIT 8",
            (repo_root, sid, cutoff),
        ).fetchall()
        for r in prior_open_loops:
            key = r["title"].strip().lower()
            if key not in seen_loops:
                seen_loops.add(key)
                open_loops.append({"id": f"PREV-{r['ref_id']}", "text": r["title"], "opened_at": r["created_at"]})

        prev_sessions = self.conn.execute(
            "SELECT * FROM sessions WHERE repo_root = ? AND id != ? ORDER BY id DESC LIMIT 10",
            (repo_root, sid),
        ).fetchall()
        history = []
        for ps in prev_sessions:
            ps_id = int(ps["id"])
            t_tot = self.conn.execute("SELECT COUNT(*) FROM items WHERE session_id = ? AND kind = 'task'", (ps_id,)).fetchone()[0]
            t_done = self.conn.execute("SELECT COUNT(*) FROM items WHERE session_id = ? AND kind = 'task' AND status = 'done'", (ps_id,)).fetchone()[0]
            s_cnt = self.conn.execute("SELECT COUNT(*) FROM items WHERE session_id = ? AND kind = 'step'", (ps_id,)).fetchone()[0]
            p_cnt = self.conn.execute("SELECT COUNT(*) FROM items WHERE session_id = ? AND kind = 'proof'", (ps_id,)).fetchone()[0]
            l_open = [x[0] for x in self.conn.execute("SELECT title FROM items WHERE session_id = ? AND kind = 'loop' AND status = 'open'", (ps_id,)).fetchall()]
            history.append({
                "session_id": ps_id,
                "started_at": ps["started_at"],
                "goal": ps["goal"],
                "state": ps["state"],
                "tasks_done": t_done,
                "tasks_total": t_tot,
                "steps_count": s_cnt,
                "proofs_count": p_cnt,
                "open_loops_remaining": l_open,
            })

        return {
            "initialized": True,
            "session_id": sid,
            "session_started_at": sess["started_at"],
            "session_updated_at": sess["updated_at"],
            "goal": sess["goal"],
            "scope": sess["scope"],
            "tasks": tasks,
            "inspirations": inspirations,
            "steps": steps,
            "proofs": proofs,
            "gaps": gaps,
            "open_loops": open_loops,
            "closed_loops": closed_loops,
            "deferred": deferred,
            "active_waits": active_waits,
            "closed_waits": closed_waits,
            "history": history,
            "telemetry": self.telemetry(repo_root),
            "event_count": len(rows),
        }

    def telemetry(self, repo_root: str) -> Dict[str, Any]:
        if self.conn is None:
            return {
                "total_sessions": 0, "visual_verified_sessions": 0,
                "approvals": 0, "rejections": 0, "open_loops_total": 0,
                "db_path": str(self.db_path), "fts5_enabled": False,
            }
        total_sessions = self.conn.execute("SELECT COUNT(*) FROM sessions WHERE repo_root = ?", (repo_root,)).fetchone()[0]
        visual_sessions = self.conn.execute(
            "SELECT COUNT(DISTINCT session_id) FROM items WHERE repo_root = ? AND ((kind = 'proof' AND json_extract(meta_json, '$.kind') = 'visual') OR (kind = 'step' AND source != ''))",
            (repo_root,),
        ).fetchone()[0]
        approvals = self.conn.execute("SELECT COUNT(*) FROM items WHERE repo_root = ? AND kind = 'feedback' AND status = 'approved'", (repo_root,)).fetchone()[0]
        rejections = self.conn.execute("SELECT COUNT(*) FROM items WHERE repo_root = ? AND kind = 'feedback' AND status = 'rejected'", (repo_root,)).fetchone()[0]
        open_loops_all = self.conn.execute("SELECT COUNT(*) FROM items WHERE repo_root = ? AND kind = 'loop' AND status = 'open'", (repo_root,)).fetchone()[0]
        return {
            "total_sessions": total_sessions,
            "visual_verified_sessions": visual_sessions,
            "approvals": approvals,
            "rejections": rejections,
            "open_loops_total": open_loops_all,
            "db_path": str(self.db_path),
            "fts5_enabled": self.has_fts5,
        }
