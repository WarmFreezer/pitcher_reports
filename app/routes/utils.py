import glob
import json
import os
import shutil
import tempfile
import time
from datetime import datetime
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from flask import current_app, jsonify, request, session
from flask.typing import ResponseReturnValue
from flask_login import current_user

from app.db.models import School, db
from app.services import game_archive, plotly_charts
from app.services.chart_prefs import ChartPrefs
from app.services.pitch_filters import PitchFilters


def get_active_school_id() -> int:
    """current_user's own school_id, unless they're a master currently acting as another school."""
    if current_user.role == 'master':
        acting_id = session.get('master_school_id')
        if acting_id and db.session.get(School, acting_id):
            return int(acting_id)
    return current_user.school_id


def get_active_school() -> School:
    """The School current_user is currently scoped to (see get_active_school_id)."""
    school = db.session.get(School, get_active_school_id())
    assert school is not None
    return school


def flash_toast(message: str, type: str = 'info') -> None:
    """Queue a toast notification, shown on the next page render then cleared."""
    toasts = session.get('_toasts', [])
    toasts.append({'message': message, 'type': type})
    session['_toasts'] = toasts


def get_school_directories() -> tuple[str, str]:
    """Return (temp_dir, reports_dir) for the current user's school, creating them if needed."""
    if not current_user.is_authenticated:
        raise Exception("User not authenticated")

    storage = current_app.config['STORAGE']

    school_temp_dir = os.path.join(storage, 'schools', str(current_user.school_id), 'temp')
    school_output_dir = os.path.join(storage, 'schools', str(current_user.school_id), 'reports')

    os.makedirs(school_temp_dir, exist_ok=True)
    os.makedirs(school_output_dir, exist_ok=True)

    return school_temp_dir, school_output_dir


def get_school_games_directory() -> str:
    """Return the archived-games dir for the current user's school, creating it if needed."""
    if not current_user.is_authenticated:
        raise Exception("User not authenticated")

    return get_games_directory(current_user.school_id)


def get_games_directory(school_id: int) -> str:
    """Return the archived-games dir for an explicit school id, creating it if needed."""
    games_dir = os.path.join(current_app.config['STORAGE'], 'schools', str(school_id), 'games')
    os.makedirs(games_dir, exist_ok=True)
    return games_dir


# -- report pages: filters, chart options, on-demand PDF exports ------------------------------

def default_chart_prefs() -> dict[str, str]:
    """The account's saved defaults for the page's scatter/heatmap and color-by toggles."""
    return {
        'view': 'scatter' if current_user.chart_style == 'pitch_point' else 'heatmap',
        'color_by': current_user.chart_color_mode,
    }


def chart_prefs(
    params: dict[str, Any], allowed_colors: tuple[str, ...] = plotly_charts.COLOR_MODES,
    default_color: str | None = None,
) -> ChartPrefs:
    """
    Chart options from the request, falling back to the account's defaults.
    Raises ValueError. A page with its own meaningful color (the catcher page's framing value)
    passes allowed_colors and the default_color it wants regardless of the account setting.
    """
    merged: dict[str, Any] = dict(default_chart_prefs())
    if default_color is not None:
        merged['color_by'] = default_color
    merged.update({k: params[k] for k in ('view', 'color_by', 'break_chart', 'show_pitch_paths', 'show_no_spin') if k in params})
    return ChartPrefs.from_request(merged, show_arrows=current_user.show_break_arrows,
                                   show_hit_indication=current_user.show_hit_indication,
                                   allowed_colors=allowed_colors)


def charts_enabled() -> bool:
    return bool(current_user.school.is_active and current_user.school.tier >= 2)


def filters_from_args() -> PitchFilters | None:
    """Filters carried on a GET (pitch-by-pitch) link as a JSON `filters` query param.
    None when the param is malformed -- callers answer 400."""
    raw = request.args.get('filters')
    if not raw:
        return PitchFilters()
    try:
        return PitchFilters.from_request(json.loads(raw))
    except ValueError:  # json.JSONDecodeError is a ValueError
        return None


@contextmanager
def export_workdir(temp_folder: str, user_id: int, max_age_seconds: int = 3600) -> Iterator[str]:
    """
    A private working directory for one PDF export, removed afterwards.

    Each export works in its own directory, so two exports running at once (two cards'
    buttons clicked back to back) can't delete or overwrite each other's files, and a PDF still
    being streamed can't block the next one (Windows won't overwrite an open file). Directories
    a crashed request left behind are swept on the way in.
    """
    cutoff = time.time() - max_age_seconds
    for path in glob.glob(os.path.join(temp_folder, '*_export_*')):
        try:
            if os.path.isdir(path) and os.path.getmtime(path) < cutoff:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass

    work_dir = tempfile.mkdtemp(prefix=f'{user_id}_export_', dir=temp_folder)
    try:
        yield work_dir
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


DATE_FORMAT = '%Y-%m-%d'
MAX_EXPORT_BYTES = 40 * 1024 * 1024


def parse_date(value: str | None, fallback: str | None = None) -> str | None:
    """ISO date string, or the fallback when absent/malformed."""
    if not value:
        return fallback
    try:
        return datetime.strptime(value, DATE_FORMAT).date().isoformat()
    except ValueError:
        return fallback


def display_date(iso_date: str | None) -> str:
    try:
        return datetime.strptime(iso_date or '', DATE_FORMAT).strftime('%m/%d/%Y')
    except (ValueError, TypeError):
        return iso_date or ''


# -- report pages: which games a request covers ---------------------------------------------

def _date_window(params: Mapping[str, Any], games_dir: str) -> tuple[str | None, str | None]:
    """The requested start/end dates, defaulting to the archive's bounds, in order."""
    earliest, latest = game_archive.date_bounds(games_dir)
    start_date = parse_date(params.get('start_date'), earliest)
    end_date = parse_date(params.get('end_date'), latest)
    if start_date and end_date and start_date > end_date:
        start_date, end_date = end_date, start_date
    return start_date, end_date


def games_listing(role: str) -> ResponseReturnValue:
    """
    A report page's game list: archived games in the requested date range, each carrying the
    `role` players ('pitchers' | 'batters' | 'catchers') on the requested side, which the page's
    player tab is built from.

    Called with no dates on first load to learn the archive's bounds, so an empty archive has to
    answer cleanly rather than erroring.
    """
    games_dir = get_school_games_directory()
    earliest, latest = game_archive.date_bounds(games_dir)
    start_date, end_date = _date_window(request.args, games_dir)
    games = game_archive.list_games(
        games_dir, current_user.school.trackman_id,
        start_date=start_date, end_date=end_date,
        include_practice=request.args.get('include_practice', '1') != '0',
        role=role, target=request.args.get('target', 'own'),
    )
    return jsonify({
        'games': games,
        'first_date': earliest,
        'last_date': latest,
        'game_count': len(game_archive.read_manifest(games_dir)),
    })


def selected_games(params: Mapping[str, Any]) -> tuple[str | None, list[dict[str, Any]] | None, ResponseReturnValue | None]:
    """
    Resolve the requested content hashes against this school's own archive.

    Returns (games_dir, [game rows], error_response). Anything not in this school's archive
    resolves to nothing and comes back 404 rather than 403, so a probe cannot distinguish
    "not yours" from "does not exist".
    """
    hashes = params.get('content_hashes') or []
    if not hashes:
        return None, None, (jsonify({'error': 'No games selected.'}), 400)
    if not isinstance(hashes, list):
        return None, None, (jsonify({'error': 'Invalid request.'}), 400)

    games_dir = get_school_games_directory()
    available = {
        g['content_hash']: g
        for g in game_archive.list_games(games_dir, current_user.school.trackman_id)
    }

    selected = [available[h] for h in hashes if h in available]
    if len(selected) != len(hashes):
        return None, None, (jsonify({'error': 'Game not found'}), 404)

    return games_dir, selected, None


def resolve_games(params: Mapping[str, Any]) -> tuple[str | None, list[dict[str, Any]] | None, ResponseReturnValue | None]:
    """
    The games a batting/catching request covers: the ones it names in `content_hashes` when
    given (see selected_games), else every game in its start_date..end_date window (the whole
    archive by default). Never empty on success.
    """
    if 'content_hashes' in params:
        return selected_games(params)

    games_dir = get_school_games_directory()
    start_date, end_date = _date_window(params, games_dir)
    if start_date is None:
        return None, None, (jsonify({
            'error': 'No games have been saved yet. Upload a game and choose Save Game first.'
        }), 400)
    games = game_archive.list_games(
        games_dir, current_user.school.trackman_id, start_date=start_date, end_date=end_date)
    if not games:
        return None, None, (jsonify({'error': 'No data in the selected date range.'}), 404)
    return games_dir, games, None
