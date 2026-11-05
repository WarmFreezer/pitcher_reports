"""
The small flight-path panel drawn above each at-bat in the pitch-by-pitch PDFs.

Every pitch is its full path from release to the plate, in the pitcher's view (left/right and
height, like the web's flight-path chart), colored by release velocity on the same cool-to-hot
scale the web charts use, and numbered where it crosses the plate, with the strike zone drawn
at the plate. A pitch with no tracked trajectory but a plate location is a numbered dot at that
location. Drawn as native ReportLab vector shapes -- no matplotlib, no image files, no browser
round trip -- so it stays sharp at any zoom and costs almost nothing to build, which matters
because a staff's bulk pitch-by-pitch download draws one of these per at-bat.

Pure Python, no Flask -- see app/services/CLAUDE.md.
"""
import math
from typing import Sequence

from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Polygon, Rect, String
from reportlab.lib.colors import Color, HexColor

from app.services.pitch_stats import PitchByPitchPitch
from app.services.plotly_charts import _PLATE_FRONT_FT
from app.services.report_theme import BASEBALL_WIDTH, ZONE_BOTTOM, ZONE_SIDE, ZONE_TOP
from app.services.velo_scale import TEMPERATURE, velo_scale

XLIM = (-3.5, 3.5)
YLIM = (0.0, 7.0)
# A path point tracked well outside the panel (a bad trajectory fit) is pinned just inside
# the frame rather than clipped, so every pitch stays legible.
MARKER_MARGIN = 0.22
_PATH_STEPS = 16

INK = HexColor('#111111')
MUTED = HexColor('#444444')
NO_VELO = HexColor('#888888')

_BAR_STEPS = 32
_BAR_WIDTH = 8.0
_BAR_GAP = 6.0
_LABEL_WIDTH = 20.0


def temperature_color(t: float) -> Color:
    """Color at position t (clamped to 0-1) along the cool-to-hot scale."""
    t = min(max(t, 0.0), 1.0)
    stops = [(pos, HexColor(hex_color)) for pos, hex_color in TEMPERATURE]
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if t <= p1:
            f = (t - p0) / (p1 - p0)
            return Color(c0.red + (c1.red - c0.red) * f,
                         c0.green + (c1.green - c0.green) * f,
                         c0.blue + (c1.blue - c0.blue) * f)
    return stops[-1][1]


def _text_color_on(fill: Color) -> Color:
    """Black or white, whichever reads better on `fill` (W3C perceived brightness)."""
    brightness = 0.299 * fill.red + 0.587 * fill.green + 0.114 * fill.blue
    return INK if brightness > 0.5 else HexColor('#ffffff')


def _clamp(x: float, y: float) -> tuple[float, float]:
    return (min(max(x, XLIM[0] + MARKER_MARGIN), XLIM[1] - MARKER_MARGIN),
            min(max(y, YLIM[0] + MARKER_MARGIN), YLIM[1] - MARKER_MARGIN))


def _flight_path(flight: tuple[float, ...]) -> list[tuple[float, float]]:
    """(x, height) points from release to the front of the plate: p0 + v0*t + a*t^2/2 over the
    flight time (the earlier root of y0 + vy0*t + ay0*t^2/2 = front of the plate). Empty when
    the fit never reaches the plate."""
    x0, y0, z0, vx0, vy0, vz0, ax0, ay0, az0 = flight
    if ay0 == 0:
        return []
    disc = vy0 ** 2 - 2 * ay0 * (y0 - _PLATE_FRONT_FT)
    if disc < 0:
        return []
    total = (-vy0 - math.sqrt(disc)) / ay0
    if total <= 0:
        return []
    times = [total * i / _PATH_STEPS for i in range(_PATH_STEPS + 1)]
    return [(x0 + vx0 * t + ax0 * t * t / 2, z0 + vz0 * t + az0 * t * t / 2) for t in times]


def _pitch_points(pitch: PitchByPitchPitch) -> list[tuple[float, float]]:
    """The pitch's drawn path in the pitcher's view; the last point is where it crosses the plate.
    Just that point (the plate location, mirrored to the pitcher's view) when there is no path."""
    if pitch.flight is not None:
        path = _flight_path(pitch.flight)
        if path:
            return path
    if pitch.plate_loc_side is not None and pitch.plate_loc_height is not None:
        return [(-pitch.plate_loc_side, pitch.plate_loc_height)]
    return []


def ab_chart_drawing(
    pitches: Sequence[PitchByPitchPitch], width: float, velo_lim: tuple[float, float] | None = None,
) -> Drawing | None:
    """
    The panel for one at-bat, `width` points wide (the square plot plus a velocity key on its
    right). None when no pitch in it has a path or a location -- the PDF then simply shows the
    table without a chart.

    velo_lim fixes the color scale so every at-bat in a report shares one; without it the
    scale comes from this at-bat's own pitches.
    """
    paths = [(p, pts) for p in pitches if (pts := _pitch_points(p))]
    if not paths:
        return None

    lo_hi = velo_lim or velo_scale([p.velo for p, _ in paths if p.velo is not None])

    side = width - (_BAR_GAP + _BAR_WIDTH + _LABEL_WIDTH)   # the plot is square
    sx = side / (XLIM[1] - XLIM[0])
    sy = side / (YLIM[1] - YLIM[0])

    def px(x: float) -> float:
        return (x - XLIM[0]) * sx

    def py(y: float) -> float:
        return (y - YLIM[0]) * sy

    d = Drawing(width, side)

    # Frame at the panel's own bounds, so a pitch at the edge reads as "at the edge of what
    # this chart tracks" rather than centered just outside an unmarked canvas.
    d.add(Rect(0, 0, side, side, fillColor=None, strokeColor=INK, strokeWidth=0.8))
    d.add(Rect(px(-ZONE_SIDE - BASEBALL_WIDTH), py(ZONE_BOTTOM - BASEBALL_WIDTH),
               2 * (ZONE_SIDE + BASEBALL_WIDTH) * sx, (ZONE_TOP - ZONE_BOTTOM + 2 * BASEBALL_WIDTH) * sy,
               fillColor=None, strokeColor=MUTED, strokeWidth=0.6, strokeDashArray=[1, 3]))
    d.add(Rect(px(-ZONE_SIDE), py(ZONE_BOTTOM), 2 * ZONE_SIDE * sx, (ZONE_TOP - ZONE_BOTTOM) * sy,
               fillColor=None, strokeColor=INK, strokeWidth=1.2, strokeDashArray=[4, 3]))
    # Home plate, tilted back like the web charts': narrower and shorter at the far edge.
    plate = [(-0.35, 0.025), (0.35, 0.025), (0.27, 0.33), (0.0, 0.6), (-0.27, 0.33)]
    d.add(Polygon([c for x, y in plate for c in (px(x), py(y))],
                  fillColor=None, strokeColor=MUTED, strokeWidth=0.6))

    radius = side * 0.034
    for pitch, points in paths:
        if pitch.velo is not None and lo_hi is not None:
            fill = temperature_color((pitch.velo - lo_hi[0]) / (lo_hi[1] - lo_hi[0]))
        else:
            fill = NO_VELO   # tracked but no velo: plotted in gray, not dropped
        clamped = [_clamp(x, y) for x, y in points]
        if len(clamped) > 1:
            line = [c for x, y in clamped for c in (px(x), py(y))]
            # A dark underlay keeps the pale middle of the scale visible on white paper.
            d.add(PolyLine(line, strokeColor=INK, strokeWidth=2.2, strokeLineJoin=1))
            d.add(PolyLine(line, strokeColor=fill, strokeWidth=1.3, strokeLineJoin=1))
        x, y = clamped[-1]
        d.add(Circle(px(x), py(y), radius, fillColor=fill, strokeColor=INK, strokeWidth=0.6))
        d.add(String(px(x), py(y) - radius * 0.38, str(pitch.number), fontName='Helvetica-Bold',
                     fontSize=radius * 1.25, fillColor=_text_color_on(fill), textAnchor='middle'))

    if lo_hi is not None:
        _add_velocity_key(d, side, lo_hi)
    return d


def _add_velocity_key(d: Drawing, plot_side: float, lo_hi: tuple[float, float]) -> None:
    """A vertical gradient bar to the right of the plot with the scale's low/mid/high speeds."""
    x0 = plot_side + _BAR_GAP
    height = plot_side * 0.6
    y0 = (plot_side - height) / 2
    step = height / _BAR_STEPS
    for i in range(_BAR_STEPS):
        d.add(Rect(x0, y0 + i * step, _BAR_WIDTH, step + 0.3,
                   fillColor=temperature_color((i + 0.5) / _BAR_STEPS), strokeColor=None, strokeWidth=0))
    d.add(Rect(x0, y0, _BAR_WIDTH, height, fillColor=None, strokeColor=INK, strokeWidth=0.4))

    lo, hi = lo_hi
    for frac, value in ((0.0, lo), (0.5, (lo + hi) / 2), (1.0, hi)):
        y = y0 + height * frac
        d.add(Line(x0 + _BAR_WIDTH, y, x0 + _BAR_WIDTH + 2, y, strokeColor=INK, strokeWidth=0.4))
        d.add(String(x0 + _BAR_WIDTH + 4, y - 2.2, f'{value:.0f}', fontName='Helvetica',
                     fontSize=6.5, fillColor=INK, textAnchor='start'))
    d.add(String(x0 + _BAR_WIDTH / 2, y0 + height + 5, 'mph', fontName='Helvetica-Bold',
                 fontSize=6.5, fillColor=INK, textAnchor='middle'))
