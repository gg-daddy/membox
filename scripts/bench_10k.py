#!/usr/bin/env python3
"""Reproducible 10,000-memory performance benchmark for membox (PRD 14.2).

Seeds the canonical 10,000-row SQLite fixture (7,000 active = 3,000 two-row
topic chains + 4,000 loose notes across current repo + global, plus 3,000
superseded rows, with memories_fts populated using membox's exact CJK bigram
tokenization) inside an isolated temporary directory and measures release-binary
wall-clock latencies (p50 / p95 / max). Python 3 stdlib only; strictly ASCII.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any


def is_cjk_cp(cp: int) -> bool:
    return (
        (0x3400 <= cp <= 0x4DBF)
        or (0x4E00 <= cp <= 0x9FFF)
        or (0xF900 <= cp <= 0xFAFF)
        or (0x20000 <= cp <= 0x2FA1F)
        or (0x3040 <= cp <= 0x309F)
        or (0x30A0 <= cp <= 0x30FF)
        or (0x31F0 <= cp <= 0x31FF)
        or (0x1100 <= cp <= 0x11FF)
        or (0x3130 <= cp <= 0x318F)
        or (0xAC00 <= cp <= 0xD7AF)
    )


def cjk_bigrams(text: str) -> str:
    """Exact port of membox.cjk_bigrams from src/search.blood."""
    tokens: list[str] = []
    in_run = False
    run_count = 0
    prev_ch = ""
    for ch in text:
        if is_cjk_cp(ord(ch)):
            if not in_run:
                in_run = True
                run_count = 1
                prev_ch = ch
            else:
                run_count += 1
                tokens.append(prev_ch + ch)
                prev_ch = ch
        else:
            if in_run and run_count == 1:
                tokens.append(prev_ch)
            in_run = False
            run_count = 0
    if in_run and run_count == 1:
        tokens.append(prev_ch)
    return " ".join(tokens)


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


def percentile_nearest_rank(sorted_vals: list[float], pct: float) -> float:
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    idx = min(n - 1, max(0, math.ceil((pct / 100.0) * n) - 1))
    return sorted_vals[idx]


def summarize_ms(samples_ms: list[float]) -> dict[str, float]:
    xs = sorted(samples_ms)
    return {
        "n": len(xs),
        "min_ms": round(xs[0], 2),
        "p50_ms": round(statistics.median(xs), 2),
        "p95_ms": round(percentile_nearest_rank(xs, 95.0), 2),
        "max_ms": round(xs[-1], 2),
        "mean_ms": round(statistics.fmean(xs), 2),
    }


def resolve_binary(bin_arg: str | None, repo_root: Path, build_tmp: Path) -> Path:
    if bin_arg:
        p = Path(bin_arg).resolve()
        if not (p.is_file() and os.access(p, os.X_OK)):
            raise RuntimeError(f"--bin is not an executable file: {p}")
        return p
    out_bin = build_tmp / "membox-release"
    build_tmp.mkdir(parents=True, exist_ok=True)
    print(f"[bench_10k] building release binary -> {out_bin}", flush=True)
    cp = subprocess.run(
        ["blood", "build", "-o", str(out_bin)],
        cwd=str(repo_root),
        capture_output=True,
        check=False,
    )
    if cp.returncode != 0:
        sys.stderr.write(cp.stderr.decode("utf-8", errors="replace"))
        raise RuntimeError(f"blood build exited {cp.returncode}")
    return out_bin


def seed_10k_fixture(
    bin_path: Path, repo_dir: Path, home_dir: Path, db_path: Path
) -> tuple[str, str]:
    git_dir = repo_dir / ".git"
    git_dir.mkdir(parents=True, exist_ok=True)
    (git_dir / "config").write_text(
        '[remote "origin"]\nurl = https://github.com/acme/membox.git\n',
        encoding="utf-8",
    )
    env = sterile_env(home_dir)

    # Probe via real membox binary so bsqlite creates exact WAL schema and reveals canonical scope.
    probe = subprocess.run(
        [
            str(bin_path),
            "remember",
            "Deploy from the release branch only.",
            "--topic",
            "deploy-branch",
            "--db",
            str(db_path),
            "--json",
        ],
        cwd=str(repo_dir),
        env=env,
        capture_output=True,
        check=True,
    )
    probe_data = json.loads(probe.stdout.decode("utf-8"))["data"]
    repo_scope: str = probe_data["scope"]
    repo_label: str = probe_data["scope_label"]

    rng = random.Random(20261230)
    agents = ["opencode", "claude-code", "codex", "cursor", "pi"]
    components = [
        "parser",
        "indexer",
        "scheduler",
        "worker",
        "router",
        "cache",
        "sandbox",
        "telemetry",
        "exporter",
        "validator",
        "gateway",
        "runner",
    ]
    verbs = [
        "validates",
        "normalizes",
        "serializes",
        "batches",
        "verifies",
        "guards",
        "bounds",
        "records",
        "audits",
        "isolates",
    ]
    cjk_phrases = [
        "\u90e8\u7f72\u5206\u652f\u6d41\u7a0b\u5fc5\u987b\u68c0\u67e5\u6d4b\u8bd5\u73af\u5883",
        "\u6570\u636e\u5e93\u7d22\u5f15\u8fc1\u79fb\u9700\u8981\u4e8b\u52a1\u4fdd\u62a4",
        "\u7070\u5ea6\u53d1\u5e03\u9a8c\u8bc1\u901a\u8fc7\u540e\u624d\u80fd\u5207\u6d41\u91cf",
        "\u63a5\u53e3\u8d85\u65f6\u91cd\u8bd5\u5fc5\u987b\u4fdd\u6301\u5e42\u7b49\u8bed\u4e49",
        "\u65e5\u5fd7\u8f93\u51fa\u4e25\u7981\u6253\u5370\u4efb\u4f55\u5bc6\u94a5\u51ed\u8bc1",
        "\u7f13\u5b58\u5931\u6548\u7b56\u7565\u91c7\u7528\u672c\u5730\u5355\u8c03\u65f6\u949f",
    ]

    base_ts = 1_790_000_000_000
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("BEGIN IMMEDIATE;")
        conn.execute("DELETE FROM memories_fts;")
        conn.execute("DELETE FROM memories;")

        rowid_seq = 1

        def insert_row(
            mem_id: str,
            scope: str,
            label: str,
            topic: str | None,
            note: str,
            pinned: int,
            recall_count: int,
            status: str,
            supersedes_id: str | None,
            agent: str,
            created_at: int,
        ) -> None:
            nonlocal rowid_seq
            rid = rowid_seq
            rowid_seq += 1
            conn.execute(
                "INSERT INTO memories("
                "rowid, id, scope, scope_label, topic, note, pinned, recall_count, "
                "status, supersedes_id, source_agent, created_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);",
                (
                    rid,
                    mem_id,
                    scope,
                    label,
                    topic,
                    note,
                    pinned,
                    recall_count,
                    status,
                    supersedes_id,
                    agent,
                    created_at,
                ),
            )
            if status == "active":
                fts_src = f"{topic} {note}" if topic is not None else note
                conn.execute(
                    "INSERT INTO memories_fts(rowid, topic, note, cjk) VALUES (?, ?, ?, ?);",
                    (rid, topic, note, cjk_bigrams(fts_src)),
                )

        # 3,000 two-row topic chains (2,100 repo + 900 global = 3,000 superseded + 3,000 active)
        for k in range(3000):
            is_repo = k < 2100
            sc = repo_scope if is_repo else "global"
            lbl = repo_label if is_repo else "global"
            topic = "deploy-branch" if k == 0 else f"chain-topic-{k:04d}"
            pinned = 1 if (k < 10 or (2100 <= k < 2105)) else 0
            agent1 = agents[k % len(agents)]
            agent2 = agents[(k + 1) % len(agents)]
            comp = components[k % len(components)]
            verb = verbs[k % len(verbs)]

            id_v1 = f"mb_{0x100000 + k:016x}"
            id_v2 = f"mb_{0x200000 + k:016x}"
            note_v1 = f"Legacy {comp} rule #{k}: {verb} draft requests in local mode."

            if k == 0:
                note_v2 = "Deploy from the release branch only."
            elif k < 20:
                note_v2 = (
                    f"Release branch rule #{k}: deploy only after green {comp} checks."
                )
            elif k % 90 == 1:
                note_v2 = f"Local {comp} integration tests require Postgres on port {5430 + (k % 9)}."
            elif k % 85 == 2:
                note_v2 = f"Coordinate release gate and schema migration for {comp} module #{k}."
            elif k % 75 == 3:
                cjk = cjk_phrases[k % len(cjk_phrases)]
                note_v2 = f"Module {comp} rule #{k}: {cjk}."
            else:
                cjk_tail = (
                    f" {cjk_phrases[(k // 7) % len(cjk_phrases)][4:]}"
                    if k % 9 == 0
                    else ""
                )
                note_v2 = (
                    f"Active {comp} guideline #{k}: {verb} structured payloads "
                    f"within deterministic byte limits.{cjk_tail}"
                )

            insert_row(
                id_v1,
                sc,
                lbl,
                topic,
                note_v1,
                pinned,
                k % 3,
                "superseded",
                None,
                agent1,
                base_ts + k * 1000,
            )
            insert_row(
                id_v2,
                sc,
                lbl,
                topic,
                note_v2,
                pinned,
                (k % 6) + 1,
                "active",
                id_v1,
                agent2,
                base_ts + 3_500_000 + k * 1000,
            )

        # 4,000 active topicless loose notes (2,800 repo + 1,200 global)
        for m in range(4000):
            is_repo = m < 2800
            sc = repo_scope if is_repo else "global"
            lbl = repo_label if is_repo else "global"
            id_loose = f"mb_{0x300000 + m:016x}"
            comp = components[rng.randrange(len(components))]
            verb = verbs[rng.randrange(len(verbs))]
            agent = agents[m % len(agents)]

            if m % 160 == 5:
                note = f"Scratch observation #{m}: Postgres fixture pool reset took {10 + (m % 30)}ms."
            elif m % 150 == 7:
                note = f"Session note #{m}: verified release tag after migration dry-run on {comp}."
            elif m % 130 == 11:
                note = f"CJK note #{m}: {cjk_phrases[m % len(cjk_phrases)]} ({comp})."
            else:
                note = (
                    f"Loose note #{m}: {comp} {verb} artifact batch {m * 3} "
                    f"without external runtime dependencies."
                )

            insert_row(
                id_loose,
                sc,
                lbl,
                None,
                note,
                0,
                m % 3,
                "active",
                None,
                agent,
                base_ts + 7_000_000 + m * 1000,
            )

        conn.execute("COMMIT;")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")

        total = conn.execute("SELECT count(*) FROM memories;").fetchone()[0]
        active = conn.execute(
            "SELECT count(*) FROM memories WHERE status = 'active';"
        ).fetchone()[0]
        superseded = conn.execute(
            "SELECT count(*) FROM memories WHERE status = 'superseded';"
        ).fetchone()[0]
        fts = conn.execute("SELECT count(*) FROM memories_fts;").fetchone()[0]
        if (total, active, superseded, fts) != (10000, 7000, 3000, 7000):
            raise RuntimeError(
                f"unexpected fixture counts: total={total} active={active} "
                f"superseded={superseded} fts={fts}"
            )
    finally:
        conn.close()

    return repo_scope, repo_label


def bench_cli_command(
    bin_path: Path,
    args: list[str],
    cwd: Path,
    env: dict[str, str],
    warmup: int,
    samples: int,
) -> list[float]:
    for _ in range(warmup):
        cp = subprocess.run(
            [str(bin_path), *args],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            check=False,
        )
        if cp.returncode != 0:
            raise RuntimeError(
                f"warmup failed ({args}): {cp.stderr.decode('utf-8', errors='replace')}"
            )

    times_ms: list[float] = []
    for _ in range(samples):
        t0 = time.perf_counter()
        cp = subprocess.run(
            [str(bin_path), *args],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            check=False,
        )
        t1 = time.perf_counter()
        if cp.returncode != 0:
            raise RuntimeError(
                f"bench failed ({args}): {cp.stderr.decode('utf-8', errors='replace')}"
            )
        times_ms.append((t1 - t0) * 1000.0)
    return times_ms


def bench_mcp_startup(
    bin_path: Path,
    db_path: Path,
    cwd: Path,
    env: dict[str, str],
    warmup: int,
    samples: int,
) -> tuple[list[float], list[float]]:
    init_frame = (
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "bench", "version": "0.1.0"},
                },
            }
        )
        + "\n"
        + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
        + "\n"
    ).encode("utf-8")
    brief_frame = (
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "brief", "arguments": {}},
            }
        )
        + "\n"
    ).encode("utf-8")

    init_ms_list: list[float] = []
    init_plus_brief_ms_list: list[float] = []

    for i in range(warmup + samples):
        t0 = time.perf_counter()
        proc = subprocess.Popen(
            [str(bin_path), "mcp", "--db", str(db_path)],
            cwd=str(cwd),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert (
            proc.stdin is not None
            and proc.stdout is not None
            and proc.stderr is not None
        )
        proc.stdin.write(init_frame)
        proc.stdin.flush()
        line1 = proc.stdout.readline()
        t_init = time.perf_counter()
        if not line1 or json.loads(line1.decode("utf-8")).get("id") != 1:
            raise RuntimeError(f"bad MCP initialize response: {line1!r}")

        proc.stdin.write(brief_frame)
        proc.stdin.flush()
        line2 = proc.stdout.readline()
        t_brief = time.perf_counter()
        if not line2 or json.loads(line2.decode("utf-8")).get("id") != 2:
            raise RuntimeError(f"bad MCP brief response: {line2!r}")

        proc.stdin.close()
        rc = proc.wait(timeout=15.0)
        err = proc.stderr.read()
        proc.stdout.close()
        proc.stderr.close()
        if rc != 0 or err:
            raise RuntimeError(f"MCP exited {rc} stderr={err!r}")

        if i >= warmup:
            init_ms_list.append((t_init - t0) * 1000.0)
            init_plus_brief_ms_list.append((t_brief - t0) * 1000.0)

    return init_ms_list, init_plus_brief_ms_list


def bench_similarity_overhead(
    bin_path: Path,
    clean_db_path: Path,
    work_dir: Path,
    cwd: Path,
    env: dict[str, str],
    warmup: int,
    samples: int,
) -> dict[str, list[float]]:
    work_dir.mkdir(parents=True, exist_ok=True)
    mcp_db = work_dir / "mcp_sim_10k.db"
    cli_db = work_dir / "cli_sim_10k.db"
    shutil.copy2(clean_db_path, mcp_db)
    shutil.copy2(clean_db_path, cli_db)

    # Part A: In-session MCP remember pairs to isolate similarity discovery cost without spawn jitter.
    proc = subprocess.Popen(
        [str(bin_path), "mcp", "--db", str(mcp_db)],
        cwd=str(cwd),
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert (
        proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    )

    def rpc(
        req_id: int, method: str, params: dict[str, Any]
    ) -> tuple[float, dict[str, Any]]:
        assert proc.stdin is not None and proc.stdout is not None
        line = (
            json.dumps(
                {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}
            )
            + "\n"
        ).encode("utf-8")
        t0 = time.perf_counter()
        proc.stdin.write(line)
        proc.stdin.flush()
        resp_raw = proc.stdout.readline()
        t1 = time.perf_counter()
        if not resp_raw:
            raise RuntimeError("unexpected EOF from membox mcp during similarity bench")
        return (t1 - t0) * 1000.0, json.loads(resp_raw.decode("utf-8"))

    _, init_resp = rpc(
        1,
        "initialize",
        {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "sim-bench", "version": "0.1.0"},
        },
    )
    if "result" not in init_resp:
        raise RuntimeError(f"MCP init failed: {init_resp}")
    proc.stdin.write(
        (
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"
        ).encode("utf-8")
    )
    proc.stdin.flush()

    mcp_evolve_ms: list[float] = []
    mcp_minimal_insert_ms: list[float] = []
    mcp_new_sim_ms: list[float] = []
    mcp_delta_vs_evolve_ms: list[float] = []
    mcp_delta_vs_insert_ms: list[float] = []

    def reset_db(target_db: Path) -> None:
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(target_db) + suffix)
            if sidecar.exists():
                sidecar.unlink()
        shutil.copy2(clean_db_path, target_db)

    req_id = 10
    total_iters = warmup + samples
    for i in range(total_iters):
        evolve_note = f"Update active component guideline cleanly ({i})."
        drift_note = f"Deploy from the release branch only ({i})."
        # 1) Evolve existing active topic on pristine 10k DB (no similarity check executed)
        reset_db(mcp_db)
        req_id += 1
        dt_evolve, r_ev = rpc(
            req_id,
            "tools/call",
            {
                "name": "remember",
                "arguments": {
                    "topic": f"chain-topic-{100 + i:04d}",
                    "note": evolve_note,
                },
            },
        )
        if r_ev.get("result", {}).get("isError"):
            raise RuntimeError(f"evolve call failed: {r_ev}")

        # 2) New topic with 1-byte punctuation note on pristine 10k DB (same INSERT tx path, zero FTS hits)
        reset_db(mcp_db)
        req_id += 1
        dt_min, r_min = rpc(
            req_id,
            "tools/call",
            {
                "name": "remember",
                "arguments": {"topic": f"zzmcp{i:04d}", "note": "."},
            },
        )
        if r_min.get("result", {}).get("isError"):
            raise RuntimeError(f"minimal insert call failed: {r_min}")

        # 3) New topic with realistic drift terms on pristine 10k DB (2 FTS probes + PK hydration + scoring)
        reset_db(mcp_db)
        req_id += 1
        dt_sim, r_sim = rpc(
            req_id,
            "tools/call",
            {
                "name": "remember",
                "arguments": {
                    "topic": f"deployment-branch-{i:03d}",
                    "note": drift_note,
                },
            },
        )
        sc = r_sim.get("result", {}).get("structuredContent", {})
        sims = sc.get("similar_topics", [])
        if not any(s.get("topic") == "deploy-branch" for s in sims):
            raise RuntimeError(
                f"expected deploy-branch similarity hit on 10k DB (iter {i}), got: {sims}"
            )

        if i >= warmup:
            mcp_evolve_ms.append(dt_evolve)
            mcp_minimal_insert_ms.append(dt_min)
            mcp_new_sim_ms.append(dt_sim)
            mcp_delta_vs_evolve_ms.append(max(0.0, dt_sim - dt_evolve))
            mcp_delta_vs_insert_ms.append(max(0.0, dt_sim - dt_min))

    proc.stdin.close()
    rc = proc.wait(timeout=15.0)
    err = proc.stderr.read()
    proc.stdout.close()
    proc.stderr.close()
    if rc != 0 or err:
        raise RuntimeError(f"MCP sim bench exited {rc}: {err!r}")

    # Part B: End-to-end CLI remember on pristine 10k DB (evolve, minimal new-topic, similarity new-topic)
    cli_evolve_ms: list[float] = []
    cli_min_insert_ms: list[float] = []
    cli_new_sim_ms: list[float] = []
    cli_delta_vs_insert_ms: list[float] = []
    for i in range(total_iters):
        evolve_note = f"Update active component guideline cleanly ({i})."
        drift_note = f"Deploy from the release branch only ({i})."
        reset_db(cli_db)
        t0 = time.perf_counter()
        cp_ev = subprocess.run(
            [
                str(bin_path),
                "remember",
                evolve_note,
                "--topic",
                f"chain-topic-{500 + i:04d}",
                "--db",
                str(cli_db),
                "--json",
            ],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            check=False,
        )
        t1 = time.perf_counter()
        if cp_ev.returncode != 0:
            raise RuntimeError(f"CLI evolve remember failed: {cp_ev.stderr!r}")

        reset_db(cli_db)
        t_m0 = time.perf_counter()
        cp_min = subprocess.run(
            [
                str(bin_path),
                "remember",
                ".",
                "--topic",
                f"zzcli{i:04d}",
                "--db",
                str(cli_db),
                "--json",
            ],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            check=False,
        )
        t_m1 = time.perf_counter()
        if cp_min.returncode != 0:
            raise RuntimeError(f"CLI minimal insert remember failed: {cp_min.stderr!r}")

        reset_db(cli_db)
        t2 = time.perf_counter()
        cp_sim = subprocess.run(
            [
                str(bin_path),
                "remember",
                drift_note,
                "--topic",
                f"deployment-cli-{i:03d}",
                "--db",
                str(cli_db),
                "--json",
            ],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            check=False,
        )
        t3 = time.perf_counter()
        if cp_sim.returncode != 0:
            raise RuntimeError(f"CLI new-topic remember failed: {cp_sim.stderr!r}")
        cli_sims = json.loads(cp_sim.stdout.decode("utf-8"))["data"]["similar_topics"]
        if not any(s.get("topic") == "deploy-branch" for s in cli_sims):
            raise RuntimeError(
                f"CLI remember missed deploy-branch similarity hit (iter {i}): {cli_sims}"
            )

        if i >= warmup:
            ev_ms = (t1 - t0) * 1000.0
            mn_ms = (t_m1 - t_m0) * 1000.0
            nw_ms = (t3 - t2) * 1000.0
            cli_evolve_ms.append(ev_ms)
            cli_min_insert_ms.append(mn_ms)
            cli_new_sim_ms.append(nw_ms)
            cli_delta_vs_insert_ms.append(max(0.0, nw_ms - mn_ms))

    return {
        "mcp_remember_evolve_no_sim": mcp_evolve_ms,
        "mcp_remember_minimal_insert": mcp_minimal_insert_ms,
        "mcp_remember_new_with_sim": mcp_new_sim_ms,
        "mcp_similarity_extra_vs_evolve": mcp_delta_vs_evolve_ms,
        "mcp_similarity_extra_vs_insert": mcp_delta_vs_insert_ms,
        "cli_remember_evolve_no_sim": cli_evolve_ms,
        "cli_remember_minimal_insert": cli_min_insert_ms,
        "cli_remember_new_with_sim": cli_new_sim_ms,
        "cli_similarity_extra_vs_insert": cli_delta_vs_insert_ms,
    }


def print_table(metrics: dict[str, dict[str, Any]]) -> None:
    header = f"{'Metric':<36} {'N':>4} {'p50 (ms)':>10} {'p95 (ms)':>10} {'max (ms)':>10} {'Target':>14} {'Gate':>6}"
    print("\n" + header)
    print("-" * len(header))
    for name, m in metrics.items():
        target = m.get("target_str", "-")
        gate = "PASS" if m.get("pass", True) else "FAIL"
        print(
            f"{name:<36} {m['n']:>4} {m['p50_ms']:>10.2f} {m['p95_ms']:>10.2f} "
            f"{m['max_ms']:>10.2f} {target:>14} {gate:>6}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark membox on a 10,000-memory SQLite fixture."
    )
    parser.add_argument(
        "--bin", dest="bin_path", default=None, help="Path to release membox binary."
    )
    parser.add_argument(
        "--samples", type=int, default=25, help="Measured samples per workload (>= 25)."
    )
    parser.add_argument(
        "--warmup", type=int, default=3, help="Warmup iterations per workload."
    )
    parser.add_argument(
        "--json-out", default=None, help="Optional file path to write JSON results."
    )
    parser.add_argument(
        "--no-check-targets",
        action="store_true",
        help="Report timings without failing on PRD 14.2 target thresholds.",
    )
    args = parser.parse_args()
    if args.samples < 25:
        raise SystemExit("--samples must be >= 25 per acceptance criteria")

    cpus = os.cpu_count() or 1
    load1 = 0.0
    load5 = 0.0
    high_load = False
    if hasattr(os, "getloadavg"):
        load1, load5, load15 = os.getloadavg()
        high_load = (load1 > cpus) or (load5 > cpus)
        print(
            f"[bench_10k] Host loadavg: {load1:.2f} {load5:.2f} {load15:.2f} ({cpus} CPUs)",
            flush=True,
        )
        if high_load:
            msg = (
                f"[bench_10k] WARNING: host CPU load (1m={load1:.2f}, 5m={load5:.2f}) exceeds "
                f"{cpus} CPUs; wall-clock timings may be inflated.\n"
            )
            sys.stdout.write(msg)
            sys.stdout.flush()

    repo_root = Path(__file__).resolve().parent.parent
    with tempfile.TemporaryDirectory(prefix="membox-bench-10k-") as raw_tmp:
        tmp_root = Path(raw_tmp)
        bin_path = resolve_binary(args.bin_path, repo_root, tmp_root / "build")
        repo_dir = tmp_root / "repo"
        home_dir = tmp_root / "home"
        db_dir = tmp_root / "db"
        repo_dir.mkdir(parents=True)
        home_dir.mkdir(parents=True)
        db_dir.mkdir(parents=True)
        db_path = db_dir / "membox.db"

        print(
            "[bench_10k] Seeding deterministic 10,000-memory SQLite fixture...",
            flush=True,
        )
        t_seed0 = time.perf_counter()
        repo_scope, repo_label = seed_10k_fixture(bin_path, repo_dir, home_dir, db_path)
        seed_s = time.perf_counter() - t_seed0
        db_size_bytes = db_path.stat().st_size
        print(
            f"[bench_10k] Seeded 10,000 rows (7,000 active, 3,000 superseded, "
            f"DB={db_size_bytes / (1024 * 1024):.2f} MiB) in {seed_s:.2f}s",
            flush=True,
        )

        # Keep an untouched snapshot of the 10k DB before recall_count updates for write benchmarks.
        clean_snapshot = tmp_root / "clean_10k_snapshot.db"
        shutil.copy2(db_path, clean_snapshot)

        env = sterile_env(home_dir, {"MEMBOX_AGENT": "opencode"})
        n = args.samples
        w = args.warmup

        print(
            f"[bench_10k] Measuring bare membox brief (warmup={w}, N={n})...",
            flush=True,
        )
        brief_ms = bench_cli_command(
            bin_path, ["--db", str(db_path)], repo_dir, env, w, n
        )

        print(
            f"[bench_10k] Measuring membox recall workloads (warmup={w}, N={n})...",
            flush=True,
        )
        recall_1en_ms = bench_cli_command(
            bin_path, ["recall", "postgres", "--db", str(db_path)], repo_dir, env, w, n
        )
        recall_2en_ms = bench_cli_command(
            bin_path,
            ["recall", "release migration", "--db", str(db_path)],
            repo_dir,
            env,
            w,
            n,
        )
        recall_cjk_ms = bench_cli_command(
            bin_path,
            ["recall", "\u90e8\u7f72\u5206\u652f", "--db", str(db_path)],
            repo_dir,
            env,
            w,
            n,
        )

        print(
            f"[bench_10k] Measuring membox mcp startup to first response (warmup={w}, N={n})...",
            flush=True,
        )
        mcp_init_ms, mcp_init_brief_ms = bench_mcp_startup(
            bin_path, db_path, repo_dir, env, w, n
        )

        print(
            f"[bench_10k] Measuring remember topic-drift similarity overhead (warmup={w}, N={n})...",
            flush=True,
        )
        sim_raw = bench_similarity_overhead(
            bin_path, clean_snapshot, tmp_root / "sim_work", repo_dir, env, w, n
        )

        def gated(
            samples_ms: list[float], p95_limit: float, label: str
        ) -> dict[str, Any]:
            st = summarize_ms(samples_ms)
            st["target_p95_ms"] = p95_limit
            st["target_str"] = label
            st["pass"] = st["p95_ms"] < p95_limit
            return st

        def info_only(samples_ms: list[float]) -> dict[str, Any]:
            st = summarize_ms(samples_ms)
            st["target_str"] = "(baseline)"
            st["pass"] = True
            return st

        metrics: dict[str, dict[str, Any]] = {
            "bare_membox_brief": gated(brief_ms, 50.0, "p95 < 50 ms"),
            "recall_1term_en": gated(recall_1en_ms, 50.0, "p95 < 50 ms"),
            "recall_2term_en": gated(recall_2en_ms, 50.0, "p95 < 50 ms"),
            "recall_cjk_3bigram": gated(recall_cjk_ms, 50.0, "p95 < 50 ms"),
            "mcp_startup_initialize": gated(mcp_init_ms, 100.0, "p95 < 100 ms"),
            "mcp_startup_plus_first_brief": gated(
                mcp_init_brief_ms, 100.0, "p95 < 100 ms"
            ),
            "mcp_remember_evolve_no_sim": info_only(
                sim_raw["mcp_remember_evolve_no_sim"]
            ),
            "mcp_remember_minimal_insert": info_only(
                sim_raw["mcp_remember_minimal_insert"]
            ),
            "mcp_remember_new_with_sim": info_only(
                sim_raw["mcp_remember_new_with_sim"]
            ),
            "mcp_similarity_extra_ms": gated(
                sim_raw["mcp_similarity_extra_vs_insert"], 10.0, "p95 < 10 ms"
            ),
            "mcp_new_vs_evolve_delta_ms": info_only(
                sim_raw["mcp_similarity_extra_vs_evolve"]
            ),
            "cli_remember_evolve_no_sim": info_only(
                sim_raw["cli_remember_evolve_no_sim"]
            ),
            "cli_remember_minimal_insert": info_only(
                sim_raw["cli_remember_minimal_insert"]
            ),
            "cli_remember_new_with_sim": info_only(
                sim_raw["cli_remember_new_with_sim"]
            ),
            "cli_similarity_extra_ms": info_only(
                sim_raw["cli_similarity_extra_vs_insert"]
            ),
        }

        print_table(metrics)

        all_passed = all(m["pass"] for m in metrics.values())
        report = {
            "ok": all_passed,
            "host": {
                "cpus": cpus,
                "loadavg_1m": round(load1, 2),
                "loadavg_5m": round(load5, 2),
                "high_load": high_load,
            },
            "fixture": {
                "total_rows": 10000,
                "active_rows": 7000,
                "active_topic_chains": 3000,
                "active_loose_notes": 4000,
                "superseded_rows": 3000,
                "fts_rows": 7000,
                "repo_scope": repo_scope,
                "repo_label": repo_label,
                "db_size_bytes": db_size_bytes,
            },
            "samples": n,
            "warmup": w,
            "metrics": metrics,
        }
        print("\n=== bench_10k JSON ===")
        print(json.dumps(report, indent=2))
        if args.json_out:
            Path(args.json_out).write_text(
                json.dumps(report, indent=2) + "\n", encoding="utf-8"
            )

        if not all_passed and not args.no_check_targets:
            failed = [k for k, m in metrics.items() if not m["pass"]]
            sys.stderr.write(f"FAILED performance targets: {failed}\n")
            if high_load:
                sys.stderr.write(
                    f"NOTE: host CPU load (1m={load1:.2f}, 5m={load5:.2f}) exceeded {cpus} CPUs; "
                    "rerun `just bench` once host load settles before diagnosing a regression.\n"
                )
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
