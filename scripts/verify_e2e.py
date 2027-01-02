#!/usr/bin/env python3
"""Binary-level concurrency stress and end-to-end acceptance verifier for membox.

Runs strictly inside isolated temporary directories with sterile environment
variables so real ~/.local/share/membox and real user agent configurations are
never read or modified. Python 3 standard library only; strictly ASCII source.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

REPO_HASH_RE = re.compile(r"repo:[0-9a-f]{16}")
INSTRUCTION_LINE = (
    'At session start, call the membox "brief" tool and follow what it says.'
)


def fail(msg: str) -> None:
    raise AssertionError(msg)


def check(cond: bool, msg: str) -> None:
    if not cond:
        fail(msg)


def sterile_env(home: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    env: dict[str, str] = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(home),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
    }
    if "TZ" in os.environ:
        env["TZ"] = os.environ["TZ"]
    if extra:
        env.update(extra)
    return env


def run_membox(
    bin_path: Path,
    args: list[str],
    cwd: Path,
    env: dict[str, str],
    stdin_data: bytes | None = None,
    timeout: float = 60.0,
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [str(bin_path), *args],
        cwd=str(cwd),
        env=env,
        input=stdin_data,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def seed_fake_git_repo(repo_dir: Path, remote_name: str = "membox") -> None:
    git_dir = repo_dir / ".git"
    git_dir.mkdir(parents=True, exist_ok=True)
    cfg = f'[remote "origin"]\nurl = https://github.com/acme/{remote_name}.git\n'
    (git_dir / "config").write_text(cfg, encoding="utf-8")


def mode_bits(path: Path) -> int:
    return stat.S_IMODE(os.lstat(path).st_mode)


def sqlite_scalar(db_path: Path, sql: str, params: tuple[Any, ...] = ()) -> Any:
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.execute(sql, params)
        row = cur.fetchone()
        return row[0] if row is not None else None
    finally:
        conn.close()


def strip_line_comments(text: str) -> str:
    """Strips // line comments outside string literals while preserving newlines."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_str = False
    while i < n:
        ch = text[i]
        if in_str:
            if ch == "\\" and i + 1 < n:
                out.append(text[i : i + 2])
                i += 2
                continue
            if ch == '"':
                in_str = False
            out.append(ch)
            i += 1
            continue
        if text.startswith("//", i):
            nl = text.find("\n", i)
            if nl == -1:
                break
            out.append("\n")
            i = nl + 1
            continue
        if ch == '"':
            in_str = True
        out.append(ch)
        i += 1
    return "".join(out)


def read_package_version() -> str:
    pkg_path = Path(__file__).resolve().parent.parent / "package.blood"
    pkg_text = strip_line_comments(pkg_path.read_text(encoding="utf-8"))
    matches = re.findall(r'\bversion\s*:\s*"([^"]+)"', pkg_text)
    check(
        len(matches) == 1,
        f"expected single version in {pkg_path}, got {matches}",
    )
    return matches[0]


# ---------------------------------------------------------------------------
# 1. Concurrent first-run initialization stress (5 rounds x 8 processes)
# ---------------------------------------------------------------------------


def verify_concurrent_first_run_init(bin_path: Path, base_dir: Path) -> dict[str, Any]:
    rounds = 5
    procs_per_round = 8
    total_ok = 0

    for r in range(rounds):
        rdir = base_dir / f"init_round_{r}"
        repo = rdir / "repo"
        home = rdir / "home"
        repo.mkdir(parents=True)
        home.mkdir(parents=True)
        seed_fake_git_repo(repo, "init-demo")

        nested_dir = rdir / "fresh_root" / "nested_a" / "nested_b"
        db_path = nested_dir / "membox.db"
        env = sterile_env(home)
        barrier = threading.Barrier(procs_per_round)

        def launch_one(
            idx: int,
            b: threading.Barrier = barrier,
            rp: Path = repo,
            dp: Path = db_path,
            ev: dict[str, str] = env,
        ) -> tuple[int, str, str]:
            b.wait(timeout=15.0)
            cp = run_membox(
                bin_path,
                [
                    "remember",
                    f"concurrent first-run note {idx}",
                    "--topic",
                    f"init-{idx}",
                    "--db",
                    str(dp),
                ],
                cwd=rp,
                env=ev,
                timeout=30.0,
            )
            return (
                cp.returncode,
                cp.stdout.decode("utf-8", errors="replace"),
                cp.stderr.decode("utf-8", errors="replace"),
            )

        with ThreadPoolExecutor(max_workers=procs_per_round) as pool:
            results = list(pool.map(launch_one, range(procs_per_round)))

        for idx, (rc, _out, err) in enumerate(results):
            check(rc == 0, f"round {r} proc {idx} exited {rc}: {err}")
            check(err == "", f"round {r} proc {idx} non-empty stderr: {err}")
            total_ok += 1

        for d in [rdir / "fresh_root", rdir / "fresh_root" / "nested_a", nested_dir]:
            m = mode_bits(d)
            check(m == 0o700, f"round {r} dir {d} mode {oct(m)} != 0o700")
        db_mode = mode_bits(db_path)
        check(db_mode == 0o600, f"round {r} db mode {oct(db_mode)} != 0o600")
        machine_path = nested_dir / "machine-id"
        machine_id = machine_path.read_text(encoding="utf-8")
        check(
            re.fullmatch(r"[0-9a-f]{16}", machine_id) is not None,
            f"round {r} invalid machine-id content {machine_id!r}",
        )
        machine_mode = mode_bits(machine_path)
        check(
            machine_mode == 0o600,
            f"round {r} machine-id mode {oct(machine_mode)} != 0o600",
        )

        jmode = str(sqlite_scalar(db_path, "PRAGMA journal_mode;")).lower()
        sver = sqlite_scalar(
            db_path, "SELECT value FROM meta WHERE key = 'schema_version';"
        )
        integ = sqlite_scalar(db_path, "PRAGMA integrity_check;")
        check(jmode == "wal", f"round {r} journal_mode={jmode}")
        check(sver == "2", f"round {r} schema_version={sver}")
        check(integ == "ok", f"round {r} integrity_check={integ}")

    return {"rounds": rounds, "procs_per_round": procs_per_round, "succeeded": total_ok}


# ---------------------------------------------------------------------------
# 2. 8 writers x 100 remember stress + WAL / Busy contention (PRD 14.2)
# ---------------------------------------------------------------------------


def verify_concurrent_writers_stress(bin_path: Path, base_dir: Path) -> dict[str, Any]:
    wdir = base_dir / "writers_8x100"
    repo = wdir / "repo"
    home = wdir / "home"
    repo.mkdir(parents=True)
    home.mkdir(parents=True)
    seed_fake_git_repo(repo, "stress-repo")
    db_path = wdir / "store" / "membox.db"
    env = sterile_env(home)

    writers = 8
    per_writer = 100
    barrier = threading.Barrier(writers)

    def writer_loop(w: int) -> list[tuple[int, int, str]]:
        failures: list[tuple[int, int, str]] = []
        barrier.wait(timeout=15.0)
        for step in range(per_writer):
            kind = step % 4
            if kind == 0:
                args = [
                    "remember",
                    f"hot shared note writer-{w} step-{step}",
                    "--topic",
                    "shared-hot",
                    "--agent",
                    f"agent-{w}",
                    "--db",
                    str(db_path),
                ]
            elif kind == 1:
                args = [
                    "remember",
                    f"squad contended note writer-{w} step-{step}",
                    "--topic",
                    f"squad-{w % 2}",
                    "--agent",
                    f"agent-{w}",
                    "--db",
                    str(db_path),
                ]
            elif kind == 2:
                args = [
                    "remember",
                    f"lane evolution note writer-{w} step-{step}",
                    "--topic",
                    f"lane-{w}",
                    "--agent",
                    f"agent-{w}",
                    "--db",
                    str(db_path),
                ]
            else:
                args = [
                    "remember",
                    f"topicless unique note writer-{w} step-{step}",
                    "--agent",
                    f"agent-{w}",
                    "--db",
                    str(db_path),
                ]
            cp = run_membox(bin_path, args, cwd=repo, env=env, timeout=60.0)
            if cp.returncode != 0:
                failures.append((w, step, cp.stderr.decode("utf-8", errors="replace")))
        return failures

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=writers) as pool:
        all_failures = [
            item for sub in pool.map(writer_loop, range(writers)) for item in sub
        ]
    elapsed_s = time.perf_counter() - t0

    check(
        not all_failures, f"writer failures ({len(all_failures)}): {all_failures[:5]}"
    )

    conn = sqlite3.connect(str(db_path))
    try:
        total_rows = conn.execute("SELECT count(*) FROM memories;").fetchone()[0]
        active_rows = conn.execute(
            "SELECT count(*) FROM memories WHERE status = 'active';"
        ).fetchone()[0]
        fts_rows = conn.execute("SELECT count(*) FROM memories_fts;").fetchone()[0]
        dup_topics = conn.execute(
            "SELECT scope, topic, count(*) FROM memories "
            "WHERE topic IS NOT NULL AND status = 'active' "
            "GROUP BY scope, topic HAVING count(*) > 1;"
        ).fetchall()
        active_rowids = [
            r[0]
            for r in conn.execute(
                "SELECT rowid FROM memories WHERE status = 'active' ORDER BY rowid;"
            ).fetchall()
        ]
        fts_rowids = [
            r[0]
            for r in conn.execute(
                "SELECT rowid FROM memories_fts ORDER BY rowid;"
            ).fetchall()
        ]
        integ = conn.execute("PRAGMA integrity_check;").fetchone()[0]
    finally:
        conn.close()

    expected_total = writers * per_writer
    expected_topics = [("shared-hot", 200), ("squad-0", 100), ("squad-1", 100)] + [
        (f"lane-{w}", 25) for w in range(writers)
    ]
    expected_active = len(expected_topics) + (writers * 25)

    check(
        total_rows == expected_total, f"memories count {total_rows} != {expected_total}"
    )
    check(not dup_topics, f"duplicate active topics found: {dup_topics}")
    check(
        active_rows == expected_active,
        f"active count {active_rows} != {expected_active}",
    )
    check(
        fts_rows == active_rows,
        f"memories_fts count {fts_rows} != active {active_rows}",
    )
    check(
        active_rowids == fts_rowids,
        "memories_fts rowids diverge from active memories rowids",
    )
    check(integ == "ok", f"integrity_check={integ}")

    machine_id = (wdir / "store" / "machine-id").read_text(encoding="utf-8")
    check(
        re.fullmatch(r"[0-9a-f]{16}", machine_id) is not None,
        f"invalid stress machine-id {machine_id!r}",
    )
    event_dir = wdir / "store" / "events" / machine_id
    check(mode_bits(event_dir) == 0o700, "event machine directory is not 0700")
    events: list[dict[str, Any]] = []
    event_files = sorted(event_dir.glob("*.jsonl"))
    check(event_files, "no JSONL event files after concurrent writes")
    required_fields = {
        "v",
        "id",
        "machine",
        "seq",
        "at",
        "channel",
        "op",
        "scope",
        "scope_label",
        "memory",
        "topic",
        "note",
        "pinned",
        "recall_count",
        "kind",
        "why",
        "sources",
        "supersedes",
        "parents",
        "agent",
    }
    for event_file in event_files:
        check(mode_bits(event_file) == 0o600, f"{event_file} is not 0600")
        raw = event_file.read_bytes()
        check(raw.endswith(b"\n"), f"{event_file} has an unterminated final line")
        for physical_line in raw.splitlines(keepends=True):
            check(
                physical_line.endswith(b"\n"),
                f"{event_file} contains an unterminated/interleaved line",
            )
            event = json.loads(physical_line)
            check(
                required_fields.issubset(event.keys()),
                f"event missing required fields: {sorted(required_fields - event.keys())}",
            )
            events.append(event)

    check(len(events) == expected_total, f"event count {len(events)} != {expected_total}")
    events.sort(key=lambda item: item["seq"])
    check(
        [event["seq"] for event in events] == list(range(1, expected_total + 1)),
        "event sequences are not contiguous 1..800",
    )
    event_ids = [event["id"] for event in events]
    check(len(set(event_ids)) == expected_total, "duplicate event IDs found")
    for event in events:
        seq = event["seq"]
        check(event["id"] == f"ev_{machine_id}-{seq}", f"bad event ID at seq {seq}")
        check(event["machine"] == machine_id, f"bad machine at seq {seq}")
        check(event["channel"] == "shared", f"bad channel at seq {seq}")
        check(event["op"] in {"remember", "pin", "forget"}, f"bad op at seq {seq}")
        check(event["recall_count"] >= 0, f"negative recall_count at seq {seq}")
        check(event["parents"] == sorted(event["parents"]), f"unsorted parents at seq {seq}")

    # Every group is causally chained in the same order as serialized SQLite mutations.
    last_by_group: dict[tuple[str, str], str] = {}
    for event in events:
        if event["topic"] is None:
            group = (event["scope"], f"N:{event['note']}")
        else:
            group = (event["scope"], f"T:{event['topic']}")
        expected_parents = [] if group not in last_by_group else [last_by_group[group]]
        check(
            event["parents"] == expected_parents,
            f"bad parents at seq {event['seq']}: {event['parents']} != {expected_parents}",
        )
        last_by_group[group] = event["id"]

    conn = sqlite3.connect(str(db_path))
    try:
        last_seq = conn.execute(
            "SELECT value FROM meta WHERE key = 'last_seq';"
        ).fetchone()[0]
        pending_rows = conn.execute("SELECT count(*) FROM pending_event;").fetchone()[0]
        pending_count = conn.execute(
            "SELECT value FROM meta WHERE key = 'pending_count';"
        ).fetchone()[0]
        applied = conn.execute(
            "SELECT value FROM meta WHERE key = ?;", (f"applied:{machine_id}",)
        ).fetchone()[0]
        indexed_events = conn.execute("SELECT count(*) FROM event_index;").fetchone()[0]
    finally:
        conn.close()
    check(last_seq == str(expected_total), f"last_seq={last_seq}")
    check(pending_rows == 0, f"pending_event rows={pending_rows}")
    check(pending_count == "0", f"pending_count={pending_count}")
    check(applied == str(expected_total), f"applied marker={applied}")
    check(indexed_events == expected_total, f"event_index rows={indexed_events}")

    # Verify linear, acyclic, complete history chains via `membox history <topic> --json`.
    for topic, want_len in expected_topics:
        cp = run_membox(
            bin_path,
            ["history", topic, "--db", str(db_path), "--json"],
            cwd=repo,
            env=env,
        )
        check(cp.returncode == 0, f"history {topic} failed: {cp.stderr!r}")
        payload = json.loads(cp.stdout.decode("utf-8"))
        check(payload.get("ok") is True, f"history {topic} not ok: {payload}")
        items = payload["data"]["items"]
        check(len(items) == want_len, f"history {topic} len {len(items)} != {want_len}")
        seen_ids: set[str] = set()
        for idx, item in enumerate(items):
            iid = item["id"]
            check(iid not in seen_ids, f"cycle/duplicate id {iid} in {topic}")
            seen_ids.add(iid)
            if idx == 0:
                check(
                    item["supersedes_id"] is None, f"root of {topic} has supersedes_id"
                )
                check(
                    item["status"] == "superseded",
                    f"item 0 of {topic} status={item['status']}",
                )
            else:
                check(
                    item["supersedes_id"] == items[idx - 1]["id"],
                    f"broken supersedes_id link at {topic}[{idx}]",
                )
                want_status = "active" if idx + 1 == want_len else "superseded"
                check(
                    item["status"] == want_status,
                    f"{topic}[{idx}] status {item['status']} != {want_status}",
                )

    return {
        "total_writes": expected_total,
        "succeeded_writes": expected_total,
        "active_rows": active_rows,
        "fts_rows": fts_rows,
        "events_verified": len(events),
        "elapsed_s": round(elapsed_s, 3),
    }


def verify_cross_db_event_sequence(bin_path: Path, base_dir: Path) -> dict[str, Any]:
    """Two DB files in one data directory must share event IDs and outbox recovery."""
    root = base_dir / "cross_db_events"
    repo = root / "repo"
    home = root / "home"
    store = root / "store"
    repo.mkdir(parents=True)
    home.mkdir(parents=True)
    seed_fake_git_repo(repo, "cross-db-demo")
    db_paths = [store / "a.db", store / "b.db"]
    env = sterile_env(home)
    writers = 8
    per_writer = 25
    barrier = threading.Barrier(writers)

    def worker(w: int) -> tuple[int, bytes]:
        db_path = db_paths[w // 4]
        barrier.wait(timeout=15.0)
        for step in range(per_writer):
            cp = run_membox(
                bin_path,
                [
                    "remember",
                    f"cross db note {w}-{step}",
                    "--agent",
                    f"cross-agent-{w}",
                    "--db",
                    str(db_path),
                ],
                cwd=repo,
                env=env,
                timeout=60.0,
            )
            if cp.returncode != 0:
                return (cp.returncode, cp.stderr)
        return (0, b"")

    with ThreadPoolExecutor(max_workers=writers) as pool:
        results = list(pool.map(worker, range(writers)))
    failures = [item for item in results if item[0] != 0]
    check(not failures, f"cross-db writer failures: {failures[:3]}")

    machine_id = (store / "machine-id").read_text(encoding="utf-8")
    event_dir = store / "events" / machine_id
    physical_events: list[dict[str, Any]] = []
    per_file_sequences: list[list[int]] = []
    for event_file in sorted(event_dir.glob("*.jsonl")):
        raw = event_file.read_bytes()
        check(raw.endswith(b"\n"), f"{event_file} missing final newline")
        file_sequences: list[int] = []
        for line in raw.splitlines():
            event = json.loads(line)
            check(event["machine"] == machine_id, "cross-db event has another machine ID")
            file_sequences.append(event["seq"])
            physical_events.append(event)
        check(
            file_sequences == sorted(file_sequences),
            f"physical event order regressed in {event_file}: {file_sequences}",
        )
        per_file_sequences.append(file_sequences)

    total = writers * per_writer
    check(len(physical_events) == total, f"cross-db events {len(physical_events)} != {total}")
    seqs = [event["seq"] for event in physical_events]
    check(seqs == sorted(seqs), f"physical JSONL sequence order regressed: {seqs}")
    check(
        sorted(seqs) == list(range(1, total + 1)),
        f"cross-db sequences are not unique contiguous 1..{total}",
    )
    check(
        len({event["id"] for event in physical_events}) == total,
        "cross-db duplicate event IDs",
    )

    max_last_seq = 0
    for db_path in db_paths:
        conn = sqlite3.connect(str(db_path))
        try:
            active = conn.execute(
                "SELECT count(*) FROM memories WHERE status = 'active';"
            ).fetchone()[0]
            pending = conn.execute("SELECT count(*) FROM pending_event;").fetchone()[0]
            last_seq = int(
                conn.execute(
                    "SELECT value FROM meta WHERE key = 'last_seq';"
                ).fetchone()[0]
            )
            pending_count = int(
                conn.execute(
                    "SELECT value FROM meta WHERE key = 'pending_count';"
                ).fetchone()[0]
            )
        finally:
            conn.close()
        check(active == 4 * per_writer, f"{db_path} active rows {active}")
        check(pending == 0 and pending_count == 0, f"{db_path} outbox not drained")
        max_last_seq = max(max_last_seq, last_seq)
    check(max_last_seq == total, f"max DB last_seq {max_last_seq} != {total}")
    return {"db_files": len(db_paths), "events": len(physical_events), "sequences": seqs[:3] + ["...", seqs[-1]]}


def verify_wal_busy_contention(bin_path: Path, base_dir: Path) -> dict[str, Any]:
    bdir = base_dir / "busy_contention"
    repo = bdir / "repo"
    home = bdir / "home"
    repo.mkdir(parents=True)
    home.mkdir(parents=True)
    seed_fake_git_repo(repo, "busy-repo")
    db_path = bdir / "store" / "membox.db"
    env = sterile_env(home)

    # Seed initial DB state (1 active row).
    seed_cp = run_membox(
        bin_path,
        [
            "remember",
            "Initial seed row.",
            "--topic",
            "seed-one",
            "--db",
            str(db_path),
            "--json",
        ],
        cwd=repo,
        env=env,
    )
    check(seed_cp.returncode == 0, f"busy seed failed: {seed_cp.stderr!r}")

    # Subcase B1: external ~400 ms BEGIN IMMEDIATE write lock -> busy_timeout + retry succeeds.
    locked_ev = threading.Event()

    def hold_brief_lock() -> None:
        conn = sqlite3.connect(str(db_path), timeout=30.0, isolation_level=None)
        try:
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute("INSERT INTO meta(key, value) VALUES ('transient_lock', '1');")
            locked_ev.set()
            time.sleep(0.42)
            conn.execute("ROLLBACK;")
        finally:
            conn.close()

    holder = threading.Thread(target=hold_brief_lock, daemon=True)
    holder.start()
    check(
        locked_ev.wait(timeout=5.0),
        "brief lock holder failed to acquire BEGIN IMMEDIATE",
    )
    t0 = time.perf_counter()
    ok_cp = run_membox(
        bin_path,
        [
            "remember",
            "Write succeeded after 400ms contention.",
            "--topic",
            "contended-ok",
            "--db",
            str(db_path),
            "--json",
        ],
        cwd=repo,
        env=env,
    )
    brief_wait_ms = (time.perf_counter() - t0) * 1000.0
    holder.join(timeout=5.0)

    check(
        ok_cp.returncode == 0,
        f"400ms contended write failed ({ok_cp.returncode}): {ok_cp.stderr!r}",
    )
    check(
        sqlite_scalar(db_path, "SELECT count(*) FROM memories;") == 2,
        "expected 2 rows after B1",
    )
    check(
        sqlite_scalar(db_path, "SELECT count(*) FROM memories_fts;") == 2,
        "expected 2 fts rows after B1",
    )
    check(
        sqlite_scalar(
            db_path, "SELECT count(*) FROM meta WHERE key = 'transient_lock';"
        )
        == 0,
        "external rollback leaked transient_lock",
    )

    # Subcase B2: external BEGIN IMMEDIATE write lock held past timeout/retries -> exit 4, zero partial writes.
    locked_long_ev = threading.Event()
    release_long_ev = threading.Event()

    def hold_long_lock() -> None:
        conn = sqlite3.connect(str(db_path), timeout=90.0, isolation_level=None)
        try:
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute("INSERT INTO meta(key, value) VALUES ('long_lock', '1');")
            locked_long_ev.set()
            release_long_ev.wait(timeout=90.0)
            conn.execute("ROLLBACK;")
        finally:
            conn.close()

    long_holder = threading.Thread(target=hold_long_lock, daemon=True)
    long_holder.start()
    check(
        locked_long_ev.wait(timeout=5.0),
        "long lock holder failed to acquire BEGIN IMMEDIATE",
    )
    t1 = time.perf_counter()
    try:
        busy_cp = run_membox(
            bin_path,
            [
                "remember",
                "Write must abort cleanly when lock exceeds retries.",
                "--topic",
                "busy-abort",
                "--db",
                str(db_path),
                "--json",
            ],
            cwd=repo,
            env=env,
            timeout=75.0,
        )
    finally:
        release_long_ev.set()
        long_holder.join(timeout=10.0)
    busy_elapsed_s = time.perf_counter() - t1

    check(
        busy_cp.returncode == 4,
        f"expected exit 4 on persistent busy lock, got {busy_cp.returncode}",
    )
    busy_payload = json.loads(busy_cp.stdout.decode("utf-8"))
    check(busy_payload.get("ok") is False, f"expected ok=false on busy: {busy_payload}")
    check(
        busy_payload.get("error", {}).get("message") == "database busy, retry",
        f"unexpected busy error payload: {busy_payload}",
    )
    check(
        sqlite_scalar(db_path, "SELECT count(*) FROM memories;") == 2,
        "partial write leaked into memories",
    )
    check(
        sqlite_scalar(db_path, "SELECT count(*) FROM memories_fts;") == 2,
        "partial write leaked into fts",
    )
    check(
        sqlite_scalar(db_path, "PRAGMA integrity_check;") == "ok",
        "integrity_check failed after busy abort",
    )

    return {
        "brief_lock_wait_ms": round(brief_wait_ms, 1),
        "busy_exhaustion_exit_code": busy_cp.returncode,
        "busy_exhaustion_s": round(busy_elapsed_s, 2),
    }


# ---------------------------------------------------------------------------
# 3. Binary-level E2E user contract flows
# ---------------------------------------------------------------------------


def verify_binary_e2e_flows(bin_path: Path, base_dir: Path) -> dict[str, Any]:
    edir = base_dir / "e2e_flows"
    repo = edir / "repo"
    home = edir / "home"
    repo.mkdir(parents=True)
    home.mkdir(parents=True)
    seed_fake_git_repo(repo, "e2e-demo")
    db_path = edir / "data" / "membox.db"
    env = sterile_env(home, {"MEMBOX_DB": str(db_path), "MEMBOX_AGENT": "opencode"})

    # 3.0 CLI --version matches package.blood
    expected_version = read_package_version()
    ver_cp = run_membox(bin_path, ["--version"], repo, env)
    check(
        ver_cp.returncode == 0,
        f"membox --version exited {ver_cp.returncode}: {ver_cp.stderr!r}",
    )
    check(
        ver_cp.stdout.decode("utf-8") == f"membox {expected_version}\n",
        f"unexpected --version stdout: {ver_cp.stdout!r}",
    )
    check(
        ver_cp.stderr == b"",
        f"membox --version emitted stderr: {ver_cp.stderr!r}",
    )

    # 3.1 CJK 2-char interior substring & bilingual English/CJK recall (human + --json)
    cjk_note = "\u90e8\u7f72\u5206\u652f\u6d41\u7a0b\u5fc5\u987b\u68c0\u67e5\u6d4b\u8bd5\u73af\u5883"
    bi_note = "Run Postgres 5433 smoke suite before \u7070\u5ea6\u53d1\u5e03\u9a8c\u8bc1 signoff."
    cjk_interior = "\u6d41\u7a0b"
    bi_interior = "\u53d1\u5e03"

    r1 = run_membox(
        bin_path, ["remember", cjk_note, "--topic", "cjk-flow", "--json"], repo, env
    )
    r2 = run_membox(
        bin_path,
        ["remember", bi_note, "--topic", "bilingual-check", "--json"],
        repo,
        env,
    )
    check(
        r1.returncode == 0 and r2.returncode == 0,
        "failed seeding CJK/bilingual memories",
    )

    rec_cjk_js = run_membox(bin_path, ["recall", cjk_interior, "--json"], repo, env)
    check(rec_cjk_js.returncode == 0, "CJK recall --json failed")
    cjk_results = json.loads(rec_cjk_js.stdout.decode("utf-8"))["data"]["results"]
    check(
        len(cjk_results) == 1 and cjk_results[0]["topic"] == "cjk-flow",
        f"bad CJK hit: {cjk_results}",
    )

    rec_bi_en = run_membox(bin_path, ["recall", "Postgres", "--json"], repo, env)
    rec_bi_zh = run_membox(bin_path, ["recall", bi_interior], repo, env)
    check(
        rec_bi_en.returncode == 0 and rec_bi_zh.returncode == 0,
        "bilingual recall failed",
    )
    en_results = json.loads(rec_bi_en.stdout.decode("utf-8"))["data"]["results"]
    check(
        len(en_results) == 1 and en_results[0]["topic"] == "bilingual-check",
        "English half of bilingual missed",
    )
    human_rec_text = rec_bi_zh.stdout.decode("utf-8")
    check(
        "bilingual-check" in human_rec_text,
        f"CJK half of bilingual missed: {human_rec_text}",
    )
    check("mb_" not in human_rec_text, f"human recall leaked mb_ ID: {human_rec_text}")
    check(
        REPO_HASH_RE.search(human_rec_text) is None,
        f"human recall leaked repo hash: {human_rec_text}",
    )

    human_brief_text = run_membox(bin_path, [], repo, env).stdout.decode("utf-8")
    check(
        "mb_" not in human_brief_text, f"human brief leaked mb_ ID: {human_brief_text}"
    )
    check(
        REPO_HASH_RE.search(human_brief_text) is None,
        f"human brief leaked repo hash: {human_brief_text}",
    )

    # 3.2 Topic evolution (3 versions) & idempotent retry (3 identical writes -> 1 row, unchanged: true)
    for idx in range(1, 4):
        cp = run_membox(
            bin_path,
            ["remember", f"Evolution stage v{idx} rule.", "--topic", "evo-topic"],
            repo,
            env,
        )
        check(cp.returncode == 0, f"evolution v{idx} failed")
    brief_after_evo = run_membox(bin_path, [], repo, env).stdout.decode("utf-8")
    check(
        "Evolution stage v3 rule." in brief_after_evo,
        "latest evolution missing from brief",
    )
    check(
        "Evolution stage v1 rule." not in brief_after_evo,
        "superseded v1 leaked into brief",
    )
    check(
        "Evolution stage v2 rule." not in brief_after_evo,
        "superseded v2 leaked into brief",
    )
    hist_evo = json.loads(
        run_membox(
            bin_path, ["history", "evo-topic", "--json"], repo, env
        ).stdout.decode("utf-8")
    )["data"]["items"]
    check(len(hist_evo) == 3, f"expected 3 history items, got {len(hist_evo)}")

    idem_ids: list[str] = []
    for idx in range(3):
        cp = run_membox(
            bin_path,
            [
                "remember",
                "Exact idempotent statement.",
                "--topic",
                "idem-topic",
                "--json",
            ],
            repo,
            env,
        )
        check(cp.returncode == 0, "idempotent remember failed")
        data = json.loads(cp.stdout.decode("utf-8"))["data"]
        idem_ids.append(data["id"])
        check(
            data["unchanged"] is (idx > 0),
            f"idem step {idx} unchanged={data['unchanged']}",
        )
    check(
        len(set(idem_ids)) == 1, f"idempotent retries created distinct IDs: {idem_ids}"
    )
    check(
        sqlite_scalar(
            db_path, "SELECT count(*) FROM memories WHERE topic = 'idem-topic';"
        )
        == 1,
        "idempotent retry inserted duplicate rows",
    )

    # 3.3 Topic-drift similarity hint (deploy-branch -> deployment-branch)
    check(
        run_membox(
            bin_path,
            [
                "remember",
                "Deploy from the release branch only.",
                "--topic",
                "deploy-branch",
            ],
            repo,
            env,
        ).returncode
        == 0,
        "seed deploy-branch failed",
    )
    drift_cp = run_membox(
        bin_path,
        [
            "remember",
            "Deploy from the release branch after green checks.",
            "--topic",
            "deployment-branch",
            "--json",
        ],
        repo,
        env,
    )
    check(drift_cp.returncode == 0, "deployment-branch remember failed")
    sims = json.loads(drift_cp.stdout.decode("utf-8"))["data"]["similar_topics"]
    check(
        any(s.get("topic") == "deploy-branch" for s in sims),
        f"deploy-branch missing in {sims}",
    )

    # 3.4 Brief prioritization (1 early pinned rule + 40 recent loose notes)
    prio_db = edir / "prio" / "membox.db"
    prio_env = sterile_env(home, {"MEMBOX_DB": str(prio_db)})
    check(
        run_membox(
            bin_path,
            [
                "remember",
                "Tag releases only from main after CI is green.",
                "--topic",
                "release-gate",
                "--pin",
            ],
            repo,
            prio_env,
        ).returncode
        == 0,
        "pinned seed failed",
    )
    for i in range(40):
        check(
            run_membox(
                bin_path,
                [
                    "remember",
                    f"Recent loose scratch observation {i:02d} padding text for brief window test.",
                ],
                repo,
                prio_env,
            ).returncode
            == 0,
            f"loose note {i} failed",
        )
    prio_cli = run_membox(bin_path, [], repo, prio_env).stdout.decode("utf-8")
    check(len(prio_cli.encode("utf-8")) <= 4096, "bare membox exceeded 4096 bytes")
    check(
        "#1 * release-gate" in prio_cli,
        f"pinned rule not #1 in CLI brief: {prio_cli[:200]}",
    )

    mcp_prio_in = (
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "e2e", "version": "1.0"},
                },
            }
        )
        + "\n"
        + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
        + "\n"
        + json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "brief", "arguments": {}},
            }
        )
        + "\n"
    ).encode("utf-8")
    mcp_prio_cp = run_membox(bin_path, ["mcp"], repo, prio_env, stdin_data=mcp_prio_in)
    check(
        mcp_prio_cp.returncode == 0 and mcp_prio_cp.stderr == b"",
        "MCP prio brief failed",
    )
    mcp_prio_lines = [
        ln for ln in mcp_prio_cp.stdout.decode("utf-8").splitlines() if ln
    ]
    mcp_prio_sc = json.loads(mcp_prio_lines[1])["result"]["structuredContent"]
    check(mcp_prio_sc["bytes"] <= 4096, "MCP brief exceeded 4096 bytes")
    check(
        mcp_prio_sc["items"][0]["topic"] == "release-gate",
        "pinned rule not #1 in MCP brief",
    )

    # 3.5 Over-budget UTF-8 truncation (max_bytes: 512 via MCP brief on long CJK notes)
    trunc_db = edir / "trunc" / "membox.db"
    trunc_env = sterile_env(home, {"MEMBOX_DB": str(trunc_db)})
    long_cjk = cjk_note * 12
    for idx in range(4):
        check(
            run_membox(
                bin_path,
                ["remember", long_cjk, "--topic", f"long-cjk-{idx}"],
                repo,
                trunc_env,
            ).returncode
            == 0,
            "seed long CJK failed",
        )
    mcp_trunc_in = (
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "e2e", "version": "1.0"},
                },
            }
        )
        + "\n"
        + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
        + "\n"
        + json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "brief", "arguments": {"max_bytes": 512}},
            }
        )
        + "\n"
    ).encode("utf-8")
    mcp_trunc_cp = run_membox(
        bin_path, ["mcp"], repo, trunc_env, stdin_data=mcp_trunc_in
    )
    check(
        mcp_trunc_cp.returncode == 0 and mcp_trunc_cp.stderr == b"",
        "MCP 512B brief failed",
    )
    trunc_res = json.loads(mcp_trunc_cp.stdout.decode("utf-8").splitlines()[1])[
        "result"
    ]
    trunc_txt = trunc_res["content"][0]["text"]
    trunc_sc = trunc_res["structuredContent"]
    trunc_utf8_len = len(trunc_txt.encode("utf-8"))
    check(
        trunc_utf8_len == trunc_sc["bytes"] <= 512, f"bad 512B budget: {trunc_utf8_len}"
    )
    check(
        "(+" in trunc_txt and "more, use recall)" in trunc_txt,
        f"missing footer: {trunc_txt}",
    )

    # 3.6 Target resolution (forget <topic>, repeat forget, history 2, missing target exit 3)
    h2_cp = run_membox(bin_path, ["history", "2", "--json"], repo, env)
    check(h2_cp.returncode == 0, f"history 2 failed: {h2_cp.stderr!r}")
    fg1 = run_membox(bin_path, ["forget", "evo-topic", "--json"], repo, env)
    fg2 = run_membox(bin_path, ["forget", "evo-topic", "--json"], repo, env)
    check(fg1.returncode == 0 and fg2.returncode == 0, "forget evo-topic failed")
    check(
        json.loads(fg1.stdout.decode("utf-8"))["data"]["unchanged"] is False,
        "first forget unchanged",
    )
    check(
        json.loads(fg2.stdout.decode("utf-8"))["data"]["unchanged"] is True,
        "repeat forget not unchanged",
    )
    miss_fg = run_membox(bin_path, ["forget", "nonexistent-target"], repo, env)
    miss_hi = run_membox(bin_path, ["history", "nonexistent-target"], repo, env)
    check(
        miss_fg.returncode == 3 and miss_hi.returncode == 3,
        "missing target did not exit 3",
    )

    # 3.7 Zero-config auto-creation after deleting DB directory (0700 dir, 0600 file, exit 0)
    zc_home = edir / "zc_home"
    zc_data_dir = zc_home / ".local" / "share" / "membox"
    zc_env = sterile_env(zc_home)
    if zc_data_dir.exists():
        shutil.rmtree(zc_data_dir)
    zc_cp = run_membox(bin_path, [], repo, zc_env)
    check(zc_cp.returncode == 0, f"zero-config cold start failed: {zc_cp.stderr!r}")
    check(mode_bits(zc_data_dir) == 0o700, f"zc dir mode {oct(mode_bits(zc_data_dir))}")
    check(mode_bits(zc_data_dir / "membox.db") == 0o600, "zc db mode != 0o600")
    shutil.rmtree(zc_data_dir)
    zc_cp2 = run_membox(bin_path, [], repo, zc_env)
    check(zc_cp2.returncode == 0, "re-creation after deleting DB dir failed")
    check(
        mode_bits(zc_data_dir) == 0o700
        and mode_bits(zc_data_dir / "membox.db") == 0o600,
        "re-created modes wrong",
    )

    # 3.8 membox connect in isolated fake HOME
    verify_connect_flow(bin_path, edir / "connect_case", repo)

    # 3.9 Real git init + git worktree add sharing repo memories and origin scope_label
    verify_real_git_worktree(bin_path, edir / "git_worktree")

    # 3.10 Live membox mcp subprocess stdio across protocol versions, pipelining, EOF & EPIPE
    verify_live_mcp_stdio(bin_path, edir / "mcp_stdio", repo)

    return {"flows_verified": 10}


def verify_connect_flow(bin_path: Path, cdir: Path, cwd: Path) -> None:
    home = cdir / "fake_home"
    empty_bin = cdir / "empty_bin"
    oc_dir = cdir / "opencode_override"
    pi_dir = cdir / "pi_override"
    claude_dir = cdir / "claude_override"
    codex_dir = cdir / "codex_override"
    cursor_dir = home / ".cursor"

    for d in [home, empty_bin, oc_dir, pi_dir, claude_dir, codex_dir, cursor_dir]:
        d.mkdir(parents=True, exist_ok=True)

    oc_cfg = oc_dir / "opencode.json"
    oc_agents = oc_dir / "AGENTS.md"
    claude_cfg = claude_dir / ".claude.json"
    claude_md = claude_dir / "CLAUDE.md"
    codex_cfg = codex_dir / "config.toml"
    codex_agents = codex_dir / "AGENTS.md"
    pi_cfg = pi_dir / "mcp.json"
    cursor_cfg = cursor_dir / "mcp.json"
    cursor_rule = cursor_dir / "rules" / "membox.mdc"

    oc_init = (
        '{\n  "$schema": "https://opencode.ai/config.json",\n'
        '  "model": "anthropic/claude-sonnet",\n'
        '  "mcp": {\n    "legacy-tool": { "type": "remote", "url": "https://example.invalid" }\n  }\n}\n'
    )
    claude_init = '{\n  "userID": "acct-42",\n  "mcpServers": {\n    "other": { "type": "stdio", "command": "echo" }\n  }\n}\n'
    codex_init = (
        '# preserve top comment\nmodel = "o3"\n\n'
        '[mcp_servers.other] # inline server comment\ncommand = "other"\n'
    )
    magpie_doc = (
        "<!-- magpie:begin -->\nManaged global instructions.\n<!-- magpie:end -->\n"
    )

    oc_cfg.write_text(oc_init, encoding="utf-8")
    oc_agents.write_text(magpie_doc, encoding="utf-8")
    fd = os.open(str(claude_cfg), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, claude_init.encode("utf-8"))
    finally:
        os.close(fd)
    os.chmod(claude_cfg, 0o600)
    claude_md.write_text("# local claude notes\n", encoding="utf-8")
    codex_cfg.write_text(codex_init, encoding="utf-8")
    codex_agents.write_text(magpie_doc, encoding="utf-8")

    cenv = {
        "HOME": str(home),
        "PATH": str(empty_bin),
        "OPENCODE_CONFIG": str(oc_cfg),
        "PI_CODING_AGENT_DIR": str(pi_dir),
        "CLAUDE_CONFIG_DIR": str(claude_dir),
        "CODEX_HOME": str(codex_dir),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
    }

    def find_backups() -> list[Path]:
        return sorted(p for p in cdir.rglob("*") if ".membox-bak." in p.name)

    # --dry-run makes zero filesystem mutations
    dry_cp = run_membox(bin_path, ["connect", "--dry-run"], cwd=cwd, env=cenv)
    check(dry_cp.returncode == 0, f"connect --dry-run failed: {dry_cp.stderr!r}")
    check(
        oc_cfg.read_text(encoding="utf-8") == oc_init, "dry-run mutated opencode.json"
    )
    check(
        claude_cfg.read_text(encoding="utf-8") == claude_init,
        "dry-run mutated .claude.json",
    )
    check(
        codex_cfg.read_text(encoding="utf-8") == codex_init,
        "dry-run mutated config.toml",
    )
    check(
        not pi_cfg.exists() and not cursor_cfg.exists() and not cursor_rule.exists(),
        "dry-run created files",
    )
    check(not find_backups(), f"dry-run created backups: {find_backups()}")

    # First --yes run
    yes1_cp = run_membox(bin_path, ["connect", "--yes"], cwd=cwd, env=cenv)
    yes1_out = yes1_cp.stdout.decode("utf-8")
    check(
        yes1_cp.returncode == 0,
        f"connect --yes failed: {yes1_out} / {yes1_cp.stderr!r}",
    )
    check("magpie" in yes1_out, f"expected magpie skip warning in output: {yes1_out}")

    # Verify backups & 0600 preservation on .claude.json
    check(
        mode_bits(claude_cfg) == 0o600,
        f".claude.json lost 0600 mode: {oct(mode_bits(claude_cfg))}",
    )
    claude_baks = list(claude_dir.glob(".claude.json.membox-bak.*"))
    check(len(claude_baks) == 1, f"expected 1 .claude.json backup, found {claude_baks}")
    check(
        mode_bits(claude_baks[0]) == 0o600,
        f".claude.json backup mode != 0600: {oct(mode_bits(claude_baks[0]))}",
    )
    check(
        len(list(oc_dir.glob("opencode.json.membox-bak.*"))) == 1,
        "missing opencode.json backup",
    )
    check(
        len(list(codex_dir.glob("config.toml.membox-bak.*"))) == 1,
        "missing config.toml backup",
    )

    # Verify unrelated keys & TOML comments preserved
    oc_parsed = json.loads(oc_cfg.read_text(encoding="utf-8"))
    check(
        oc_parsed["model"] == "anthropic/claude-sonnet", "opencode unrelated key lost"
    )
    check("legacy-tool" in oc_parsed["mcp"], "opencode legacy mcp entry lost")
    check(
        oc_parsed["mcp"]["servers"]["membox"]["environment"]["MEMBOX_AGENT"]
        == "opencode",
        "opencode membox entry invalid",
    )

    claude_parsed = json.loads(claude_cfg.read_text(encoding="utf-8"))
    check(claude_parsed["userID"] == "acct-42", ".claude.json userID lost")
    check("other" in claude_parsed["mcpServers"], ".claude.json sibling server lost")
    check(
        claude_parsed["mcpServers"]["membox"]["env"]["MEMBOX_AGENT"] == "claude-code",
        "claude membox entry invalid",
    )

    codex_after = codex_cfg.read_text(encoding="utf-8")
    for needle in [
        "# preserve top comment",
        "# inline server comment",
        'model = "o3"',
        "[mcp_servers.membox]",
        'MEMBOX_AGENT = "codex"',
    ]:
        check(needle in codex_after, f"codex config missing {needle!r}: {codex_after}")

    check(
        json.loads(pi_cfg.read_text(encoding="utf-8"))["mcpServers"]["membox"]["env"][
            "MEMBOX_AGENT"
        ]
        == "pi",
        "pi entry bad",
    )
    check(
        json.loads(cursor_cfg.read_text(encoding="utf-8"))["mcpServers"]["membox"][
            "env"
        ]["MEMBOX_AGENT"]
        == "cursor",
        "cursor entry bad",
    )

    # Verify magpie-managed AGENTS.md skipped untouched, normal CLAUDE.md appended, Cursor .mdc created
    check(
        oc_agents.read_text(encoding="utf-8") == magpie_doc,
        "magpie opencode AGENTS.md was modified",
    )
    check(
        codex_agents.read_text(encoding="utf-8") == magpie_doc,
        "magpie codex AGENTS.md was modified",
    )
    check(
        INSTRUCTION_LINE in claude_md.read_text(encoding="utf-8"),
        "CLAUDE.md missing instruction line",
    )
    mdc_text = cursor_rule.read_text(encoding="utf-8")
    check(
        "alwaysApply: true" in mdc_text and INSTRUCTION_LINE in mdc_text,
        f"bad cursor rule: {mdc_text}",
    )

    backups_after_first = find_backups()
    # Sleep past 1-second timestamp boundary so any spurious backup would get a distinct filename.
    time.sleep(1.1)
    yes2_cp = run_membox(bin_path, ["connect", "--yes"], cwd=cwd, env=cenv)
    check(yes2_cp.returncode == 0, f"second connect --yes failed: {yes2_cp.stderr!r}")
    check(
        "already connected" in yes2_cp.stdout.decode("utf-8"),
        "second connect did not report already connected",
    )
    check(
        find_backups() == backups_after_first,
        "second connect --yes created unexpected new backups",
    )


def verify_real_git_worktree(bin_path: Path, gdir: Path) -> None:
    main_repo = gdir / "main_checkout"
    wt_repo = gdir / "linked_worktree"
    home = gdir / "home"
    main_repo.mkdir(parents=True)
    home.mkdir(parents=True)
    db_path = gdir / "shared.db"
    env = sterile_env(home, {"MEMBOX_DB": str(db_path)})

    def git(args: list[str], cwd: Path) -> None:
        cp = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            check=False,
        )
        check(
            cp.returncode == 0,
            f"git {args} failed: {cp.stderr.decode('utf-8', errors='replace')}",
        )

    git(["init"], main_repo)
    git(["config", "user.email", "test@example.invalid"], main_repo)
    git(["config", "user.name", "Membox Test"], main_repo)
    git(
        ["remote", "add", "origin", "https://github.com/acme/shared-brain.git"],
        main_repo,
    )
    (main_repo / "README.txt").write_text("seed\n", encoding="utf-8")
    git(["add", "README.txt"], main_repo)
    git(["commit", "-m", "initial"], main_repo)
    git(["worktree", "add", "-b", "wt-branch", str(wt_repo)], main_repo)

    w_cp = run_membox(
        bin_path,
        [
            "remember",
            "Worktree shared rule from main.",
            "--topic",
            "wt-rule",
            "--pin",
            "--json",
        ],
        cwd=main_repo,
        env=env,
    )
    check(w_cp.returncode == 0, f"main repo remember failed: {w_cp.stderr!r}")
    w_data = json.loads(w_cp.stdout.decode("utf-8"))["data"]
    check(w_data["scope_label"] == "shared-brain", f"unexpected scope_label: {w_data}")

    wt_sub = wt_repo / "nested" / "dir"
    wt_sub.mkdir(parents=True)
    b_cp = run_membox(bin_path, ["--json"], cwd=wt_sub, env=env)
    check(b_cp.returncode == 0, f"worktree brief failed: {b_cp.stderr!r}")
    b_data = json.loads(b_cp.stdout.decode("utf-8"))["data"]
    check(b_data["repo"] == "shared-brain", f"worktree repo label mismatch: {b_data}")
    check(
        len(b_data["items"]) == 1 and b_data["items"][0]["id"] == w_data["id"],
        "worktree missed main memory",
    )

    r_cp = run_membox(
        bin_path, ["recall", "Worktree", "--repo-only", "--json"], cwd=wt_repo, env=env
    )
    r_res = json.loads(r_cp.stdout.decode("utf-8"))["data"]["results"]
    check(
        len(r_res) == 1 and r_res[0]["scope"] == w_data["scope"],
        f"worktree scope mismatch: {r_res}",
    )


def verify_live_mcp_stdio(bin_path: Path, mdir: Path, repo: Path) -> None:
    home = mdir / "home"
    home.mkdir(parents=True)
    db_path = mdir / "mcp.db"
    env = sterile_env(home, {"MEMBOX_DB": str(db_path), "MEMBOX_AGENT": "codex"})

    # 1) Clean EOF exits 0 with empty stdout and empty stderr
    eof_cp = run_membox(bin_path, ["mcp"], cwd=repo, env=env, stdin_data=b"")
    check(
        eof_cp.returncode == 0 and eof_cp.stdout == b"" and eof_cp.stderr == b"",
        "MCP clean EOF failed",
    )

    # 2) 2025-06-18 and 2025-11-25 handshakes + pipelined requests + tools/list == 4 tools
    expected_version = read_package_version()
    for proto in ["2025-06-18", "2025-11-25"]:
        reqs = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": proto,
                    "capabilities": {},
                    "clientInfo": {"name": "verifier", "version": "0.1.0"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "remember",
                    "arguments": {
                        "note": f"Pipelined note for {proto}.",
                        "topic": f"pipe-{proto}",
                    },
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "recall", "arguments": {"query": "Pipelined"}},
            },
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "brief", "arguments": {}},
            },
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {"name": "forget", "arguments": {"target": f"pipe-{proto}"}},
            },
        ]
        raw_in = ("\n".join(json.dumps(r) for r in reqs) + "\n").encode("utf-8")
        cp = run_membox(bin_path, ["mcp"], cwd=repo, env=env, stdin_data=raw_in)
        check(cp.returncode == 0, f"MCP {proto} exited {cp.returncode}: {cp.stderr!r}")
        check(cp.stderr == b"", f"MCP {proto} emitted stderr: {cp.stderr!r}")
        lines = cp.stdout.decode("utf-8").splitlines()
        check(
            len(lines) == 6,
            f"MCP {proto} expected 6 JSON-RPC responses, got {len(lines)}",
        )
        parsed = [json.loads(line) for line in lines]
        for obj in parsed:
            check(obj.get("jsonrpc") == "2.0", f"non-JSON-RPC stdout line: {obj}")
        check(
            parsed[0]["result"]["protocolVersion"] == proto,
            f"echoed version != {proto}",
        )
        server_info = parsed[0]["result"]["serverInfo"]
        check(
            server_info.get("name") == "membox",
            f"MCP {proto} serverInfo.name != 'membox': {server_info}",
        )
        check(
            server_info.get("version") == expected_version,
            f"MCP {proto} serverInfo.version != {expected_version!r}: {server_info}",
        )
        tools = [t["name"] for t in parsed[1]["result"]["tools"]]
        check(
            tools == ["brief", "remember", "recall", "forget"],
            f"unexpected tools: {tools}",
        )

    # 3) 2026-07-28 modern server/discover + tools/list + -32601 on initialize
    modern_meta = {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {},
    }
    modern_reqs = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "server/discover",
            "params": {"_meta": modern_meta},
        },
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/list",
            "params": {"_meta": modern_meta},
        },
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "initialize",
            "params": {
                "protocolVersion": "2026-07-28",
                "capabilities": {},
                "clientInfo": {"name": "modern", "version": "1.0"},
                "_meta": modern_meta,
            },
        },
    ]
    mcp_mod = run_membox(
        bin_path,
        ["mcp"],
        cwd=repo,
        env=env,
        stdin_data=("\n".join(json.dumps(r) for r in modern_reqs) + "\n").encode(
            "utf-8"
        ),
    )
    check(
        mcp_mod.returncode == 0 and mcp_mod.stderr == b"",
        f"modern MCP failed: {mcp_mod.stderr!r}",
    )
    mod_objs = [json.loads(ln) for ln in mcp_mod.stdout.decode("utf-8").splitlines()]
    check(len(mod_objs) == 3, f"expected 3 modern responses, got {len(mod_objs)}")
    check(
        mod_objs[0]["result"]["resultType"] == "complete",
        "discover missing resultType=complete",
    )
    check(len(mod_objs[1]["result"]["tools"]) == 4, "modern tools/list != 4")
    check(
        mod_objs[2]["error"]["code"] == -32601,
        f"expected -32601 on modern initialize: {mod_objs[2]}",
    )

    # 4) Broken stdout pipe exits 0 with empty stderr
    proc = subprocess.Popen(
        [str(bin_path), "mcp"],
        cwd=str(repo),
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert (
        proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    )
    # Close stdout read end immediately so server writes encounter OS EPIPE.
    proc.stdout.close()
    burst = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "epipe", "version": "1.0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
    ] + [
        {"jsonrpc": "2.0", "id": 10 + i, "method": "tools/list", "params": {}}
        for i in range(120)
    ]
    try:
        proc.stdin.write(
            ("\n".join(json.dumps(r) for r in burst) + "\n").encode("utf-8")
        )
        proc.stdin.flush()
    except BrokenPipeError:
        pass
    try:
        proc.stdin.close()
    except BrokenPipeError:
        pass
    epipe_rc = proc.wait(timeout=15.0)
    epipe_err = proc.stderr.read()
    proc.stderr.close()
    check(epipe_rc == 0, f"broken stdout pipe exited {epipe_rc}: {epipe_err!r}")
    check(epipe_err == b"", f"broken stdout pipe wrote stderr: {epipe_err!r}")


def resolve_binary(bin_arg: str | None, repo_root: Path, build_tmp: Path) -> Path:
    if bin_arg:
        p = Path(bin_arg).resolve()
        check(
            p.is_file() and os.access(p, os.X_OK),
            f"--bin is not an executable file: {p}",
        )
        return p
    out_bin = build_tmp / "membox-release"
    print(f"[verify_e2e] building release binary -> {out_bin}", flush=True)
    cp = subprocess.run(
        ["blood", "build", "-o", str(out_bin)],
        cwd=str(repo_root),
        capture_output=True,
        check=False,
    )
    if cp.returncode != 0:
        sys.stderr.write(cp.stderr.decode("utf-8", errors="replace"))
        fail(f"blood build exited {cp.returncode}")
    return out_bin


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run membox concurrency stress and binary E2E checks."
    )
    parser.add_argument(
        "--bin", dest="bin_path", default=None, help="Path to release membox binary."
    )
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    with tempfile.TemporaryDirectory(prefix="membox-verify-e2e-") as raw_tmp:
        tmp_root = Path(raw_tmp)
        bin_path = resolve_binary(args.bin_path, repo_root, tmp_root / "build")

        print(
            "[1/5] Concurrent first-run initialization stress (5 rounds x 8 procs)...",
            flush=True,
        )
        init_stats = verify_concurrent_first_run_init(bin_path, tmp_root)
        print(f"      PASS: {init_stats}", flush=True)

        print(
            "[2/5] 8 writers x 100 remember concurrency stress (PRD 14.2 Case A)...",
            flush=True,
        )
        writer_stats = verify_concurrent_writers_stress(bin_path, tmp_root)
        print(f"      PASS: {writer_stats}", flush=True)

        print(
            "[3/5] Cross-DB shared event sequence stress...",
            flush=True,
        )
        cross_db_stats = verify_cross_db_event_sequence(bin_path, tmp_root)
        print(f"      PASS: {cross_db_stats}", flush=True)

        print(
            "[4/5] External WAL write-lock contention & retry/abort (Case B)...",
            flush=True,
        )
        busy_stats = verify_wal_busy_contention(bin_path, tmp_root)
        print(f"      PASS: {busy_stats}", flush=True)

        print(
            "[5/5] Binary-level E2E user contract flows (10 scenarios)...", flush=True
        )
        e2e_stats = verify_binary_e2e_flows(bin_path, tmp_root)
        print(f"      PASS: {e2e_stats}", flush=True)

        summary = {
            "ok": True,
            "init_stress": init_stats,
            "writers_8x100": writer_stats,
            "cross_db_events": cross_db_stats,
            "wal_busy_contention": busy_stats,
            "e2e_flows": e2e_stats,
        }
        print("\n=== verify_e2e SUMMARY ===")
        print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
