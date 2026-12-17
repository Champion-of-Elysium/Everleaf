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

Check **Add to courses** beside an item row to create or reuse a course with that name and link the row's items to it. Leave it unchecked to keep the items only in the library. Inside a package, select an item tab and choose **Edit item** to change its name, quantity, and course link together. Renaming a linked item also renames its course. Unchecking the option removes the group's course links without deleting the course. Increasing quantity adds entries; reducing it removes the last entries and their saved data. Individual numbered entries retain their metadata editor without a course checkbox. **Edit package** remains available on the library list.

The dashboard's **Library progress** overview shows overall and progressed durations in **HH:MM:SS**, with expandable package totals and their courses, chapters or items. Progressed duration sums completed items with a saved duration. The course table shows the same totals for linked materials, alongside time recorded with the study timer. Package containers are not counted again, and marking a package itself complete does not change its individual items' progress.

Each course has one summary row. Choose **Expand** for its completed items and completion dates, focus sessions with their dates and durations, and tasks with scheduled dates and status. Stopping the focus timer saves the session; study time sums the course's sessions, including elapsed time from a running session, plus the adjusted durations of dated completed items. Completion dates are recorded for newly completed items. For older completions, use **+** beside the missing date to choose and save a completion date. Unchecking an item clears its completion date and study-time contribution. Completed-item titles display their original saved text. Use the three-dot control on the library list to edit a package.

Choose **Add group** inside a package section, name it, and select its items. Grouping preserves the original item order. Adjacent members share a group card; separated members appear with a **Continued** header in their original places. New groups are only available for package items. **Edit group** lets you change its name, members, shared notes, and one private handwritten-notes upload up to 20 MB. Removing a group keeps its items. Existing item notes and uploads move into individual groups when migration 0011 runs; previously saved library groups remain accessible.

Check an item to save its completion and strike through its duration in a fainter color. When checking a video, enter its playback speed (0.25×–4×): a 60-minute video at 2× adds 30 minutes to **Study time today** and its course's study time. The prompt previews the added time; canceling leaves the item unchecked. Durations are divided by speed and rounded to the nearest second, attributed to the completion day in Asia/Tehran. Other material types use their full duration, and package containers contribute no time. Existing completions default to 1×; items without a completion date or duration contribute no study time until those are supplied. The **⋮** editor lets you correct duration and, for completed videos, playback speed; corrections update the original day's contribution. **Video time by item** and **Library progress** continue to display content durations. The dashboard's **Library progress** also shows completed content duration for today, the last 7 days, and the last 30 days.

Inside a package, choose a course or section tab. Each tab displays all its checkboxes on one page, numbered from 1 in an aligned grid. Enter durations as hours, minutes and seconds; optional duration tags use **HH:MM:SS**. Numbers are plain text; the **⋮** control opens the item's metadata. The content type appears beside **Package contents**.

Run `.\.venv\Scripts\python manage.py test` to check the main workflows. Compiled styles are included. After changing CSS or Tailwind classes, run `npm ci` and `npm run build`.

For just the group and duration changes, run `python manage.py test planner.test_library_groups` and `node --test --test-name-pattern="video progress" tests/library_completion.test.cjs`. The focused browser check is `python tests/browser_library_groups.py` (requires Playwright and Microsoft Edge).

Run `npm run test:js` for browser-script regression tests, including the completion-date item ID. For the optional full Firefox workflow, install Playwright in the development environment (`python -m pip install playwright` and `python -m playwright install firefox`) and run `python tests/browser_workflows.py` with the usual Django database settings. It uses a separate test database and checks date saving, timers, tasks, package editing, and course totals.

