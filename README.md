# Everleaf

Small steps. Lasting growth.

Everleaf is a personal study planner built with Django Templates, PostgreSQL and locally compiled Tailwind CSS. Each account has its own goals, courses, tasks, timers and library. Dates use Asia/Tehran, with the Shamsi calendar in Farsi.

## Run with Docker

From this folder, run `docker compose up -d --build` and open http://127.0.0.1:8000. Compose starts PostgreSQL 16, waits for it to be ready and runs Django migrations before starting the local development server.

Choose **Create an account**, set a username and password, then enter your reason for studying, a goal and at least one course. Open **Edit plan** on the dashboard to update your goals or manage your courses. You can remove a course while it has no tasks, library items or sessions.

Everleaf translates saved study text between English and Farsi locally. The first build downloads about 242 MB of [Argos models](https://data.argosopentech.com/argospm/v1/) and verifies each archive. The app keeps the original text for editing and uses it if translation is unavailable. After installation, translations run offline.

Use `docker compose down` to stop the stack. Study records persist in the PostgreSQL volume and uploaded files in the handouts volume. Run `docker compose exec web python manage.py test` to test the app against a temporary PostgreSQL database.

You can set `POSTGRES_DB`, `POSTGRES_USER` and `POSTGRES_PASSWORD` in a project-root `.env` file before the first start. PostgreSQL uses those values when it initializes the volume. The database is accessible only within the Compose network.

## Run locally on Windows

For a native installation, create a PostgreSQL database and a role that owns it. Set the following PowerShell environment variables to match your local server, then install and start Django.

```powershell
$env:POSTGRES_DB = "study_grove"
$env:POSTGRES_USER = "study_grove"
$env:POSTGRES_PASSWORD = "your-local-password"
$env:POSTGRES_HOST = "127.0.0.1"
$env:POSTGRES_PORT = "5432"
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python translation_models/install.py
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py runserver
```

Open http://127.0.0.1:8000. The native installation stores records in the configured PostgreSQL database. The old `study.sqlite3` file is unused.

## Library

Choose **Single** or **Package** and enter a title. For packages, use **Add item** to list courses, chapters or individual items. A quantity above one creates a named section of numbered entries. You can add more rows later, up to 10,000 items per package.

Check an item to save its completion. Use its **⋮** control to edit its duration or page count, notes and one private handout up to 20 MB. Bundled items keep their existing title and course/section when metadata is edited. Package information contains only **Title** and **Notes**. Standalone materials also allow editing their title and choosing a course or custom section name.

Inside a package, choose a course or section tab. Each tab displays all its checkboxes on one page, numbered from 1 in an aligned grid. Enter durations as hours, minutes and seconds; optional duration tags use **HH:MM:SS**. Numbers are plain text; the **⋮** control opens the item's metadata. The content type appears beside **Package contents**.

Run `.\.venv\Scripts\python manage.py test` to check the main workflows. Compiled styles are included. After changing CSS or Tailwind classes, run `npm ci` and `npm run build`.

