import csv
import html
import os
import secrets
import sqlite3
from datetime import date, datetime
from http import cookies
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

DB_PATH = os.environ.get('DB_PATH', 'handover.db')
HOST = os.environ.get('HOST', '0.0.0.0')
PORT = int(os.environ.get('PORT', '8000'))

ASSETS = [(1, 'Phone'), (2, 'Computer')]
SESSIONS = {}


def db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = db_connection()
    cur = conn.cursor()
    cur.executescript(
        '''
        CREATE TABLE IF NOT EXISTS employees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            department TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS assets (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            employee_id INTEGER NOT NULL,
            asset_id INTEGER NOT NULL,
            checked_by TEXT,
            checked_date TEXT,
            is_checked INTEGER NOT NULL DEFAULT 0,
            UNIQUE(employee_id, asset_id),
            FOREIGN KEY(employee_id) REFERENCES employees(id),
            FOREIGN KEY(asset_id) REFERENCES assets(id)
        );

        CREATE TABLE IF NOT EXISTS history_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            employee_id INTEGER NOT NULL,
            asset_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            checked_by TEXT NOT NULL,
            checked_date TEXT NOT NULL,
            FOREIGN KEY(employee_id) REFERENCES employees(id),
            FOREIGN KEY(asset_id) REFERENCES assets(id)
        );
        '''
    )

    for asset_id, name in ASSETS:
        cur.execute('INSERT OR IGNORE INTO assets (id, name) VALUES (?, ?)', (asset_id, name))

    if cur.execute('SELECT COUNT(*) AS c FROM employees').fetchone()['c'] == 0:
        sample = [
            ('Ahmet Yılmaz', 'Operations'),
            ('Zeynep Kaya', 'Finance'),
            ('Mehmet Demir', 'Engineering'),
        ]
        cur.executemany('INSERT INTO employees (name, department) VALUES (?, ?)', sample)

    employee_ids = [row['id'] for row in cur.execute('SELECT id FROM employees').fetchall()]
    for employee_id in employee_ids:
        for asset_id, _ in ASSETS:
            cur.execute(
                'INSERT OR IGNORE INTO assignments (employee_id, asset_id, is_checked) VALUES (?, ?, 0)',
                (employee_id, asset_id),
            )

    conn.commit()
    conn.close()


def parse_cookies(environ):
    cookie_header = environ.get('HTTP_COOKIE', '')
    jar = cookies.SimpleCookie()
    jar.load(cookie_header)
    return jar


def get_current_user(environ):
    jar = parse_cookies(environ)
    session_id = jar.get('session_id')
    if not session_id:
        return None
    return SESSIONS.get(session_id.value)


def render_page(title, content, current_user=None):
    nav_user = f'<span class="badge">IT Staff: {html.escape(current_user)}</span>' if current_user else ''
    return f'''<!doctype html>
<html>
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>{html.escape(title)}</title>
  <style>
    body {{font-family: Arial, sans-serif; margin: 0; background: #f4f6f9;}}
    .nav {{display: flex; gap: 12px; align-items: center; background: #1e3a8a; color: #fff; padding: 12px 18px; flex-wrap: wrap;}}
    .nav a {{color: #fff; text-decoration: none; font-weight: 600;}}
    .container {{max-width: 1150px; margin: 22px auto; padding: 0 16px;}}
    .card {{background: #fff; border-radius: 8px; padding: 18px; box-shadow: 0 1px 5px rgba(0,0,0,.12); overflow-x: auto;}}
    table {{border-collapse: collapse; width: 100%; min-width: 950px;}}
    th, td {{border: 1px solid #d7dce2; padding: 10px; text-align: left;}}
    th {{background: #eef2ff;}}
    input[type=text] {{padding: 8px; border: 1px solid #c7ced9; border-radius: 6px; width: 280px; max-width: 100%;}}
    .btn {{border: 0; border-radius: 6px; padding: 8px 12px; cursor: pointer; font-weight: 600;}}
    .btn-primary {{background: #2563eb; color: #fff;}}
    .btn-muted {{background: #64748b; color: #fff;}}
    .badge {{background: #dcfce7; color: #166534; border-radius: 999px; padding: 6px 10px; font-size: 13px; font-weight: 700;}}
    .muted {{color: #64748b; font-size: 13px;}}
    .inline {{display: inline-block; margin-right: 6px;}}
  </style>
</head>
<body>
  <div class="nav">
    <a href="/">Dashboard</a>
    <a href="/history">Asset History</a>
    <a href="/admin">Admin</a>
    <a href="/export">Export CSV</a>
    {nav_user}
  </div>
  <div class="container">
    {content}
  </div>
</body>
</html>
'''.encode('utf-8')


def redirect(start_response, location):
    start_response('302 Found', [('Location', location)])
    return [b'']


def not_found(start_response):
    start_response('404 Not Found', [('Content-Type', 'text/plain; charset=utf-8')])
    return [b'Not Found']


def read_body(environ):
    size = int(environ.get('CONTENT_LENGTH') or 0)
    return environ['wsgi.input'].read(size).decode('utf-8')


def login_page(start_response):
    content = '''
    <div class="card" style="max-width:520px; margin:auto;">
      <h2>IT Staff Login</h2>
      <p class="muted">Enter your name. It will automatically be used as <strong>Checked By</strong>.</p>
      <form method="post" action="/set-user">
        <input type="text" name="staff_name" placeholder="e.g. Kenan" required />
        <button class="btn btn-primary" type="submit">Enter System</button>
      </form>
    </div>
    '''
    body = render_page('IT Asset Tracker - Login', content)
    start_response('200 OK', [('Content-Type', 'text/html; charset=utf-8')])
    return [body]


def dashboard_page(environ, start_response, current_user):
    params = parse_qs(environ.get('QUERY_STRING', ''))
    keyword = params.get('q', [''])[0].strip()

    conn = db_connection()
    cur = conn.cursor()
    if keyword:
        employees = cur.execute(
            'SELECT id, name, department FROM employees WHERE name LIKE ? OR department LIKE ? ORDER BY name',
            (f'%{keyword}%', f'%{keyword}%'),
        ).fetchall()
    else:
        employees = cur.execute('SELECT id, name, department FROM employees ORDER BY name').fetchall()

    table_rows = []
    for emp in employees:
        records = cur.execute(
            '''
            SELECT a.asset_id, a.is_checked, a.checked_by, a.checked_date, s.name AS asset_name
            FROM assignments a
            JOIN assets s ON s.id = a.asset_id
            WHERE a.employee_id = ?
            ORDER BY a.asset_id
            ''',
            (emp['id'],),
        ).fetchall()
        by_asset = {r['asset_id']: r for r in records}

        def check_cell(asset_id):
            item = by_asset.get(asset_id)
            checked = 'checked' if item and item['is_checked'] else ''
            date_val = item['checked_date'] or '-'
            by_val = item['checked_by'] or '-'
            return f'''
                <td>
                    <form method="post" action="/toggle" class="inline">
                        <input type="hidden" name="employee_id" value="{emp['id']}" />
                        <input type="hidden" name="asset_id" value="{asset_id}" />
                        <input type="hidden" name="next_value" value="{'0' if checked else '1'}" />
                        <input type="checkbox" onChange="this.form.submit()" {checked} />
                    </form>
                </td>
                <td>{html.escape(date_val)}</td>
                <td>{html.escape(by_val)}</td>
            '''

        row = f'''
            <tr>
                <td>{html.escape(emp['name'])}</td>
                <td>{html.escape(emp['department'])}</td>
                {check_cell(1)}
                {check_cell(2)}
            </tr>
        '''
        table_rows.append(row)

    conn.close()

    content = f'''
      <div class="card">
        <h2>Employee Asset Handover Dashboard</h2>
        <p class="muted">Check devices to store date and IT staff automatically.</p>
        <form method="get" action="/" style="margin:12px 0;">
          <input type="text" name="q" value="{html.escape(keyword)}" placeholder="Search employee or department" />
          <button class="btn btn-muted" type="submit">Search</button>
        </form>
        <table>
          <thead>
            <tr>
              <th>Employee Name</th>
              <th>Department</th>
              <th>Phone</th>
              <th>Phone Date</th>
              <th>Phone Checked By</th>
              <th>Computer</th>
              <th>Computer Date</th>
              <th>Computer Checked By</th>
            </tr>
          </thead>
          <tbody>
            {''.join(table_rows) if table_rows else '<tr><td colspan="8">No employees found.</td></tr>'}
          </tbody>
        </table>
      </div>
    '''
    body = render_page('IT Asset Tracker', content, current_user)
    start_response('200 OK', [('Content-Type', 'text/html; charset=utf-8')])
    return [body]


def handle_set_user(environ, start_response):
    form = parse_qs(read_body(environ))
    staff_name = form.get('staff_name', [''])[0].strip()
    if not staff_name:
        return redirect(start_response, '/')

    sid = secrets.token_hex(16)
    SESSIONS[sid] = staff_name
    headers = [('Location', '/'), ('Set-Cookie', f'session_id={sid}; HttpOnly; Path=/; SameSite=Lax')]
    start_response('302 Found', headers)
    return [b'']


def handle_toggle(environ, start_response, current_user):
    if not current_user:
        return redirect(start_response, '/')

    form = parse_qs(read_body(environ))
    employee_id = int(form.get('employee_id', ['0'])[0])
    asset_id = int(form.get('asset_id', ['0'])[0])
    next_value = int(form.get('next_value', ['0'])[0])
    today = date.today().isoformat()

    conn = db_connection()
    cur = conn.cursor()
    if next_value == 1:
        cur.execute(
            '''
            UPDATE assignments
            SET is_checked = 1, checked_by = ?, checked_date = ?
            WHERE employee_id = ? AND asset_id = ?
            ''',
            (current_user, today, employee_id, asset_id),
        )
        action = 'checked'
    else:
        cur.execute(
            '''
            UPDATE assignments
            SET is_checked = 0, checked_by = ?, checked_date = ?
            WHERE employee_id = ? AND asset_id = ?
            ''',
            (current_user, today, employee_id, asset_id),
        )
        action = 'unchecked'

    cur.execute(
        '''
        INSERT INTO history_logs (employee_id, asset_id, action, checked_by, checked_date)
        VALUES (?, ?, ?, ?, ?)
        ''',
        (employee_id, asset_id, action, current_user, datetime.utcnow().isoformat(timespec='seconds')),
    )
    conn.commit()
    conn.close()

    return redirect(start_response, '/')


def history_page(start_response, current_user):
    conn = db_connection()
    rows = conn.execute(
        '''
        SELECT h.checked_date, h.action, h.checked_by, e.name AS employee_name, a.name AS asset_name
        FROM history_logs h
        JOIN employees e ON e.id = h.employee_id
        JOIN assets a ON a.id = h.asset_id
        ORDER BY h.id DESC
        LIMIT 200
        '''
    ).fetchall()
    conn.close()

    items = ''.join(
        f"<tr><td>{html.escape(r['checked_date'])}</td><td>{html.escape(r['employee_name'])}</td>"
        f"<td>{html.escape(r['asset_name'])}</td><td>{html.escape(r['action'])}</td><td>{html.escape(r['checked_by'])}</td></tr>"
        for r in rows
    )
    content = f'''
      <div class="card">
        <h2>Asset History Log</h2>
        <table>
          <thead><tr><th>Date</th><th>Employee</th><th>Asset</th><th>Action</th><th>Performed By</th></tr></thead>
          <tbody>{items or '<tr><td colspan="5">No history yet.</td></tr>'}</tbody>
        </table>
      </div>
    '''
    body = render_page('History', content, current_user)
    start_response('200 OK', [('Content-Type', 'text/html; charset=utf-8')])
    return [body]


def admin_page(start_response, current_user):
    content = '''
      <div class="card" style="max-width: 620px;">
        <h2>Add Employee</h2>
        <form method="post" action="/admin/add">
          <p><input type="text" name="name" placeholder="Employee name" required /></p>
          <p><input type="text" name="department" placeholder="Department" required /></p>
          <button class="btn btn-primary" type="submit">Add Employee</button>
        </form>
      </div>
    '''
    body = render_page('Admin', content, current_user)
    start_response('200 OK', [('Content-Type', 'text/html; charset=utf-8')])
    return [body]


def handle_admin_add(environ, start_response, current_user):
    if not current_user:
        return redirect(start_response, '/')

    form = parse_qs(read_body(environ))
    name = form.get('name', [''])[0].strip()
    department = form.get('department', [''])[0].strip()
    if not name or not department:
        return redirect(start_response, '/admin')

    conn = db_connection()
    cur = conn.cursor()
    cur.execute('INSERT INTO employees (name, department) VALUES (?, ?)', (name, department))
    employee_id = cur.lastrowid
    for asset_id, _ in ASSETS:
        cur.execute(
            'INSERT INTO assignments (employee_id, asset_id, is_checked) VALUES (?, ?, 0)',
            (employee_id, asset_id),
        )
    cur.execute(
        '''
        INSERT INTO history_logs (employee_id, asset_id, action, checked_by, checked_date)
        VALUES (?, ?, ?, ?, ?)
        ''',
        (employee_id, 1, 'employee_created', current_user, datetime.utcnow().isoformat(timespec='seconds')),
    )
    conn.commit()
    conn.close()
    return redirect(start_response, '/')


def export_csv(start_response, current_user):
    conn = db_connection()
    rows = conn.execute(
        '''
        SELECT e.name AS employee_name,
               e.department,
               p.is_checked AS phone_checked,
               p.checked_date AS phone_date,
               p.checked_by AS phone_by,
               c.is_checked AS computer_checked,
               c.checked_date AS computer_date,
               c.checked_by AS computer_by
        FROM employees e
        LEFT JOIN assignments p ON p.employee_id = e.id AND p.asset_id = 1
        LEFT JOIN assignments c ON c.employee_id = e.id AND c.asset_id = 2
        ORDER BY e.name
        '''
    ).fetchall()
    conn.close()

    output = []
    headers = [
        'Employee Name', 'Department', 'Phone', 'Phone Date', 'Phone Checked By',
        'Computer', 'Computer Date', 'Computer Checked By',
    ]
    output.append(headers)

    for row in rows:
        output.append([
            row['employee_name'],
            row['department'],
            'Yes' if row['phone_checked'] else 'No',
            row['phone_date'] or '',
            row['phone_by'] or '',
            'Yes' if row['computer_checked'] else 'No',
            row['computer_date'] or '',
            row['computer_by'] or '',
        ])

    from io import StringIO
    sio = StringIO()
    writer = csv.writer(sio)
    writer.writerows(output)
    data = sio.getvalue().encode('utf-8')

    start_response(
        '200 OK',
        [
            ('Content-Type', 'text/csv; charset=utf-8'),
            ('Content-Disposition', 'attachment; filename="asset_handover_export.csv"'),
        ],
    )
    return [data]


def app(environ, start_response):
    path = environ.get('PATH_INFO', '/')
    method = environ.get('REQUEST_METHOD', 'GET')
    current_user = get_current_user(environ)

    if path == '/' and method == 'GET':
        if not current_user:
            return login_page(start_response)
        return dashboard_page(environ, start_response, current_user)
    if path == '/set-user' and method == 'POST':
        return handle_set_user(environ, start_response)
    if path == '/toggle' and method == 'POST':
        return handle_toggle(environ, start_response, current_user)
    if path == '/history' and method == 'GET':
        if not current_user:
            return redirect(start_response, '/')
        return history_page(start_response, current_user)
    if path == '/admin' and method == 'GET':
        if not current_user:
            return redirect(start_response, '/')
        return admin_page(start_response, current_user)
    if path == '/admin/add' and method == 'POST':
        return handle_admin_add(environ, start_response, current_user)
    if path == '/export' and method == 'GET':
        if not current_user:
            return redirect(start_response, '/')
        return export_csv(start_response, current_user)

    return not_found(start_response)


if __name__ == '__main__':
    init_db()
    print(f'Running on http://{HOST}:{PORT}')
    with make_server(HOST, PORT, app) as server:
        server.serve_forever()
