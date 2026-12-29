# Stat_Line — Baseball Analytics for College Programs

**Live at [stat-line.app](https://stat-line.app)**

Turn a raw TrackMan export into branded, coach-ready reports in about the time it takes to walk from the field to the office.

Stat_Line is a hosted, school-scoped web application. Your staff uploads and saves a game file; the app returns pitch heat maps, movement profiles, hitter spray charts, plate-discipline tables, and print-ready PDFs carrying your school's colors and logo. Data from one program is never visible to another.

Deployed on [Railway](https://railway.app) with automated SSL.

---

## What it does for your program

### Turn a game file into a report before the bus leaves

A TrackMan export is thousands of rows nobody reads. Upload and save it, then open **Pitching** and pick one game or several (a weekend series reads as one report). Stat_Line returns one row per pitch type, ranked by usage:

| Group | Columns |
|---|---|
| **Usage** | `Thrown` — share of total pitches |
| **Velocity band** | `Low` / `Vel.` / `High` — the range, not just the average, so you can see a tiring arm |
| **Movement** | `IVB`, `HB` — induced vertical and horizontal break |
| **Spin** | `Spin` rate and `Axis` — spin direction as a clock face |
| **Approach** | `VAA`, `HAA` — vertical and horizontal approach angle |
| **Release** | `RelH`, `RelS`, `Ext.` — height, side, and extension |
| **Results** | `Zone%`, `Chase%`, `CSW%` |

Alongside the table: heat maps split by batter handedness, and a break map showing the whole arsenal at a glance with the pitcher's arm angle computed from it. Filter any report by pitch type and velocity range, switch charts between heat map and scatter, and color by pitch type or velocity. Export one pitcher's PDF or one merged file for the whole staff, plus a pitch-by-pitch PDF of every at-bat.

You also get pitch usage broken out separately against left- and right-handed batters, which is where platoon problems show up first.

You can point the same file at the other dugout. Flip to **Opponent** and the app builds the identical report for the arms your hitters are about to face.

### Scout hitters across a time frame, not just a game

One game tells you very little about a hitter. The **Batting** page works across your saved game archive: pick a date range, tick the games and hitters you want, and the report is built from every pitch they saw.

- **Spray charts split by pitcher handedness** — where the ball actually lands, sized by exit velocity and shaped by batted-ball type, so pull tendencies and platoon splits are visible at a glance
- **Slash line and batted-ball profile** — AVG / OBP / SLG / OPS, hard-hit rate, average and max exit velocity, launch angle, ground-ball and fly-ball mix
- **Plate discipline by pitch type** — swing, whiff, chase, and contact rates, so you can see which pitch is actually beating a hitter

Point it at opponents to build a defensive positioning card, or at your own roster to track a swing change over the back half of a season.

### See which catchers are earning strikes

The **Catching** page uses the same game and player picker to build framing reports: every taken pitch is scored by how likely it was to be called a strike, so you can see who steals strikes on the edges and who gives them away.

### Track development over a season, not just a start

Saved games roll into a team dashboard: per-pitcher averages across every outing, situational splits for lead-off and two-out effectiveness, and a team-wide overview table. Anything on the dashboard exports to Excel for staff who would rather work in a spreadsheet.

### Reports that look like they came from your program

Every PDF and every page carries your colors, your logo, and your players' photos. Upload a roster CSV, drop in headshots individually or in bulk, and set your palette from the subscription page with a live preview before you commit. Reports you hand a recruit or a parent look like your program produced them, because it did.

### Built for a staff, not a single laptop

- **Multiple accounts per school** with admin and member roles
- **Self-service signup** — register the school, subscribe, and create the first admin account without waiting on anyone
- **Domain-restricted registration**, so only people with a school email address can join your program
- **Every query is scoped to your school.** Cross-program data access is prevented at the query layer and covered by a dedicated isolation test suite.

### Works with the data you already have

Stat_Line reads the TrackMan export as-is — `.csv`, `.xlsx`, or `.xls`, no reformatting. Uploads are validated on extension, MIME type, file signature, and column presence before anything is processed, so a wrong file gets a clear error rather than a broken report. Pitchers found in a game file but missing from your roster are added automatically.

---

## How a season runs

| Stage | What your staff does |
|---|---|
| **Setup, once** | Register the school, subscribe, set colors and logo, upload the roster |
| **After each game** | Upload the TrackMan file, confirm the summary, click **Save Game**, then open **Pitching** |
| **Before a series** | Upload the opponent's file with **Opponent** selected; build hitter reports over a date range |
| **Through the season** | Watch the dashboard trends; export to Excel or PDF as needed |

**Save Game** is the step that matters most. Every report (pitching, batting and catching) is built from the saved game archive, so a file that is uploaded but never saved produces no reports at all. Saving archives the raw file and writes the outing to the dashboard database. Mark a file as **practice** to keep it reportable without counting it in the dashboard or season totals. Saved games can be reviewed and deleted from the upload page.

---

## Access and subscriptions

Stat_Line is subscription-based, billed through Stripe Embedded Checkout.

Tables and statistics are always available. **Charts — heat maps, break maps, and spray charts — require an active subscription.** A lapsed subscription degrades the reports rather than locking you out: your numbers keep working.

---

## Tech Stack

- **Framework**: Flask 3.x
- **Database**: PostgreSQL (production) / SQLite (local dev), managed with Flask-Migrate
- **Auth**: Flask-Login + Flask-Bcrypt
- **PDF Generation**: ReportLab
- **Visualizations**: Plotly.js in the browser (figures built server-side as JSON); ReportLab vector drawings for pitch-by-pitch PDFs
- **Payments**: Stripe (Embedded Checkout + Webhooks)
- **Production Server**: Gunicorn
- **Deployment**: Railway

---

## Local Development

```bash
git clone https://github.com/WarmFreezer/pitcher_reports.git
cd pitcher_reports

python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # Mac/Linux

pip install -r requirements.txt
flask --app app.main db upgrade
flask --app app.main run
```

Navigate to `http://127.0.0.1:5000`. Omitting `DATABASE_URL` falls back to local SQLite.

Create a `.env` in the project root:

```env
APP_SECRET_KEY=your-secret-key

# Database (omit to use SQLite locally)
DATABASE_URL=postgresql://user:pass@localhost/pitcher_reports

# Email verification (Resend; sends from no-reply@stat-line.app)
RESEND_API_KEY=re_...
APP_BASE_URL=https://stat-line.app
NEWSLETTER_ADDRESS=Eubank Technologies LLC, 123 Main St, City, ST 00000  # required footer address; send-newsletter refuses without it

# Stripe
STRIPE_SECRET_KEY=sk_test_...
STRIPE_PUBLISHABLE_KEY=pk_test_...
STRIPE_PRICE_ID=price_...
STRIPE_WHSEC=whsec_...
```

### News & newsletter

Put each update in `app/news/YYYY-MM-DD-slug.html` (start it with an `<h1>` for the title). It appears on `/news` after a deploy, and the same file is the newsletter body:

```
flask --app app.main send-newsletter 2026-10-15-slug "Subject" app/news/2026-10-15-slug.html [--limit 50] [--dry-run]   # --dry-run mails only a test copy to thomas@stat-line.app
```

Run the test suite with `pytest`.

### CLI Commands

```bash
# Database
flask --app app.main db upgrade          # Run pending migrations
flask --app app.main init-db             # Create tables (dev only)
flask --app app.main reset-db            # Drop and recreate all tables (destructive)
flask --app app.main seed-pitch-types    # Populate the pitch_types lookup table

# Schools
flask --app app.main create-school-func NAME SLUG PRIMARY SECONDARY TERTIARY ACCENT LIGHT DARK
flask --app app.main list-schools
flask --app app.main create-signup-link EMAIL [EMAIL ...]   # Print a 30-day, no-payment Tier 2 signup link per admin email; run with production's APP_SECRET_KEY + APP_BASE_URL

# Users
flask --app app.main create-user-func EMAIL PASSWORD [--first-name X] [--last-name Y] [--school-id N] [--role admin|member]
flask --app app.main list-users

# Storage
flask --app app.main rebuild-game-index       # Rebuild every school's games/index.json manifest
flask --app app.main migrate-school-storage   # One-time: move storage from slug-keyed to id-keyed dirs (idempotent)
```

### Deployment

Deployed on Railway. `DATABASE_URL` is provided by Railway and rewritten from `postgres://` to `postgresql://` at startup; SSL is provisioned automatically; `gunicorn` serves in production.

**A persistent volume must be mounted at `/app/app/storage`.** Branding, logos, player photos, and the archived game files that power date-ranged hitting reports all live there. `entrypoint.sh` seeds defaults into the volume on first boot without overwriting existing files. Without a volume, uploaded assets and the game archive are lost on every deploy.

---

## Required Data Format

Standard TrackMan game exports in `.csv`, `.xlsx`, or `.xls`. Pitcher reports require:

| Column | Description |
|---|---|
| `Pitcher`, `PitcherId` | Pitcher name and identifier |
| `PitcherTeam` | Team ID, matched against the school's `trackman_id` |
| `TaggedPitchType` | Pitch type label |
| `PlateLocHeight`, `PlateLocSide` | Plate location |
| `BatterSide` | `Left` or `Right` |
| `RelSpeed`, `SpinRate`, `InducedVertBreak`, `HorzBreak` | Velocity and movement |
| `VertApprAngle`, `HorzApprAngle`, `RelHeight`, `RelSide`, `Extension`, `Tilt` | Release and approach |

Hitting reports additionally use `Batter`, `BatterId`, `PitcherThrows`, `PlayResult`, `KorBB`, and the batted-ball fields `ExitSpeed`, `Angle`, `Bearing`, and `Distance`. TrackMan populates these on balls in play; rows without them are treated as non-batted-ball events.

---

## School Branding

Branding lives in `app/storage/schools/{school_id}/assets/branding.json` and is normally set through the subscription page rather than edited by hand.

```json
{
    "school": {
        "name": "School Name",
        "short_name": "Short Name",
        "mascot": "Mascot",
        "slug": "school_slug"
    },
    "colors": {
        "primary": "#0033A0",
        "secondary": "#FFCF00",
        "tertiary": "#001D39",
        "dark": "#343434",
        "light": "#ECECEC",
        "accent": "#005EB8"
    },
    "logos": { "primary": "assets/logo.png" },
    "typography": { "font_family": "Graduate, sans-serif" },
    "report_settings": {
        "header_height_px": 120,
        "show_logo": true,
        "footer_text": "© 2026 School Name. All rights reserved."
    }
}
```

Logos load from `assets/logo.png`; player photos from `assets/players/{trackman_id}/pfp.png`.

---

## File Structure

```
pitcher_reports/
├── app/
│   ├── main.py                     # App factory, blueprint registration, storage routes
│   ├── cli.py                      # Flask CLI commands
│   ├── db/
│   │   ├── models.py               # School, User, SchoolInvite, TierThreeRequest, Pitcher, Outing, Pitch_Types, Outing_Pitch_Stat
│   │   └── session.py
│   ├── routes/
│   │   ├── auth.py                 # Login, registration, school signup
│   │   ├── pages.py                # Dashboard, team overview, Excel exports
│   │   ├── upload.py               # Game upload, save game, saved-game manager
│   │   ├── pitching.py             # Pitcher reports, PDF export, pitch-by-pitch PDFs
│   │   ├── batting.py              # Hitter reports, PDF export, pitch-by-pitch PDFs
│   │   ├── catching.py             # Catcher framing reports and PDF export
│   │   ├── master.py               # Master-only school admin (tiers, branding, custom reports)
│   │   ├── account.py              # Account settings
│   │   ├── subscription.py         # Billing, branding, roster, player photos
│   │   ├── payments.py             # Stripe checkout + webhooks
│   │   └── utils.py                # Storage paths, game selection, chart prefs, export workdir
│   ├── services/
│   │   ├── auth.py
│   │   ├── branding_loader.py
│   │   ├── file_validator.py
│   │   ├── report.py               # Pitcher stats aggregation
│   │   ├── hitter_report.py        # Hitter stats aggregation
│   │   ├── catching_report.py      # Catcher framing aggregation
│   │   ├── *_card.py               # One pitcher/hitter/catcher's tables + figures
│   │   ├── pitch_filters.py        # Pitch type / velocity filters
│   │   ├── plotly_charts.py        # Plotly figure specs (drawn by the browser)
│   │   ├── ab_chart.py             # Vector at-bat panels for pitch-by-pitch PDFs
│   │   ├── chart_images.py         # Validates browser-rendered chart PNGs for PDFs
│   │   ├── custom_report_loader.py # Tier-3 school scripts
│   │   ├── report_theme.py         # Strike zone, pitch order and colors
│   │   ├── game_archive.py         # Per-school raw game archive + manifest
│   │   ├── team_stats.py           # Database persistence for saved games
│   │   └── report_lab_generator.py # ReportLab PDF generation
│   ├── static/
│   ├── storage/
│   │   └── schools/{school_id}/
│   │       ├── assets/             # branding.json, logo, roster, player photos
│   │       ├── temp/               # Staged uploads and export scratch (per-user)
│   │       ├── games/              # Archived game files + index.json manifest
│   │       └── reports/            # Pitch-by-pitch PDFs (per-user)
│   └── templates/
├── migrations/                     # Alembic migration files
├── tests/
├── requirements.txt
└── README.md
```

---

## License

This project is source-available for non-commercial use only. Commercial licensing available upon request.

University logos, seals, and trademarks are the property of their respective institutions and are not licensed for reuse or redistribution.

## Contact

Thomas Eubank — [thomas@stat-line.app](mailto:thomas@stat-line.app)

Project Link: [https://github.com/WarmFreezer/pitcher_reports](https://github.com/WarmFreezer/pitcher_reports)

Live Site: [https://stat-line.app](https://stat-line.app)
