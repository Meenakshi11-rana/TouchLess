"""
Theme picker window - a grid of theme cards (4 colour swatches each),
a Light / Dark filter, "Match system", "Surprise me" and a live preview.

Hover a card to preview it, click a card to apply it to the whole
dashboard instantly.  The choice is saved by the dashboard.
"""

import random
import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageDraw

from utils.themes import THEMES, THEME_ORDER, build_palette, mix



FONT = "Segoe UI"

COLUMNS = 5
SWATCH_W, SWATCH_H = 140, 44


# ==========================================
# DRAWING HELPERS
# ==========================================

_IMAGES = {}


def swatch_image(name):
    """Rounded card showing the 4 main colours of a theme (anti-aliased)."""

    if name in _IMAGES:
        return _IMAGES[name]

    pal = build_palette(name)
    scale = 4
    w, h = SWATCH_W * scale, SWATCH_H * scale

    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle(
        (0, 0, w - 1, h - 1),
        radius=12 * scale,
        fill=pal["card"],
        outline=mix(pal["card"], "#808080", 0.40),
        width=scale
    )

    pad = 8 * scale
    size = 30 * scale
    gap = (w - 2 * pad - 4 * size) / 3
    top = (h - size) / 2

    for i, color in enumerate(pal["swatches"]):
        x = pad + i * (size + gap)
        draw.rounded_rectangle(
            (x, top, x + size, top + size),
            radius=7 * scale,
            fill=color
        )

    img = img.resize((SWATCH_W * 2, SWATCH_H * 2), Image.Resampling.LANCZOS)

    ctk_image = ctk.CTkImage(
        light_image=img, dark_image=img, size=(SWATCH_W, SWATCH_H)
    )
    _IMAGES[name] = ctk_image
    return ctk_image


def round_rect(canvas, x0, y0, x1, y1, r, **options):
    r = max(0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    points = [
        x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r,
        x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1,
        x0, y1, x0, y1 - r, x0, y0 + r, x0, y0,
    ]
    return canvas.create_polygon(points, smooth=True, **options)


# ==========================================
# PICKER WINDOW
# ==========================================

class ThemePicker(ctk.CTkToplevel):

    def __init__(self, app):

        super().__init__(app)

        self.app = app
        self.filter = "All"
        self.tiles = {}
        self.hover_name = None
        self.selected_name = None

        self.title("TouchLess | Themes")
        self.transient(app)

        screen_h = self.winfo_screenheight()
        width = 960
        height = max(560, min(760, screen_h - 120))

        x = app.winfo_rootx() + max(0, (app.winfo_width() - width) // 2)
        y = app.winfo_rooty() + 30
        x = max(0, min(x, self.winfo_screenwidth() - width - 10))
        y = max(0, min(y, screen_h - height - 60))

        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(width, 520)
        self.resizable(False, True)

        app.paint(self, fg_color="bg")

        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda event: self.close())

        self.build_header()
        self.build_grid()
        self.build_preview()

        app.theme_hooks.append(self.on_theme_changed)

        self.on_theme_changed()
        self.show_preview(app.active_theme)

        self.after(150, self.focus)

    # ------------------------------------------
    # BUILD
    # ------------------------------------------

    def build_header(self):

        app = self.app

        header = app.mk(ctk.CTkFrame, self, c={"fg_color": "transparent"})
        header.pack(fill="x", padx=28, pady=(24, 4))
        header.grid_columnconfigure(0, weight=1)

        app.mk(
            ctk.CTkLabel, header,
            text="Theme",
            font=(FONT, 28, "bold")
        ).grid(row=0, column=0, sticky="w")

        app.mk(
            ctk.CTkLabel, header,
            c={"text_color": "muted"},
            text="Choose a theme for your TouchLess dashboard",
            font=(FONT, 13)
        ).grid(row=1, column=0, sticky="w")

        controls = app.mk(
            ctk.CTkFrame, header, c={"fg_color": "transparent"}
        )
        controls.grid(row=0, column=1, rowspan=2, sticky="e")

        self.filter_buttons = {}

        for i, key in enumerate(("All", "Light", "Dark")):
            button = app.mk(
                ctk.CTkButton, controls,
                c={"fg_color": "tile", "hover_color": "border",
                   "text_color": "text", "border_color": "border"},
                text=key, width=62, height=32, corner_radius=16,
                border_width=1, font=(FONT, 12, "bold"),
                command=lambda k=key: self.set_filter(k)
            )
            button.grid(row=0, column=i, padx=3)
            self.filter_buttons[key] = button

        self.system_button = app.mk(
            ctk.CTkButton, controls,
            c={"fg_color": "tile", "hover_color": "border",
               "text_color": "text", "border_color": "border"},
            text="◐  Match system", width=130, height=32,
            corner_radius=16, border_width=1, font=(FONT, 12, "bold"),
            command=lambda: app.set_theme("System")
        )
        self.system_button.grid(row=0, column=3, padx=(14, 3))

        app.mk(
            ctk.CTkButton, controls,
            c={"fg_color": "tile", "hover_color": "border",
               "text_color": "text", "border_color": "border"},
            text="🎲  Surprise me", width=124, height=32,
            corner_radius=16, border_width=1, font=(FONT, 12, "bold"),
            command=self.surprise
        ).grid(row=0, column=4, padx=3)

        self.update_filter_buttons()

    def build_grid(self):

        app = self.app

        self.scroll = app.mk(
            ctk.CTkScrollableFrame, self,
            c={"fg_color": "transparent",
               "scrollbar_button_color": "border",
               "scrollbar_button_hover_color": "muted"},
            corner_radius=0
        )
        self.scroll.pack(fill="both", expand=True, padx=(22, 14), pady=(10, 4))

        for column in range(COLUMNS):
            self.scroll.grid_columnconfigure(column, weight=1)

        for name in THEME_ORDER:
            self.tiles[name] = self.make_tile(name)

        self.layout_tiles()

    def make_tile(self, name):

        app = self.app

        tile = app.mk(
            ctk.CTkFrame, self.scroll,
            c={"fg_color": "transparent", "border_color": "hand"},
            corner_radius=14, border_width=0
        )

        swatch = ctk.CTkLabel(
            tile, text="", image=swatch_image(name), fg_color="transparent"
        )
        swatch.pack(padx=10, pady=(10, 2))

        label = app.mk(
            ctk.CTkLabel, tile,
            text=name, font=(FONT, 12, "bold")
        )
        label.pack(pady=(0, 9))

        for widget in (tile, swatch, label):
            widget.configure(cursor="hand2")
            widget.bind("<Button-1>",
                        lambda event, n=name: self.choose(n), add="+")
            widget.bind("<Enter>",
                        lambda event, n=name: self.on_enter(n), add="+")
            widget.bind("<Leave>",
                        lambda event, t=tile: self.on_leave(event, t),
                        add="+")

        return tile, label

    def build_preview(self):

        app = self.app

        footer = app.mk(ctk.CTkFrame, self, c={"fg_color": "transparent"})
        footer.pack(fill="x", padx=28, pady=(4, 20))

        top = app.mk(ctk.CTkFrame, footer, c={"fg_color": "transparent"})
        top.pack(fill="x", pady=(0, 6))

        app.mk(
            ctk.CTkLabel, top,
            text="Preview", font=(FONT, 18, "bold")
        ).pack(side="left")

        self.preview_name = app.mk(
            ctk.CTkLabel, top,
            c={"text_color": "muted"},
            text="", font=(FONT, 12, "bold")
        )
        self.preview_name.pack(side="right")

        self.preview = tk.Canvas(
            footer, height=156, highlightthickness=0, bd=0
        )
        self.preview.pack(fill="x")
        self.preview.bind(
            "<Configure>", lambda event: self.draw_preview(self.preview_pal)
        )
        self.preview_pal = build_palette(app.active_theme)

    # ------------------------------------------
    # FILTER / LAYOUT
    # ------------------------------------------

    def visible_names(self):

        names = []

        for name in THEME_ORDER:

            dark = THEMES[name]["dark"]

            if self.filter == "Light" and dark:
                continue
            if self.filter == "Dark" and not dark:
                continue

            names.append(name)

        return names

    def layout_tiles(self):

        for tile, _ in self.tiles.values():
            tile.grid_forget()

        for index, name in enumerate(self.visible_names()):
            self.tiles[name][0].grid(
                row=index // COLUMNS,
                column=index % COLUMNS,
                padx=5, pady=5, sticky="n"
            )

    def set_filter(self, key):

        self.filter = key
        self.update_filter_buttons()
        self.layout_tiles()

    def update_filter_buttons(self):

        for key, button in self.filter_buttons.items():

            if key == self.filter:
                self.app.paint(
                    button,
                    fg_color="hand", hover_color="hand_hover",
                    text_color="on_hand", border_color="hand"
                )
            else:
                self.app.paint(
                    button,
                    fg_color="tile", hover_color="border",
                    text_color="text", border_color="border"
                )

    def update_system_button(self):

        if self.app.theme == "System":
            self.app.paint(
                self.system_button,
                fg_color="hand", hover_color="hand_hover",
                text_color="on_hand", border_color="hand"
            )
        else:
            self.app.paint(
                self.system_button,
                fg_color="tile", hover_color="border",
                text_color="text", border_color="border"
            )

    # ------------------------------------------
    # INTERACTION
    # ------------------------------------------

    def choose(self, name):
        self.app.set_theme(name)

    def surprise(self):

        options = [n for n in THEME_ORDER if n != self.app.active_theme]
        self.app.set_theme(random.choice(options))

    def on_enter(self, name):

        self.hover_name = name
        self.show_preview(name)

    def on_leave(self, event, tile):

        # Moving between the card's own children also fires <Leave>
        try:
            widget = self.winfo_containing(event.x_root, event.y_root)
        except (KeyError, tk.TclError):
            widget = None

        while widget is not None:
            if widget is tile:
                return
            widget = getattr(widget, "master", None)

        self.hover_name = None
        self.after(90, self.restore_preview)

    def restore_preview(self):

        if self.hover_name is None:
            self.show_preview(self.app.active_theme)

    def close(self):

        app = self.app

        if self.on_theme_changed in app.theme_hooks:
            app.theme_hooks.remove(self.on_theme_changed)

        app.forget(self)
        app.picker = None

        self.destroy()

    # ------------------------------------------
    # STATE
    # ------------------------------------------

    def on_theme_changed(self):
        """Called by the dashboard after every theme change."""

        app = self.app

        wanted = app.theme if app.theme != "System" else None

        if wanted != self.selected_name or wanted is None:

            for name, (tile, label) in self.tiles.items():

                selected = name == wanted

                app.paint(
                    tile, fg_color="tile" if selected else "transparent"
                )
                tile.configure(border_width=2 if selected else 0)

                app.paint(
                    label,
                    text_color="hand_text" if selected else "text"
                )
                label.configure(text=("✓  " if selected else "") + name)

            self.selected_name = wanted

        self.update_system_button()
        self.show_preview(app.active_theme)

    # ------------------------------------------
    # PREVIEW
    # ------------------------------------------

    def show_preview(self, name):

        pal = build_palette(name)
        self.preview_pal = pal

        self.preview_name.configure(
            text=f"{name}  ·  {'Dark' if pal['dark'] else 'Light'}"
        )
        self.draw_preview(pal)

    def draw_preview(self, pal):
        """A tiny mock-up of the dashboard drawn in the theme's colours."""

        cv = self.preview
        cv.delete("all")

        width = max(cv.winfo_width(), 420)
        height = max(cv.winfo_height(), 120)

        cv.configure(bg=self.app.pal["bg"])

        round_rect(cv, 1, 1, width - 1, height - 1, 16,
                   fill=pal["bg"], outline=pal["border"])

        # ---- sidebar
        sw = int(width * 0.21)
        round_rect(cv, 8, 8, 8 + sw, height - 8, 12,
                   fill=pal["sidebar"], outline="")

        cv.create_text(22, 26, text="◈  TouchLess", anchor="w",
                       fill=pal["hand_text"], font=(FONT, 10, "bold"))

        round_rect(cv, 18, 44, sw - 2, 68, 9, fill=pal["hand"], outline="")
        cv.create_text(28, 56, text="Hand Gesture", anchor="w",
                       fill=pal["on_hand"], font=(FONT, 8, "bold"))

        round_rect(cv, 18, 75, sw - 2, 99, 9,
                   fill=pal["sidebar"], outline=pal["border"])
        cv.create_text(28, 87, text="Eye Blink", anchor="w",
                       fill=pal["text"], font=(FONT, 8, "bold"))

        cv.create_line(20, 121, sw - 6, 121, fill=pal["track"],
                       width=5, capstyle="round")
        cv.create_line(20, 121, 20 + (sw - 26) * 0.6, 121,
                       fill=pal["hand"], width=5, capstyle="round")
        knob = 20 + (sw - 26) * 0.6
        cv.create_oval(knob - 6, 115, knob + 6, 127,
                       fill=pal["hand"], outline="")

        # ---- camera card
        x0 = 8 + sw + 12
        avail = width - x0 - 12
        cam_w = avail * 0.60

        round_rect(cv, x0, 12, x0 + cam_w, height - 44, 12,
                   fill=pal["card"], outline=pal["border"])
        cv.create_text(x0 + 14, 26, text="LIVE CAMERA FEED", anchor="w",
                       fill=pal["text"], font=(FONT, 8, "bold"))
        cv.create_text(x0 + cam_w - 14, 26, text="●  LIVE", anchor="e",
                       fill=pal["good_t"], font=(FONT, 7, "bold"))

        round_rect(cv, x0 + 12, 38, x0 + cam_w - 12, height - 56, 8,
                   fill=pal["camera"], outline="")

        hud = "#%02X%02X%02X" % tuple(reversed(pal["hud_hand"]))
        cx0, cy0 = x0 + 22, 48
        cx1, cy1 = x0 + cam_w - 22, height - 66
        for (cx, cy, dx, dy) in ((cx0, cy0, 1, 1), (cx1, cy0, -1, 1),
                                 (cx0, cy1, 1, -1), (cx1, cy1, -1, -1)):
            cv.create_line(cx, cy, cx + 12 * dx, cy, fill=hud, width=2)
            cv.create_line(cx, cy, cx, cy + 12 * dy, fill=hud, width=2)

        # ---- right panel
        rx = x0 + cam_w + 10
        rw = width - 12

        round_rect(cv, rx, 12, rw, 62, 12,
                   fill=pal["card"], outline=pal["border"])
        cv.create_text(rx + 14, 26, text="GESTURE STATUS", anchor="w",
                       fill=pal["muted"], font=(FONT, 7, "bold"))
        cv.create_text(rx + 14, 46, text="Pinch Detected", anchor="w",
                       fill=pal["text"], font=(FONT, 11, "bold"))

        round_rect(cv, rx, 70, rw, height - 44, 12,
                   fill=pal["card"], outline=pal["border"])

        bar_w = rw - rx - 28
        for row, (key, fraction) in enumerate((("hand", 0.68),
                                               ("eye", 0.38))):
            y = 84 + row * 15
            round_rect(cv, rx + 14, y, rx + 14 + bar_w, y + 8, 4,
                       fill=pal["track"], outline="")
            round_rect(cv, rx + 14, y, rx + 14 + bar_w * fraction, y + 8, 4,
                       fill=pal[key], outline="")

        # ---- control buttons
        buttons = (
            ("▶  START", pal["hand"], pal["on_hand"]),
            ("Ⅱ  PAUSE", pal["warn"], pal["on_warn"]),
            ("■  STOP", pal["bad"], pal["on_bad"]),
        )

        bw, gap = 86, 10
        total = len(buttons) * bw + (len(buttons) - 1) * gap
        start = x0 + (width - x0 - 12 - total) / 2

        for i, (text, fill, ink) in enumerate(buttons):
            bx = start + i * (bw + gap)
            round_rect(cv, bx, height - 36, bx + bw, height - 12, 12,
                       fill=fill, outline="")
            cv.create_text(bx + bw / 2, height - 24, text=text,
                           fill=ink, font=(FONT, 8, "bold"))
