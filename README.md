# Everleaf

Small steps. Lasting growth.

A personal study planner for the master's entrance exam, built with Django Templates, PostgreSQL and locally compiled Tailwind CSS. All browsers visiting the same installation share one workspace. Dates use Asia/Tehran.

## Run with Docker

From this folder, run `docker compose up -d --build` and open http://127.0.0.1:8001. Compose starts PostgreSQL 16, waits for it to be ready and runs Django migrations before starting the local development server. The first run creates the 12 subjects and three starter tasks.

Use `docker compose down` to stop the stack. Study records persist in the named PostgreSQL volume. Run `docker compose exec web python manage.py test` to test the app against a temporary PostgreSQL database.

To change the browser port, set `WEB_PORT` in a project-root `.env` file. You can also set `POSTGRES_DB`, `POSTGRES_USER` and `POSTGRES_PASSWORD` there before the first start. PostgreSQL uses those values when it initializes the volume. The database is accessible only within the Compose network.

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
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py runserver
```

Open http://127.0.0.1:8000. The native installation stores records in the configured PostgreSQL database. The old `study.sqlite3` file is unused.

The dashboard supports dated tasks and a persistent subject timer. Subjects shows exam weights, question counts and tracked time. Video library accepts the number of lessons and their individual lengths in whole minutes, then totals the time per subject and across the library.

Run `.\.venv\Scripts\python manage.py test` to check the main workflows. Compiled styles are included. After changing CSS or Tailwind classes, run `npm ci` and `npm run build`.

