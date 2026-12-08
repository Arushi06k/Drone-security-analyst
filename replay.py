"""Replay the warehouse scenario and print the persistent decision log."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from core.alert_engine import Policy
from core.context_engine import ContextEngine
from simulator.generator import generate_frames

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "data/warehouse_alerts.sqlite")
    parser.add_argument("--config", type=Path, default=ROOT / "config/alert_rules.json")
    args = parser.parse_args()
    policy = Policy(**json.loads(args.config.read_text(encoding="utf-8")))
    args.db.parent.mkdir(parents=True, exist_ok=True)
    engine = ContextEngine(args.db, policy=policy)
    engine.ingest_many(generate_frames())
    local = timezone(timedelta(minutes=policy.utc_offset_minutes))
    rows = engine.decisions()
    for row in rows:
        clock = datetime.fromisoformat(row["timestamp"]).astimezone(local).strftime("%H:%M")
        print(f"{clock}  {row['severity']:8} {row['subject']:10} {row['rule']} ({row['disposition']})")
        print(f"  {row['reason']} Evidence: {', '.join(row['evidence'])}")
        print(f"  {row['recommendation']}")
    alerts = sum(row["disposition"] == "alert" for row in rows)
    print(f"Stored decisions: {alerts} alerts, {len(rows) - alerts} suppressed.")


if __name__ == "__main__":
    main()
