"""
One-time migration: uploads all local CSV data and PNG charts to Supabase.

Run once from the project folder:
    python3 migrate_to_supabase.py

Safe to re-run — skips rows/files that already exist in the cloud.
"""
import csv
import os
import sys

# Load .env before importing supabase_db
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import supabase_db as db

SCRIPT_DIR    = os.path.dirname(os.path.abspath(__file__))
BASELINE_FILE = os.path.join(SCRIPT_DIR, "viscosity_baselines.csv")
RUN_FILE      = os.path.join(SCRIPT_DIR, "viscosity_log.csv")


def _float_or_none(val):
    try:
        return float(val) if val not in ("", None) else None
    except ValueError:
        return None


def migrate_baselines(client):
    if not os.path.exists(BASELINE_FILE):
        print("  No baselines CSV found — skipping.")
        return

    with open(BASELINE_FILE, "r") as f:
        rows = list(csv.DictReader(f))

    if not rows:
        print("  Baselines CSV is empty — skipping.")
        return

    # Fetch IDs already in cloud
    existing = {r["baseline_id"] for r in client.table("baselines").select("baseline_id").execute().data}

    to_insert = []
    for r in rows:
        if int(r["baseline_id"]) in existing:
            print(f"  baseline {r['baseline_id']} already in cloud — skipping")
            continue
        to_insert.append({
            "baseline_id": int(r["baseline_id"]),
            "setup_name":  r["setup_name"],
            "timestamp":   r["timestamp"].replace(" ", "T"),
            "current_a":   float(r["current_A"]),
            "rpm":         r.get("rpm", ""),
            "notes":       r.get("notes", ""),
        })

    if to_insert:
        client.table("baselines").insert(to_insert).execute()
        print(f"  Uploaded {len(to_insert)} baseline(s).")
    else:
        print("  All baselines already in cloud.")


def migrate_runs(client):
    if not os.path.exists(RUN_FILE):
        print("  No runs CSV found — skipping.")
        return

    with open(RUN_FILE, "r") as f:
        rows = list(csv.DictReader(f))

    if not rows:
        print("  Runs CSV is empty — skipping.")
        return

    existing = {r["run_id"] for r in client.table("runs").select("run_id").execute().data}

    to_insert = []
    for r in rows:
        if int(r["run_id"]) in existing:
            print(f"  run {r['run_id']} already in cloud — skipping")
            continue
        to_insert.append({
            "run_id":                   int(r["run_id"]),
            "timestamp":                r["timestamp"].replace(" ", "T"),
            "baseline_id":              int(r["baseline_id"]),
            "setup_name":               r.get("setup_name", ""),
            "mix_id":                   r.get("mix_id", ""),
            "loaded_current_a":         float(r["loaded_current_A"]),
            "viscosity_index":          float(r["viscosity_index"]),
            "power_w":                  float(r["power_W"]),
            "temp_c":                   _float_or_none(r.get("temp_C")),
            "humidity_pct":             _float_or_none(r.get("humidity_pct")),
            "accelerant_flow_ml_min":   _float_or_none(r.get("accelerant_flow_mL_min")),
            "vma_flow_ml_min":          _float_or_none(r.get("vma_flow_mL_min")),
            "notes":                    r.get("notes", ""),
        })

    if to_insert:
        client.table("runs").insert(to_insert).execute()
        print(f"  Uploaded {len(to_insert)} run(s).")
    else:
        print("  All runs already in cloud.")


def migrate_charts(client):
    pngs = [f for f in os.listdir(SCRIPT_DIR) if f.endswith(".png")]
    if not pngs:
        print("  No PNG charts found — skipping.")
        return

    # Fetch filenames already in the bucket
    try:
        existing = {f["name"] for f in client.storage.from_("run-charts").list()}
    except Exception:
        existing = set()

    uploaded = 0
    for filename in sorted(pngs):
        if filename in existing:
            print(f"  {filename} already in cloud — skipping")
            continue
        local_path = os.path.join(SCRIPT_DIR, filename)
        with open(local_path, "rb") as f:
            client.storage.from_("run-charts").upload(
                path=filename,
                file=f,
                file_options={"content-type": "image/png", "upsert": "true"},
            )
        print(f"  Uploaded {filename}")
        uploaded += 1

    if uploaded:
        print(f"  Uploaded {uploaded} chart(s).")
    else:
        print("  All charts already in cloud.")


def main():
    if not db.is_configured():
        print("ERROR: Supabase not configured. Create a .env file with SUPABASE_URL and SUPABASE_KEY.")
        sys.exit(1)

    client = db.get_client()

    print("Migrating baselines...")
    migrate_baselines(client)

    print("Migrating runs...")
    migrate_runs(client)

    print("Migrating PNG charts...")
    migrate_charts(client)

    print("Done.")


if __name__ == "__main__":
    main()
