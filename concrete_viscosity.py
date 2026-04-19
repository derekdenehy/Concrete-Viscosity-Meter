import labjack.ljm as ljm
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
import time
import csv
import os
from datetime import datetime
from collections import defaultdict

# ── Config ─────────────────────────────────────────────────────────────────────
SENSOR_RATIO      = 20
VOLTAGE           = 110
FAST_SAMPLES      = 100
AVERAGE_SAMPLES   = 200
BASELINE_DURATION = 10
MEASURE_DURATION  = 15
SCRIPT_DIR        = os.path.dirname(os.path.abspath(__file__))
RUN_FILE          = os.path.join(SCRIPT_DIR, "viscosity_log.csv")
BASELINE_FILE     = os.path.join(SCRIPT_DIR, "viscosity_baselines.csv")

# ── LabJack ────────────────────────────────────────────────────────────────────
handle = ljm.open(ljm.constants.dtT7, ljm.constants.ctUSB, "ANY")
ljm.eWriteName(handle, "AIN0_RANGE", 1.0)

# ── File setup ─────────────────────────────────────────────────────────────────
if not os.path.exists(BASELINE_FILE):
    with open(BASELINE_FILE, "w", newline="") as f:
        csv.writer(f).writerow([
            "baseline_id", "setup_name", "timestamp",
            "current_A", "rpm", "notes"
        ])

if not os.path.exists(RUN_FILE):
    with open(RUN_FILE, "w", newline="") as f:
        csv.writer(f).writerow([
            "run_id", "timestamp", "baseline_id", "setup_name",
            "mix_id", "loaded_current_A", "viscosity_index", "power_W",
            "temp_C", "humidity_pct", "notes"
        ])

# ── Data helpers ───────────────────────────────────────────────────────────────
def next_id(filepath):
    try:
        with open(filepath, "r") as f:
            rows = list(csv.reader(f))
            return 1 if len(rows) <= 1 else int(rows[-1][0]) + 1
    except:
        return 1

def load_baselines():
    try:
        with open(BASELINE_FILE, "r") as f:
            return list(csv.DictReader(f))
    except:
        return []

def load_runs(baseline_id=None, mix_id=None):
    try:
        with open(RUN_FILE, "r") as f:
            rows = list(csv.DictReader(f))
        if baseline_id:
            rows = [r for r in rows if r["baseline_id"] == str(baseline_id)]
        if mix_id:
            rows = [r for r in rows if r["mix_id"] == mix_id]
        return rows
    except:
        return []

def get_known_mixes():
    mixes = set()
    try:
        with open(RUN_FILE, "r") as f:
            for r in csv.DictReader(f):
                if r.get("mix_id"):
                    mixes.add(r["mix_id"])
    except:
        pass
    return sorted(mixes)

def save_baseline(setup_name, current_a, rpm, notes=""):
    bid = next_id(BASELINE_FILE)
    ts  = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(BASELINE_FILE, "a", newline="") as f:
        csv.writer(f).writerow([bid, setup_name, ts,
                                 round(current_a, 4), rpm, notes])
    return bid

def save_run(run_id, baseline_id, setup_name, mix_id, loaded, baseline_current,
             temp_c, humidity, notes=""):
    vi    = round((loaded - baseline_current) / baseline_current, 4) if baseline_current > 0 else 0
    power = round(VOLTAGE * loaded, 2)
    ts    = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(RUN_FILE, "a", newline="") as f:
        csv.writer(f).writerow([run_id, ts, baseline_id, setup_name,
                                 mix_id, round(loaded, 4), vi, power,
                                 temp_c, humidity, notes])
    return vi, power

# ── Measurement ────────────────────────────────────────────────────────────────
def get_current(n=FAST_SAMPLES):
    s = np.array([ljm.eReadName(handle, "AIN0") for _ in range(n)])
    s -= np.mean(s)
    return float(np.sqrt(np.mean(s**2))) * SENSOR_RATIO

def average_current(duration, times_data=None, currents_data=None, start_time=None):
    readings = []
    end_time = time.time() + duration
    while time.time() < end_time:
        a = get_current(AVERAGE_SAMPLES)
        readings.append(a)
        if times_data is not None:
            times_data.append(time.time() - start_time)
            currents_data.append(a)
        print(f"  Sampling... {end_time-time.time():.1f}s left | {a:.3f}A", end="\r")
    print()
    return float(np.mean(readings))

# ── Plotting ───────────────────────────────────────────────────────────────────
def plot_run(times_data, currents_data, baseline_current, loaded,
             run_id, vi, mix_id, setup_name, baseline_id,
             temp_c=None, humidity=None, timestamp=None):

    all_runs      = load_runs(baseline_id=baseline_id)
    all_runs_ever = load_runs()  # all runs across all baselines for env correlation
    this_mix_runs = load_runs(baseline_id=baseline_id, mix_id=mix_id)

    fig = plt.figure(figsize=(18, 7))
    fig.patch.set_facecolor('white')
    fig.suptitle(f"Setup: {setup_name}  |  Baseline: {baseline_current:.3f}A",
                 fontsize=12, fontweight='bold', y=0.98)
    gs = gridspec.GridSpec(2, 5, figure=fig, hspace=0.55, wspace=0.42,
                           top=0.90, bottom=0.09, left=0.05, right=0.98,
                           height_ratios=[1.4, 1])

    # ── TOP: Current trace ──
    ax1 = fig.add_subplot(gs[0, :])
    all_y = ([baseline_current, loaded] +
             (currents_data if currents_data else []))
    y_span = max(all_y) - min(all_y)
    pad    = max(y_span * 0.4, 0.05)
    y_min  = min(all_y) - pad
    y_max  = max(all_y) + pad

    ax1.plot(times_data, currents_data, color='#1565C0', linewidth=1.5,
             alpha=0.9, label='Current (A)', zorder=5)
    ax1.axhline(y=baseline_current, color='#4CAF50', linestyle='--', linewidth=2,
                label=f'Baseline [{setup_name}]: {baseline_current:.3f}A', zorder=4)
    ax1.axhline(y=loaded, color='#F44336', linestyle='--', linewidth=2,
                label=f'Measured avg: {loaded:.3f}A', zorder=4)

    # Shade the measurement window
    if times_data:
        ax1.axvspan(times_data[0], times_data[-1], alpha=0.08,
                    color='#2196F3', label='Measurement window')

    if not times_data:
        ax1.text(0.5, 0.5, "Raw trace data not available\n(reconstructed from saved metrics)",
                 transform=ax1.transAxes, ha='center', va='center',
                 fontsize=11, color='#888',
                 bbox=dict(boxstyle='round,pad=0.5', facecolor='#F5F5F5',
                           edgecolor='#ccc', alpha=0.9))
    ax1.set_xlabel("Time (s)", fontsize=11)
    ax1.set_ylabel("Current (A)", fontsize=11)
    ax1.set_title(f"Run #{run_id}  [{mix_id}]  —  Measurement", fontsize=12)
    ax1.set_ylim(y_min, y_max)
    if times_data:
        ax1.set_xlim(min(times_data) - 0.5, max(times_data) + 0.5)
    ax1.legend(fontsize=9, loc='lower right')
    ax1.grid(True, alpha=0.3)
    ax1.set_facecolor('#FAFAFA')
    if temp_c is not None and humidity is not None:
        ax1.text(0.01, 0.97, f"🌡 {temp_c}°C   💧 {humidity}%",
                 transform=ax1.transAxes, fontsize=9,
                 va='top', ha='left', color='#555',
                 bbox=dict(boxstyle='round,pad=0.3', facecolor='white',
                           edgecolor='#ccc', alpha=0.8))

    # ── BOTTOM col 0: Avg viscosity index per mix ──
    ax2 = fig.add_subplot(gs[1, 0])
    if all_runs:
        mix_data   = defaultdict(list)
        for r in all_runs:
            mix_data[r["mix_id"]].append(float(r["viscosity_index"]))
        mix_names  = list(mix_data.keys())
        mix_avgs   = [np.mean(v) for v in mix_data.values()]
        mix_stds   = [np.std(v)  for v in mix_data.values()]
        mix_counts = [len(v)     for v in mix_data.values()]
        colors     = ['#F44336' if m == mix_id else '#2196F3' for m in mix_names]
        bars = ax2.bar(mix_names, mix_avgs, color=colors, width=0.5,
                       edgecolor='white', yerr=mix_stds, capsize=4,
                       error_kw={'elinewidth': 1.5, 'ecolor': '#555'})
        for bar, avg, count in zip(bars, mix_avgs, mix_counts):
            ax2.text(bar.get_x() + bar.get_width()/2,
                     bar.get_height() + max(mix_stds or [0]) * 0.1 + 0.002,
                     f'{avg:.3f}\n(n={count})', ha='center', va='bottom', fontsize=7)
        ax2.axhline(y=0, color='#4CAF50', linestyle='--', linewidth=1, alpha=0.7)
        ax2.set_xlabel("Mix ID", fontsize=9)
        ax2.set_ylabel("Avg viscosity index", fontsize=9)
        ax2.set_title(f"Avg by mix\n[{setup_name}]", fontsize=9)
        ax2.set_ylim(0, max(mix_avgs) * 1.5 if mix_avgs else 0.5)
        ax2.grid(True, alpha=0.3, axis='y')
        ax2.set_facecolor('#FAFAFA')
        plt.setp(ax2.xaxis.get_majorticklabels(), rotation=15, ha='right', fontsize=7)

    # ── BOTTOM col 1: All runs this baseline, color coded by mix ──
    ax3 = fig.add_subplot(gs[1, 1])
    if all_runs:
        palette    = ['#E53935','#1E88E5','#43A047','#FB8C00',
                      '#8E24AA','#00ACC1','#F4511E','#6D4C41']
        all_mixes  = list({r["mix_id"] for r in all_runs})
        mix_colors = {m: palette[i % len(palette)] for i, m in enumerate(all_mixes)}
        plotted    = set()
        for r in all_runs:
            m     = r["mix_id"]
            label = m if m not in plotted else "_nolegend_"
            plotted.add(m)
            ax3.scatter(int(r["run_id"]), float(r["viscosity_index"]),
                        color=mix_colors[m], s=60, zorder=5, label=label)
            ax3.annotate(f'#{r["run_id"]}',
                         (int(r["run_id"]), float(r["viscosity_index"])),
                         textcoords="offset points", xytext=(4, 4), fontsize=7)
        ax3.axhline(y=0, color='#4CAF50', linestyle='--', linewidth=2, zorder=3)
        x_max = max(int(r["run_id"]) for r in all_runs)
        ax3.text(x_max + 0.2, 0, f'Baseline\n{baseline_current:.3f}A',
                 va='center', ha='left', fontsize=7,
                 color='#4CAF50', fontweight='bold')
        ax3.set_xlabel("Run ID", fontsize=9)
        ax3.set_ylabel("Viscosity index", fontsize=9)
        ax3.set_title(f"All runs — [{setup_name}]", fontsize=9)
        ax3.legend(fontsize=7, title="Mix", title_fontsize=7)
        ax3.grid(True, alpha=0.3)
        ax3.set_facecolor('#FAFAFA')
        ax3.set_xlim(left=min(int(r["run_id"]) for r in all_runs) - 0.5,
                     right=x_max + 2)

    # ── BOTTOM col 2: Viscosity index vs Temperature (all runs ever) ──
    ax5 = fig.add_subplot(gs[1, 2])
    env_runs = [r for r in all_runs_ever
                if r.get("temp_C") and r.get("viscosity_index")
                and r["temp_C"] not in ("", "None")]
    if env_runs:
        palette    = ['#E53935','#1E88E5','#43A047','#FB8C00',
                      '#8E24AA','#00ACC1','#F4511E','#6D4C41']
        all_mixes  = list({r["mix_id"] for r in env_runs})
        mix_colors = {m: palette[i % len(palette)] for i, m in enumerate(all_mixes)}
        plotted    = set()
        for r in env_runs:
            m     = r["mix_id"]
            label = m if m not in plotted else "_nolegend_"
            plotted.add(m)
            ax5.scatter(float(r["temp_C"]), float(r["viscosity_index"]),
                        color=mix_colors[m], s=60, zorder=5, label=label,
                        alpha=0.85)
        # Highlight current run
        if temp_c is not None:
            ax5.scatter(temp_c, vi, color='#F44336', s=120, zorder=6,
                        marker='*', label=f'This run')
        # Trend line
        if len(env_runs) >= 3:
            temps = [float(r["temp_C"]) for r in env_runs]
            vis   = [float(r["viscosity_index"]) for r in env_runs]
            if temp_c is not None and not any(abs(float(r["temp_C"]) - temp_c) < 1e-6
                                              and abs(float(r["viscosity_index"]) - vi) < 1e-6
                                              for r in env_runs):
                temps.append(temp_c)
                vis.append(vi)
            z = np.polyfit(temps, vis, 1)
            p = np.poly1d(z)
            x_line = np.linspace(min(temps), max(temps), 50)
            ax5.plot(x_line, p(x_line), 'k--', linewidth=1, alpha=0.4, label='Trend')
        ax5.set_xlabel("Temperature (°C)", fontsize=9)
        ax5.set_ylabel("Viscosity index", fontsize=9)
        ax5.set_title("Viscosity vs Temperature\n(all runs)", fontsize=9)
        ax5.legend(fontsize=7, title="Mix", title_fontsize=7)
        ax5.grid(True, alpha=0.3)
        ax5.set_facecolor('#FAFAFA')
    else:
        ax5.axis('off')
        ax5.text(0.5, 0.5, "Not enough data yet\nfor temp correlation",
                 ha='center', va='center', fontsize=9, color='#888',
                 transform=ax5.transAxes)
        ax5.set_title("Viscosity vs Temperature", fontsize=9)

    # ── BOTTOM col 3: Viscosity index vs Humidity (all runs ever) ──
    ax6 = fig.add_subplot(gs[1, 3])
    if env_runs:
        hum_runs = [r for r in env_runs
                    if r.get("humidity_pct") and r["humidity_pct"] not in ("", "None")]
        plotted = set()
        for r in hum_runs:
            m     = r["mix_id"]
            label = m if m not in plotted else "_nolegend_"
            plotted.add(m)
            ax6.scatter(float(r["humidity_pct"]), float(r["viscosity_index"]),
                        color=mix_colors.get(m, '#2196F3'), s=60, zorder=5,
                        label=label, alpha=0.85)
        if humidity is not None:
            ax6.scatter(humidity, vi, color='#F44336', s=120, zorder=6,
                        marker='*', label='This run')
        if len(hum_runs) >= 3:
            hums = [float(r["humidity_pct"]) for r in hum_runs]
            vis  = [float(r["viscosity_index"]) for r in hum_runs]
            if humidity is not None and not any(abs(float(r["humidity_pct"]) - humidity) < 1e-6
                                                and abs(float(r["viscosity_index"]) - vi) < 1e-6
                                                for r in hum_runs):
                hums.append(humidity)
                vis.append(vi)
            z = np.polyfit(hums, vis, 1)
            p = np.poly1d(z)
            x_line = np.linspace(min(hums), max(hums), 50)
            ax6.plot(x_line, p(x_line), 'k--', linewidth=1, alpha=0.4, label='Trend')
        ax6.set_xlabel("Humidity (%)", fontsize=9)
        ax6.set_ylabel("Viscosity index", fontsize=9)
        ax6.set_title("Viscosity vs Humidity\n(all runs)", fontsize=9)
        ax6.legend(fontsize=7, title="Mix", title_fontsize=7)
        ax6.grid(True, alpha=0.3)
        ax6.set_facecolor('#FAFAFA')
    else:
        ax6.axis('off')
        ax6.text(0.5, 0.5, "Not enough data yet\nfor humidity correlation",
                 ha='center', va='center', fontsize=9, color='#888',
                 transform=ax6.transAxes)
        ax6.set_title("Viscosity vs Humidity", fontsize=9)

    # ── BOTTOM col 4: Summary table ──
    ax4 = fig.add_subplot(gs[1, 4])
    ax4.axis('off')
    mix_vi_vals = [float(r["viscosity_index"]) for r in this_mix_runs]
    mix_avg_vi  = np.mean(mix_vi_vals) if mix_vi_vals else 0
    summary = [
        ["Run ID",          str(run_id)],
        ["Mix ID",          mix_id],
        ["Timestamp",       (timestamp or datetime.now()).strftime("%Y-%m-%d %H:%M")],
        ["Temperature",     f"{temp_c} °C"],
        ["Humidity",        f"{humidity} %"],
        ["Baseline",        f"{baseline_current:.3f} A"],
        ["Measured",        f"{loaded:.3f} A"],
        ["Viscosity index", f"{vi:.4f}"],
        ["Load increase",   f"{vi*100:.2f}%"],
        ["Mix avg index",   f"{mix_avg_vi:.4f}"],
        ["Apparent power",  f"{VOLTAGE*loaded:.1f} W"],
    ]
    table = ax4.table(cellText=summary, colLabels=["Metric", "Value"],
                      loc='center', cellLoc='left')
    table.auto_set_font_size(False)
    table.set_fontsize(7.5)
    table.scale(1.05, 1.45)
    env_rows = [i+1 for i, row in enumerate(summary) if row[0] in ("Temperature", "Humidity")]
    for (row, col), cell in table.get_celld().items():
        if row == 0:
            cell.set_facecolor('#1565C0')
            cell.set_text_props(color='white', fontweight='bold')
        elif row in env_rows:
            cell.set_facecolor('#E3F2FD')
            cell.set_text_props(color='#0D47A1', fontweight='bold')
        elif row % 2 == 0:
            cell.set_facecolor('#F5F5F5')
    ax4.set_title("Run summary", fontsize=9, pad=14)

    ts_str = (timestamp or datetime.now()).strftime('%Y%m%d_%H%M%S')
    save_path = os.path.join(SCRIPT_DIR,
        f"run_{run_id}_{mix_id}_{ts_str}.png")
    plt.savefig(save_path, dpi=150, bbox_inches='tight')
    print(f"\n  Graph saved: {save_path}")
    plt.show()

# ── Baseline management ────────────────────────────────────────────────────────
def select_or_create_baseline():
    baselines = load_baselines()
    if not baselines:
        print("\n  No baseline recorded yet — taking one now.")
        return create_new_baseline()

    latest  = baselines[-1]
    age_hrs = (datetime.now() - datetime.strptime(
        latest["timestamp"], "%Y-%m-%d %H:%M:%S")).total_seconds() / 3600

    print(f"\n  Current baseline: '{latest['setup_name']}' "
          f"({latest['current_A']}A @ {latest['rpm']}RPM, {age_hrs:.1f}hrs ago)")
    print("\n  Has anything changed since last baseline?")
    print("  1. No  — same RPM and impeller, reuse baseline")
    print("  2. Yes — RPM or impeller changed, take new baseline")
    print("  3. Choose a different saved baseline")

    choice = input("\n  Select: ").strip()
    if choice == "1":
        print(f"  Using: '{latest['setup_name']}' ({latest['current_A']}A)")
        return int(latest["baseline_id"]), latest["setup_name"], float(latest["current_A"])
    elif choice == "2":
        return create_new_baseline()
    elif choice == "3":
        print("\n  Saved baselines:")
        for i, b in enumerate(baselines, 1):
            print(f"  {i}. [{b['baseline_id']}] '{b['setup_name']}' "
                  f"— {b['current_A']}A @ {b['rpm']}RPM  ({b['timestamp']})")
        sel = input("  Select number: ").strip()
        if sel.isdigit() and 0 < int(sel) <= len(baselines):
            b = baselines[int(sel)-1]
            return int(b["baseline_id"]), b["setup_name"], float(b["current_A"])
    return int(latest["baseline_id"]), latest["setup_name"], float(latest["current_A"])

def create_new_baseline():
    print("\n  ── New Baseline Setup ──")
    setup_name = input("  Setup name (e.g. 'Anchor-15RPM'): ").strip()
    rpm        = input("  RPM setting: ").strip()
    notes      = input("  Notes (or Enter to skip): ").strip()
    print(f"\n  Motor on, reservoir empty — measuring for {BASELINE_DURATION}s")
    input("  Press Enter when ready...")
    current_a = average_current(BASELINE_DURATION)
    bid = save_baseline(setup_name, current_a, rpm, notes)
    print(f"  Baseline saved: '{setup_name}' = {current_a:.3f}A")
    return bid, setup_name, current_a

# ── Test flow ──────────────────────────────────────────────────────────────────
def run_test():
    run_id = next_id(RUN_FILE)
    print(f"\n{'='*55}")
    print(f"  CONCRETE VISCOSITY TEST — RUN #{run_id}")
    print(f"{'='*55}")

    baseline_id, setup_name, baseline_current = select_or_create_baseline()

    known_mixes = get_known_mixes()
    if known_mixes:
        print("\n  Known mixes:")
        for i, m in enumerate(known_mixes, 1):
            print(f"  {i}. {m}")
        print("  N. New mix")
        choice = input("\n  Select mix or N for new: ").strip()
        if choice.upper() == "N" or not choice.isdigit():
            mix_id = input("  Mix ID: ").strip()
        else:
            idx    = int(choice) - 1
            mix_id = known_mixes[idx] if 0 <= idx < len(known_mixes) else input("  Mix ID: ").strip()
    else:
        mix_id = input("\n  Mix ID (e.g. MIX-A, CONTROL): ").strip()

    notes      = input("  Notes (or Enter to skip): ").strip()

    # Temperature and humidity
    print("\n  ── Environmental Conditions ──")
    while True:
        try:
            temp_c   = float(input("  Temperature (°C): ").strip())
            humidity = float(input("  Humidity (%): ").strip())
            break
        except ValueError:
            print("  Please enter a valid number.")

    times_data    = []
    currents_data = []
    start_time    = time.time()

    print(f"\n  Add material to reservoir and wait for it to settle.")
    input("  Press Enter when material is settled and ready to measure...")

    print(f"\n  Measuring — {MEASURE_DURATION}s")
    loaded = average_current(MEASURE_DURATION, times_data, currents_data, start_time)

    vi, power = save_run(run_id, baseline_id, setup_name,
                         mix_id, loaded, baseline_current,
                         temp_c, humidity, notes)

    print(f"\n{'='*55}")
    print(f"  Setup           : {setup_name}")
    print(f"  Mix ID          : {mix_id}")
    print(f"  Temperature     : {temp_c} °C")
    print(f"  Humidity        : {humidity} %")
    print(f"  Baseline        : {baseline_current:.3f} A")
    print(f"  Measured        : {loaded:.3f} A")
    print(f"  Viscosity index : {vi:.4f}  ({vi*100:.2f}% above baseline)")
    print(f"  Power           : {power:.1f} W")
    print(f"{'='*55}")

    plot_run(times_data, currents_data, baseline_current, loaded,
             run_id, vi, mix_id, setup_name, baseline_id,
             temp_c, humidity)

# ── History view ───────────────────────────────────────────────────────────────
def show_history(filter_mix=None, filter_baseline=None):
    runs = load_runs(baseline_id=filter_baseline, mix_id=filter_mix)
    if not runs:
        print("\n  No runs found.")
        return
    print(f"\n{'='*85}")
    print(f"  {'Run':<5} {'Setup':<18} {'Mix':<12} {'Timestamp':<18} "
          f"{'Loaded':>8} {'Visc.Idx':>10} {'Power':>8}")
    print(f"{'='*85}")
    for r in runs:
        print(f"  {r['run_id']:<5} {r['setup_name']:<18} {r['mix_id']:<12} "
              f"{r['timestamp'][:16]:<18} "
              f"{float(r['loaded_current_A']):>7.3f}A "
              f"{float(r['viscosity_index']):>10.4f} "
              f"{float(r['power_W']):>7.1f}W")
    mix_data = defaultdict(list)
    for r in runs:
        mix_data[r["mix_id"]].append(float(r["viscosity_index"]))
    print(f"\n{'─'*55}")
    print(f"  {'Mix':<15} {'Runs':>5} {'Avg Index':>10} {'Std Dev':>10}")
    print(f"{'─'*55}")
    for mix, vals in mix_data.items():
        print(f"  {mix:<15} {len(vals):>5} {np.mean(vals):>10.4f} {np.std(vals):>10.4f}")
    print(f"{'─'*55}\n")

# ── Regenerate PNG ─────────────────────────────────────────────────────────────
def regenerate_run_png():
    runs = load_runs()
    if not runs:
        print("\n  No runs found.")
        return

    print(f"\n{'='*85}")
    print(f"  {'Run':<5} {'Setup':<18} {'Mix':<12} {'Timestamp':<18} "
          f"{'Loaded':>8} {'Visc.Idx':>10}")
    print(f"{'='*85}")
    for r in runs:
        print(f"  {r['run_id']:<5} {r['setup_name']:<18} {r['mix_id']:<12} "
              f"{r['timestamp'][:16]:<18} "
              f"{float(r['loaded_current_A']):>7.3f}A "
              f"{float(r['viscosity_index']):>10.4f}")

    run_id_str = input("\n  Enter run ID to regenerate PNG: ").strip()
    if not run_id_str.isdigit():
        print("  Invalid run ID.")
        return

    target_id = int(run_id_str)
    matching = [r for r in runs if int(r["run_id"]) == target_id]
    if not matching:
        print(f"  Run #{target_id} not found.")
        return

    run = matching[0]

    baselines = load_baselines()
    baseline = next((b for b in baselines
                     if int(b["baseline_id"]) == int(run["baseline_id"])), None)
    if not baseline:
        print(f"  Baseline #{run['baseline_id']} not found.")
        return

    baseline_current = float(baseline["current_A"])
    loaded           = float(run["loaded_current_A"])
    vi               = float(run["viscosity_index"])
    temp_c    = float(run["temp_C"]) if run.get("temp_C") and run["temp_C"] not in ("", "None") else None
    humidity  = float(run["humidity_pct"]) if run.get("humidity_pct") and run["humidity_pct"] not in ("", "None") else None
    timestamp = datetime.strptime(run["timestamp"], "%Y-%m-%d %H:%M:%S")

    print(f"\n  Regenerating PNG for Run #{target_id} "
          f"({run['mix_id']}, {run['timestamp'][:16]})...")

    plot_run([], [], baseline_current, loaded,
             target_id, vi, run["mix_id"], run["setup_name"],
             int(run["baseline_id"]), temp_c, humidity, timestamp=timestamp)

# ── Entry point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("\nCONCRETE VISCOSITY MEASUREMENT SYSTEM")
    print(f"Runs file     : {RUN_FILE}")
    print(f"Baselines file: {BASELINE_FILE}")
    while True:
        print("\n  1. Start new test run")
        print("  2. Manage baselines")
        print("  3. View all runs")
        print("  4. View runs by mix")
        print("  5. Regenerate PNG for previous run")
        print("  6. Exit")
        choice = input("\nSelect: ").strip()
        if choice == "1":
            run_test()
        elif choice == "2":
            baselines = load_baselines()
            if not baselines:
                print("  No baselines yet.")
            else:
                print(f"\n  {'ID':<5} {'Setup':<20} {'Current':>9} "
                      f"{'RPM':>6}  {'Timestamp'}")
                print(f"  {'─'*60}")
                for b in baselines:
                    print(f"  {b['baseline_id']:<5} {b['setup_name']:<20} "
                          f"{float(b['current_A']):>8.3f}A {b['rpm']:>6}  {b['timestamp']}")
        elif choice == "3":
            show_history()
        elif choice == "4":
            known = get_known_mixes()
            if not known:
                print("  No mixes recorded yet.")
            else:
                for i, m in enumerate(known, 1):
                    print(f"  {i}. {m}")
                sel = input("Select mix: ").strip()
                if sel.isdigit() and 0 < int(sel) <= len(known):
                    show_history(filter_mix=known[int(sel)-1])
        elif choice == "5":
            regenerate_run_png()
        elif choice == "6":
            ljm.close(handle)
            break
