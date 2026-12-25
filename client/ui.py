"""The look: one light, Apple-style theme.

A light grey page, white rounded cards, grey fields, hairlines between rows, a rose
tint for what you can press, and a floating tab bar. Tk paints opaque pixels, so
the glass is drawn (with Pillow, antialiased) rather than truly see-through.
Without Pillow everything still works, just flatter.
"""

from __future__ import annotations

import tkinter as tk
from functools import lru_cache

from . import motion
from .backdrop import round_corners

# -- palette: Apple's light system greys with the phone app's Rose tint ---------------
HOME_BG, GLASS, SURFACE, HOVER = "#f2f2f7", "#ffffff", "#eeeef1", "#e4e4e9"
EDGE, PRIMARY, SECONDARY, TINT = "#e5e5ea", "#1c1c1e", "#6c6c70", "#9d4563"
TINT_HOVER, TINT_DOWN, ON_TINT, ALERT = "#b0566f", "#86384f", "#ffffff", "#d70015"
CONTROL = "#2f6bb8"  # control mode, so that you see at once that it isn't a talk
FAINT, SOFT, GREEN, AMBER = "#8e8e93", "#f6e6ec", "#34c759", "#ff9500"
YOU, HER = TINT, GLASS  # chat bubbles: yours rose, hers white

# older names, so every window shares the same colors
BG, CARD, LINE, INK, DIM, FIELD = HOME_BG, GLASS, EDGE, PRIMARY, SECONDARY, SURFACE
ACCENT, ACCENT_DOWN, ERROR = TINT, TINT_HOVER, ALERT
DESKTOP_BG, DESKTOP_PANEL, DESKTOP_INPUT = HOME_BG, GLASS, SURFACE
DESKTOP_TEXT, DESKTOP_DIM, DESKTOP_ACCENT, DESKTOP_ALERT = PRIMARY, SECONDARY, TINT, ALERT

HOME_FONT, BIG_FONT = "Segoe UI Variable Text", "Segoe UI Variable Display"
TITLE, HEAD = (BIG_FONT, 20, "bold"), (HOME_FONT, 11, "bold")
BODY, SMALL = (HOME_FONT, 11), (HOME_FONT, 9)
LARGE = (BIG_FONT, 24, "bold")  # a page's title
HEADING = (BIG_FONT, 13, "bold")  # over a card

ICON_FILES = (r"C:\Windows\Fonts\SegoeIcons.ttf", r"C:\Windows\Fonts\segmdl2.ttf")
ICONS = dict(send="\ue724", mic="\ue720", photo="\ue91b", paste="\ue77f", focus="\ue916",
             schedule="\ue787", gallery="\ue8b9", settings="\ue713", bell="\uea8f",
             heart="\ueb51", light="\uea80", screen="\ue7f4", help="\ue897", copy="\ue8c8",
             voice="\ue767", mute="\ue74f", add="\ue710", delete="\ue74d", clock="\ue823",
             chat="\ue8bd", edit="\ue70f", sun="\ue706", moon="\ue708", refresh="\ue72c",
             check="\ue73e", home="\ue80f", sparkle="\ue945", more="\ue712", note="\ue70b",
             chevron="\ue76c", calendar="\ue787", down="\ue70d",
             pointer="\ue8b0", window="\ue78b", hide="\ued1a", block="\ue733", power="\ue7e8")


def solid(widget: tk.Misc, color: str) -> str:
    """Any Tk color (even a Windows one like SystemWindow) as #rrggbb, which Pillow can read."""
    return "#%02x%02x%02x" % tuple(v // 257 for v in widget.winfo_rgb(color))


def _rgb(color: str) -> tuple[int, int, int]:
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


# -- shapes ------------------------------------------------------------------

@lru_cache(maxsize=32)
def _corner(radius: int):
    """Top-left corner of a rounded shape, antialiased (4x supersampled)."""
    from PIL import Image, ImageDraw
    big = Image.new("L", (radius * 4, radius * 4), 0)
    ImageDraw.Draw(big).pieslice((0, 0, radius * 8, radius * 8), 180, 270, fill=255)
    return big.resize((radius, radius), Image.LANCZOS)


def _round_mask(width: int, height: int, radius: int):
    from PIL import Image, ImageOps
    mask = Image.new("L", (width, height), 255)
    radius = max(1, min(radius, width // 2, height // 2))
    corner = _corner(radius)
    mask.paste(corner, (0, 0))
    mask.paste(ImageOps.mirror(corner), (width - radius, 0))
    mask.paste(ImageOps.flip(corner), (0, height - radius))
    mask.paste(ImageOps.flip(ImageOps.mirror(corner)), (width - radius, height - radius))
    return mask


def plate(size, radius: int, fill: str, rim: str | None = None, under=None):
    """A rounded shape as a Pillow image: transparent outside when `under` is None,
    otherwise drawn over `under` (a color, or an image of the same size)."""
    from PIL import Image
    width, height = max(2, int(size[0])), max(2, int(size[1]))
    shape = Image.new("RGBA", (width, height), rim or fill)
    if rim and width > 4 and height > 4:
        shape.paste(Image.new("RGBA", (width - 2, height - 2), fill), (1, 1),
                    _round_mask(width - 2, height - 2, radius - 1))
    shape.putalpha(_round_mask(width, height, radius))
    if under is None:
        return shape
    base = Image.new("RGBA", (width, height), under) if isinstance(under, str) else under.convert("RGBA")
    base.alpha_composite(shape)
    return base


def _shadow(image, box, radius: int, strength: int = 16):
    """A soft, rounded shadow just under `box` that fades out before the image's edge."""
    from PIL import Image, ImageDraw, ImageFilter
    width, height = image.size
    mask = Image.new("L", (width, height), 0)
    x0, y0, x1, y1 = box
    ImageDraw.Draw(mask).rounded_rectangle((x0 + 5, y0 + 5, x1 - 5, y1 - 4), radius, fill=strength)
    mask = mask.filter(ImageFilter.GaussianBlur(2.5))
    return Image.composite(Image.new("RGBA", (width, height), (0, 0, 0, 255)), image, mask)


# -- icons -------------------------------------------------------------------

@lru_cache(maxsize=1)
def _icon_face_path() -> str | None:
    try:
        from PIL import ImageFont
    except ImportError:
        return None
    for path in ICON_FILES:
        try:
            ImageFont.truetype(path, 12)
            return path
        except OSError:
            continue
    return None


def icon(root: tk.Misc, name: str, color: str = PRIMARY, size: int = 16):
    """A Fluent icon as a Tk image (None if the icon font or Pillow is missing)."""
    cache = root.winfo_toplevel().__dict__.setdefault("_deskmate_icons", {})
    key = (name, color, size)
    if key not in cache:
        path = _icon_face_path()
        if not path or name not in ICONS:
            return None
        from PIL import Image, ImageDraw, ImageFont, ImageTk
        image = Image.new("RGBA", (size + 4, size + 4), (0, 0, 0, 0))
        ImageDraw.Draw(image).text(((size + 4) / 2, (size + 4) / 2), ICONS[name],
                                   font=ImageFont.truetype(path, size), fill=color, anchor="mm")
        cache[key] = ImageTk.PhotoImage(image, master=root)
    return cache[key]


# -- ttk styles ----------------------------------------------------------------

# -- small widgets -----------------------------------------------------------------

def tip(widget: tk.Misc, text: str) -> None:
    """A short explanation that appears when the mouse rests on `widget`."""
    state: dict = {"job": None, "win": None}

    def show() -> None:
        state["job"] = None
        win = state["win"] = tk.Toplevel(widget)
        win.wm_overrideredirect(True)
        win.attributes("-topmost", True)
        win.withdraw()
        tk.Label(win, text=text, bg=GLASS, fg=PRIMARY, font=SMALL, padx=12, pady=7,
                 wraplength=260, justify="left").pack()
        win.update_idletasks()
        x = min(widget.winfo_rootx(), widget.winfo_screenwidth() - win.winfo_reqwidth() - 8)
        y = widget.winfo_rooty() + widget.winfo_height() + 6
        if y + win.winfo_reqheight() > widget.winfo_screenheight() - 40:
            y = widget.winfo_rooty() - win.winfo_reqheight() - 6
        win.geometry(f"+{max(0, x)}+{y}")
        round_corners(win)
        motion.appear(win, dy=4)

    def hide(_event=None) -> None:
        if state["job"]:
            widget.after_cancel(state["job"])
            state["job"] = None
        if state["win"] is not None:
            try:
                state["win"].destroy()
            except tk.TclError:
                pass  # already gone with its widget
            state["win"] = None

    def enter(_event=None) -> None:
        hide()
        state["job"] = widget.after(600, show)

    widget.bind("<Enter>", enter, add="+")
    widget.bind("<Leave>", hide, add="+")
    widget.bind("<ButtonPress>", hide, add="+")
    widget.bind("<Destroy>", hide, add="+")


SHORTCUT_HELP = (("ask", "Ask something from anywhere"), ("talk", "Talk out loud, or hang up"), ("control", "Control mode: say what to do on this PC"),
                 ("mic", "Microphone off, or on again, in a conversation"), ("hide", "Hide the figure, or bring it back"),
                 ("mute", "Voice off, or on again"), ("through", "Let clicks pass through the figure"))


# -- phone-style pieces -------------------------------------------------------------

