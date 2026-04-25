import tkinter as tk
from tkinter import ttk, messagebox
import threading
import queue
import time
import csv
import os
import numpy as np
from datetime import datetime
from collections import defaultdict

# ── LabJack (optional — falls back to demo mode if not connected) ───────────────
try:
    import labjack.ljm as ljm
    handle = ljm.open(ljm.constants.dtT7, ljm.constants.ctUSB, "ANY")
    ljm.eWriteName(handle, "AIN0_RANGE", 1.0)
    LABJACK_CONNECTED = True
except Exception as _lj_err:
    ljm = None
    handle = None
    LABJACK_CONNECTED = False
    _LABJACK_ERROR = str(_lj_err)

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

# ── File setup ─────────────────────────────────────────────────────────────────
RUN_COLS = [
    "run_id", "timestamp", "baseline_id", "setup_name",
    "mix_id", "loaded_current_A", "viscosity_index", "power_W",
    "temp_C", "humidity_pct", "accelerant_flow_mL_min", "vma_flow_mL_min", "notes"
]

def ensure_files():
    if not os.path.exists(BASELINE_FILE):
        with open(BASELINE_FILE, "w", newline="") as f:
            csv.writer(f).writerow([
                "baseline_id", "setup_name", "timestamp",
                "current_A", "rpm", "notes"
            ])

    if not os.path.exists(RUN_FILE):
        with open(RUN_FILE, "w", newline="") as f:
            csv.writer(f).writerow(RUN_COLS)
    else:
        # Migrate existing CSV if it's missing the new columns
        with open(RUN_FILE, "r", newline="") as f:
            reader = csv.DictReader(f)
            existing_cols = list(reader.fieldnames or [])
            rows = list(reader)
        missing = [c for c in RUN_COLS if c not in existing_cols]
        if missing:
            for row in rows:
                for col in missing:
                    row.setdefault(col, "")
            with open(RUN_FILE, "w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=RUN_COLS)
                writer.writeheader()
                writer.writerows(rows)

# ── Data helpers (unchanged from original) ─────────────────────────────────────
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
             temp_c, humidity, notes="", accelerant_flow="", vma_flow=""):
    vi    = round((loaded - baseline_current) / baseline_current, 4) if baseline_current > 0 else 0
    power = round(VOLTAGE * loaded, 2)
    ts    = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(RUN_FILE, "a", newline="") as f:
        csv.writer(f).writerow([run_id, ts, baseline_id, setup_name,
                                 mix_id, round(loaded, 4), vi, power,
                                 temp_c, humidity, accelerant_flow, vma_flow, notes])
    return vi, power

def delete_run(run_id):
    with open(RUN_FILE, "r", newline="") as f:
        rows = list(csv.DictReader(f))
    rows = [r for r in rows if int(r["run_id"]) != run_id]
    with open(RUN_FILE, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=RUN_COLS)
        writer.writeheader()
        writer.writerows(rows)

# ── Supabase cloud storage (optional) ──────────────────────────────────────────
# If a .env file with SUPABASE_URL / SUPABASE_KEY is present and the supabase
# package is installed, all reads and writes go to the cloud automatically.
# Otherwise the app falls back to local CSV files as before.
_USING_SUPABASE = False
try:
    import supabase_db as _sdb
    if _sdb.is_configured():
        load_baselines  = _sdb.load_baselines
        load_runs       = _sdb.load_runs
        get_known_mixes = _sdb.get_known_mixes
        save_baseline   = _sdb.save_baseline
        save_run        = _sdb.save_run
        delete_run      = _sdb.delete_run
        _USING_SUPABASE = True
except Exception:
    pass

# ── Measurement ────────────────────────────────────────────────────────────────
def get_current(n=FAST_SAMPLES):
    if not LABJACK_CONNECTED:
        return 0.30 + abs(np.random.normal(0, 0.015))
    s = np.array([ljm.eReadName(handle, "AIN0") for _ in range(n)])
    s -= np.mean(s)
    return float(np.sqrt(np.mean(s**2))) * SENSOR_RATIO

def measure_average(duration, reading_queue, stop_event):
    readings = []
    end_time = time.time() + duration
    while time.time() < end_time and not stop_event.is_set():
        a = get_current(AVERAGE_SAMPLES)
        readings.append(a)
        reading_queue.put(("reading", a, end_time - time.time()))
    return float(np.mean(readings)) if readings else 0.0

# ── Plotting (unchanged logic, non-blocking show) ──────────────────────────────
def plot_run(times_data, currents_data, baseline_current, loaded,
             run_id, vi, mix_id, setup_name, baseline_id,
             temp_c=None, humidity=None, timestamp=None):
    import matplotlib
    matplotlib.use("TkAgg")
    import matplotlib.pyplot as plt
    import matplotlib.gridspec as gridspec

    all_runs      = load_runs(baseline_id=baseline_id)
    all_runs_ever = load_runs()
    this_mix_runs = load_runs(baseline_id=baseline_id, mix_id=mix_id)

    fig = plt.figure(figsize=(18, 7))
    fig.patch.set_facecolor('white')
    fig.suptitle(f"Setup: {setup_name}  |  Baseline: {baseline_current:.3f}A",
                 fontsize=12, fontweight='bold', y=0.98)
    gs = gridspec.GridSpec(2, 5, figure=fig, hspace=0.55, wspace=0.42,
                           top=0.90, bottom=0.09, left=0.05, right=0.98,
                           height_ratios=[1.4, 1])

    ax1 = fig.add_subplot(gs[0, :])
    all_y  = ([baseline_current, loaded] + (currents_data if currents_data else []))
    y_span = max(all_y) - min(all_y)
    pad    = max(y_span * 0.4, 0.05)
    ax1.plot(times_data, currents_data, color='#1565C0', linewidth=1.5,
             alpha=0.9, label='Current (A)', zorder=5)
    ax1.axhline(y=baseline_current, color='#4CAF50', linestyle='--', linewidth=2,
                label=f'Baseline [{setup_name}]: {baseline_current:.3f}A', zorder=4)
    ax1.axhline(y=loaded, color='#F44336', linestyle='--', linewidth=2,
                label=f'Measured avg: {loaded:.3f}A', zorder=4)
    if times_data:
        ax1.axvspan(times_data[0], times_data[-1], alpha=0.08,
                    color='#2196F3', label='Measurement window')
    if not times_data:
        ax1.text(0.5, 0.5, "Raw trace data not available\n(reconstructed from saved metrics)",
                 transform=ax1.transAxes, ha='center', va='center', fontsize=11, color='#888',
                 bbox=dict(boxstyle='round,pad=0.5', facecolor='#F5F5F5', edgecolor='#ccc', alpha=0.9))
    ax1.set_xlabel("Time (s)", fontsize=11)
    ax1.set_ylabel("Current (A)", fontsize=11)
    ax1.set_title(f"Run #{run_id}  [{mix_id}]  —  Measurement", fontsize=12)
    ax1.set_ylim(min(all_y) - pad, max(all_y) + pad)
    if times_data:
        ax1.set_xlim(min(times_data) - 0.5, max(times_data) + 0.5)
    ax1.legend(fontsize=9, loc='lower right')
    ax1.grid(True, alpha=0.3)
    ax1.set_facecolor('#FAFAFA')
    if temp_c is not None and humidity is not None:
        ax1.text(0.01, 0.97, f"Temp: {temp_c}°C   Humidity: {humidity}%",
                 transform=ax1.transAxes, fontsize=9, va='top', ha='left', color='#555',
                 bbox=dict(boxstyle='round,pad=0.3', facecolor='white', edgecolor='#ccc', alpha=0.8))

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
            ax3.annotate(f'#{r["run_id"]}', (int(r["run_id"]), float(r["viscosity_index"])),
                         textcoords="offset points", xytext=(4, 4), fontsize=7)
        ax3.axhline(y=0, color='#4CAF50', linestyle='--', linewidth=2, zorder=3)
        x_max = max(int(r["run_id"]) for r in all_runs)
        ax3.text(x_max + 0.2, 0, f'Baseline\n{baseline_current:.3f}A',
                 va='center', ha='left', fontsize=7, color='#4CAF50', fontweight='bold')
        ax3.set_xlabel("Run ID", fontsize=9)
        ax3.set_ylabel("Viscosity index", fontsize=9)
        ax3.set_title(f"All runs — [{setup_name}]", fontsize=9)
        ax3.legend(fontsize=7, title="Mix", title_fontsize=7)
        ax3.grid(True, alpha=0.3)
        ax3.set_facecolor('#FAFAFA')
        ax3.set_xlim(left=min(int(r["run_id"]) for r in all_runs) - 0.5, right=x_max + 2)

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
                        color=mix_colors[m], s=60, zorder=5, label=label, alpha=0.85)
        if temp_c is not None:
            ax5.scatter(temp_c, vi, color='#F44336', s=120, zorder=6, marker='*', label='This run')
        if len(env_runs) >= 3:
            temps = [float(r["temp_C"]) for r in env_runs]
            vis   = [float(r["viscosity_index"]) for r in env_runs]
            if temp_c is not None and not any(abs(float(r["temp_C"]) - temp_c) < 1e-6
                                              and abs(float(r["viscosity_index"]) - vi) < 1e-6
                                              for r in env_runs):
                temps.append(temp_c); vis.append(vi)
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
                 ha='center', va='center', fontsize=9, color='#888', transform=ax5.transAxes)
        ax5.set_title("Viscosity vs Temperature", fontsize=9)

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
            ax6.scatter(humidity, vi, color='#F44336', s=120, zorder=6, marker='*', label='This run')
        if len(hum_runs) >= 3:
            hums = [float(r["humidity_pct"]) for r in hum_runs]
            vis  = [float(r["viscosity_index"]) for r in hum_runs]
            if humidity is not None and not any(abs(float(r["humidity_pct"]) - humidity) < 1e-6
                                                and abs(float(r["viscosity_index"]) - vi) < 1e-6
                                                for r in hum_runs):
                hums.append(humidity); vis.append(vi)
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
                 ha='center', va='center', fontsize=9, color='#888', transform=ax6.transAxes)
        ax6.set_title("Viscosity vs Humidity", fontsize=9)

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

    ts_str    = (timestamp or datetime.now()).strftime('%Y%m%d_%H%M%S')
    save_path = os.path.join(SCRIPT_DIR, f"run_{run_id}_{mix_id}_{ts_str}.png")
    plt.savefig(save_path, dpi=150, bbox_inches='tight')
    print(f"Graph saved: {save_path}")
    if _USING_SUPABASE:
        _sdb.upload_chart(save_path, os.path.basename(save_path))
    plt.show(block=False)


# ── GUI App ────────────────────────────────────────────────────────────────────
class ViscosityApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Concrete Viscosity Meter")
        self.root.resizable(False, False)
        self.root.configure(bg="#F0F0F0")

        # Runtime state
        self.state            = "IDLE"
        self.baseline_id      = None
        self.baseline_name    = None
        self.baseline_current = None
        self.run_id           = None
        self.times_data       = []
        self.currents_data    = []
        self.start_time       = None
        self.q                = queue.Queue()
        self.stop_event       = threading.Event()

        if not _USING_SUPABASE:
            ensure_files()
        self._apply_styles()
        self._build_ui()
        self._refresh_baseline_display()
        self._start_live_monitor()

    # ── Live monitor ───────────────────────────────────────────────────────────
    def _start_live_monitor(self):
        if not LABJACK_CONNECTED:
            self.current_label.config(text="No T7 connected")
            return

        def monitor():
            while True:
                if self.state == "IDLE" or self.state == "COMPLETE":
                    try:
                        val = get_current()
                        self.root.after(0, lambda v=val: self.current_label.config(
                            text=f"{v:.3f}  A"))
                    except Exception:
                        pass
                time.sleep(0.3)

        threading.Thread(target=monitor, daemon=True).start()

    # ── Styles ─────────────────────────────────────────────────────────────────
    def _apply_styles(self):
        style = ttk.Style()
        # Stay on the native macOS Aqua theme — don't call theme_use("clam")
        style.configure("TNotebook.Tab", font=("Helvetica", 11, "bold"), padding=[16, 6])
        style.configure("TLabelframe.Label", font=("Helvetica", 10, "bold"))
        style.configure("Treeview", font=("Helvetica", 10), rowheight=24)
        style.configure("Treeview.Heading", font=("Helvetica", 10, "bold"))
        style.map("Treeview", background=[("selected", "#BBDEFB")])

    # ── Top-level layout ────────────────────────────────────────────────────────
    def _build_ui(self):
        # Header
        header = tk.Frame(self.root, bg="#1565C0", pady=10)
        header.pack(fill="x")
        tk.Label(header, text="CONCRETE VISCOSITY METER",
                 font=("Helvetica", 16, "bold"),
                 bg="#1565C0", fg="white").pack()
        if not LABJACK_CONNECTED:
            tk.Label(header, text="Demo mode — LabJack not connected",
                     font=("Helvetica", 9, "italic"),
                     bg="#1565C0", fg="#FFCC80").pack()

        # Notebook
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=12, pady=10)

        run_tab     = tk.Frame(self.notebook, bg="#F0F0F0")
        history_tab = tk.Frame(self.notebook, bg="#F0F0F0")
        self.notebook.add(run_tab,     text="  New Run  ")
        self.notebook.add(history_tab, text="  History  ")
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_change)

        self._build_run_tab(run_tab)
        self._build_history_tab(history_tab)

    # ── Run tab ────────────────────────────────────────────────────────────────
    def _build_run_tab(self, parent):
        P = 12  # horizontal pad

        # ── Baseline ──────────────────────────────────────────────────────────
        bf = ttk.LabelFrame(parent, text="Baseline", padding=12)
        bf.pack(fill="x", padx=P, pady=(10, 6))

        self.baseline_info_label = ttk.Label(bf, text="Loading...",
                                              font=("Helvetica", 10))
        self.baseline_info_label.grid(row=0, column=0, columnspan=3,
                                       sticky="w", pady=(0, 8))

        self.baseline_choice = tk.StringVar(value="reuse")
        ttk.Radiobutton(bf, text="Recent configuration", value="reuse",
                        variable=self.baseline_choice,
                        command=self._on_baseline_choice).grid(row=1, column=0, sticky="w")
        ttk.Radiobutton(bf, text="New baseline", value="new",
                        variable=self.baseline_choice,
                        command=self._on_baseline_choice).grid(row=1, column=1, sticky="w", padx=16)
        ttk.Radiobutton(bf, text="Choose saved", value="choose",
                        variable=self.baseline_choice,
                        command=self._on_baseline_choice).grid(row=1, column=2, sticky="w")

        # New-baseline sub-fields (hidden until selected)
        self.new_baseline_frame = ttk.Frame(bf)
        self.new_baseline_frame.grid(row=2, column=0, columnspan=3,
                                      sticky="ew", pady=(10, 0))

        ttk.Label(self.new_baseline_frame, text="Setup name:").grid(
            row=0, column=0, sticky="w")
        self.setup_name_var = tk.StringVar()
        ttk.Entry(self.new_baseline_frame, textvariable=self.setup_name_var,
                  width=22).grid(row=0, column=1, sticky="w", padx=(6, 0))

        ttk.Label(self.new_baseline_frame, text="RPM:").grid(
            row=0, column=2, sticky="w", padx=(16, 0))
        self.rpm_var = tk.StringVar()
        ttk.Entry(self.new_baseline_frame, textvariable=self.rpm_var,
                  width=8).grid(row=0, column=3, sticky="w", padx=(6, 0))

        ttk.Label(self.new_baseline_frame, text="Notes:").grid(
            row=1, column=0, sticky="w", pady=(6, 0))
        self.baseline_notes_var = tk.StringVar()
        ttk.Entry(self.new_baseline_frame, textvariable=self.baseline_notes_var,
                  width=44).grid(row=1, column=1, columnspan=3,
                                  sticky="ew", padx=(6, 0), pady=(6, 0))
        self.new_baseline_frame.grid_remove()

        # ── Run Inputs ────────────────────────────────────────────────────────
        rf = ttk.LabelFrame(parent, text="Run Inputs", padding=12)
        rf.pack(fill="x", padx=P, pady=6)

        # Row labels
        for col, text in enumerate(("Mix ID", "Temp (°C)", "Humidity (%)")):
            ttk.Label(rf, text=text, font=("Helvetica", 10, "bold")).grid(
                row=0, column=col, sticky="w", padx=(0, 24))

        # Row inputs
        self.mix_var   = tk.StringVar()
        self.mix_combo = ttk.Combobox(rf, textvariable=self.mix_var, width=20)
        self.mix_combo.grid(row=1, column=0, sticky="w", padx=(0, 24), pady=(3, 0))
        self._refresh_mixes()

        self.temp_var = tk.StringVar()
        ttk.Entry(rf, textvariable=self.temp_var, width=10).grid(
            row=1, column=1, sticky="w", padx=(0, 24), pady=(3, 0))

        self.humidity_var = tk.StringVar()
        ttk.Entry(rf, textvariable=self.humidity_var, width=10).grid(
            row=1, column=2, sticky="w", pady=(3, 0))

        ttk.Separator(rf, orient="horizontal").grid(
            row=2, column=0, columnspan=3, sticky="ew", pady=(12, 0))

        # Optional flow rates
        for col, text in enumerate(("Accelerant (mL/min)", "VMA (mL/min)")):
            ttk.Label(rf, text=text, font=("Helvetica", 10, "bold")).grid(
                row=3, column=col, sticky="w", padx=(0, 24), pady=(10, 0))
        ttk.Label(rf, text="optional — leave blank if not used",
                  foreground="gray").grid(row=3, column=2, sticky="w", pady=(10, 0))

        self.accelerant_var = tk.StringVar()
        ttk.Entry(rf, textvariable=self.accelerant_var, width=12).grid(
            row=4, column=0, sticky="w", padx=(0, 24), pady=(3, 0))

        self.vma_var = tk.StringVar()
        ttk.Entry(rf, textvariable=self.vma_var, width=12).grid(
            row=4, column=1, sticky="w", padx=(0, 24), pady=(3, 0))

        ttk.Separator(rf, orient="horizontal").grid(
            row=5, column=0, columnspan=3, sticky="ew", pady=(12, 0))

        ttk.Label(rf, text="Notes", font=("Helvetica", 10, "bold")).grid(
            row=6, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.notes_var = tk.StringVar()
        ttk.Entry(rf, textvariable=self.notes_var, width=62).grid(
            row=7, column=0, columnspan=3, sticky="ew", pady=(3, 0))

        # ── Action button ─────────────────────────────────────────────────────
        btn_frame = ttk.Frame(parent)
        btn_frame.pack(fill="x", padx=P, pady=12)

        self.action_btn = tk.Button(
            btn_frame,
            text="START RUN",
            font=("Helvetica", 15, "bold"),
            cursor="hand2",
            padx=32, pady=12,
            command=self._on_action,
        )
        self.action_btn.pack(anchor="center")

        self.status_label = ttk.Label(
            btn_frame, text="Fill in the form above and click Start Run.",
            font=("Helvetica", 10), foreground="#555", wraplength=400)
        self.status_label.pack(anchor="center", pady=(6, 0))

        # ── Live reading ──────────────────────────────────────────────────────
        lf = ttk.LabelFrame(parent, text="Live Reading", padding=10)
        lf.pack(fill="x", padx=P, pady=6)

        self.current_label = tk.Label(
            lf, text="—  A",
            font=("Courier", 40, "bold"), fg="#1565C0")
        self.current_label.pack()

        self.time_label = ttk.Label(lf, text="", font=("Helvetica", 10),
                                     foreground="gray")
        self.time_label.pack()

        # ── Last result ───────────────────────────────────────────────────────
        rf2 = ttk.LabelFrame(parent, text="Last Result", padding=10)
        rf2.pack(fill="x", padx=P, pady=(6, 14))

        self.results_label = ttk.Label(rf2, text="", justify="left",
                                        font=("Courier", 10))
        self.results_label.pack(anchor="w")

    # ── History tab ────────────────────────────────────────────────────────────
    def _build_history_tab(self, parent):
        toolbar = ttk.Frame(parent)
        toolbar.pack(fill="x", padx=12, pady=(10, 4))

        ttk.Label(toolbar, text="Filter by mix:",
                  font=("Helvetica", 10)).pack(side="left")

        self.hist_filter_var = tk.StringVar(value="All")
        self.hist_filter_combo = ttk.Combobox(
            toolbar, textvariable=self.hist_filter_var,
            width=16, font=("Helvetica", 10), state="readonly")
        self.hist_filter_combo.pack(side="left", padx=(6, 0))
        self.hist_filter_combo.bind("<<ComboboxSelected>>", lambda _: self._refresh_history())

        tk.Button(toolbar, text="Refresh", font=("Helvetica", 10),
                  bg="#1976D2", fg="white", relief="flat", cursor="hand2",
                  padx=12, pady=4,
                  command=self._refresh_history).pack(side="left", padx=10)

        tk.Button(toolbar, text="Open Chart for Selected Run",
                  font=("Helvetica", 10),
                  bg="#388E3C", fg="white", relief="flat", cursor="hand2",
                  padx=12, pady=4,
                  command=self._regen_selected_chart).pack(side="left")

        tk.Button(toolbar, text="Delete Selected Run",
                  font=("Helvetica", 10),
                  bg="#C62828", fg="white", relief="flat", cursor="hand2",
                  padx=12, pady=4,
                  command=self._delete_selected_run).pack(side="left", padx=10)

        # Treeview
        cols = ("run_id", "setup", "mix", "timestamp",
                "current_a", "visc_idx", "power_w", "temp", "humidity",
                "accelerant", "vma")
        col_labels = ("Run", "Setup", "Mix", "Timestamp",
                      "Current (A)", "Visc. Index", "Power (W)", "Temp (°C)", "Humidity (%)",
                      "Accelerant (mL/min)", "VMA (mL/min)")
        col_widths = (45, 130, 100, 135, 90, 90, 75, 75, 90, 120, 100)

        tree_frame = tk.Frame(parent, bg="#F0F0F0")
        tree_frame.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings",
                                  selectmode="browse")
        for col, label, width in zip(cols, col_labels, col_widths):
            self.tree.heading(col, text=label,
                              command=lambda c=col: self._sort_tree(c))
            self.tree.column(col, width=width, anchor="center")
        self.tree.column("setup",     anchor="w")
        self.tree.column("mix",       anchor="w")
        self.tree.column("timestamp", anchor="w")

        vsb = ttk.Scrollbar(tree_frame, orient="vertical",   command=self.tree.yview)
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)

        # Alternating row colours
        self.tree.tag_configure("odd",  background="#FFFFFF", foreground="#000000")
        self.tree.tag_configure("even", background="#E3F2FD", foreground="#000000")

        # Summary bar at bottom
        self.hist_summary_label = tk.Label(
            parent, text="", font=("Helvetica", 9), fg="#555", bg="#F0F0F0")
        self.hist_summary_label.pack(pady=(0, 6))

        self._sort_col = None
        self._sort_asc = True
        self._refresh_history()

    # ── History helpers ────────────────────────────────────────────────────────
    def _refresh_history(self):
        mix_filter = self.hist_filter_var.get()
        runs = load_runs(mix_id=None if mix_filter == "All" else mix_filter)

        # Update filter dropdown
        mixes = ["All"] + get_known_mixes()
        self.hist_filter_combo["values"] = mixes

        # Clear and repopulate tree
        for row in self.tree.get_children():
            self.tree.delete(row)

        for i, r in enumerate(runs):
            tag = "even" if i % 2 == 0 else "odd"
            self.tree.insert("", "end", iid=r["run_id"], tags=(tag,), values=(
                r["run_id"],
                r["setup_name"],
                r["mix_id"],
                r["timestamp"][:16],
                f"{float(r['loaded_current_A']):.3f}",
                f"{float(r['viscosity_index']):.4f}",
                f"{float(r['power_W']):.1f}",
                r.get("temp_C", ""),
                r.get("humidity_pct", ""),
                r.get("accelerant_flow_mL_min", ""),
                r.get("vma_flow_mL_min", ""),
            ))

        count = len(runs)
        if runs:
            vis_vals = [float(r["viscosity_index"]) for r in runs]
            self.hist_summary_label.config(
                text=(f"{count} run{'s' if count != 1 else ''}   |   "
                      f"Avg viscosity index: {np.mean(vis_vals):.4f}   "
                      f"Std dev: {np.std(vis_vals):.4f}"))
        else:
            self.hist_summary_label.config(text="No runs recorded yet.")

    def _sort_tree(self, col):
        rows = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]
        try:
            rows.sort(key=lambda x: float(x[0]), reverse=not self._sort_asc)
        except ValueError:
            rows.sort(key=lambda x: x[0], reverse=not self._sort_asc)
        for i, (_, k) in enumerate(rows):
            self.tree.move(k, "", i)
            tag = "even" if i % 2 == 0 else "odd"
            self.tree.item(k, tags=(tag,))
        self._sort_asc = not self._sort_asc if col == self._sort_col else True
        self._sort_col = col

    def _regen_selected_chart(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("No selection", "Select a run from the table first.")
            return
        run_id_str = sel[0]
        runs = load_runs()
        matching = [r for r in runs if r["run_id"] == run_id_str]
        if not matching:
            messagebox.showerror("Not found", f"Run #{run_id_str} not found in CSV.")
            return
        run = matching[0]

        # Try to open the saved PNG first — it has the live current trace.
        # Use a glob rather than an exact name because the PNG timestamp is
        # captured at plot time, which can be a second or two after the CSV
        # timestamp is written.
        import glob, subprocess
        matches  = glob.glob(os.path.join(
            SCRIPT_DIR, f"run_{run['run_id']}_{run['mix_id']}_*.png"))
        if matches:
            png_path = sorted(matches, key=os.path.getmtime)[-1]
            subprocess.Popen(["open", png_path])
            return

        timestamp = datetime.strptime(run["timestamp"], "%Y-%m-%d %H:%M:%S")

        # PNG not found — regenerate from CSV (trace data will be unavailable)
        if not messagebox.askyesno(
            "PNG not found",
            f"No saved chart found for Run #{run_id_str}.\n\n"
            "Regenerate from CSV? (the current trace will not be shown)"
        ):
            return

        baselines = load_baselines()
        baseline  = next((b for b in baselines
                          if int(b["baseline_id"]) == int(run["baseline_id"])), None)
        if not baseline:
            messagebox.showerror("Not found", f"Baseline #{run['baseline_id']} not found.")
            return

        baseline_current = float(baseline["current_A"])
        loaded           = float(run["loaded_current_A"])
        vi               = float(run["viscosity_index"])
        temp_c    = float(run["temp_C"]) if run.get("temp_C") and run["temp_C"] not in ("", "None") else None
        humidity  = float(run["humidity_pct"]) if run.get("humidity_pct") and run["humidity_pct"] not in ("", "None") else None

        self.root.after(100, lambda: plot_run(
            [], [], baseline_current, loaded,
            int(run["run_id"]), vi, run["mix_id"], run["setup_name"],
            int(run["baseline_id"]), temp_c, humidity, timestamp=timestamp
        ))

    # ── Tab change ─────────────────────────────────────────────────────────────
    def _on_tab_change(self, event):
        tab = self.notebook.index("current")
        if tab == 1:  # History tab
            self._refresh_history()

    # ── Baseline helpers ───────────────────────────────────────────────────────
    def _refresh_baseline_display(self):
        baselines = load_baselines()
        if not baselines:
            self.baseline_info_label.config(text="No baseline recorded yet.")
            self.baseline_choice.set("new")
            self._on_baseline_choice()
        else:
            b = baselines[-1]
            age_hrs = (datetime.now() - datetime.strptime(
                b["timestamp"], "%Y-%m-%d %H:%M:%S")).total_seconds() / 3600
            self.baseline_info_label.config(
                text=(f"Latest:  '{b['setup_name']}'  —  {b['current_A']} A "
                      f"@ {b['rpm']} RPM   ({age_hrs:.1f} hrs ago)"))
            self._store_baseline(int(b["baseline_id"]), b["setup_name"], float(b["current_A"]))

    def _store_baseline(self, bid, name, current_a):
        self.baseline_id      = bid
        self.baseline_name    = name
        self.baseline_current = current_a

    def _on_baseline_choice(self):
        choice = self.baseline_choice.get()
        if choice == "new":
            self.new_baseline_frame.grid()
        else:
            self.new_baseline_frame.grid_remove()
        if choice == "choose":
            self._choose_saved_baseline()

    def _choose_saved_baseline(self):
        baselines = load_baselines()
        if not baselines:
            messagebox.showinfo("No baselines", "No saved baselines found.")
            self.baseline_choice.set("new")
            self._on_baseline_choice()
            return

        dlg = tk.Toplevel(self.root)
        dlg.title("Choose Baseline")
        dlg.grab_set()
        dlg.resizable(False, False)
        dlg.configure(bg="#F0F0F0")

        tk.Label(dlg, text="Select a baseline:",
                 font=("Helvetica", 11, "bold"),
                 bg="#F0F0F0").pack(padx=14, pady=(12, 4))

        lb = tk.Listbox(dlg, width=68, height=min(len(baselines), 10),
                        font=("Courier", 10), selectbackground="#BBDEFB")
        for b in baselines:
            lb.insert(tk.END,
                      f"[{b['baseline_id']:>3}]  {b['setup_name']:<24}"
                      f"{float(b['current_A']):.3f} A  @ {b['rpm']} RPM  "
                      f"({b['timestamp']})")
        lb.pack(padx=14, pady=4)
        lb.selection_set(len(baselines) - 1)

        def on_select():
            sel = lb.curselection()
            if sel:
                b = baselines[sel[0]]
                self._store_baseline(int(b["baseline_id"]), b["setup_name"], float(b["current_A"]))
                self.baseline_info_label.config(
                    text=f"Selected:  '{b['setup_name']}'  —  {b['current_A']} A @ {b['rpm']} RPM")
            else:
                self.baseline_choice.set("reuse")
                self._on_baseline_choice()
            dlg.destroy()

        tk.Button(dlg, text="Use Selected", command=on_select,
                  font=("Helvetica", 10, "bold"),
                  padx=16, pady=6).pack(pady=10)

    def _refresh_mixes(self):
        self.mix_combo["values"] = get_known_mixes()

    # ── State machine ──────────────────────────────────────────────────────────
    def _set_state(self, state):
        self.state = state
        btn = self.action_btn
        if state == "IDLE":
            btn.config(text="START RUN", state="normal")
            self.status_label.config(text="Fill in the form above and click Start Run.")
        elif state == "WAIT_BASELINE":
            btn.config(text=f"BEGIN BASELINE  ({BASELINE_DURATION}s)", state="normal")
            self.status_label.config(
                text="Motor ON, reservoir EMPTY. Click when ready to measure the baseline.")
        elif state == "MEASURING_BASELINE":
            btn.config(text="MEASURING...", state="disabled")
            self.status_label.config(text="Measuring baseline — please wait.")
        elif state == "WAIT_RUN":
            btn.config(text=f"BEGIN MEASUREMENT  ({MEASURE_DURATION}s)", state="normal")
            self.status_label.config(
                text="Add material to the reservoir. Click when settled and ready to measure.")
        elif state == "MEASURING_RUN":
            btn.config(text="STOP", state="normal")
            self.status_label.config(text="Measuring run current...")
        elif state == "COMPLETE":
            btn.config(text="NEW RUN", state="normal")
            self.status_label.config(text="Run complete. Chart opening...")

    def _on_action(self):
        if   self.state == "IDLE":             self._start_run()
        elif self.state == "WAIT_BASELINE":    self._begin_baseline_measurement()
        elif self.state == "MEASURING_RUN":    self._stop_measurement()
        elif self.state == "WAIT_RUN":         self._begin_run_measurement()
        elif self.state == "COMPLETE":         self._reset_for_new_run()

    # ── Input validation ───────────────────────────────────────────────────────
    def _validate_run_inputs(self):
        if not self.mix_var.get().strip():
            messagebox.showerror("Input Error", "Please enter a Mix ID.")
            return False
        try:
            float(self.temp_var.get())
        except ValueError:
            messagebox.showerror("Input Error", "Temperature must be a number.")
            return False
        try:
            float(self.humidity_var.get())
        except ValueError:
            messagebox.showerror("Input Error", "Humidity must be a number.")
            return False
        return True

    # ── Run flow ───────────────────────────────────────────────────────────────
    def _start_run(self):
        if not self._validate_run_inputs():
            return
        if self.baseline_choice.get() == "new":
            if not self.setup_name_var.get().strip():
                messagebox.showerror("Input Error", "Enter a setup name for the new baseline.")
                return
            if not self.rpm_var.get().strip():
                messagebox.showerror("Input Error", "Enter an RPM value for the new baseline.")
                return
            self._set_state("WAIT_BASELINE")
        else:
            if self.baseline_id is None:
                messagebox.showerror("Error", "No baseline selected.")
                return
            self._set_state("WAIT_RUN")

    def _begin_baseline_measurement(self):
        self._set_state("MEASURING_BASELINE")
        self.stop_event.clear()
        self.q = queue.Queue()
        def worker():
            avg = measure_average(BASELINE_DURATION, self.q, self.stop_event)
            self.q.put(("baseline_done", avg))
        threading.Thread(target=worker, daemon=True).start()
        self.root.after(100, self._poll_queue)

    def _begin_run_measurement(self):
        try:
            self.run_id = _sdb.next_run_id() if _USING_SUPABASE else next_id(RUN_FILE)
        except Exception:
            self.run_id = next_id(RUN_FILE)
        self.times_data    = []
        self.currents_data = []
        self.start_time    = time.time()
        self._set_state("MEASURING_RUN")
        self.stop_event.clear()
        self.q = queue.Queue()
        def worker():
            avg = measure_average(MEASURE_DURATION, self.q, self.stop_event)
            self.q.put(("run_done", avg))
        threading.Thread(target=worker, daemon=True).start()
        self.root.after(100, self._poll_queue)

    def _stop_measurement(self):
        self.stop_event.set()
        self.status_label.config(text="Stopping — computing average from samples collected so far...")

    def _poll_queue(self):
        try:
            while True:
                msg = self.q.get_nowait()
                tag = msg[0]
                if tag == "reading":
                    _, val, time_left = msg
                    self.current_label.config(text=f"{val:.3f}  A")
                    self.time_label.config(text=f"{max(0.0, time_left):.1f} s remaining")
                    if self.state == "MEASURING_RUN" and self.start_time is not None:
                        self.times_data.append(time.time() - self.start_time)
                        self.currents_data.append(val)
                elif tag == "baseline_done":
                    avg = msg[1]
                    bid = save_baseline(self.setup_name_var.get().strip(), avg,
                                        self.rpm_var.get().strip(),
                                        self.baseline_notes_var.get().strip())
                    self._store_baseline(bid, self.setup_name_var.get().strip(), avg)
                    self.baseline_info_label.config(
                        text=f"New baseline saved:  '{self.baseline_name}'  —  {avg:.3f} A")
                    self.current_label.config(text=f"{avg:.3f}  A")
                    self.time_label.config(text="Baseline complete")
                    self._set_state("WAIT_RUN")
                    return
                elif tag == "run_done":
                    self._finish_run(msg[1])
                    return
        except queue.Empty:
            pass
        if self.state in ("MEASURING_BASELINE", "MEASURING_RUN"):
            self.root.after(100, self._poll_queue)

    def _finish_run(self, loaded):
        mix_id          = self.mix_var.get().strip()
        temp_c          = float(self.temp_var.get())
        humidity        = float(self.humidity_var.get())
        notes           = self.notes_var.get().strip()
        accelerant_flow = self.accelerant_var.get().strip()
        vma_flow        = self.vma_var.get().strip()

        vi, power = save_run(self.run_id, self.baseline_id, self.baseline_name,
                              mix_id, loaded, self.baseline_current,
                              temp_c, humidity, notes,
                              accelerant_flow, vma_flow)

        self.current_label.config(text=f"{loaded:.3f}  A")
        self.time_label.config(text="")

        accel_line = f"Accelerant:      {accelerant_flow} mL/min\n" if accelerant_flow else ""
        vma_line   = f"VMA:             {vma_flow} mL/min\n"        if vma_flow        else ""
        self.results_label.config(text=(
            f"Run #{self.run_id}  |  Mix: {mix_id}\n"
            f"Baseline:        {self.baseline_current:.3f} A\n"
            f"Measured:        {loaded:.3f} A\n"
            f"Viscosity index: {vi:.4f}  ({vi*100:.2f}% above baseline)\n"
            f"Apparent power:  {power:.1f} W\n"
            f"Temp: {temp_c} °C   Humidity: {humidity} %\n"
            f"{accel_line}{vma_line}"
        ).rstrip())
        self._set_state("COMPLETE")
        self._refresh_mixes()
        self.root.after(200, lambda: plot_run(
            self.times_data, self.currents_data,
            self.baseline_current, loaded,
            self.run_id, vi, mix_id, self.baseline_name, self.baseline_id,
            temp_c, humidity
        ))

    def _delete_selected_run(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("No selection", "Select a run from the table first.")
            return
        run_id = sel[0]
        if not messagebox.askyesno("Confirm delete",
                                   f"Permanently delete run #{run_id}? This cannot be undone."):
            return
        delete_run(int(run_id))
        self._refresh_history()
        self._refresh_mixes()

    def _reset_for_new_run(self):
        self.baseline_choice.set("reuse")
        self._on_baseline_choice()
        self.notes_var.set("")
        self.accelerant_var.set("")
        self.vma_var.set("")
        self.times_data    = []
        self.currents_data = []
        self.results_label.config(text="")
        self.current_label.config(text="—  A")
        self.time_label.config(text="")
        self._refresh_baseline_display()
        self._refresh_mixes()
        self._set_state("IDLE")


# ── Entry point ────────────────────────────────────────────────────────────────
def main():
    root = tk.Tk()
    app  = ViscosityApp(root)

    def on_close():
        if LABJACK_CONNECTED and handle is not None:
            try:
                ljm.close(handle)
            except Exception:
                pass
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()


if __name__ == "__main__":
    main()
