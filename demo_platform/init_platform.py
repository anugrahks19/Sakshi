"""Deterministic initializer for the local multi-component demo data platform.

Creates a realistic e-commerce/logistics data platform under `demo_platform/`
with SQLite warehouse + pipeline metadata + lineage tables, structured JSONL
logs, 24h baseline KPI metrics, a real local Git repository with commit history,
and historical incident tickets.

Contains ZERO ground-truth fault labels and ZERO imports of `sakshi` or `fault_injector`.
"""

from __future__ import annotations

import csv
import json
import os
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional


def _run_git(repo_dir: Path, args: list[str]) -> None:
    env = os.environ.copy()
    env.setdefault("GIT_AUTHOR_NAME", "Sakshi Platform Bot")
    env.setdefault("GIT_AUTHOR_EMAIL", "platform-bot@demo.local")
    env.setdefault("GIT_COMMITTER_NAME", "Sakshi Platform Bot")
    env.setdefault("GIT_COMMITTER_EMAIL", "platform-bot@demo.local")
    subprocess.run(
        ["git", *args],
        cwd=str(repo_dir),
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )


def _init_sqlite(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE raw_orders (
            order_id TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL,
            order_ts TEXT NOT NULL,
            total_amt REAL NOT NULL,
            currency TEXT NOT NULL,
            shipping_zone TEXT NOT NULL,
            status TEXT NOT NULL
        );

        CREATE TABLE stg_orders (
            order_id TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL,
            order_date TEXT NOT NULL,
            total_amt_usd REAL NOT NULL,
            shipping_zone TEXT NOT NULL
        );

        CREATE TABLE analytics_daily_orders (
            order_date TEXT PRIMARY KEY,
            order_count INTEGER NOT NULL,
            gross_revenue_usd REAL NOT NULL,
            avg_order_value_usd REAL NOT NULL,
            updated_at_utc TEXT NOT NULL
        );

        CREATE TABLE pipeline_runs (
            run_id TEXT PRIMARY KEY,
            pipeline TEXT NOT NULL,
            started_at_utc TEXT NOT NULL,
            finished_at_utc TEXT NOT NULL,
            status TEXT NOT NULL,
            rows_processed INTEGER NOT NULL,
            error_message TEXT
        );

        CREATE TABLE dependency_graph (
            upstream TEXT NOT NULL,
            downstream TEXT NOT NULL,
            edge_type TEXT NOT NULL,
            PRIMARY KEY (upstream, downstream)
        );

        CREATE TABLE schema_registry (
            table_name TEXT NOT NULL,
            column_name TEXT NOT NULL,
            data_type TEXT NOT NULL,
            nullable INTEGER NOT NULL,
            PRIMARY KEY (table_name, column_name)
        );

        CREATE TABLE cloud_service_status (
            service TEXT PRIMARY KEY,
            region TEXT NOT NULL,
            status TEXT NOT NULL,
            detail TEXT NOT NULL,
            updated_at_utc TEXT NOT NULL
        );
        """
    )

    base_ts = datetime(2026, 12, 22, 0, 0, 0, tzinfo=timezone.utc)
    zones = ["US-EAST", "US-WEST", "EU-CENTRAL", "AP-SOUTH"]
    for i in range(1, 61):
        ts = base_ts + timedelta(minutes=i * 20)
        oid = f"ORD-{10000 + i}"
        cid = f"CUST-{200 + (i % 15)}"
        amt = round(25.0 + (i % 12) * 14.5, 2)
        zone = zones[i % len(zones)]
        cur.execute(
            "INSERT INTO raw_orders VALUES (?, ?, ?, ?, ?, ?, ?)",
            (oid, cid, ts.isoformat().replace("+00:00", "Z"), amt, "USD", zone, "DELIVERED"),
        )
        cur.execute(
            "INSERT INTO stg_orders VALUES (?, ?, ?, ?, ?)",
            (oid, cid, ts.strftime("%Y-%m-%d"), amt, zone),
        )

    for day_offset in range(7):
        day = (base_ts - timedelta(days=day_offset)).strftime("%Y-%m-%d")
        cur.execute(
            "INSERT INTO analytics_daily_orders VALUES (?, ?, ?, ?, ?)",
            (day, 1240 + day_offset * 15, 118400.50 + day_offset * 950.0, 95.48, "2026-12-23T01:00:00Z"),
        )

    runs = [
        ("run-ing-099", "orders_ingest", "2026-12-23T00:00:00Z", "2026-12-23T00:04:12Z", "SUCCESS", 1255, None),
        ("run-trn-099", "orders_transform", "2026-12-23T00:05:00Z", "2026-12-23T00:08:41Z", "SUCCESS", 1255, None),
        ("run-agg-099", "daily_orders_agg", "2026-12-23T00:10:00Z", "2026-12-23T00:11:30Z", "SUCCESS", 1, None),
    ]
    cur.executemany("INSERT INTO pipeline_runs VALUES (?, ?, ?, ?, ?, ?, ?)", runs)

    edges = [
        ("api:shipping_rates", "service:orders_api", "http_dependency"),
        ("service:orders_api", "pipeline:orders_ingest", "event_stream"),
        ("iam:ingest_sa", "pipeline:orders_ingest", "auth_binding"),
        ("pipeline:orders_ingest", "table:raw_orders", "writes"),
        ("table:raw_orders", "pipeline:orders_transform", "reads"),
        ("repo:data-pipelines/sql/orders_transform.sql", "pipeline:orders_transform", "defines"),
        ("pipeline:orders_transform", "table:stg_orders", "writes"),
        ("table:stg_orders", "pipeline:daily_orders_agg", "reads"),
        ("repo:data-pipelines/sql/daily_orders_agg.sql", "pipeline:daily_orders_agg", "defines"),
        ("pipeline:daily_orders_agg", "table:analytics_daily_orders", "writes"),
        ("table:analytics_daily_orders", "dashboard:exec_revenue", "powers"),
        ("gcp:bigquery_slots", "pipeline:orders_transform", "compute_quota"),
        ("k8s:orders-transform-worker", "pipeline:orders_transform", "runs_on"),
    ]
    cur.executemany("INSERT INTO dependency_graph VALUES (?, ?, ?)", edges)

    schema_rows = [
        ("raw_orders", "order_id", "TEXT", 0),
        ("raw_orders", "customer_id", "TEXT", 0),
        ("raw_orders", "order_ts", "TEXT", 0),
        ("raw_orders", "total_amt", "REAL", 0),
        ("raw_orders", "currency", "TEXT", 0),
        ("raw_orders", "shipping_zone", "TEXT", 0),
        ("stg_orders", "order_id", "TEXT", 0),
        ("stg_orders", "total_amt_usd", "REAL", 0),
        ("analytics_daily_orders", "order_date", "TEXT", 0),
        ("analytics_daily_orders", "gross_revenue_usd", "REAL", 0),
    ]
    cur.executemany("INSERT INTO schema_registry VALUES (?, ?, ?, ?)", schema_rows)

    cloud_rows = [
        ("bigquery", "us-central1", "OPERATIONAL", "Slot utilization 42% (2000 reserved)", "2026-12-23T01:00:00Z"),
        ("dataflow", "us-central1", "OPERATIONAL", "All streaming workers healthy", "2026-12-23T01:00:00Z"),
        ("cloud_iam", "global", "OPERATIONAL", "Token issuance nominal", "2026-12-23T01:00:00Z"),
        ("pubsub", "us-central1", "OPERATIONAL", "Delivery latency p99 18ms", "2026-12-23T01:00:00Z"),
    ]
    cur.executemany("INSERT INTO cloud_service_status VALUES (?, ?, ?, ?, ?)", cloud_rows)

    conn.commit()
    conn.close()


def _init_logs_and_metrics(platform_dir: Path) -> None:
    logs_dir = platform_dir / "logs"
    metrics_dir = platform_dir / "metrics"
    logs_dir.mkdir(parents=True, exist_ok=True)
    metrics_dir.mkdir(parents=True, exist_ok=True)

    baseline_logs = {
        "orders_ingest.jsonl": [
            {"utc_ts": "2026-12-23T00:00:01Z", "level": "INFO", "service": "orders_ingest", "msg": "Started batch ingestion run-ing-099"},
            {"utc_ts": "2026-12-23T00:04:12Z", "level": "INFO", "service": "orders_ingest", "msg": "Committed 1255 rows to raw_orders; schema_version=v1"},
        ],
        "orders_transform.jsonl": [
            {"utc_ts": "2026-12-23T00:05:01Z", "level": "INFO", "service": "orders_transform", "msg": "Executing sql/orders_transform.sql for run-trn-099"},
            {"utc_ts": "2026-12-23T00:08:41Z", "level": "INFO", "service": "orders_transform", "msg": "Completed stg_orders refresh (1255 rows, 0 nulls)"},
        ],
        "api_gateway.jsonl": [
            {"utc_ts": "2026-12-23T00:30:00Z", "level": "INFO", "service": "orders_api", "msg": "GET /v1/orders 200 latency_ms=42"},
            {"utc_ts": "2026-12-23T00:45:00Z", "level": "INFO", "service": "orders_api", "msg": "POST /v1/rates 200 upstream=shipping_rates latency_ms=61"},
        ],
        "iam_auth.jsonl": [
            {"utc_ts": "2026-12-23T00:00:00Z", "level": "INFO", "service": "iam_auth", "msg": "ServiceAccount ingest-sa@demo.iam.gserviceaccount.com token validated"},
        ],
        "warehouse_db.jsonl": [
            {"utc_ts": "2026-12-23T00:11:30Z", "level": "INFO", "service": "warehouse_db", "msg": "Table analytics_daily_orders updated; freshness_lag_sec=120"},
        ],
    }
    for fname, entries in baseline_logs.items():
        with (logs_dir / fname).open("w", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps(e) + "\n")

    # 24-hour baseline KPI timeseries
    start = datetime(2026, 12, 22, 1, 0, 0, tzinfo=timezone.utc)
    rows = []
    for h in range(24):
        ts = (start + timedelta(hours=h)).isoformat().replace("+00:00", "Z")
        rows.append(
            {
                "utc_ts": ts,
                "component": "pipeline:orders_transform",
                "latency_p95_ms": 420 + (h % 5) * 15,
                "error_rate": 0.002,
                "rows_processed": 1240 + (h % 4) * 10,
                "freshness_lag_sec": 120 + (h % 3) * 15,
                "memory_util_pct": 48.0 + (h % 6) * 2.0,
                "api_429_rate": 0.0,
            }
        )

    (metrics_dir / "kpi_timeseries.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    with (metrics_dir / "kpi_timeseries.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _init_git_repo(repo_dir: Path) -> None:
    if (repo_dir / ".git").exists():
        return
    repo_dir.mkdir(parents=True, exist_ok=True)
    for sub in ("sql", "dags", "config", "iam", "app"):
        (repo_dir / sub).mkdir(parents=True, exist_ok=True)

    (repo_dir / "sql" / "orders_transform.sql").write_text(
        "-- Nightly orders staging transformation\n"
        "SELECT\n"
        "    order_id,\n"
        "    customer_id,\n"
        "    substr(order_ts, 1, 10) AS order_date,\n"
        "    total_amt AS total_amt_usd,\n"
        "    shipping_zone\n"
        "FROM raw_orders\n"
        "WHERE status != 'CANCELLED';\n",
        encoding="utf-8",
    )

    (repo_dir / "sql" / "daily_orders_agg.sql").write_text(
        "-- Daily orders executive aggregation\n"
        "SELECT\n"
        "    order_date,\n"
        "    COUNT(*) AS order_count,\n"
        "    SUM(total_amt_usd) AS gross_revenue_usd,\n"
        "    SUM(total_amt_usd) / NULLIF(COUNT(*), 0) AS avg_order_value_usd\n"
        "FROM stg_orders\n"
        "GROUP BY order_date;\n",
        encoding="utf-8",
    )

    (repo_dir / "dags" / "orders_pipeline_dag.py").write_text(
        '"""Airflow-style DAG definition for orders analytics pipeline."""\n\n'
        "DAG_EDGES = [\n"
        '    ("orders_ingest", "orders_transform"),\n'
        '    ("orders_transform", "daily_orders_agg"),\n'
        '    ("daily_orders_agg", "publish_exec_dashboard"),\n'
        "]\n\n"
        "DEFAULT_ARGS = {\n"
        '    "retries": 2,\n'
        '    "retry_delay_sec": 60,\n'
        '    "sla_minutes": 30,\n'
        "}\n",
        encoding="utf-8",
    )

    (repo_dir / "config" / "pipeline_config.yaml").write_text(
        "pipeline: orders_transform\n"
        "region: us-central1\n"
        "bigquery_slots: 500\n"
        "timeout_sec: 300\n"
        "batch_size: 1000\n"
        "retry_backoff_sec: 5\n",
        encoding="utf-8",
    )

    (repo_dir / "config" / "k8s_deployment.yaml").write_text(
        "apiVersion: apps/v1\n"
        "kind: Deployment\n"
        "metadata:\n"
        "  name: orders-transform-worker\n"
        "spec:\n"
        "  replicas: 2\n"
        "  template:\n"
        "    spec:\n"
        "      containers:\n"
        "        - name: worker\n"
        "          image: gcr.io/demo/orders-transform:1.4.0\n"
        "          resources:\n"
        "            limits:\n"
        "              memory: 2Gi\n"
        "              cpu: '1'\n",
        encoding="utf-8",
    )

    (repo_dir / "iam" / "service_account_policy.json").write_text(
        json.dumps(
            {
                "service_account": "ingest-sa@demo.iam.gserviceaccount.com",
                "bindings": [
                    {"role": "roles/bigquery.dataViewer", "resource": "dataset:raw_orders"},
                    {"role": "roles/bigquery.dataEditor", "resource": "dataset:stg_orders"},
                    {"role": "roles/logging.logWriter", "resource": "project:demo-analytics"},
                ],
                "token_expiry_utc": "2027-01-31T00:00:00Z",
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    (repo_dir / "app" / "orders_api.py").write_text(
        '"""Orders API service handler."""\n\n'
        "def normalize_order_payload(payload: dict) -> dict:\n"
        '    zone = payload.get("shipping_zone", "UNKNOWN")\n'
        "    return {\n"
        '        "order_id": payload["order_id"],\n'
        '        "total_amt": float(payload["total_amt"]),\n'
        '        "shipping_zone": zone,\n'
        "    }\n",
        encoding="utf-8",
    )

    _run_git(repo_dir, ["init", "-b", "main"])
    _run_git(repo_dir, ["add", "."])
    _run_git(repo_dir, ["commit", "-m", "feat: initialize orders analytics platform SQL, DAGs, configs, and IAM"])


def _init_past_incidents(platform_dir: Path) -> None:
    past_dir = platform_dir / "past_incidents"
    past_dir.mkdir(parents=True, exist_ok=True)
    tickets = [
        {
            "ticket_id": "INC-2026-0811",
            "date": "2026-08-11",
            "failure_class": "schema_or_data_contract_change",
            "summary": "Upstream vendor renamed price_usd to unit_price breaking staging SQL.",
            "resolution": "Added compatibility alias in staging SQL model and notified upstream producer.",
        },
        {
            "ticket_id": "INC-2026-0924",
            "date": "2026-09-24",
            "failure_class": "api_rate_limit",
            "summary": "Shipping rates API returned 429 during peak sale; exponential backoff resolved.",
            "resolution": "Enabled jittered exponential backoff and increased local rate cache TTL.",
        },
        {
            "ticket_id": "INC-2026-1019",
            "date": "2026-10-19",
            "failure_class": "auth_permissions_connectivity",
            "summary": "Staging service account token expired after 90-day rotation window.",
            "resolution": "Rotated workload identity credential and added 7-day pre-expiry monitor.",
        },
        {
            "ticket_id": "INC-2026-1102",
            "date": "2026-11-02",
            "failure_class": "infra_config_change",
            "summary": "Worker pod OOMKilled after memory limit typo (256Mi vs 2Gi).",
            "resolution": "Restored memory limit to 2Gi in k8s_deployment.yaml.",
        },
    ]
    with (past_dir / "tickets.jsonl").open("w", encoding="utf-8") as f:
        for t in tickets:
            f.write(json.dumps(t) + "\n")


def init_demo_platform(platform_dir: Optional[Path] = None) -> Path:
    """Create or refresh the local read-only demo platform."""
    root = Path(platform_dir) if platform_dir else Path(__file__).resolve().parent
    _init_sqlite(root / "db" / "warehouse.db")
    _init_logs_and_metrics(root)
    _init_git_repo(root / "repo")
    _init_past_incidents(root)
    return root


if __name__ == "__main__":
    out = init_demo_platform()
    print(f"Initialized demo_platform at: {out}")
