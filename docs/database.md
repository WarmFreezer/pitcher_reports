# Database Schema

Source of truth is `app/db/models.py`; this diagram shows keys and the main columns.
Every school-owned row reaches `schools` through `school_id` (directly or via `pitchers`).

Reports (pitching, batting, catching) do not read these tables -- they read the saved game
archive on disk (`storage/schools/{school_id}/games/`). The tables back accounts, billing and
the season dashboard. A practice file is archived but never written here.

```mermaid
erDiagram
    schools ||--o{ users : has
    schools ||--o{ school_invites : has
    schools ||--o{ pitchers : has
    pitchers ||--o{ outings : has
    pitchers ||--o{ outing_pitch_stats : has
    outings ||--o{ outing_pitch_stats : has
    pitch_types ||--o{ outing_pitch_stats : "used in"

    schools {
        int id PK
        string name
        string slug "display only, not unique"
        string admin_email
        string trackman_id "matched against PitcherTeam"
        int tier
        string stripe_customer_id
        string stripe_subscription_id
        string stripe_subscription_status
    }
    users {
        int id PK
        int school_id FK
        string email
        string role
        bool email_verified
        bool newsletter_opt_in
        string chart_style
        string chart_color_mode
        string ink_mode
        bool show_break_arrows
        bool show_hit_indication
    }
    school_invites {
        int id PK
        int school_id FK
        string email
    }
    tier_three_requests {
        int id PK
        string org_name
        string contact_email
    }
    pitchers {
        int id PK
        int school_id FK
        string name
        string trackman_id
    }
    outings {
        int id PK
        int pitcher_id FK
        string content_hash "same key as the game archive"
        string date
        string opponent
        bool is_home
        int pitch_count
        float lo_obp "lead-off splits"
        float two_out_eff_percentage "two-out splits"
    }
    pitch_types {
        int id PK
        string name
        string abbreviation
    }
    outing_pitch_stats {
        int id PK
        int pitcher_id FK
        int outing_id FK
        int pitch_type_id FK
        float count
        float strike_count
        float sw_miss_count
        float low_quartile_speed
        float median_speed
        float high_quartile_speed
    }
```
