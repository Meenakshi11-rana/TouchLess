import collections
import json
import os
import queue
import threading
import time
import traceback
import tkinter as tk

import cv2
import customtkinter as ctk
from PIL import Image, ImageTk

from modules.hand_tracking import HandTracker
from modules.pinch_scrolling import PinchScrollController

from modules.face_tracking import FaceTracker
from modules.eye_blink import EyeBlinkDetector
from modules.blink_scrolling import BlinkScrollController

from utils.smooth_scroll import SmoothScroller
from utils.themes import THEMES, DEFAULT_THEME, build_palette
from utils.theme_picker import ThemePicker


SETTINGS_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "settings.json"
)


# ==========================================
# DESIGN
#
# Colours are NOT hard-coded any more.  Every widget asks for a colour
# *token* ("card", "muted", "hand", "eye_text"...) and the active theme
# (see utils/themes.py) decides what that token looks like.  Changing the
# theme re-paints the whole dashboard instantly.
# ==========================================

FONT = "Segoe UI"

MODE_TITLES = {"HAND": "Hand Gesture", "EYE": "Eye Blink"}

# What "System" resolves to (follows the Windows light / dark setting)
SYSTEM_THEMES = {"Dark": "Midnight", "Light": "Daylight"}


# ==========================================
# SMALL COLOUR STRIP  (used in the sidebar theme chip)
# ==========================================

class Swatches(tk.Canvas):
    """Four little dots showing the colours of the active theme."""

    SIZE, GAP = 14, 5

    def __init__(self, master):
        width = 4 * self.SIZE + 3 * self.GAP + 2

        super().__init__(
            master,
            width=width,
            height=self.SIZE + 2,
            highlightthickness=0,
            bd=0
        )

    def set(self, colors, background, outline):

        self.configure(bg=background)
        self.delete("all")

        for i, color in enumerate(colors):
            x = 1 + i * (self.SIZE + self.GAP)
            self.create_oval(
                x, 1, x + self.SIZE, 1 + self.SIZE,
                fill=color, outline=outline
            )


# ==========================================
# LIVE EAR GRAPH
# ==========================================

class EarGraph(tk.Canvas):
    """Scrolling line graph of the eye aspect ratio with blink thresholds."""

    POINTS = 120
    Y_MIN, Y_MAX = 0.04, 0.42

    def __init__(self, master, palette, height=110):
        super().__init__(
            master,
            height=height,
            highlightthickness=0,
            bd=0
        )

        self.values = collections.deque(maxlen=self.POINTS)
        self.close_threshold = None
        self.open_threshold = None

        self.restyle(palette)
        self.bind("<Configure>", lambda event: self.redraw())

    def restyle(self, palette):
        self.accent = palette["eye"]
        self.good = palette["good"]
        self.bad = palette["bad"]
        self.configure(bg=palette["graph_bg"])
        self.redraw()

    def push(self, ear, close_threshold, open_threshold):
        self.values.append(ear)
        self.close_threshold = close_threshold
        self.open_threshold = open_threshold

    def clear(self):
        self.values.clear()
        self.close_threshold = None
        self.open_threshold = None
        self.redraw()

    def _y(self, value, height):
        value = min(max(value, self.Y_MIN), self.Y_MAX)
        ratio = (value - self.Y_MIN) / (self.Y_MAX - self.Y_MIN)
        return height - 6 - ratio * (height - 12)

    def redraw(self):
        self.delete("all")

        width = self.winfo_width()
        height = self.winfo_height()

        if width < 20 or height < 20:
            return

        if self.open_threshold:
            y = self._y(self.open_threshold, height)
            self.create_line(0, y, width, y, fill=self.good, dash=(4, 4))

        if self.close_threshold:
            y = self._y(self.close_threshold, height)
            self.create_line(0, y, width, y, fill=self.bad, dash=(4, 4))

        values = list(self.values)

        if len(values) < 2:
            return

        step = width / (self.POINTS - 1)
        x_start = width - (len(values) - 1) * step

        points = [
            (x_start + i * step, self._y(v, height))
            for i, v in enumerate(values)
        ]

        for i in range(1, len(points)):

            closed = (
                self.close_threshold is not None
                and values[i] < self.close_threshold
            )

            self.create_line(
                points[i - 1][0], points[i - 1][1],
                points[i][0], points[i][1],
                fill=self.bad if closed else self.accent,
                width=2
            )


# ==========================================
# DASHBOARD
#
# Threading model (this is what removes the "hang"):
#
#   worker thread : camera read + MediaPipe + gesture logic + drawing
#   scroll thread : releases queued scrolling smoothly (SmoothScroller)
#   UI thread     : only shows the newest frame and updates labels
#
# ==========================================

class TouchLessDashboard(ctk.CTk):

    def __init__(self, start_threads=True):
        super().__init__()

        self.title("TouchLess | Smart Interaction System")
        self.geometry("1360x860")
        self.minsize(1180, 760)

        # ---------------- saved settings ----------------
        settings = self.load_settings()

        self.theme = settings.get("theme", DEFAULT_THEME)
        if self.theme != "System" and self.theme not in THEMES:
            self.theme = DEFAULT_THEME

        self.sensitivity = self.clamp(settings.get("sensitivity", 1.0), 0.5, 3.0)
        self.window_seconds = self.clamp(settings.get("window", 0.55), 0.30, 1.00)

        # ---------------- theme engine ----------------
        self.themed = {}          # id(widget) -> [widget, {option: token}]
        self.theme_hooks = []     # called after every theme change
        self.picker = None

        self.active_theme = self.resolve_theme(self.theme)
        self.pal = build_palette(self.active_theme)
        self.hud = {
            "HAND": self.pal["hud_hand"],
            "EYE": self.pal["hud_eye"],
        }

        ctk.set_appearance_mode("Dark" if self.pal["dark"] else "Light")
        ctk.set_default_color_theme("blue")
        self.configure(fg_color=self.pal["bg"])

        # ---------------- state ----------------
        self.mode = "HAND"
        self.running = False
        self.paused = False
        self.alive = True
        self.cap = None
        self.cap_lock = threading.Lock()
        self.camera_image = None

        # worker -> UI hand-over
        self.frame_lock = threading.Lock()
        self.latest_frame = None
        self.latest_info = {}
        self.frame_seq = 0
        self.shown_seq = -1
        self.events = queue.Queue()
        self.ear_samples = collections.deque(maxlen=400)

        # UI -> worker requests
        self.display_size = (640, 480)
        self.frame_size = (640, 480)
        self.req_hand_reset = False
        self.req_blink_reset = False
        self.req_recalibrate = False

        self.was_pinching = False
        self.was_calibrating = True
        self.double_flash_until = 0.0
        self.fps = 0.0
        self.last_frame_time = time.perf_counter()

        self.event_count = 0
        self.ear_graph = None          # created later in build_eye_monitor
        self.flash_job = None
        self.tick_count = 0
        self.label_cache = {}

        # ---------------- tracking modules ----------------
        self.scroller = SmoothScroller(autostart=start_threads)

        self.hand_tracker = HandTracker(max_hands=1)
        self.hand_controller = PinchScrollController(
            sensitivity=self.sensitivity,
            dead_zone=2,
            scroller=self.scroller
        )

        self.face_tracker = FaceTracker()
        self.eye_detector = EyeBlinkDetector()
        self.blink_controller = BlinkScrollController(
            sensitivity=self.sensitivity,
            double_blink_window=self.window_seconds,
            scroller=self.scroller
        )

        self.create_dashboard()
        self.apply_mode_ui()

        self.bind("<space>", lambda event: self.toggle_run())
        self.bind("<Key-1>", lambda event: self.change_mode("HAND"))
        self.bind("<Key-2>", lambda event: self.change_mode("EYE"))
        self.bind("<Key-t>", lambda event: self.open_theme_picker())

        self.protocol("WM_DELETE_WINDOW", self.close_application)

        self.worker = None
        if start_threads:
            self.worker = threading.Thread(
                target=self.worker_loop, daemon=True
            )
            self.worker.start()

        self.after(100, self.ui_tick)

    # ==========================================
    # SETTINGS
    # ==========================================

    @staticmethod
    def clamp(value, low, high):
        try:
            return max(low, min(high, float(value)))
        except (TypeError, ValueError):
            return low
    def load_settings(self):
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as file:
                data = json.load(file)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def save_settings(self):
        try:
            with open(SETTINGS_FILE, "w", encoding="utf-8") as file:
                json.dump({
                    "theme": self.theme,
                    "sensitivity": self.sensitivity,
                    "window": self.window_seconds,
                }, file, indent=2)
        except Exception:
            pass

    # ==========================================
    # THEME ENGINE
    # ==========================================

    def resolve_theme(self, name):
        """'System' follows the operating-system light / dark setting."""

        if name != "System":
            return name

        ctk.set_appearance_mode("System")
        dark = ctk.get_appearance_mode() == "Dark"

        return SYSTEM_THEMES["Dark" if dark else "Light"]

    def col(self, token):
        """Token name (or a literal colour) -> real colour of this theme."""

        if token is None:
            return None

        if token == "transparent" or token.startswith("#"):
            return token

        return self.pal[token]

    def register(self, widget, tokens):
        entry = self.themed.get(id(widget))

        if entry is None:
            self.themed[id(widget)] = [widget, dict(tokens)]
        else:
            entry[1].update(tokens)

    def paint(self, widget, **tokens):
        """Colour a widget from tokens and remember it for theme changes."""

        self.register(widget, tokens)
        widget.configure(**{k: self.col(v) for k, v in tokens.items()})

    def mk(self, cls, parent, c=None, **kwargs):
        """
        Create a themed widget.   c = {option: token}  (colours)
        everything else is passed to the widget as usual.
        """

        c = dict(c or {})

        if cls is ctk.CTkLabel and "text_color" not in c:
            c["text_color"] = "text"

        widget = cls(
            parent,
            **{option: self.col(token) for option, token in c.items()},
            **kwargs
        )

        self.register(widget, c)

        return widget

    def forget(self, root):
        """Stop tracking a widget and everything inside it."""

        prefix = str(root)

        for key in [
            key for key, (widget, _) in self.themed.items()
            if str(widget) == prefix or str(widget).startswith(prefix + ".")
        ]:
            del self.themed[key]

    def set_theme(self, name):

        if name != "System" and name not in THEMES:
            return

        self.theme = name
        self.active_theme = self.resolve_theme(name)
        self.pal = build_palette(self.active_theme)

        self.hud = {
            "HAND": self.pal["hud_hand"],
            "EYE": self.pal["hud_eye"],
        }

        mode = "Dark" if self.pal["dark"] else "Light"
        if ctk.get_appearance_mode() != mode:
            ctk.set_appearance_mode(mode)

        self.apply_theme()
        self.save_settings()

    def apply_theme(self):
        """Re-paint every registered widget with the new palette."""

        self.configure(fg_color=self.pal["bg"])

        dead = []

        for key, (widget, tokens) in self.themed.items():
            try:
                widget.configure(
                    **{o: self.col(t) for o, t in tokens.items()}
                )
            except (tk.TclError, AttributeError, ValueError):
                dead.append(key)

        for key in dead:
            del self.themed[key]

        self.restyle_native()

        for hook in list(self.theme_hooks):
            hook()

    def restyle_native(self):
        """Plain tkinter widgets are not CTk widgets - colour them by hand."""

        pal = self.pal

        if hasattr(self, "camera_label"):
            self.camera_label.configure(bg=pal["camera"], fg=pal["muted"])

        if self.ear_graph is not None:
            self.ear_graph.restyle(pal)

        if hasattr(self, "theme_dots"):
            self.theme_dots.set(pal["swatches"], pal["tile"], pal["border"])
            self.theme_name.configure(
                text="System (auto)" if self.theme == "System"
                else self.active_theme
            )

    def open_theme_picker(self):

        if self.picker is not None:
            try:
                if self.picker.winfo_exists():
                    self.picker.deiconify()
                    self.picker.lift()
                    self.picker.focus()
                    return
            except tk.TclError:
                pass

        self.picker = ThemePicker(self)

    # ==========================================
    # SMALL UI HELPERS
    # ==========================================

    def make_card(self, parent):
        return self.mk(
            ctk.CTkFrame, parent,
            c={"fg_color": "card", "border_color": "border"},
            corner_radius=16,
            border_width=1
        )

    def caption(self, parent, text):
        return self.mk(
            ctk.CTkLabel, parent,
            c={"text_color": "muted"},
            text=text,
            font=(FONT, 11, "bold")
        )

    def sidebar_section(self, title):
        self.caption(self.sidebar, title).pack(
            anchor="w", padx=24, pady=(18, 6)
        )

    def set_label(self, widget, text=None, color=None):
        """configure() only when something really changed (CTk redraws are slow)."""

        key = id(widget)
        new = (text, color)

        if self.label_cache.get(key) == new:
            return

        self.label_cache[key] = new

        options = {}
        if text is not None:
            options["text"] = text
        if color is not None:
            self.register(widget, {"text_color": color})
            options["text_color"] = self.col(color)

        widget.configure(**options)

    def set_bar(self, bar, value):

        value = max(0.0, min(1.0, value))
        key = id(bar)

        previous = self.label_cache.get(key)

        if previous is not None and abs(previous - value) < 0.01:
            return

        self.label_cache[key] = value
        bar.set(value)

    # ==========================================
    # DASHBOARD UI
    # ==========================================

    def create_dashboard(self):

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.build_sidebar()
        self.build_main_area()

    # ------------------------------------------
    # SIDEBAR
    # ------------------------------------------

    def build_sidebar(self):

        self.sidebar = self.mk(
            ctk.CTkFrame, self,
            c={"fg_color": "sidebar"},
            width=280,
            corner_radius=0
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)

        # Footer first so it stays pinned to the bottom
        footer = self.mk(
            ctk.CTkFrame, self.sidebar, c={"fg_color": "transparent"}
        )
        footer.pack(side="bottom", fill="x", padx=24, pady=(0, 14))

        self.mk(
            ctk.CTkLabel, footer,
            c={"text_color": "hand_text"},
            text="TOUCHLESS v1.0",
            font=(FONT, 11, "bold")
        ).pack(anchor="w")

        self.mk(
            ctk.CTkLabel, footer,
            c={"text_color": "muted"},
            text="Space: start / pause    T: themes\n1: hand    2: eye",
            font=(FONT, 10),
            justify="left"
        ).pack(anchor="w", pady=(4, 0))

        # Logo
        logo = self.mk(
            ctk.CTkFrame, self.sidebar, c={"fg_color": "transparent"}
        )
        logo.pack(fill="x", padx=24, pady=(22, 2))

        self.mk(
            ctk.CTkLabel, logo,
            c={"text_color": "hand_text"},
            text="◈",
            font=(FONT, 34, "bold")
        ).pack(side="left")

        self.mk(
            ctk.CTkLabel, logo,
            text="TouchLess",
            font=(FONT, 27, "bold")
        ).pack(side="left", padx=10)

        self.mk(
            ctk.CTkLabel, self.sidebar,
            c={"text_color": "muted"},
            text="SMART INTERACTION SYSTEM",
            font=(FONT, 10, "bold")
        ).pack(anchor="w", padx=28, pady=(0, 6))

        # Mode buttons
        self.sidebar_section("CONTROL MODE")

        self.mode_buttons = {}

        options = (
            ("HAND", "Hand Gesture", "Pinch and move to scroll"),
            ("EYE", "Eye Blink", "Blink / double blink to scroll"),
        )

        for key, title, subtitle in options:

            button = self.mk(
                ctk.CTkButton, self.sidebar,
                c={"fg_color": "transparent", "hover_color": "tile",
                   "border_color": "border", "text_color": "text"},
                text=f"{title}\n{subtitle}",
                height=58,
                corner_radius=14,
                anchor="w",
                font=(FONT, 13, "bold"),
                border_width=1,
                command=lambda k=key: self.change_mode(k)
            )
            button.pack(fill="x", padx=20, pady=4)

            self.mode_buttons[key] = button

        # Sensitivity
        self.sidebar_section("SCROLL SENSITIVITY")

        self.sensitivity_value = self.mk(
            ctk.CTkLabel, self.sidebar,
            c={"text_color": "hand_text"},
            text=f"{self.sensitivity:.1f}x",
            font=(FONT, 17, "bold")
        )
        self.sensitivity_value.pack(anchor="w", padx=24)

        self.sensitivity_slider = self.mk(
            ctk.CTkSlider, self.sidebar,
            c={"fg_color": "track", "progress_color": "hand_hover",
               "button_color": "hand", "button_hover_color": "hand_hover"},
            from_=0.5,
            to=3.0,
            number_of_steps=25,
            command=self.change_sensitivity
        )
        self.sensitivity_slider.set(self.sensitivity)
        self.sensitivity_slider.pack(fill="x", padx=22, pady=(6, 0))

        # Double blink window
        self.sidebar_section("DOUBLE-BLINK WINDOW")

        self.window_value = self.mk(
            ctk.CTkLabel, self.sidebar,
            c={"text_color": "eye_text"},
            text=f"{self.window_seconds:.2f} s",
            font=(FONT, 17, "bold")
        )
        self.window_value.pack(anchor="w", padx=24)

        self.window_slider = self.mk(
            ctk.CTkSlider, self.sidebar,
            c={"fg_color": "track", "progress_color": "eye_hover",
               "button_color": "eye", "button_hover_color": "eye_hover"},
            from_=0.30,
            to=1.00,
            number_of_steps=14,
            command=self.change_window
        )
        self.window_slider.set(self.window_seconds)
        self.window_slider.pack(fill="x", padx=22, pady=(6, 0))

        self.mk(
            ctk.CTkLabel, self.sidebar,
            c={"text_color": "muted"},
            text="Longer = easier double blink,\nslower single blink.",
            font=(FONT, 10),
            justify="left"
        ).pack(anchor="w", padx=24, pady=(6, 0))

        self.mk(
            ctk.CTkButton, self.sidebar,
            c={"fg_color": "transparent", "border_color": "eye_text",
               "text_color": "eye_text", "hover_color": "tile"},
            text="Recalibrate eyes",
            height=36,
            corner_radius=10,
            border_width=1,
            font=(FONT, 12, "bold"),
            command=self.recalibrate_eyes
        ).pack(fill="x", padx=22, pady=(14, 0))

        # Theme
        self.sidebar_section("APPEARANCE")
        self.build_theme_chip()

    def build_theme_chip(self):
        """Shows the active theme; click it to open the theme picker."""

        chip = self.mk(
            ctk.CTkFrame, self.sidebar,
            c={"fg_color": "tile", "border_color": "border"},
            corner_radius=14,
            border_width=1
        )
        chip.pack(fill="x", padx=22)

        inner = self.mk(ctk.CTkFrame, chip, c={"fg_color": "transparent"})
        inner.pack(fill="x", padx=12, pady=8)

        self.theme_dots = Swatches(inner)
        self.theme_dots.grid(row=0, column=0, sticky="w")

        self.theme_name = self.mk(
            ctk.CTkLabel, inner,
            text=self.active_theme,
            font=(FONT, 13, "bold")
        )
        self.theme_name.grid(row=0, column=1, sticky="w", padx=(10, 0))

        arrow = self.mk(
            ctk.CTkLabel, inner,
            c={"text_color": "hand_text"},
            text="›",
            font=(FONT, 20, "bold")
        )
        arrow.grid(row=0, column=2, sticky="e")

        inner.grid_columnconfigure(1, weight=1)

        self.theme_dots.set(
            self.pal["swatches"], self.pal["tile"], self.pal["border"]
        )

        for widget in (chip, inner, self.theme_name, self.theme_dots, arrow):
            widget.configure(cursor="hand2")
            widget.bind(
                "<Button-1>",
                lambda event: self.open_theme_picker(),
                add="+"
            )

    # ------------------------------------------
    # MAIN AREA
    # ------------------------------------------

    def build_main_area(self):

        self.main_area = self.mk(
            ctk.CTkFrame, self,
            c={"fg_color": "transparent"},
            corner_radius=0
        )
        self.main_area.grid(
            row=0, column=1, padx=22, pady=18, sticky="nsew"
        )

        self.main_area.grid_columnconfigure(0, weight=1)
        self.main_area.grid_rowconfigure(1, weight=1)

        self.build_header()
        self.build_content()
        self.build_controls()

    def build_header(self):

        header = self.mk(
            ctk.CTkFrame, self.main_area, c={"fg_color": "transparent"}
        )
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        header.grid_columnconfigure(0, weight=1)

        self.mk(
            ctk.CTkLabel, header,
            text="Control Center",
            font=(FONT, 29, "bold")
        ).grid(row=0, column=0, sticky="w")

        self.mk(
            ctk.CTkLabel, header,
            c={"text_color": "muted"},
            text="Control your computer without touching it",
            font=(FONT, 12)
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        self.theme_button = self.mk(
            ctk.CTkButton, header,
            c={"fg_color": "tile", "hover_color": "border",
               "text_color": "text", "border_color": "border"},
            text="◐  Themes",
            width=118,
            height=34,
            corner_radius=17,
            border_width=1,
            font=(FONT, 12, "bold"),
            command=self.open_theme_picker
        )
        self.theme_button.grid(row=0, column=1, rowspan=2, padx=4)

        self.top_status = self.mk(
            ctk.CTkLabel, header,
            c={"fg_color": "tile", "text_color": "hand_text"},
            text="●  READY",
            width=140,
            height=34,
            corner_radius=17,
            font=(FONT, 12, "bold")
        )
        self.top_status.grid(row=0, column=2, rowspan=2, padx=4)

    def build_content(self):

        content = self.mk(
            ctk.CTkFrame, self.main_area, c={"fg_color": "transparent"}
        )
        content.grid(row=1, column=0, sticky="nsew")

        content.grid_columnconfigure(0, weight=1)
        content.grid_columnconfigure(1, weight=0, minsize=360)
        content.grid_rowconfigure(0, weight=1)

        self.build_camera_card(content)
        self.build_side_panel(content)

    # ------------------------------------------
    # CAMERA CARD
    # ------------------------------------------

    def build_camera_card(self, parent):

        self.camera_card = self.make_card(parent)
        self.camera_card.grid(row=0, column=0, sticky="nsew", padx=(0, 14))

        head = self.mk(
            ctk.CTkFrame, self.camera_card, c={"fg_color": "transparent"}
        )
        head.pack(fill="x", padx=20, pady=(16, 6))

        self.mk(
            ctk.CTkLabel, head,
            text="LIVE CAMERA FEED",
            font=(FONT, 13, "bold")
        ).pack(side="left")

        self.camera_indicator = self.mk(
            ctk.CTkLabel, head,
            c={"text_color": "warn_t"},
            text="●  OFFLINE",
            font=(FONT, 11, "bold")
        )
        self.camera_indicator.pack(side="right")

        self.camera_area = self.mk(
            ctk.CTkFrame, self.camera_card,
            c={"fg_color": "camera"},
            corner_radius=12
        )
        self.camera_area.pack(
            fill="both", expand=True, padx=20, pady=(4, 20)
        )
        self.camera_area.pack_propagate(False)

        # A plain tk.Label + PhotoImage is much faster than CTkLabel + CTkImage
        # (no per-frame DPI scaling), and is placed so its image size can
        # never change the size of the card.
        self.camera_label = tk.Label(
            self.camera_area,
            text=self.placeholder_text(),
            font=(FONT, 16, "bold"),
            bd=0,
            highlightthickness=0
        )
        self.camera_label.place(relx=0.5, rely=0.5, anchor="center")
        self.restyle_native()

    def placeholder_text(self):
        return "CAMERA IS STOPPED\n\nPress START to begin"

    # ------------------------------------------
    # RIGHT PANEL
    # ------------------------------------------

    def build_side_panel(self, parent):

        panel = self.mk(ctk.CTkFrame, parent, c={"fg_color": "transparent"})
        panel.grid(row=0, column=1, sticky="nsew")

        # --- gesture status
        self.gesture_card = self.make_card(panel)
        self.gesture_card.pack(fill="x")

        self.caption(self.gesture_card, "GESTURE STATUS").pack(
            anchor="w", padx=18, pady=(14, 2)
        )

        self.gesture_label = self.mk(
            ctk.CTkLabel, self.gesture_card,
            text="Waiting for gesture...",
            font=(FONT, 19, "bold"),
            wraplength=310,
            justify="left"
        )
        self.gesture_label.pack(anchor="w", padx=18)

        self.gesture_sub = self.mk(
            ctk.CTkLabel, self.gesture_card,
            c={"text_color": "muted"},
            text="Last action: none yet",
            font=(FONT, 11)
        )
        self.gesture_sub.pack(anchor="w", padx=18, pady=(2, 14))

        # --- stat tiles
        tiles = self.mk(ctk.CTkFrame, panel, c={"fg_color": "transparent"})
        tiles.pack(fill="x", pady=10)
        tiles.grid_columnconfigure((0, 1, 2), weight=1)

        self.fps_value = self.make_tile(tiles, 0, "FPS", "0")
        self.events_value = self.make_tile(tiles, 1, "EVENTS", "0")
        self.counts_value = self.make_tile(tiles, 2, "1x / 2x BLINKS", "0 / 0")

        # --- monitor card (changes with the mode)
        self.monitor_card = self.make_card(panel)
        self.monitor_card.pack(fill="x")

        self.monitor_title = self.caption(self.monitor_card, "MONITOR")
        self.monitor_title.pack(anchor="w", padx=18, pady=(14, 8))

        self.build_hand_monitor()
        self.build_eye_monitor()

        # --- activity log
        log_card = self.make_card(panel)
        log_card.pack(fill="both", expand=True, pady=(10, 0))

        self.caption(log_card, "ACTIVITY").pack(
            anchor="w", padx=18, pady=(14, 6)
        )

        self.activity = self.mk(
            ctk.CTkTextbox, log_card,
            c={"fg_color": "tile", "text_color": "text"},
            font=(FONT, 12),
            corner_radius=10,
            activate_scrollbars=False
        )
        self.activity.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.activity.configure(state="disabled")

    def make_tile(self, parent, column, title, value):

        tile = self.mk(
            ctk.CTkFrame, parent,
            c={"fg_color": "tile"},
            corner_radius=14
        )
        tile.grid(
            row=0, column=column, sticky="ew",
            padx=(0 if column == 0 else 5, 0 if column == 2 else 5)
        )

        self.caption(tile, title).pack(anchor="w", padx=12, pady=(10, 0))

        label = self.mk(
            ctk.CTkLabel, tile,
            text=value,
            font=(FONT, 18, "bold")
        )
        label.pack(anchor="w", padx=12, pady=(0, 10))

        return label

    def build_hand_monitor(self):

        self.hand_monitor = self.mk(
            ctk.CTkFrame, self.monitor_card, c={"fg_color": "transparent"}
        )

        row = self.mk(
            ctk.CTkFrame, self.hand_monitor, c={"fg_color": "transparent"}
        )
        row.pack(fill="x", padx=18)

        self.mk(
            ctk.CTkLabel, row, text="Pinch strength", font=(FONT, 12)
        ).pack(side="left")

        self.pinch_caption = self.mk(
            ctk.CTkLabel, row,
            c={"text_color": "muted"},
            text="no hand",
            font=(FONT, 12, "bold")
        )
        self.pinch_caption.pack(side="right")

        self.pinch_meter = self.mk(
            ctk.CTkProgressBar, self.hand_monitor,
            c={"fg_color": "track", "progress_color": "hand"},
            height=14,
            corner_radius=7
        )
        self.pinch_meter.set(0)
        self.pinch_meter.pack(fill="x", padx=18, pady=(8, 6))

        self.mk(
            ctk.CTkLabel, self.hand_monitor,
            c={"text_color": "muted"},
            text="Pinch thumb + index to grab the page.\n"
                 "Hand up = scroll down, hand down = scroll up.",
            font=(FONT, 11),
            justify="left"
        ).pack(anchor="w", padx=18, pady=(2, 16))

    def build_eye_monitor(self):

        self.eye_monitor = self.mk(
            ctk.CTkFrame, self.monitor_card, c={"fg_color": "transparent"}
        )

        self.ear_graph = EarGraph(self.eye_monitor, self.pal, height=110)
        self.ear_graph.pack(fill="x", padx=18)

        row = self.mk(
            ctk.CTkFrame, self.eye_monitor, c={"fg_color": "transparent"}
        )
        row.pack(fill="x", padx=18, pady=(10, 4))

        self.mk(
            ctk.CTkLabel, row, text="Blink 1", font=(FONT, 12)
        ).pack(side="left")

        self.blink_dot1 = self.mk(
            ctk.CTkLabel, row,
            c={"text_color": "muted"},
            text="●",
            font=(FONT, 18)
        )
        self.blink_dot1.pack(side="left", padx=(6, 18))

        self.mk(
            ctk.CTkLabel, row, text="Blink 2", font=(FONT, 12)
        ).pack(side="left")

        self.blink_dot2 = self.mk(
            ctk.CTkLabel, row,
            c={"text_color": "muted"},
            text="●",
            font=(FONT, 18)
        )
        self.blink_dot2.pack(side="left", padx=(6, 0))

        self.eye_state = self.mk(
            ctk.CTkLabel, row,
            c={"text_color": "muted"},
            text="",
            font=(FONT, 11, "bold")
        )
        self.eye_state.pack(side="right")

        self.window_bar = self.mk(
            ctk.CTkProgressBar, self.eye_monitor,
            c={"fg_color": "track", "progress_color": "eye"},
            height=8,
            corner_radius=4
        )
        self.window_bar.set(0)
        self.window_bar.pack(fill="x", padx=18, pady=(2, 6))

        self.eye_note = self.mk(
            ctk.CTkLabel, self.eye_monitor,
            c={"text_color": "muted"},
            text="Calibrating...",
            font=(FONT, 11),
            justify="left",
            wraplength=310
        )
        self.eye_note.pack(anchor="w", padx=18, pady=(0, 16))

    # ------------------------------------------
    # CONTROL BUTTONS
    # ------------------------------------------

    def build_controls(self):

        self.controls = self.mk(
            ctk.CTkFrame, self.main_area, c={"fg_color": "transparent"}
        )
        self.controls.grid(row=2, column=0, pady=(14, 2))

        self.start_button = self.mk(
            ctk.CTkButton, self.controls,
            c={"fg_color": "hand", "hover_color": "hand_hover",
               "text_color": "on_hand"},
            text="▶  START",
            width=160,
            height=46,
            corner_radius=23,
            font=(FONT, 13, "bold"),
            command=self.start_camera
        )
        self.start_button.grid(row=0, column=0, padx=8)

        self.pause_button = self.mk(
            ctk.CTkButton, self.controls,
            c={"fg_color": "warn", "hover_color": "warn_hover",
               "text_color": "on_warn"},
            text="Ⅱ  PAUSE",
            width=160,
            height=46,
            corner_radius=23,
            font=(FONT, 13, "bold"),
            command=self.pause_camera
        )
        self.pause_button.grid(row=0, column=1, padx=8)

        self.stop_button = self.mk(
            ctk.CTkButton, self.controls,
            c={"fg_color": "bad", "hover_color": "bad_hover",
               "text_color": "on_bad"},
            text="■  STOP",
            width=160,
            height=46,
            corner_radius=23,
            font=(FONT, 13, "bold"),
            command=self.stop_camera
        )
        self.stop_button.grid(row=0, column=2, padx=8)

    # ==========================================
    # MODE SELECTION
    # ==========================================

    def change_mode(self, selected_mode):

        if selected_mode == self.mode:
            return

        self.mode = selected_mode

        if selected_mode == "HAND":
            self.req_hand_reset = True
        else:
            self.req_blink_reset = True

        self.scroller.clear()
        self.apply_mode_ui()

        self.set_label(self.gesture_label, text="Waiting for gesture...")
        self.log_activity(f"Switched to {MODE_TITLES[selected_mode]} mode")

    def apply_mode_ui(self):

        for key, button in self.mode_buttons.items():

            token = key.lower()

            if key == self.mode:
                self.paint(
                    button,
                    fg_color=token,
                    hover_color=f"{token}_hover",
                    border_color=token,
                    text_color=f"on_{token}"
                )
            else:
                self.paint(
                    button,
                    fg_color="transparent",
                    hover_color="tile",
                    border_color="border",
                    text_color="text"
                )

        self.hand_monitor.pack_forget()
        self.eye_monitor.pack_forget()

        if self.mode == "HAND":
            self.monitor_title.configure(text="HAND MONITOR")
            self.hand_monitor.pack(fill="x", padx=2, pady=(0, 2))
        else:
            self.monitor_title.configure(text="EYE MONITOR")
            self.eye_monitor.pack(fill="x", padx=2, pady=(0, 2))

        if not (self.running and not self.paused):
            self.paint(
                self.top_status, text_color=f"{self.mode.lower()}_text"
            )

    # ==========================================
    # SENSITIVITY / WINDOW
    # ==========================================

    def change_sensitivity(self, value):

        self.sensitivity = round(float(value), 1)

        self.sensitivity_value.configure(text=f"{self.sensitivity}x")

        self.hand_controller.sensitivity = self.sensitivity
        self.blink_controller.set_sensitivity(self.sensitivity)
    def change_window(self, value):

        self.window_seconds = round(float(value), 2)

        self.window_value.configure(text=f"{self.window_seconds:.2f} s")

        self.blink_controller.set_double_blink_window(self.window_seconds)
    def recalibrate_eyes(self):

        self.req_recalibrate = True

        self.ear_samples.clear()
        self.ear_graph.clear()

        self.log_activity("Eye calibration restarted - keep eyes open")

    # ==========================================
    # ACTIVITY LOG + FEEDBACK
    # ==========================================

    def log_activity(self, text):

        stamp = time.strftime("%H:%M:%S")

        self.activity.configure(state="normal")
        self.activity.insert("end", f"{stamp}   {text}\n")

        lines = int(self.activity.index("end-1c").split(".")[0])
        if lines > 80:
            self.activity.delete("1.0", "2.0")

        self.activity.see("end")
        self.activity.configure(state="disabled")
    def handle_event(self, text):

        self.event_count += 1

        self.events_value.configure(text=str(self.event_count))
        self.gesture_sub.configure(text=f"Last action: {text}")

        self.log_activity(text)
        self.flash(self.mode.lower())

    def flash(self, token):

        if self.flash_job is not None:
            self.after_cancel(self.flash_job)

        self.paint(self.gesture_card, border_color=token)
        self.gesture_card.configure(border_width=2)

        self.flash_job = self.after(450, self.end_flash)

    def end_flash(self):

        self.flash_job = None

        self.paint(self.gesture_card, border_color="border")
        self.gesture_card.configure(border_width=1)

    # ==========================================
    # START / PAUSE / STOP
    # ==========================================

    def open_camera(self):

        backends = [cv2.CAP_ANY]

        if os.name == "nt":
            # DirectShow opens faster and has less lag than the default
            backends = [cv2.CAP_DSHOW, cv2.CAP_ANY]

        for backend in backends:

            cap = cv2.VideoCapture(0, backend)

            if cap.isOpened():

                try:
                    cap.set(cv2.CAP_PROP_FOURCC,
                            cv2.VideoWriter_fourcc(*"MJPG"))
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                    cap.set(cv2.CAP_PROP_FPS, 30)
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                except Exception:
                    pass

                return cap

            cap.release()

        return None
    def toggle_run(self):

        if not self.running or self.paused:
            self.start_camera()
        else:
            self.pause_camera()

    def start_camera(self):

        if self.running:

            self.paused = False

        else:

            cap = self.open_camera()

            if cap is None:

                self.top_status.configure(text="●  CAMERA ERROR")
                self.paint(self.top_status, text_color="bad_t")
                return

            with self.cap_lock:
                self.cap = cap

            self.req_hand_reset = True
            self.req_blink_reset = True

            self.running = True
            self.paused = False
            self.last_frame_time = time.perf_counter()

        self.top_status.configure(text="●  RUNNING")
        self.paint(self.top_status, text_color="good_t")

        self.camera_indicator.configure(text="●  LIVE")
        self.paint(self.camera_indicator, text_color="good_t")

        self.set_label(self.gesture_label, text="Waiting for gesture...")

    def pause_camera(self):

        if self.running:

            self.paused = True

            self.req_hand_reset = True
            self.req_blink_reset = True
            self.scroller.clear()

            self.top_status.configure(text="●  PAUSED")
            self.paint(self.top_status, text_color="warn_t")

            self.set_label(self.gesture_label, text="Tracking paused")

    def stop_camera(self):

        self.running = False
        self.paused = False

        with self.cap_lock:
            if self.cap is not None:
                self.cap.release()
                self.cap = None

        self.camera_image = None

        self.req_hand_reset = True
        self.req_blink_reset = True
        self.scroller.clear()

        self.camera_label.configure(
            image="",
            text=self.placeholder_text()
        )

        self.top_status.configure(text="●  STOPPED")
        self.paint(self.top_status, text_color="warn_t")

        self.camera_indicator.configure(text="●  OFFLINE")
        self.paint(self.camera_indicator, text_color="warn_t")

        self.set_label(self.gesture_label, text="Tracking stopped")

        self.set_bar(self.pinch_meter, 0)
        self.set_bar(self.window_bar, 0)

    # ==========================================
    # WORKER THREAD  (never touches widgets)
    # ==========================================

    def worker_loop(self):

        while self.alive:

            try:
                worked = self.process_one_frame()
            except Exception:
                traceback.print_exc()
                worked = False
                time.sleep(0.2)

            if not worked:
                time.sleep(0.01)
    def apply_requests(self):

        if self.req_recalibrate:
            self.req_recalibrate = False
            self.eye_detector.calibrate()
            self.blink_controller.cancel()
            self.was_calibrating = True

        if self.req_hand_reset:
            self.req_hand_reset = False
            self.hand_controller = PinchScrollController(
                sensitivity=self.sensitivity,
                dead_zone=2,
                scroller=self.scroller
            )
            self.was_pinching = False

        if self.req_blink_reset:
            self.req_blink_reset = False
            self.blink_controller.cancel()
    def process_one_frame(self):
        """Read + analyse + draw one frame. Returns False if nothing was read."""

        self.apply_requests()

        if not self.running:
            return False

        with self.cap_lock:
            cap = self.cap
            if cap is None:
                return False
            success, frame = cap.read()

        if not success:
            return False

        frame = cv2.flip(frame, 1)
        self.frame_size = (frame.shape[1], frame.shape[0])

        mode = self.mode

        if self.paused:
            info = {"mode": mode, "message": "PAUSED"}
        elif mode == "HAND":
            info = self.process_hand(frame)
        else:
            info = self.process_eye(frame)

        # FPS
        now = time.perf_counter()
        elapsed = max(now - self.last_frame_time, 1e-3)
        self.last_frame_time = now
        self.fps = 0.9 * self.fps + 0.1 * (1.0 / elapsed)
        info["fps"] = self.fps

        # Prepare the picture for the UI
        display_w, display_h = self.display_size

        frame = cv2.resize(
            frame, (display_w, display_h),
            interpolation=cv2.INTER_AREA
        )

        self.draw_hud(frame, info.get("message", ""), mode)

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        with self.frame_lock:
            self.latest_frame = rgb
            self.latest_info = info
            self.frame_seq += 1

        return True
    def process_hand(self, frame):

        frame = self.hand_tracker.detect_hands(frame)

        landmarks = self.hand_tracker.get_landmarks(frame)

        is_pinching, distance, scroll = (
            self.hand_controller.process(landmarks)
        )

        if is_pinching and not self.was_pinching:
            self.events.put(("log", "Pinch grabbed"))

        elif not is_pinching and self.was_pinching:
            self.events.put(("event", "Pinch scroll finished"))

        self.was_pinching = is_pinching

        if distance is None:
            strength = 0.0
            caption = ("no hand", "muted")
        else:
            strength = max(0.0, min(1.0, 1.0 - distance / 0.8))
            caption = (
                f"distance {distance:.2f}",
                "accent" if is_pinching else "muted"
            )

        if is_pinching:
            message = "PINCH DETECTED - SCROLLING"
        elif landmarks:
            message = "SHOW PINCH GESTURE"
        else:
            message = "NO HAND DETECTED"

        return {
            "mode": "HAND",
            "message": message,
            "strength": strength,
            "caption": caption,
        }
    def process_eye(self, frame):

        frame = self.face_tracker.detect_face(frame)

        landmarks = self.face_tracker.get_landmarks(frame)

        left, right, average = self.eye_detector.detect_eyes(landmarks)

        info = {"mode": "EYE"}

        if average is None:

            self.blink_controller.cancel()

            info.update(
                message="FACE NOT DETECTED",
                eye_state="NO FACE",
                calibrating=self.eye_detector.calibrating,
                progress=self.eye_detector.calibration_progress,
                waiting=False,
                double_recent=False,
                window=0.0,
                baseline=self.eye_detector.baseline,
                single=self.blink_controller.single_count,
                double=self.blink_controller.double_count,
            )
            return info

        status = self.eye_detector.get_eye_status(average)

        # ---------------- calibration phase ----------------
        if self.eye_detector.calibrating:

            self.was_calibrating = True
            self.ear_samples.append((average, None, None))

            percent = int(self.eye_detector.calibration_progress * 100)

            info.update(
                message=f"CALIBRATING EYES... {percent}%",
                eye_state="CALIBRATING",
                calibrating=True,
                progress=self.eye_detector.calibration_progress,
                waiting=False,
                double_recent=False,
                window=0.0,
                baseline=None,
                single=self.blink_controller.single_count,
                double=self.blink_controller.double_count,
            )
            return info

        if self.was_calibrating:

            self.was_calibrating = False
            self.blink_controller.cancel()
            self.events.put((
                "log",
                f"Eyes calibrated (open EAR {self.eye_detector.baseline:.2f})"
            ))

        # ---------------- blink detection ----------------
        eyes_closed = status == "EYES CLOSED"

        event = self.blink_controller.process(eyes_closed)

        self.ear_samples.append((
            average,
            self.eye_detector.closed_threshold,
            self.eye_detector.open_threshold
        ))

        if event:

            self.events.put(("event", event))

            if event.startswith("DOUBLE"):
                self.double_flash_until = time.monotonic() + 0.7

        waiting = self.blink_controller.blink_count > 0

        if event:
            message = event
        elif waiting:
            message = "1 BLINK - WAITING FOR 2ND..."
        else:
            message = status

        info.update(
            message=message,
            eye_state="CLOSED" if eyes_closed else "OPEN",
            calibrating=False,
            progress=1.0,
            waiting=waiting,
            double_recent=time.monotonic() < self.double_flash_until,
            window=self.blink_controller.pending_fraction(),
            baseline=self.eye_detector.baseline,
            single=self.blink_controller.single_count,
            double=self.blink_controller.double_count,
        )

        return info
    def draw_hud(self, frame, message, mode):

        height, width = frame.shape[:2]
        color = self.hud[mode]

        # Viewfinder corners
        length = max(18, width // 26)
        margin = 14

        corners = (
            (margin, margin, 1, 1),
            (width - margin, margin, -1, 1),
            (margin, height - margin, 1, -1),
            (width - margin, height - margin, -1, -1),
        )

        for x, y, dx, dy in corners:
            cv2.line(frame, (x, y), (x + dx * length, y),
                     color, 2, cv2.LINE_AA)
            cv2.line(frame, (x, y), (x, y + dy * length),
                     color, 2, cv2.LINE_AA)

        # FPS (top right)
        fps_text = f"{self.fps:.0f} FPS"
        (tw, th), _ = cv2.getTextSize(
            fps_text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1
        )
        cv2.putText(
            frame, fps_text, (width - tw - 28, 34),
            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (235, 235, 235), 1, cv2.LINE_AA
        )

        # Mode (top left)
        cv2.putText(
            frame, MODE_TITLES[mode].upper(), (28, 34),
            cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2, cv2.LINE_AA
        )

        # Status chip (bottom left)
        if message:

            (tw, th), _ = cv2.getTextSize(
                message, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2
            )

            x0, x1 = 26, 26 + tw + 48
            y1 = height - 26
            y0 = y1 - th - 22

            overlay = frame.copy()
            cv2.rectangle(overlay, (x0, y0), (x1, y1), (24, 20, 14), -1)
            cv2.addWeighted(overlay, 0.65, frame, 0.35, 0, frame)

            cv2.circle(frame, (x0 + 18, (y0 + y1) // 2), 6,
                       color, -1, cv2.LINE_AA)

            cv2.putText(
                frame, message, (x0 + 34, y1 - 11),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2,
                cv2.LINE_AA
            )

    # ==========================================
    # UI THREAD
    # ==========================================

    def update_display_size(self):
        """Tell the worker how big the picture should be (keeps aspect ratio)."""

        frame_w, frame_h = self.frame_size

        available_w = max(320, self.camera_area.winfo_width() - 8)
        available_h = max(240, self.camera_area.winfo_height() - 8)

        scale = min(available_w / frame_w, available_h / frame_h)

        self.display_size = (
            max(160, int(frame_w * scale)),
            max(120, int(frame_h * scale))
        )
    def ui_tick(self):

        if not self.alive:
            return

        self.tick_count += 1

        # Events coming from the worker
        try:
            while True:
                kind, text = self.events.get_nowait()

                if kind == "event":
                    self.handle_event(text)
                else:
                    self.log_activity(text)
        except queue.Empty:
            pass

        if self.tick_count % 15 == 0:
            self.update_display_size()

        # Newest camera frame
        with self.frame_lock:
            sequence = self.frame_seq
            frame = self.latest_frame
            info = self.latest_info

        if self.running and frame is not None and sequence != self.shown_seq:

            self.shown_seq = sequence

            self.camera_image = ImageTk.PhotoImage(Image.fromarray(frame))
            self.camera_label.configure(image=self.camera_image, text="")

            self.apply_info(info)

        # EAR graph
        pushed = False

        while self.ear_samples:
            ear, close_threshold, open_threshold = self.ear_samples.popleft()
            self.ear_graph.push(ear, close_threshold, open_threshold)
            pushed = True

        if pushed and self.mode == "EYE":
            self.ear_graph.redraw()

        self.after(30, self.ui_tick)
    def apply_info(self, info):

        message = info.get("message", "")

        if message:
            self.set_label(self.gesture_label, text=message.title())

        if self.tick_count % 6 == 0:
            self.set_label(self.fps_value, text=f"{info.get('fps', 0):.0f}")

        if info.get("mode") != self.mode:
            return

        if self.mode == "HAND":
            self.apply_hand_info(info)
        else:
            self.apply_eye_info(info)
    def apply_hand_info(self, info):

        self.set_bar(self.pinch_meter, info.get("strength", 0.0))

        text, tone = info.get("caption", ("no hand", "muted"))

        self.set_label(
            self.pinch_caption,
            text=text,
            color="hand_text" if tone == "accent" else "muted"
        )
    def apply_eye_info(self, info):

        state = info.get("eye_state", "")

        colors = {
            "OPEN": "good_t",
            "CLOSED": "bad_t",
            "CALIBRATING": "warn_t",
            "NO FACE": "muted",
        }

        self.set_label(
            self.eye_state, text=state, color=colors.get(state, "muted")
        )

        waiting = info.get("waiting", False)
        double_recent = info.get("double_recent", False)

        self.set_label(
            self.blink_dot1,
            color="eye_text" if (waiting or double_recent) else "muted"
        )
        self.set_label(
            self.blink_dot2,
            color="good_t" if double_recent else "muted"
        )

        if info.get("calibrating"):

            progress = info.get("progress", 0.0)

            self.set_bar(self.window_bar, progress)
            self.set_label(
                self.eye_note,
                text=f"Calibrating... keep your eyes open "
                     f"({int(progress * 100)}%)"
            )

        else:

            self.set_bar(self.window_bar, info.get("window", 0.0))

            baseline = info.get("baseline")
            baseline_text = f"{baseline:.2f}" if baseline else "-"

            self.set_label(
                self.eye_note,
                text=f"Eyes calibrated (open EAR {baseline_text}). "
                     f"Blink once = down, blink twice quickly = up."
            )

        self.set_label(
            self.counts_value,
            text=f"{info.get('single', 0)} / {info.get('double', 0)}"
        )

    # ==========================================
    # CLOSE APPLICATION
    # ==========================================

    def close_application(self):

        self.alive = False
        self.running = False

        if self.worker is not None:
            self.worker.join(timeout=1.5)

        self.scroller.stop()

        with self.cap_lock:
            if self.cap is not None:
                self.cap.release()
                self.cap = None

        self.hand_tracker.close()
        self.face_tracker.close()

        self.save_settings()

        cv2.destroyAllWindows()
        self.destroy()


if __name__ == "__main__":

    app = TouchLessDashboard()
    app.mainloop()
