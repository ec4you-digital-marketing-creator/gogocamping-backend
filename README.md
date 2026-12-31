# gogocamping-backend

The Django backend of the GOGO Camping website: rental and bookings, events, leads, blogs, gallery, testimonials, and the team's admin.

## Run on your computer

```bash
python -m venv venv
venv/Scripts/pip install -r requirements.txt
cp .env.example .env
venv/Scripts/python manage.py migrate
venv/Scripts/python manage.py runserver 8000
```

Admin: http://127.0.0.1:8000/admin/ (first login: `manage.py createsuperuser`). Tests: `manage.py test`.

## Deploy

Every push to `main` runs the tests and starts the new version on the VPS (`.github/workflows/deploy.yml`, `deploy/activate.sh`).

- Repository secrets: `VPS_HOST`, `VPS_USERNAME`, `VPS_PORT`, `VPS_SSH_KEY`, `PROJECT_PATH`
- Repository variables (optional): `APP_PORT` (8002), `APP_HOST` (core.gogocamping.in), `WEBSITE_URL` (http://staging.gogocamping.in)

On the VPS the site uses MySQL 8.4+ or MariaDB 10.11+ (on your computer SQLite, when `.env` has no `DB_NAME`).
`PROJECT_PATH/.env` holds the MySQL login (see `.env.example`), `PROJECT_PATH/shared/` the photos and the secret key. They are never on GitHub and a deploy never replaces them.
Cron starts the backend again when it stopped (`shared/run.sh`, log in `shared/gunicorn.log`).
Before each deploy the data is copied to `shared/backups/`. When `shared/data.json` exists, it is loaded once into a new, empty database.
