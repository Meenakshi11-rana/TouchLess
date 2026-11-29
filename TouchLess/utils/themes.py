"""
TouchLess theme engine.

A theme is described by only a few colours (the same idea as daisyUI):

    base      three background shades  (card, page, sidebar)
    content   the main text colour
    primary   hand-gesture accent
    secondary eye-blink accent
    accent    extra accent   (swatch only)
    neutral   dark/neutral   (swatch only)

build_palette(name) turns that into every colour the dashboard needs
(cards, tiles, borders, muted text, buttons, graph, HUD...).

Contrast is checked automatically, so even a very bright theme such as
"Cyberpunk" or a very dark one such as "Black" keeps readable text and
visible bars, sliders and buttons.
"""

# ==========================================
# COLOUR MATHS
# ==========================================


def hex_to_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#%02X%02X%02X" % tuple(
        max(0, min(255, int(round(v)))) for v in rgb
    )


def mix(a, b, t):
    """Blend colour a into colour b.  t=0 -> a, t=1 -> b."""
    ra, rb = hex_to_rgb(a), hex_to_rgb(b)
    return rgb_to_hex([x + (y - x) * t for x, y in zip(ra, rb)])


def luminance(value):
    def channel(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in hex_to_rgb(value))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def distance(a, b):
    ra, rb = hex_to_rgb(a), hex_to_rgb(b)
    return sum((x - y) ** 2 for x, y in zip(ra, rb)) ** 0.5


def readable(color, backgrounds, ratio):
    """
    Push `color` towards white (dark backgrounds) or black (light
    backgrounds) until it reaches `ratio` contrast on every background.
    """
    if isinstance(backgrounds, str):
        backgrounds = [backgrounds]

    def ok(c):
        return all(contrast(c, bg) >= ratio for bg in backgrounds)

    if ok(color):
        return color

    dark_ui = luminance(backgrounds[0]) < 0.4
    target = "#FFFFFF" if dark_ui else "#000000"

    for step in range(1, 21):
        candidate = mix(color, target, step / 20)
        if ok(candidate):
            return candidate

    return target


def on_color(fill):
    """Best text colour (near black or white) to put on top of `fill`."""
    dark, light = "#0B1220", "#FFFFFF"
    return dark if contrast(fill, dark) >= contrast(fill, light) else light


def to_bgr(value):
    r, g, b = hex_to_rgb(value)
    return (b, g, r)


def hud_color(value):
    """Brighten a colour so it is visible on top of a camera picture."""
    for step in range(0, 11):
        candidate = mix(value, "#FFFFFF", step / 10)
        if luminance(candidate) >= 0.30:
            return candidate
    return "#FFFFFF"


# ==========================================
# THEME DATA
#
#   name: (dark?, (card, page, sidebar), content,
#          primary, secondary, accent, neutral)
# ==========================================

_RAW = [
    # --- TouchLess originals ---
    ("Midnight", True, ("#152033", "#0B1220", "#0F1829"), "#EAF1FB",
     "#22B8CF", "#9D7BFF", "#20B486", "#0B1220"),
    ("Daylight", False, ("#FFFFFF", "#F2F5FA", "#E4EAF4"), "#16202F",
     "#22B8CF", "#9D7BFF", "#20B486", "#16202F"),

    # --- row 1 ---
    ("Light", False, ("#FFFFFF", "#F2F4F7", "#E3E7ED"), "#1F2937",
     "#4A2FD4", "#F13A9C", "#0FD1B4", "#14161C"),
    ("Dark", True, ("#1D232A", "#191E24", "#15191E"), "#A6ADBB",
     "#6366F1", "#EC2F94", "#12C9B0", "#171A21"),
    ("Cupcake", False, ("#FAF7F5", "#EFEAE6", "#E7E2DF"), "#291334",
     "#56D8CB", "#F7C3DE", "#FBD3A6", "#2A2A2A"),
    ("Bumblebee", False, ("#FFFFFF", "#F5F5F4", "#E7E5E4"), "#1C1917",
     "#F5C000", "#F78A05", "#0A0A0A", "#4A443F"),
    ("Emerald", False, ("#FFFFFF", "#F3F4F6", "#E5E7EB"), "#333C4D",
     "#66CC8A", "#377CFB", "#F68067", "#333C4D"),
    ("Corporate", False, ("#FFFFFF", "#F1F3F6", "#E1E5EB"), "#181A2A",
     "#0A7AC2", "#5F7390", "#0E9488", "#0B0B0B"),
    ("Synthwave", True, ("#1A103D", "#140C33", "#0E0826"), "#F9F7FD",
     "#F55FBF", "#5CCBF5", "#FF9C1A", "#3A22B8"),
    ("Retro", False, ("#ECE0BC", "#E1D2A5", "#D2C08F"), "#282425",
     "#EF8C88", "#8FC2A6", "#CC8A00", "#5C5448"),

    # --- row 2 ---
    ("Cyberpunk", False, ("#FFF04A", "#F2E224", "#E3D31A"), "#14120A",
     "#FF5CAD", "#00D9F5", "#C77DFF", "#14173A"),
    ("Valentine", False, ("#F7E1EE", "#EFD0E3", "#E3BAD4"), "#5A1A3A",
     "#E33D8D", "#A65CF0", "#58B8E6", "#7C1A4B"),
    ("Halloween", True, ("#212121", "#1A1A1A", "#121212"), "#CDCDCD",
     "#FF8A00", "#8A00C8", "#4AAE00", "#2A1A0A"),
    ("Garden", False, ("#E9E7E7", "#DEDCDC", "#D0CECE"), "#1A1717",
     "#E3076F", "#8C3F5C", "#5B7F67", "#2A2308"),
    ("Forest", True, ("#171212", "#110D0D", "#0B0808"), "#CFCFCF",
     "#1EB854", "#1FB8A8", "#1DB88E", "#19362D"),
    ("Aqua", True, ("#345DA7", "#2D5296", "#264785"), "#E6EFFF",
     "#1BE5F0", "#9672B3", "#FFE58A", "#0B1A6B"),
    ("Lofi", False, ("#FFFFFF", "#F2F2F2", "#E6E6E6"), "#000000",
     "#0D0D0D", "#4D4D4D", "#262626", "#000000"),
    ("Pastel", False, ("#FFFFFF", "#F9FAFB", "#EDEFF6"), "#2F3E5A",
     "#B59AF0", "#F6A6BB", "#7FD9B4", "#5B7090"),

    # --- row 3 ---
    ("Fantasy", False, ("#FFFFFF", "#F3F4F6", "#E5E7EB"), "#1F2937",
     "#6E0B75", "#007EBD", "#F8860D", "#1F2937"),
    ("Wireframe", False, ("#FFFFFF", "#EFEFEF", "#DEDEDE"), "#000000",
     "#B8B8B8", "#B8B8B8", "#B8B8B8", "#EBEBEB"),
    ("Black", True, ("#000000", "#0D0D0D", "#1A1919"), "#D6D6D6",
     "#373737", "#373737", "#373737", "#272626"),
    ("Luxury", True, ("#09090B", "#171618", "#2E2D2F"), "#DCA54C",
     "#FFFFFF", "#152747", "#513448", "#331800"),
    ("Dracula", True, ("#282A36", "#232530", "#1D1E29"), "#F8F8F2",
     "#FF79C6", "#BD93F9", "#FFB86C", "#414558"),
    ("Cmyk", False, ("#FFFFFF", "#F3F4F6", "#E5E7EB"), "#1A1A1A",
     "#45AEEE", "#E8488A", "#FFF232", "#1A1A1A"),
    ("Autumn", False, ("#F2EFED", "#E6E2DF", "#D8D3CF"), "#2B1D1A",
     "#8C0327", "#D85251", "#D59B6A", "#826A5C"),
    ("Business", True, ("#202020", "#1C1C1C", "#181818"), "#CDCDCD",
     "#1C4E80", "#7C909A", "#EA6947", "#23282E"),

    # --- row 4 ---
    ("Acid", False, ("#FAFAFA", "#F0F0F0", "#E2E2E2"), "#111111",
     "#FF00F4", "#FF7400", "#CBFD03", "#17004D"),
    ("Lemonade", False, ("#FFFFFF", "#F7FBE9", "#EBF2D3"), "#1C2100",
     "#519903", "#B8B800", "#E5CF00", "#353100"),
    ("Night", True, ("#0F172A", "#0C1322", "#0A101C"), "#B5C2DA",
     "#38BDF8", "#818CF8", "#F471B5", "#1E293B"),
    ("Coffee", True, ("#20161F", "#1B121A", "#160E15"), "#C59F60",
     "#DB924B", "#263E3F", "#10576D", "#120C12"),
    ("Winter", False, ("#FFFFFF", "#F2F7FF", "#E3ECF8"), "#394E6A",
     "#047AFF", "#463AA2", "#C148AC", "#021431"),
    ("Dim", True, ("#2A303C", "#242933", "#20252E"), "#B2CCD6",
     "#9FE88D", "#FF7D5C", "#C792E9", "#1C212B"),
    ("Nord", False, ("#ECEFF4", "#E5E9F0", "#D8DEE9"), "#2E3440",
     "#5E81AC", "#81A1C1", "#88C0D0", "#4C566A"),
    ("Sunset", True, ("#121C22", "#0E171E", "#091319"), "#9FB9D0",
     "#FF865B", "#FD6F9C", "#B387FA", "#1B262C"),
]

THEMES = {}
THEME_ORDER = []

for (_name, _dark, _base, _content,
     _primary, _secondary, _accent, _neutral) in _RAW:

    THEMES[_name] = {
        "dark": _dark,
        "base": _base,
        "content": _content,
        "primary": _primary,
        "secondary": _secondary,
        "accent": _accent,
        "neutral": _neutral,
    }
    THEME_ORDER.append(_name)

DEFAULT_THEME = "Midnight"

# Same on every theme; adjusted per theme for contrast
GOOD, WARN, BAD = "#20B486", "#E09F3E", "#E05252"


# ==========================================
# PALETTE BUILDER
# ==========================================

_CACHE = {}


def build_palette(name):
    """Return a dict with every colour token the dashboard uses."""

    if name not in THEMES:
        name = DEFAULT_THEME

    if name in _CACHE:
        return _CACHE[name]

    t = THEMES[name]
    dark = t["dark"]
    card, page, side = t["base"]

    text = readable(t["content"], [card, page, side], 6.5)

    tile = mix(card, text, 0.07)
    border = mix(card, text, 0.17)
    track = mix(card, text, 0.16)

    surfaces = [card, page, side, tile]

    muted = readable(mix(text, card, 0.42), surfaces, 4.0)

    # ---------- accents ----------
    hand = readable(t["primary"], card, 2.8)

    eye = None
    for candidate in (t["secondary"], t["accent"]):
        candidate = readable(candidate, card, 2.8)
        if distance(candidate, hand) >= 70:
            eye = candidate
            break

    if eye is None:
        # Monochrome themes (Wireframe, Black...) - derive a second shade
        eye = readable(mix(hand, text, 0.45), card, 2.8)

    def hover(color):
        return mix(color, "#FFFFFF" if dark else "#000000", 0.16)

    good = readable(GOOD, card, 2.6)
    warn = readable(WARN, card, 2.6)
    bad = readable(BAD, card, 2.6)

    palette = {
        "name": name,
        "dark": dark,
        "swatches": (t["primary"], t["secondary"], t["accent"], t["neutral"]),

        # surfaces
        "bg": page,
        "sidebar": side,
        "card": card,
        "tile": tile,
        "border": border,
        "track": track,
        "camera": side if luminance(side) <= luminance(card) else tile,
        "graph_bg": tile,

        # text
        "text": text,
        "muted": muted,

        # mode accents
        "hand": hand,
        "hand_hover": hover(hand),
        "hand_text": readable(hand, surfaces, 4.5),
        "on_hand": on_color(hand),

        "eye": eye,
        "eye_hover": hover(eye),
        "eye_text": readable(eye, surfaces, 4.5),
        "on_eye": on_color(eye),

        # status colours
        "good": good,
        "good_t": readable(good, surfaces, 4.5),
        "warn": warn,
        "warn_hover": hover(warn),
        "warn_t": readable(warn, surfaces, 4.5),
        "on_warn": on_color(warn),
        "bad": bad,
        "bad_hover": hover(bad),
        "bad_t": readable(bad, surfaces, 4.5),
        "on_bad": on_color(bad),

        # OpenCV (BGR) colours drawn on the camera picture
        "hud_hand": to_bgr(hud_color(hand)),
        "hud_eye": to_bgr(hud_color(eye)),
    }

    _CACHE[name] = palette
    return palette
