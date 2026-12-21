#!/usr/bin/env python3
"""
Local SQLite + FTS5 + zero-dependency hashed-ngram cosine vector store for agent-standups.
- Zero external dependencies (Python 3 stdlib sqlite3 + hashlib + math).
- Zero API keys, zero model downloads, <10ms hybrid recall.
- Default DB: ~/.agent-standups/standups.db (override with AGENT_STANDUPS_DB env var or --db).
"""

import hashlib
import json
import math
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

VEC_DIM = 128
TOKEN_RX = re.compile(r"[a-z0-9_]{2,}")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_db_path(explicit: Optional[str] = None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("AGENT_STANDUPS_DB")
    if env:
        return Path(env).expanduser().resolve()
    return (Path.home() / ".agent-standups" / "standups.db").resolve()


def compute_local_vector(text: str, dim: int = VEC_DIM) -> List[float]:
    """
    Deterministic, zero-dependency, zero-API-key 128-dim local semantic-ish embedding
    using signed feature hashing over word unigrams, word bigrams, and character trigrams.
    Captures morphology, partial tokens, and fuzzy matches alongside FTS5 BM25.
    """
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
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA synchronous=NORMAL;")
        self._init_schema()

    def close(self) -> None:
        self.conn.close()

    def _init_schema(self) -> None:
        cur = self.conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                repo_root TEXT NOT NULL,
                started_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                goal TEXT NOT NULL,
                scope TEXT DEFAULT '',
                state TEXT DEFAULT 'IN PROGRESS',
                standup_html_path TEXT DEFAULT '',
                verdict_summary TEXT DEFAULT '',
                decision_needed TEXT DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_sessions_repo ON sessions(repo_root, id DESC);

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
        # Check FTS5 availability (standard on macOS/Linux Python 3)
        self.has_fts5 = False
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
        self.conn.commit()

    def start_session(self, repo_root: str, goal: str, scope: str = "", tasks: Optional[List[str]] = None) -> int:
        now = utc_now()
        cur = self.conn.cursor()
        cur.execute(
            "INSERT INTO sessions(repo_root, started_at, updated_at, goal, scope) VALUES (?, ?, ?, ?, ?)",
            (repo_root, now, now, goal, scope),
        )
        sid = int(cur.lastrowid)
        for idx, t in enumerate(tasks or [], 1):
            t_clean = t.strip()
            if t_clean:
                self._insert_item(sid, repo_root, "task", f"T{idx}", "pending", "", t_clean, "", "", {})
        self.conn.commit()
        return sid

    def latest_session(self, repo_root: str) -> Optional[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM sessions WHERE repo_root = ? ORDER BY id DESC LIMIT 1",
            (repo_root,),
        ).fetchone()

    def ensure_session(self, repo_root: str, fallback_goal: str = "Active session") -> int:
        row = self.latest_session(repo_root)
        if row:
            return int(row["id"])
        return self.start_session(repo_root, fallback_goal)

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

    def add_task(self, repo_root: str, title: str) -> str:
        sid = self.ensure_session(repo_root)
        ref = self._next_ref(sid, "task", "T")
        self._insert_item(sid, repo_root, "task", ref, "pending", "", title, "", "", {})
        self.conn.commit()
        return ref

    def update_task(self, repo_root: str, ref_or_sub: str, status: str, note: str = "") -> str:
        sid = self.ensure_session(repo_root)
        rows = self.conn.execute(
            "SELECT * FROM items WHERE session_id = ? AND kind = 'task' ORDER BY id ASC",
            (sid,),
        ).fetchall()
        key = ref_or_sub.strip().lower()
        target = next((r for r in rows if r["ref_id"].lower() == key), None)
        if not target:
            target = next((r for r in rows if key in r["title"].lower()), None)
        now = utc_now()
        if target:
            new_body = note if note else target["body"]
            self.conn.execute(
                "UPDATE items SET status = ?, body = ?, updated_at = ? WHERE id = ?",
                (status, new_body, now, target["id"]),
            )
            vec = compute_local_vector(f"task {target['title']} {new_body}")
            self.conn.execute("INSERT OR REPLACE INTO item_vectors(item_id, vec_json) VALUES (?, ?)", (target["id"], json.dumps(vec)))
            self.conn.commit()
            return target["ref_id"]
        ref = self._next_ref(sid, "task", "T")
        self._insert_item(sid, repo_root, "task", ref, status, "", ref_or_sub, note, "", {})
        self.conn.commit()
        return ref

    def add_inspire(self, repo_root: str, kind: str, source: str, takeaway: str) -> int:
        sid = self.ensure_session(repo_root)
        iid = self._insert_item(sid, repo_root, "inspire", "", "recorded", kind, takeaway, "", source, {"kind": kind})
        self.conn.commit()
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
    ) -> str:
        sid = self.ensure_session(repo_root)
        meta = {"did": did, "saw": saw, "media": media, "underneath": underneath, "choice": choice, "wait_ms": wait_ms}
        body = " | ".join(x for x in (did, saw, choice) if x)
        existing = self.conn.execute(
            "SELECT * FROM items WHERE session_id = ? AND kind = 'step' AND lower(title) = lower(?)",
            (sid, title),
        ).fetchone()
        now = utc_now()
        if existing:
            self.conn.execute(
                "UPDATE items SET status = ?, body = ?, source = ?, meta_json = ?, updated_at = ? WHERE id = ?",
                (status, body, media, json.dumps(meta, ensure_ascii=False), now, existing["id"]),
            )
            vec = compute_local_vector(f"step {title} {body} {underneath}")
            self.conn.execute("INSERT OR REPLACE INTO item_vectors(item_id, vec_json) VALUES (?, ?)", (existing["id"], json.dumps(vec)))
            self.conn.commit()
            return existing["ref_id"]
        ref = self._next_ref(sid, "step", "S")
        self._insert_item(sid, repo_root, "step", ref, status, "", title, body, media, meta)
        self.conn.commit()
        return ref

    def add_proof(self, repo_root: str, kind: str, ref: str, result: str = "pass", level: str = "", note: str = "") -> int:
        sid = self.ensure_session(repo_root)
        lvl = level or ("verified-ui" if kind == "visual" else "wired")
        iid = self._insert_item(sid, repo_root, "proof", "", result, lvl, note or ref, note, ref, {"kind": kind})
        self.conn.commit()
        return iid

    def add_gap(self, repo_root: str, kind: str, text: str) -> str:
        sid = self.ensure_session(repo_root)
        ref = self._next_ref(sid, "gap", "G")
        self._insert_item(sid, repo_root, "gap", ref, "open", kind, text, "", "", {"kind": kind})
        self.conn.commit()
        return ref

    def add_loop(self, repo_root: str, text: str) -> str:
        sid = self.ensure_session(repo_root)
        ref = self._next_ref(sid, "loop", "L")
        self._insert_item(sid, repo_root, "loop", ref, "open", "", text, "", "", {})
        self.conn.commit()
        return ref

    def close_loop(self, repo_root: str, ref_or_sub: str, note: str = "") -> Optional[str]:
        sid = self.ensure_session(repo_root)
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
        self.conn.commit()
        return target["ref_id"]

    def add_defer(self, repo_root: str, text: str, reason: str = "Out of current scope") -> int:
        sid = self.ensure_session(repo_root)
        iid = self._insert_item(sid, repo_root, "defer", "", "deferred", "", text, reason, "", {"reason": reason})
        self.conn.commit()
        return iid

    def add_wait(self, repo_root: str, what: str, check_at: str = "", mechanism: str = "wakeup") -> str:
        sid = self.ensure_session(repo_root)
        ref = self._next_ref(sid, "wait", "W")
        self._insert_item(sid, repo_root, "wait", ref, "open", mechanism, what, check_at, "", {"check_at": check_at, "mechanism": mechanism})
        self.conn.commit()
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
        self.conn.commit()
        return target["ref_id"]

    def add_feedback(self, repo_root: str, verdict: str, note: str) -> int:
        """Record human standup approval or rejection so future sessions learn from rejections."""
        sid = self.ensure_session(repo_root)
        iid = self._insert_item(sid, repo_root, "feedback", "", verdict, "", note, "", "", {"verdict": verdict})
        self.conn.commit()
        return iid

    def record_standup_meta(self, repo_root: str, state: str, summary: str, decision: str, html_path: str) -> None:
        row = self.latest_session(repo_root)
        if not row:
            return
        self.conn.execute(
            "UPDATE sessions SET state = ?, verdict_summary = ?, decision_needed = ?, standup_html_path = ?, updated_at = ? WHERE id = ?",
            (state, summary, decision, html_path, utc_now(), row["id"]),
        )
        self.conn.commit()

    def recall(self, repo_root: str, query: str, limit: int = 5, kinds: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """
        Hybrid local recall: SQLite FTS5 BM25 + 128-dim local n-gram cosine similarity
        + same-repo boost + priority boost for past rejections & open loops.
        """
        kinds = kinds or ["feedback", "loop", "wait", "inspire", "gap", "defer"]
        q_vec = compute_local_vector(query)

        # 1. FTS5 lexical scores (normalized)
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
                        # bm25 in SQLite is negative (more negative = better)
                        fts_scores[int(r["rowid"])] = max(0.0, -float(r["score"]))
                except sqlite3.OperationalError:
                    pass

        max_fts = max(fts_scores.values()) if fts_scores else 1.0

        # 2. Candidate items across repo + global rejections/inspirations
        placeholders = ",".join("?" for _ in kinds)
        candidates = self.conn.execute(
            f"""
            SELECT i.*, v.vec_json
            FROM items i
            LEFT JOIN item_vectors v ON v.item_id = i.id
            WHERE i.kind IN ({placeholders})
              AND (i.repo_root = ? OR i.kind IN ('feedback', 'inspire'))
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

    def materialize_state(self, repo_root: str) -> Dict[str, Any]:
        sess = self.latest_session(repo_root)
        if not sess:
            return {
                "initialized": False,
                "session_id": None,
                "session_started_at": None,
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

        # Also carry over open loops/waits from earlier sessions in this repo
        prior_open_loops = self.conn.execute(
            "SELECT * FROM items WHERE repo_root = ? AND session_id != ? AND kind = 'loop' AND status = 'open' ORDER BY id DESC LIMIT 10",
            (repo_root, sid),
        ).fetchall()
        for r in prior_open_loops:
            open_loops.append({"id": f"PREV-{r['ref_id']}", "text": r["title"], "opened_at": r["created_at"]})

        # Prior sessions for History tab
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

    def active_context(self, repo_root: str) -> Dict[str, Any]:
        """Unconditionally return active session summary, open loops, active waits, and recent rejections for this repo."""
        sess = self.latest_session(repo_root)
        open_loops = [
            {"ref": r["ref_id"], "text": r["title"]}
            for r in self.conn.execute(
                "SELECT ref_id, title FROM items WHERE repo_root = ? AND kind = 'loop' AND status = 'open' ORDER BY id ASC LIMIT 12",
                (repo_root,),
            ).fetchall()
        ]
        active_waits = [
            {"ref": r["ref_id"], "what": r["title"], "check_at": r["body"]}
            for r in self.conn.execute(
                "SELECT ref_id, title, body FROM items WHERE repo_root = ? AND kind = 'wait' AND status = 'open' ORDER BY id ASC LIMIT 8",
                (repo_root,),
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
        if sess:
            tasks = [
                {"ref": r["ref_id"], "status": r["status"], "title": r["title"]}
                for r in self.conn.execute(
                    "SELECT ref_id, status, title FROM items WHERE session_id = ? AND kind = 'task' ORDER BY id ASC LIMIT 15",
                    (sess["id"],),
                ).fetchall()
            ]
        return {
            "has_session": sess is not None,
            "session_id": int(sess["id"]) if sess else None,
            "goal": sess["goal"] if sess else None,
            "tasks": tasks,
            "open_loops": open_loops,
            "active_waits": active_waits,
            "repo_rejections": repo_rejections,
        }

    def telemetry(self, repo_root: str) -> Dict[str, Any]:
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
