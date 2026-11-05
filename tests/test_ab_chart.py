"""The at-bat flight-path panels in the pitch-by-pitch PDFs (native ReportLab drawings)."""
from reportlab.graphics.shapes import Circle, PolyLine, String

from app.services import ab_chart
from app.services.pitch_stats import PitchByPitchPitch, flight_params

# x0, y0, z0, vx0, vy0, vz0, ax0, ay0, az0: a ~89 mph pitch released 54 ft out, 6 ft up.
FLIGHT = (-1.5, 54.0, 6.0, 4.0, -130.0, -5.0, -6.0, 25.0, -18.0)


def _pitch(number, pitch_type='FB', flight=FLIGHT, side=0.0, height=2.5, velo=90.0):
    return PitchByPitchPitch(
        number=number, pitch_type=pitch_type, velo=velo, balls=0, strikes=0, result='StrikeCalled',
        plate_loc_side=side, plate_loc_height=height, flight=flight)


def _shapes(drawing, kind):
    return [s for s in drawing.contents if isinstance(s, kind)]


def test_draws_a_path_and_a_numbered_dot_per_pitch_with_a_trajectory():
    drawing = ab_chart.ab_chart_drawing([_pitch(1), _pitch(2), _pitch(3)], 180)

    assert len(_shapes(drawing, PolyLine)) == 3 * 2    # a dark underlay and the colored line each
    assert len(_shapes(drawing, Circle)) == 3
    assert {'1', '2', '3'} <= {s.text for s in _shapes(drawing, String)}


def test_the_path_runs_from_release_down_to_the_plate():
    drawing = ab_chart.ab_chart_drawing([_pitch(1)], 180)

    points = _shapes(drawing, PolyLine)[1].points
    ys = points[1::2]
    assert ys[0] > ys[-1]    # released high, crossing the plate lower


def test_faster_pitches_are_hotter_on_a_shared_scale():
    slow, fast = _pitch(1, velo=82.0), _pitch(2, velo=96.0)
    drawing = ab_chart.ab_chart_drawing([slow, fast], 180, velo_lim=(82.0, 96.0))

    cold_dot, hot_dot = _shapes(drawing, Circle)[:2]
    assert cold_dot.fillColor.blue > cold_dot.fillColor.red
    assert hot_dot.fillColor.red > hot_dot.fillColor.blue
    assert cold_dot.fillColor == _shapes(drawing, PolyLine)[1].strokeColor    # path and dot share a color


def test_a_pitch_with_no_tracked_velo_is_gray_not_dropped():
    drawing = ab_chart.ab_chart_drawing([_pitch(1, velo=None), _pitch(2)], 180)

    circles = _shapes(drawing, Circle)
    assert len(circles) == 2
    assert circles[0].fillColor == ab_chart.NO_VELO


def test_the_key_is_drawn_only_when_there_is_a_scale():
    with_scale = ab_chart.ab_chart_drawing([_pitch(1)], 180)
    without = ab_chart.ab_chart_drawing([_pitch(1, velo=None)], 180)

    assert 'mph' in [s.text for s in _shapes(with_scale, String)]
    assert 'mph' not in [s.text for s in _shapes(without, String)]


def test_temperature_runs_cool_to_hot_and_clamps():
    cold, hot = ab_chart.temperature_color(0.0), ab_chart.temperature_color(1.0)

    assert cold.blue > cold.red and hot.red > hot.blue
    assert ab_chart.temperature_color(-5) == cold and ab_chart.temperature_color(5) == hot


def test_the_drawing_is_the_requested_width_with_a_square_plot():
    drawing = ab_chart.ab_chart_drawing([_pitch(1)], 180)

    assert drawing.width == 180
    assert drawing.height < drawing.width    # the width includes the key


def test_a_pitch_with_only_a_location_is_a_dot_in_the_pitchers_view():
    drawing = ab_chart.ab_chart_drawing([_pitch(1, flight=None, side=0.5)], 180)

    assert not _shapes(drawing, PolyLine)
    dot = _shapes(drawing, Circle)[0]
    assert dot.cx < drawing.height / 2    # catcher's +0.5 ft is left of center from the mound


def test_no_path_or_location_means_no_chart():
    bare = PitchByPitchPitch(number=1, pitch_type='FB', velo=90.0, balls=0, strikes=0, result='BallCalled')

    assert ab_chart.ab_chart_drawing([bare], 180) is None
    assert ab_chart.ab_chart_drawing([], 180) is None


def test_a_trajectory_that_never_reaches_the_plate_falls_back_to_the_location():
    stalled = (0.0, 54.0, 6.0, 0.0, 10.0, 0.0, 0.0, 25.0, 0.0)   # moving away from the plate

    drawing = ab_chart.ab_chart_drawing([_pitch(1, flight=stalled)], 180)

    assert not _shapes(drawing, PolyLine)
    assert len(_shapes(drawing, Circle)) == 1


def test_a_pitch_far_outside_the_panel_is_pinned_inside_the_frame():
    wild = (-1.5, 54.0, 6.0, 400.0, -130.0, -5.0, 0.0, 25.0, -18.0)
    drawing = ab_chart.ab_chart_drawing([_pitch(1, flight=wild)], 180)

    side = drawing.height
    for x, y in zip(*[iter(_shapes(drawing, PolyLine)[1].points)] * 2):
        assert 0 < x < side and 0 < y < side


def test_flight_params_needs_every_column():
    import pandas as pd

    row = pd.Series(dict(zip(('x0', 'y0', 'z0', 'vx0', 'vy0', 'vz0', 'ax0', 'ay0', 'az0'), FLIGHT)))

    assert flight_params(row) == FLIGHT
    assert flight_params(row.drop('az0')) is None
    assert flight_params(row.where(row.index != 'vx0')) is None


def test_the_drawing_renders_to_a_pdf_page(tmp_path):
    from reportlab.graphics import renderPDF
    from reportlab.pdfgen import canvas

    drawing = ab_chart.ab_chart_drawing([_pitch(1), _pitch(2), _pitch(3, flight=None)], 190)
    c = canvas.Canvas(str(tmp_path / 'panel.pdf'))
    renderPDF.draw(drawing, c, 50, 500)
    c.save()

    assert (tmp_path / 'panel.pdf').stat().st_size > 500
