**Running**

This application builds from main and runs at

https://adaptive-deadline-planner.onrender.com

**Setup**

Use Python 3.11. Create a virtual environment:

```sh
python -m venv .venv
```

Activate it with `.venv\Scripts\activate` in Windows Command Prompt or
`source .venv/bin/activate` on macOS or Linux. Then install the requirements:

```sh
python -m pip install -r requirements.txt
```

Copy `.env.example` to a local file named `.env` and fill in your Supabase
project credentials:

```dotenv
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your-anon-key
SECRET_KEY=replace-with-a-random-secret
DATABASE_URL=postgresql://postgres.PROJECT_REF:PASSWORD@POOLER_HOST:5432/postgres?sslmode=require
APP_TIMEZONE=America/New_York
```

Use the session pooler connection string from Supabase's Connect dialog for
`DATABASE_URL`. Keep `.env` and the database password out of Git.

For a new Supabase project, run these files once, in order, in its SQL Editor:

1. `sql/001_tasks.sql`
2. `sql/002_availability.sql`
3. `sql/003_work_date.sql`

For an existing database, run only files that have not already been applied.
The scripts use the `auth.users` table and roles supplied by Supabase.

Start the local website:

```sh
python -m flask --app wsgi run
```

Open http://127.0.0.1:5000. The app uses Supabase for login and data storage.

**Testing**

To manually run the tests:

```sh
python -m pytest
```

Tests run automatically after you create a PR. They use a fake authentication
client, so they do not need real Supabase credentials.

Database tests require `TEST_DATABASE_URL` to point to a separate PostgreSQL
test server. The test user needs permission to create databases and roles.
The tests create a temporary database, apply all three SQL files and remove
the database when finished. Do not use the live database for tests.

**Coverage**

GitHub Actions runs pytest with coverage for the Python code in `app`. Download
`coverage-report` from a successful run, extract it, and open `index.html`.

To run it locally:

```sh
python -m coverage run -m pytest
python -m coverage report -m
python -m coverage html
```

Open `htmlcov/index.html` for the full report. Database tests are skipped locally
unless `TEST_DATABASE_URL` is set. GitHub Actions supplies PostgreSQL for them.
