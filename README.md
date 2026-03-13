# IT Asset Handover Tracking App

Simple internal web app for IT teams to track asset handovers (Phone/Computer) per employee.

## Features

- IT staff identity captured on login and auto-used as `Checked By`
- Employee dashboard with checkbox columns for Phone and Computer
- Checkbox action auto-saves current date and performer name
- SQLite database with `employees`, `assets`, `assignments`, and `history_logs`
- Search employees by name/department
- CSV export for Excel-compatible reporting
- Admin page to add employees
- History page for audit trail

## Run locally

```bash
python app.py
```

Then open: `http://localhost:8000`

## Database

A local SQLite file `handover.db` is created automatically on first run.

## Deployment notes

- Set `HOST`, `PORT`, and `DB_PATH` environment variables as needed.
- For production, run behind a reverse proxy (Nginx/IIS/Apache).
