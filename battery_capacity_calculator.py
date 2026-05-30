import customtkinter as ctk
import tkinter as tk
import json
import glob
import os
import time
import csv
import ctypes
from datetime import datetime
from PIL import Image, ImageTk
from battery_monitor import BatteryMonitor

# Keep system awake constants
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002

def set_keep_awake(awake=True):
    """Prevents Windows from going to sleep during measurements."""
    try:
        if awake:
            # Prevent system sleep and display sleep
            ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)
        else:
            # Restore normal sleep behavior
            ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
    except Exception as e:
        print(f"SetThreadExecutionState failed: {e}")

try:
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False


# ──────────────────────────────────────────────────────────────────────
#  Theme, Colors & Fonts
# ──────────────────────────────────────────────────────────────────────

ctk.set_appearance_mode("System")
ctk.set_default_color_theme("blue")

# Fonts
F_MAIN = "Segoe UI Variable Display"  # Modern Windows font (fallback automatically to Segoe UI if not found by Windows)
F_MONO = "Cascadia Code"              # Modern monospace font
F_BOLD = "Segoe UI Variable Display Semib"

C_BG           = ("#F0F2F5", "#0f1117")
C_CARD         = ("#FFFFFF", "#1a1d27")
C_CARD_BORDER  = ("#E5E7EB", "#2a2d3a")
C_ACCENT_BLUE  = ("#2563eb", "#3b82f6")
C_ACCENT_GREEN = ("#16a34a", "#22c55e")
C_ACCENT_RED   = ("#dc2626", "#ef4444")
C_ACCENT_AMBER = ("#d97706", "#f59e0b")
C_ACCENT_PURPLE = ("#9333ea", "#a855f7")
C_TEXT         = ("#1e293b", "#e2e8f0")
C_TEXT_DIM     = ("#64748b", "#94a3b8")
C_TEXT_BRIGHT  = ("#0f172a", "#f8fafc")


# ──────────────────────────────────────────────────────────────────────
#  Chart Viewer (Toplevel window)
# ──────────────────────────────────────────────────────────────────────

class ChartViewer(ctk.CTkToplevel):
    def __init__(self, master, csv_file, test_date):
        super().__init__(master)
        self.title(f"Test Data Charts — {test_date}")
        self.geometry("1300x700")
        self.minsize(600, 480)
        self.configure(fg_color=C_BG)
        
        # Inherit icon from master
        if hasattr(master, 'icon_img'):
            self.icon_img = master.icon_img
            self.after(200, lambda: self.wm_iconphoto(False, self.icon_img))
            if ctk.get_appearance_mode() == "Dark":
                self.after(50, lambda: self._windows_set_titlebar_color("dark"))
                
        self.transient(master)
        
        
        self._csv_file = csv_file
        self.times, self.voltages, self.currents, self.powers, self.capacities, self.levels = [], [], [], [], [], []
        
        self._load_data()
        self._build_ui()

    def _load_data(self):
        if not HAS_MATPLOTLIB:
            return
        try:
            with open(self._csv_file, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    try:
                        self.times.append(float(row["TimeSeconds"]) / 60.0) # Convert to minutes
                        self.voltages.append(float(row["Voltage_V"]))
                        self.currents.append(float(row["Current_A"]))
                        self.powers.append(float(row["Power_W"]))
                        self.capacities.append(float(row["Accumulated_Wh"]))
                        self.levels.append(float(row["ChargeLevel_Pct"]))
                    except (ValueError, KeyError):
                        pass
        except Exception as e:
            print(f"Error reading data: {e}")

    def _build_ui(self):
        if not HAS_MATPLOTLIB:
            lbl = ctk.CTkLabel(
                self, text="Matplotlib is required for charts.\nPlease run: pip install matplotlib", 
                font=ctk.CTkFont(family=F_MAIN, size=16), text_color=C_ACCENT_RED
            )
            lbl.pack(expand=True)
            return

        if not self.times:
            ctk.CTkLabel(self, text="No valid data to plot.", text_color=C_ACCENT_RED).pack(expand=True)
            return

        self.mode_idx = 1 if ctk.get_appearance_mode().lower() == "dark" else 0

        # Top controls
        controls = ctk.CTkFrame(self, fg_color="transparent")
        controls.pack(fill="x", padx=16, pady=(16, 8))

        self.chart_type = ctk.StringVar(value="Voltage (V)")
        segmented = ctk.CTkSegmentedButton(
            controls, 
            values=["Voltage (V)", "Current (A)", "Power (W)", "Level (%)", "Capacity (Wh)"],
            variable=self.chart_type,
            command=self._draw_chart,
            font=ctk.CTkFont(family=F_MAIN, size=12, weight="bold"),
            selected_color=C_ACCENT_BLUE[self.mode_idx],
            selected_hover_color=C_ACCENT_BLUE[0] # Slightly lighter on hover
        )
        segmented.pack(expand=True, fill="x")

        # Matplotlib Figure
        self.fig = Figure(figsize=(8, 6), facecolor=C_CARD[self.mode_idx], dpi=100)
        self.fig.subplots_adjust(top=0.92, bottom=0.15, left=0.1, right=0.95)

        self.canvas = FigureCanvasTkAgg(self.fig, master=self)
        self.canvas.get_tk_widget().pack(fill="both", expand=True, padx=16, pady=4)

        # Toolbar
        self.toolbar_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.toolbar_frame.pack(fill="x", padx=16, pady=(0, 10))
        self.toolbar = NavigationToolbar2Tk(self.canvas, self.toolbar_frame)
        self.toolbar.update()

        # Initial draw
        self._draw_chart(self.chart_type.get())

    def _draw_chart(self, selection):
        self.fig.clf()
        ax = self.fig.add_subplot(111)

        txt_color = C_TEXT[self.mode_idx]
        grid_color = C_CARD_BORDER[self.mode_idx]
        bg_col = C_BG[self.mode_idx]

        ax.set_facecolor(bg_col)
        ax.tick_params(axis='x', colors=txt_color, labelsize=10)
        ax.tick_params(axis='y', colors=txt_color, labelsize=10)
        ax.grid(True, color=grid_color, linestyle='--', alpha=0.6)
        for spine in ax.spines.values():
            spine.set_color(grid_color)
        
        ax.set_title(selection, color=txt_color, fontsize=13, fontfamily='sans-serif', fontweight='bold', pad=8)
        ax.set_xlabel("Time (Minutes)", color=txt_color, fontsize=11, fontweight='bold', labelpad=8)

        if selection == "Voltage (V)":
            ax.plot(self.times, self.voltages, color=C_ACCENT_RED[self.mode_idx], linewidth=2)
        elif selection == "Current (A)":
            ax.plot(self.times, self.currents, color=C_ACCENT_AMBER[self.mode_idx], linewidth=2)
        elif selection == "Power (W)":
            ax.plot(self.times, self.powers, color=C_ACCENT_BLUE[self.mode_idx], linewidth=2)
        elif selection == "Level (%)":
            ax.plot(self.times, self.levels, color=C_ACCENT_PURPLE[self.mode_idx], linewidth=2)
            if self.levels:
                ax.set_ylim(max(0, min(self.levels) - 5), min(105, max(self.levels) + 5))
        elif selection == "Capacity (Wh)":
            ax.plot(self.times, self.capacities, color=C_ACCENT_GREEN[self.mode_idx], linewidth=2)
            ax.fill_between(self.times, self.capacities, color=C_ACCENT_GREEN[self.mode_idx], alpha=0.3)

        self.canvas.draw()


# ──────────────────────────────────────────────────────────────────────
#  History Viewer (Toplevel window)
# ──────────────────────────────────────────────────────────────────────

class HistoryViewer(ctk.CTkToplevel):
    """Modal window to browse past test results."""

    def __init__(self, master, results_dir):
          # Initialize appearance mode before calling super
        super().__init__(master)
        self.title("Test History")
        self.geometry("480x420")
        self.minsize(400, 400)
        self.configure(fg_color=C_BG)
        
        # Inherit icon from master
        if hasattr(master, 'icon_img'):
            self.icon_img = master.icon_img
            self.after(200, lambda: self.wm_iconphoto(False, self.icon_img))
            if ctk.get_appearance_mode() == "Dark":
                self.after(50, lambda: self._windows_set_titlebar_color("dark"))

        self.transient(master)
        self.grab_set()

        self._results_dir = results_dir
        self._results = self._load_results()

        self._build_ui()

    def _load_results(self):
        """Load all summary.json files in history subfolders, sorted newest first."""
        pattern = os.path.join(self._results_dir, "history", "*", "summary.json")
        files = sorted(glob.glob(pattern), reverse=True)
        results = []
        for f in files:
            try:
                with open(f, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                
                # Auto-recover interrupted tests from CSV, or upgrade old JSONs
                needs_update = False
                if not data.get("is_completed", False) or "start_charge_pct" not in data:
                    csv_file = os.path.join(os.path.dirname(f), "telemetry.csv")
                    if os.path.exists(csv_file):
                        try:
                            with open(csv_file, "r", encoding="utf-8") as f_csv:
                                lines = [line.strip() for line in f_csv if line.strip()]
                            if len(lines) > 1: # Ensure there is data beyond the header
                                first_line = lines[1].split(",")
                                last_line = lines[-1].split(",")
                                data["elapsed_seconds"] = float(last_line[0])
                                data["accumulated_capacity_Wh"] = float(last_line[4])
                                data["sample_count"] = len(lines) - 1
                                data["start_charge_pct"] = float(first_line[5])
                                data["end_charge_pct"] = float(last_line[5])
                                avg_p = data["accumulated_capacity_Wh"] / (data["elapsed_seconds"] / 3600.0) if data["elapsed_seconds"] > 0 else 0
                                data["avg_power_W"] = round(avg_p, 2)
                        except Exception:
                            pass
                    
                    data["is_completed"] = True
                    needs_update = True

                # Re-save the corrected JSON if needed
                if needs_update:
                    try:
                        with open(f, "w", encoding="utf-8") as fh:
                            json.dump(data, fh, indent=2, ensure_ascii=False)
                    except Exception:
                        pass

                data["_filepath"] = f
                results.append(data)
            except (json.JSONDecodeError, IOError):
                pass
        
        # Sort by start date (newest first)
        results.sort(key=lambda x: x.get("test_date", ""), reverse=True)
        return results

    def _build_ui(self):
        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(16, 4))

        ctk.CTkLabel(
            header, text="📋 Test History",
            font=ctk.CTkFont(family=F_MAIN, size=20, weight="bold"),
            text_color=C_TEXT_BRIGHT,
        ).pack(side="left")

        ctk.CTkLabel(
            header, text=f"{len(self._results)} results",
            font=ctk.CTkFont(family=F_MAIN, size=13), text_color=C_TEXT_DIM,
        ).pack(side="right")

        if not self._results:
            ctk.CTkLabel(
                self, text="No test results found.\nRun a test first!",
                font=ctk.CTkFont(family=F_MAIN, size=16), text_color=C_TEXT_DIM,
            ).pack(expand=True)
            return

        # Scrollable list
        scroll = ctk.CTkScrollableFrame(
            self, fg_color="transparent",
            scrollbar_button_color=C_CARD_BORDER,
            scrollbar_button_hover_color=C_ACCENT_BLUE,
        )
        scroll.pack(fill="both", expand=True, padx=16, pady=(8, 16))

        for i, res in enumerate(self._results):
            self._make_result_card(scroll, res, i)

    def _make_result_card(self, parent, res, index):
        mode = res.get("mode", "?")
        wh = res.get("accumulated_capacity_Wh", 0)
        elapsed = res.get("elapsed_seconds", 0)
        samples = res.get("sample_count", 0)
        date_str = res.get("test_date", "")
        bat_info = res.get("battery_info", {})
        bat_name = bat_info.get("name", "Unknown")

        # Format date
        try:
            dt = datetime.fromisoformat(date_str)
            display_date = dt.strftime("%d/%m/%Y  %H:%M:%S")
        except (ValueError, TypeError):
            display_date = date_str

        # Format elapsed
        h = int(elapsed) // 3600
        m = (int(elapsed) % 3600) // 60
        s = int(elapsed) % 60
        elapsed_fmt = f"{h:02d}:{m:02d}:{s:02d}"

        csv_file = os.path.join(os.path.dirname(res["_filepath"]), "telemetry.csv")
        has_csv = os.path.exists(csv_file)
        card_cursor = "hand2" if has_csv else ""

        # Card colors
        if mode == "Charge":
            accent = C_ACCENT_GREEN
            mode_icon = "🔌"
        else:
            accent = C_ACCENT_RED
            mode_icon = "🔋"

        card = ctk.CTkFrame(
            parent, fg_color=C_CARD, corner_radius=10,
            border_width=1, border_color=C_CARD_BORDER,
            cursor=card_cursor
        )
        card.pack(fill="x", pady=4)

        # Top row: mode + date
        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=14, pady=(10, 2))

        ctk.CTkLabel(
            top_row, text=f"{mode_icon} {mode}",
            font=ctk.CTkFont(family=F_MAIN, size=14, weight="bold"), text_color=accent,
            cursor=card_cursor
        ).pack(side="left")

        ctk.CTkLabel(
            top_row, text=display_date,
            font=ctk.CTkFont(family=F_MAIN, size=11), text_color=C_TEXT_DIM,
            cursor=card_cursor
        ).pack(side="right")

        # Big capacity value
        ctk.CTkLabel(
            card, text=f"{wh:.4f} Wh",
            font=ctk.CTkFont(family=F_MONO, size=28, weight="bold"),
            text_color=accent,
            cursor=card_cursor
        ).pack(padx=14, pady=(2, 2))

        # Details row
        details = ctk.CTkFrame(card, fg_color="transparent")
        details.pack(fill="x", padx=10, pady=(0, 14))

        start_pct = res.get("start_charge_pct")
        end_pct = res.get("end_charge_pct")
        charge_range = f"{start_pct:.1f}% → {end_pct:.1f}%" if start_pct is not None and end_pct is not None else "—"
        
        avg_power = res.get("avg_power_W")
        avg_power_str = f"{avg_power:.1f}W" if avg_power is not None else "—"

        for label, value in [
            ("Battery", bat_name),
            ("Duration", elapsed_fmt),
            ("Range", charge_range),
            ("Avg Pwr", avg_power_str),
        ]:
            item = ctk.CTkFrame(details, fg_color="transparent")
            item.pack(side="left", expand=True)
            ctk.CTkLabel(
                item, text=label,
                font=ctk.CTkFont(family=F_MAIN, size=10), text_color=C_TEXT_DIM,
                cursor=card_cursor
            ).pack()
            ctk.CTkLabel(
                item, text=value,
                font=ctk.CTkFont(family=F_MONO, size=12, weight="bold"),
                text_color=C_TEXT,
                cursor=card_cursor
            ).pack()

        # Add hover/click interactions
        if has_csv:
            def on_enter(e):
                card.configure(border_color=C_ACCENT_BLUE)
            def on_leave(e):
                card.configure(border_color=C_CARD_BORDER)
            def on_click(e, c=csv_file, d=display_date):
                ChartViewer(self, c, d)

            def bind_events(widget):
                widget.bind("<Enter>", on_enter)
                widget.bind("<Leave>", on_leave)
                widget.bind("<Button-1>", on_click)
                if hasattr(widget, "_canvas"):
                    widget._canvas.bind("<Enter>", on_enter)
                    widget._canvas.bind("<Leave>", on_leave)
                    widget._canvas.bind("<Button-1>", on_click)
                if hasattr(widget, "_label"):
                    widget._label.bind("<Enter>", on_enter)
                    widget._label.bind("<Leave>", on_leave)
                    widget._label.bind("<Button-1>", on_click)
                for child in widget.winfo_children():
                    bind_events(child)
            
            bind_events(card)


# ──────────────────────────────────────────────────────────────────────
#  Main App
# ──────────────────────────────────────────────────────────────────────

class BatteryCapacityTester(ctk.CTk):
    SAMPLE_INTERVAL_MS = 1000  # 1 second

    def __init__(self):
        super().__init__()

        # ── Window setup ──
        self.title("Battery Capacity Calculator")
        self.geometry("420x640")
        self.minsize(380, 580)
        self.configure(fg_color=C_BG)
        self.resizable(True, True)
        
        self._iconbitmap_method_called = True
        try:
            self.icon_img = ImageTk.PhotoImage(Image.open("icon_app.png"))
            self.wm_iconphoto(True, self.icon_img)
        except Exception as e:
            print(f"Không thể tải icon_app.png: {e}")

        # ── State ──
        self._monitor = None
        self._running = False
        self._mode = "Discharge"
        self._accumulated_wh = 0.0
        self._last_time = None
        self._elapsed_seconds = 0
        self._sample_count = 0

        # ── Initialize monitor ──
        try:
            self._monitor = BatteryMonitor()
        except Exception:
            self._monitor = None

        self._build_ui()
        self._update_live_readings()

    # ──────────────────────────────────────────────────────────────
    #  UI Construction
    # ──────────────────────────────────────────────────────────────

    def _build_ui(self):
        # ── Header ──
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(16, 4))

        title_row = ctk.CTkFrame(header, fg_color="transparent")
        title_row.pack(fill="x")

        ctk.CTkLabel(
            title_row, text="Battery Calculator",
            font=ctk.CTkFont(family=F_MAIN, size=20, weight="bold"),
            text_color=C_TEXT_BRIGHT,
        ).pack(side="left")

        # History button in header
        self.btn_history = ctk.CTkButton(
            title_row, text="History",
            font=ctk.CTkFont(family=F_MAIN, size=12, weight="bold"),
            fg_color=C_ACCENT_PURPLE, hover_color=("#7e22ce", "#9333ea"),
            text_color="#ffffff",
            width=80, height=28, corner_radius=6,
            command=self._open_history,
        )
        self.btn_history.pack(side="right")

        self.btn_info = ctk.CTkButton(
            title_row, text="How to Use",
            font=ctk.CTkFont(family=F_MAIN, size=12, weight="bold"),
            fg_color=C_ACCENT_BLUE, hover_color=("#1d4ed8", "#2563eb"),
            text_color="#ffffff",
            width=80, height=28, corner_radius=6,
            command=self._open_instructions,
        )
        self.btn_info.pack(side="right", padx=(0, 8))

        battery_name = "No battery detected"
        if self._monitor and self._monitor.has_battery:
            bat = self._monitor.batteries[0]
            battery_name = f"{bat['name']}  •  {bat['chemistry']}"
        ctk.CTkLabel(
            header, text=battery_name,
            font=ctk.CTkFont(family=F_MAIN, size=12), text_color=C_TEXT_DIM,
        ).pack(anchor="w", pady=(0, 0))

        # ── Live Readings Card ──
        live_card = ctk.CTkFrame(self, fg_color=C_CARD, corner_radius=10, border_width=1, border_color=C_CARD_BORDER)
        live_card.pack(fill="x", padx=16, pady=(8, 4))

        ctk.CTkLabel(
            live_card, text="LIVE READINGS",
            font=ctk.CTkFont(family=F_MAIN, size=10, weight="bold"), text_color=C_ACCENT_BLUE,
        ).pack(anchor="w", padx=12, pady=(8, 4))

        readings_grid = ctk.CTkFrame(live_card, fg_color="transparent")
        readings_grid.pack(fill="x", padx=12, pady=(0, 8))
        readings_grid.columnconfigure((0, 1, 2), weight=1)

        self.lbl_voltage = self._make_reading_tile(readings_grid, "Voltage", "— V", 0, 0)
        self.lbl_power   = self._make_reading_tile(readings_grid, "Power", "— W", 0, 1)
        self.lbl_current = self._make_reading_tile(readings_grid, "Current", "— A", 0, 2)

        readings_grid2 = ctk.CTkFrame(live_card, fg_color="transparent")
        readings_grid2.pack(fill="x", padx=12, pady=(0, 10))
        readings_grid2.columnconfigure((0, 1, 2), weight=1)

        self.lbl_charge = self._make_reading_tile(readings_grid2, "Charge", "— %", 0, 0)
        self.lbl_status = self._make_reading_tile(readings_grid2, "Status", "—", 0, 1)
        self.lbl_temp   = self._make_reading_tile(readings_grid2, "Temp", "— °C", 0, 2)

        # ── Mode Selection Card ──
        mode_card = ctk.CTkFrame(self, fg_color=C_CARD, corner_radius=10, border_width=1, border_color=C_CARD_BORDER)
        mode_card.pack(fill="x", padx=16, pady=4)

        ctk.CTkLabel(
            mode_card, text="MEASUREMENT MODE",
            font=ctk.CTkFont(family=F_MAIN, size=10, weight="bold"), text_color=C_ACCENT_BLUE,
        ).pack(anchor="w", padx=12, pady=(8, 4))

        mode_frame = ctk.CTkFrame(mode_card, fg_color="transparent")
        mode_frame.pack(fill="x", padx=12, pady=(0, 10))

        self.btn_discharge = ctk.CTkButton(
            mode_frame, text="Discharge",
            font=ctk.CTkFont(family=F_MAIN, size=13, weight="bold"),
            fg_color=C_ACCENT_RED, hover_color=("#b91c1c", "#dc2626"),
            text_color="#ffffff",
            height=36, corner_radius=6,
            command=lambda: self._set_mode("Discharge"),
        )
        self.btn_discharge.pack(side="left", expand=True, fill="x", padx=(0, 4))

        self.btn_charge = ctk.CTkButton(
            mode_frame, text="Charge",
            font=ctk.CTkFont(family=F_MAIN, size=13, weight="bold"),
            fg_color=C_CARD_BORDER, hover_color=("#d1d5db", "#374151"),
            text_color=C_TEXT,
            height=36, corner_radius=6,
            command=lambda: self._set_mode("Charge"),
        )
        self.btn_charge.pack(side="right", expand=True, fill="x", padx=(4, 0))

        # ── Result Card ──
        result_card = ctk.CTkFrame(self, fg_color=C_CARD, corner_radius=10, border_width=1, border_color=C_CARD_BORDER)
        result_card.pack(fill="x", padx=16, pady=4)

        ctk.CTkLabel(
            result_card, text="ACCUMULATED CAPACITY",
            font=ctk.CTkFont(family=F_MAIN, size=10, weight="bold"), text_color=C_ACCENT_BLUE,
        ).pack(anchor="w", padx=12, pady=(8, 0))

        self.lbl_accumulated = ctk.CTkLabel(
            result_card, text="0.0000 Wh",
            font=ctk.CTkFont(family=F_MONO, size=32, weight="bold"),
            text_color=C_ACCENT_GREEN,
        )
        self.lbl_accumulated.pack(padx=12, pady=(0, 2))

        info_row = ctk.CTkFrame(result_card, fg_color="transparent")
        info_row.pack(fill="x", padx=12, pady=(0, 10))
        info_row.columnconfigure((0, 1, 2), weight=1)

        self.lbl_elapsed   = self._make_info_label(info_row, "Elapsed", "00:00:00", 0)
        self.lbl_samples   = self._make_info_label(info_row, "Samples", "0", 1)
        self.lbl_avg_power = self._make_info_label(info_row, "Avg Power", "— W", 2)

        # ── Progress indicator ──
        self.progress_bar = ctk.CTkProgressBar(
            self, height=3, corner_radius=2,
            fg_color=C_CARD_BORDER, progress_color=C_ACCENT_BLUE,
        )
        self.progress_bar.pack(fill="x", padx=16, pady=(4, 4))
        self.progress_bar.set(0)

        # ── Control Buttons ──
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(fill="x", padx=16, pady=(4, 6))

        self.btn_start = ctk.CTkButton(
            btn_frame, text="Start",
            font=ctk.CTkFont(family=F_MAIN, size=14, weight="bold"),
            fg_color=C_ACCENT_GREEN, hover_color=("#15803d", "#16a34a"),
            text_color=("#ffffff", "#052e16"),
            height=40, corner_radius=8,
            command=self._start_measurement,
        )
        self.btn_start.pack(side="left", expand=True, fill="x", padx=(0, 4))

        self.btn_stop = ctk.CTkButton(
            btn_frame, text="Stop & Save",
            font=ctk.CTkFont(family=F_MAIN, size=14, weight="bold"),
            fg_color=C_ACCENT_RED, hover_color=("#b91c1c", "#dc2626"),
            text_color="#ffffff",
            height=40, corner_radius=8,
            command=self._stop_measurement,
            state="disabled",
        )
        self.btn_stop.pack(side="right", expand=True, fill="x", padx=(4, 0))

        # ── Status bar ──
        self.lbl_statusbar = ctk.CTkLabel(
            self, text="Ready — Select mode and press Start",
            font=ctk.CTkFont(family=F_MAIN, size=11), text_color=C_TEXT_DIM,
        )
        self.lbl_statusbar.pack(pady=(0, 8))

    # ── Helper widgets ──

    def _make_reading_tile(self, parent, title, initial, row, col):
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.grid(row=row, column=col, padx=4, pady=2, sticky="nsew")
        ctk.CTkLabel(frame, text=title, font=ctk.CTkFont(family=F_MAIN, size=11), text_color=C_TEXT_DIM).pack(anchor="center")
        lbl = ctk.CTkLabel(frame, text=initial, font=ctk.CTkFont(family=F_MONO, size=18, weight="bold"), text_color=C_TEXT)
        lbl.pack(anchor="center")
        return lbl

    def _make_info_label(self, parent, title, initial, col):
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.grid(row=0, column=col, padx=4, sticky="nsew")
        ctk.CTkLabel(frame, text=title, font=ctk.CTkFont(family=F_MAIN, size=10), text_color=C_TEXT_DIM).pack(anchor="center")
        lbl = ctk.CTkLabel(frame, text=initial, font=ctk.CTkFont(family=F_MONO, size=14, weight="bold"), text_color=C_TEXT)
        lbl.pack(anchor="center")
        return lbl

    # ──────────────────────────────────────────────────────────────
    #  Mode selection
    # ──────────────────────────────────────────────────────────────

    def _set_mode(self, mode):
        if self._running:
            return

        self._mode = mode
        if mode == "Discharge":
            self.btn_discharge.configure(fg_color=C_ACCENT_RED, text_color="#ffffff")
            self.btn_charge.configure(fg_color=C_CARD_BORDER, text_color=C_TEXT)
            self.lbl_accumulated.configure(text_color=C_ACCENT_RED)
        else:
            self.btn_charge.configure(fg_color=C_ACCENT_GREEN, text_color=("#ffffff", "#052e16"))
            self.btn_discharge.configure(fg_color=C_CARD_BORDER, text_color=C_TEXT)
            self.lbl_accumulated.configure(text_color=C_ACCENT_GREEN)

        self.lbl_statusbar.configure(text=f"Mode: {mode} — Press Start to begin")

    # ──────────────────────────────────────────────────────────────
    #  Start / Stop
    # ──────────────────────────────────────────────────────────────

    def _start_measurement(self):
        if not self._monitor or not self._monitor.has_battery:
            self.lbl_statusbar.configure(text="❌ No battery detected!", text_color=C_ACCENT_RED)
            return

        self._running = True
        self._accumulated_wh = 0.0
        self._last_time = time.monotonic()
        self._elapsed_seconds = 0
        self._sample_count = 0
        
        status = self._monitor.query_status(0) if self._monitor else {}
        self._start_charge_pct = status.get("charge_level_pct", 0) or 0.0
        self._end_charge_pct = self._start_charge_pct

        # Create file and start time right away for auto-saving
        self._start_time_iso = datetime.now().isoformat()
        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        script_dir = os.path.dirname(os.path.abspath(__file__))
        history_dir = os.path.join(script_dir, "history")
        test_dir = os.path.join(history_dir, f"test_{self._mode.lower()}_{timestamp_str}")
        os.makedirs(test_dir, exist_ok=True)
        
        self._current_test_dir = test_dir
        self._current_json_filepath = os.path.join(test_dir, "summary.json")
        self._current_csv_filepath = os.path.join(test_dir, "telemetry.csv")

        # Initialize CSV header
        with open(self._current_csv_filepath, "w", encoding="utf-8") as f:
            f.write("TimeSeconds,Voltage_V,Current_A,Power_W,Accumulated_Wh,ChargeLevel_Pct\n")

        self.lbl_accumulated.configure(text="0.000 Wh")
        self.lbl_elapsed.configure(text="00:00:00")
        self.lbl_samples.configure(text="0")
        self.lbl_avg_power.configure(text="— W")
        self.progress_bar.set(0)

        # Lock UI
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.btn_charge.configure(state="disabled")
        self.btn_discharge.configure(state="disabled")
        self.btn_history.configure(state="disabled")
        self.btn_info.configure(state="disabled")

        color = C_ACCENT_GREEN if self._mode == "Charge" else C_ACCENT_RED
        self.lbl_accumulated.configure(text_color=color)
        self.progress_bar.configure(progress_color=color)

        self.lbl_statusbar.configure(
            text=f"⏱ Measuring {self._mode}... (CSV tracking)",
            text_color=C_ACCENT_AMBER,
        )

        # Prevent Windows from sleeping
        set_keep_awake(True)

        # Initial save and start loops
        self._save_summary(is_completed=False)
        self._tick_accumulate()

    def _stop_measurement(self):
        if not self._running:
            return

        self._running = False

        # Unlock UI
        self.btn_start.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        self.btn_charge.configure(state="normal")
        self.btn_discharge.configure(state="normal")
        self.btn_history.configure(state="normal")
        self.btn_info.configure(state="normal")

        # Save final state to JSON
        self._save_summary(is_completed=True)
        folder_name = os.path.basename(self._current_test_dir)
        self.lbl_statusbar.configure(
            text=f"✅ Saved to history/{folder_name}/",
            text_color=C_ACCENT_GREEN,
        )

        # Allow Windows to sleep again
        set_keep_awake(False)

    # ──────────────────────────────────────────────────────────────
    #  Accumulation loop
    # ──────────────────────────────────────────────────────────────

    def _tick_accumulate(self):
        if not self._running:
            return

        now = time.monotonic()
        dt = now - self._last_time
        self._last_time = now
        self._elapsed_seconds += dt

        # Query battery
        status = self._monitor.query_status(0)
        voltage = status.get("voltage_V")
        current = status.get("charge_discharge_current_A")
        power = status.get("charge_discharge_rate_W")
        direction = status.get("rate_direction")
        charge_level = status.get("charge_level_pct")
        if charge_level is not None:
            self._end_charge_pct = charge_level

        # Only accumulate if direction matches selected mode
        if power is not None and direction is not None:
            should_accumulate = (
                (self._mode == "Charge" and direction == "Charging") or
                (self._mode == "Discharge" and direction == "Discharging")
            )
            if should_accumulate:
                self._accumulated_wh += power * (dt / 3600.0)
                self._sample_count += 1
                
                # Append to CSV for charting
                try:
                    with open(self._current_csv_filepath, "a", encoding="utf-8") as f:
                        f.write(f"{self._elapsed_seconds:.1f},{voltage or 0:.3f},{current or 0:.3f},{power or 0:.3f},{self._accumulated_wh:.6f},{charge_level or 0:.1f}\n")
                except Exception:
                    pass

        # Update UI
        self._update_accumulation_display()

        # Auto-save logic
        if charge_level is not None:
            if self._mode == "Charge" and charge_level >= 100 and direction == "Idle":
                self._stop_measurement()
                return
            elif self._mode == "Discharge" and charge_level <= 5:
                self._stop_measurement()
                return

        # Schedule next tick
        self.after(self.SAMPLE_INTERVAL_MS, self._tick_accumulate)

    def _update_accumulation_display(self):
        self.lbl_accumulated.configure(text=f"{self._accumulated_wh:.4f} Wh")

        h = int(self._elapsed_seconds) // 3600
        m = (int(self._elapsed_seconds) % 3600) // 60
        s = int(self._elapsed_seconds) % 60
        self.lbl_elapsed.configure(text=f"{h:02d}:{m:02d}:{s:02d}")

        self.lbl_samples.configure(text=str(self._sample_count))

        if self._sample_count > 0 and self._elapsed_seconds > 0:
            avg = self._accumulated_wh / (self._elapsed_seconds / 3600.0)
            self.lbl_avg_power.configure(text=f"{avg:.1f} W")

        phase = (self._elapsed_seconds % 10 + 1) / 10.0
        self.progress_bar.set(phase)

    # ──────────────────────────────────────────────────────────────
    #  Live readings (always updating)
    # ──────────────────────────────────────────────────────────────

    def _update_live_readings(self):
        if self._monitor and self._monitor.has_battery:
            status = self._monitor.query_status(0)

            v  = status.get("voltage_V")
            p  = status.get("charge_discharge_rate_W")
            c  = status.get("charge_discharge_current_A")
            cl = status.get("charge_level_pct")
            d  = status.get("rate_direction", "—")
            t  = status.get("temperature_C")

            self.lbl_voltage.configure(text=f"{v:.3f} V" if v else "— V")
            self.lbl_power.configure(text=f"{p:.1f} W" if p else "— W")
            self.lbl_current.configure(text=f"{c:.3f} A" if c else "— A")
            self.lbl_charge.configure(text=f"{cl:.1f} %" if cl else "— %")
            self.lbl_status.configure(text=d if d else "—")
            self.lbl_temp.configure(text=f"{t:.1f} °C" if t else "— °C")

            if d == "Charging":
                self.lbl_status.configure(text_color=C_ACCENT_GREEN)
            elif d == "Discharging":
                self.lbl_status.configure(text_color=C_ACCENT_RED)
            else:
                self.lbl_status.configure(text_color=C_TEXT_DIM)

        self.after(2000, self._update_live_readings)

    # ──────────────────────────────────────────────────────────────
    #  Save summary JSON
    # ──────────────────────────────────────────────────────────────

    def _save_summary(self, is_completed=False):
        bat_info = {}
        if self._monitor and self._monitor.has_battery:
            bat = self._monitor.batteries[0]
            bat_info = {
                "name": bat["name"],
                "manufacturer": bat["manufacturer"],
                "chemistry": bat["chemistry"],
                "designed_capacity_mWh": bat["designed_capacity_mWh"],
                "full_charged_capacity_mWh": bat["full_charged_capacity_mWh"],
                "degradation_pct": round(bat["degradation_pct"], 2) if bat["degradation_pct"] else None,
                "cycle_count": bat["cycle_count"],
            }

        avg_power = (self._accumulated_wh / (self._elapsed_seconds / 3600.0)) if self._elapsed_seconds > 0 else 0.0

        result = {
            "test_date": self._start_time_iso,
            "mode": self._mode,
            "is_completed": is_completed,
            "start_charge_pct": round(self._start_charge_pct, 1),
            "end_charge_pct": round(self._end_charge_pct, 1),
            "avg_power_W": round(avg_power, 2),
            "accumulated_capacity_Wh": round(self._accumulated_wh, 4),
            "elapsed_seconds": round(self._elapsed_seconds, 1),
            "sample_count": self._sample_count,
            "battery_info": bat_info,
        }

        try:
            with open(self._current_json_filepath, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"Error saving summary: {e}")

    # ──────────────────────────────────────────────────────────────
    #  History & Instructions
    # ──────────────────────────────────────────────────────────────

    def _open_history(self):
        results_dir = os.path.dirname(os.path.abspath(__file__))
        HistoryViewer(self, results_dir)

    def _open_instructions(self):
        from tkinter import messagebox
        msg = (
            "Cách sử dụng phần mềm để đo dung lượng pin thực tế:\n\n"
            "� Phần mềm sẽ TỰ ĐỘNG giữ sáng màn hình và chặn máy tính tự Sleep trong quá trình đo.\n"
            "⚠️ LƯU Ý: Vui lòng KHÔNG GẬP MÀN HÌNH (Lid) nếu máy của bạn có cài đặt Sleep khi gập!\n\n"
            "▶ Chế độ đo Sạc (Charge):\n"
            " 1. Xả pin xuống mức 5%.\n"
            " 2. Cắm sạc và bấm 'Start'.\n"
            " 3. Chờ pin lên 100% (và trạng thái là Idle). App sẽ tự động lưu.\n\n"
            "▶ Chế độ đo Xả (Discharge):\n"
            " 1. Sạc đầy pin lên 100%.\n"
            " 2. Rút sạc và bấm 'Start'.\n"
            " 3. Chờ đến khi pin xả xuống 5%. App sẽ tự động lưu."
        )
        messagebox.showinfo("Hướng dẫn sử dụng", msg, parent=self)

    # ──────────────────────────────────────────────────────────────
    #  Cleanup
    # ──────────────────────────────────────────────────────────────

    def on_closing(self):
        if self._running:
            from tkinter import messagebox
            if not messagebox.askyesno("Confirm Exit", "A measurement is currently running.\nAre you sure you want to stop and exit?", parent=self):
                return
            self._stop_measurement()
        
        # Ensure system can sleep if exited abruptly
        set_keep_awake(False)
        
        if self._monitor:
            self._monitor.close()
        self.destroy()


# ──────────────────────────────────────────────────────────────────────
#  Entry point
# ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = BatteryCapacityTester()
    app.protocol("WM_DELETE_WINDOW", app.on_closing)
    app.mainloop()
