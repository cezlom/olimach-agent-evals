"""Minimal dependency-free horizontal bar chart as SVG."""
from xml.sax.saxutils import escape

INK, MUTED, GRID = "#1f2328", "#59636e", "#d1d9e0"
PALETTE = {"default": "#2f6db5", "alt": "#c4651b", "ok": "#2b8a57", "muted": "#8c959f"}


def bar_chart(path, title, rows, unit="", label_w=230, width=720, bar_h=22, gap=8):
    """rows: list of (label, value, color_key). Writes an SVG file."""
    top, left, right = 48, label_w, 70
    height = top + len(rows) * (bar_h + gap) + 24
    vmax = max((v for _, v, _ in rows), default=1) or 1
    plot_w = width - left - right
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="-apple-system,Segoe UI,Helvetica,Arial,sans-serif">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text x="16" y="28" font-size="17" font-weight="600" fill="{INK}">{escape(title)}</text>',
    ]
    for i, (label, value, color) in enumerate(rows):
        y = top + i * (bar_h + gap)
        w = max(1, plot_w * value / vmax)
        out.append(f'<text x="{left - 10}" y="{y + bar_h * 0.7:.1f}" font-size="13" '
                   f'text-anchor="end" fill="{INK}">{escape(label)}</text>')
        out.append(f'<rect x="{left}" y="{y}" width="{w:.1f}" height="{bar_h}" rx="3" '
                   f'fill="{PALETTE.get(color, color)}"/>')
        shown = f"{value:g}{unit}"
        out.append(f'<text x="{left + w + 6:.1f}" y="{y + bar_h * 0.7:.1f}" font-size="13" '
                   f'fill="{MUTED}">{escape(shown)}</text>')
    out.append(f'<line x1="{left}" y1="{top - 6}" x2="{left}" y2="{height - 20}" stroke="{GRID}"/>')
    out.append("</svg>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
