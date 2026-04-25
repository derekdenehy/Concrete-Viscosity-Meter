"""
Supabase cloud backend for Concrete Viscosity Meter.

Setup:
  1. pip install supabase python-dotenv
  2. Copy .env.example to .env and fill in your credentials
  3. Run supabase_setup.sql in your Supabase project's SQL editor
"""
import os
from datetime import datetime

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")
VOLTAGE = 110  # must match GUI constant

_client = None


def is_configured():
    return bool(SUPABASE_URL and SUPABASE_KEY)


def get_client():
    global _client
    if _client is None:
        from supabase import create_client
        _client = create_client(SUPABASE_URL, SUPABASE_KEY)
    return _client


# ── Row normalisation ───────────────────────────────────────────────────────────
# Supabase returns lowercase column names; the rest of the app expects the
# original CSV-style mixed-case keys, so we remap here.

def _to_baseline_dict(r):
    return {
        "baseline_id": str(r["baseline_id"]),
        "setup_name":  r["setup_name"],
        "timestamp":   r["timestamp"][:19].replace("T", " "),
        "current_A":   str(r["current_a"]),
        "rpm":         str(r.get("rpm") or ""),
        "notes":       r.get("notes") or "",
    }


def _to_run_dict(r):
    return {
        "run_id":           str(r["run_id"]),
        "timestamp":        r["timestamp"][:19].replace("T", " "),
        "baseline_id":      str(r["baseline_id"]),
        "setup_name":       r.get("setup_name") or "",
        "mix_id":           r.get("mix_id") or "",
        "loaded_current_A": str(r["loaded_current_a"]),
        "viscosity_index":  str(r["viscosity_index"]),
        "power_W":          str(r["power_w"]),
        "temp_C":                   str(r.get("temp_c") or ""),
        "humidity_pct":             str(r.get("humidity_pct") or ""),
        "accelerant_flow_mL_min":   str(r.get("accelerant_flow_ml_min") or ""),
        "vma_flow_mL_min":          str(r.get("vma_flow_ml_min") or ""),
        "notes":                    r.get("notes") or "",
    }


# ── ID generation ───────────────────────────────────────────────────────────────

def next_baseline_id():
    res = (get_client().table("baselines")
           .select("baseline_id")
           .order("baseline_id", desc=True)
           .limit(1)
           .execute())
    return 1 if not res.data else res.data[0]["baseline_id"] + 1


def next_run_id():
    res = (get_client().table("runs")
           .select("run_id")
           .order("run_id", desc=True)
           .limit(1)
           .execute())
    return 1 if not res.data else res.data[0]["run_id"] + 1


# ── Data helpers (same signatures as CSV versions) ──────────────────────────────

def load_baselines():
    try:
        res = (get_client().table("baselines")
               .select("*")
               .order("baseline_id")
               .execute())
        return [_to_baseline_dict(r) for r in res.data]
    except Exception as e:
        print(f"Supabase load_baselines failed: {e}")
        return []


def load_runs(baseline_id=None, mix_id=None):
    try:
        q = get_client().table("runs").select("*").order("run_id")
        if baseline_id is not None:
            q = q.eq("baseline_id", int(baseline_id))
        if mix_id is not None:
            q = q.eq("mix_id", mix_id)
        return [_to_run_dict(r) for r in q.execute().data]
    except Exception as e:
        print(f"Supabase load_runs failed: {e}")
        return []


def get_known_mixes():
    try:
        res = get_client().table("runs").select("mix_id").execute()
        return sorted({r["mix_id"] for r in res.data if r.get("mix_id")})
    except Exception as e:
        print(f"Supabase get_known_mixes failed: {e}")
        return []


def save_baseline(setup_name, current_a, rpm, notes=""):
    bid = next_baseline_id()
    get_client().table("baselines").insert({
        "baseline_id": bid,
        "setup_name":  setup_name,
        "timestamp":   datetime.now().isoformat(),
        "current_a":   round(current_a, 4),
        "rpm":         rpm,
        "notes":       notes,
    }).execute()
    return bid


def delete_run(run_id):
    get_client().table("runs").delete().eq("run_id", run_id).execute()


def upload_chart(local_path, filename):
    try:
        with open(local_path, "rb") as f:
            get_client().storage.from_("run-charts").upload(
                path=filename,
                file=f,
                file_options={"content-type": "image/png", "upsert": "true"},
            )
        print(f"Chart uploaded to Supabase Storage: {filename}")
    except Exception as e:
        print(f"Supabase upload_chart failed: {e}")


def save_run(run_id, baseline_id, setup_name, mix_id, loaded, baseline_current,
             temp_c, humidity, notes="", accelerant_flow="", vma_flow=""):
    vi    = round((loaded - baseline_current) / baseline_current, 4) if baseline_current > 0 else 0
    power = round(VOLTAGE * loaded, 2)
    get_client().table("runs").insert({
        "run_id":                   run_id,
        "timestamp":                datetime.now().isoformat(),
        "baseline_id":              baseline_id,
        "setup_name":               setup_name,
        "mix_id":                   mix_id,
        "loaded_current_a":         round(loaded, 4),
        "viscosity_index":          vi,
        "power_w":                  power,
        "temp_c":                   temp_c,
        "humidity_pct":             humidity,
        "accelerant_flow_ml_min":   accelerant_flow if accelerant_flow != "" else None,
        "vma_flow_ml_min":          vma_flow if vma_flow != "" else None,
        "notes":                    notes,
    }).execute()
    return vi, power
