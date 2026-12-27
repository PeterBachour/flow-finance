import calendar
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .db import connection
from .startup import initialize
from .v7_operations import router as operations
from .v7_transfers import router as transfers
from .finance import budget_status, goal_summary, month_key
from .forecast import PlannedEvent, build_forecast
from .safe_to_spend_explanation import build_safe_to_spend_explanation
from .security import protect
from fastapi.responses import HTMLResponse
from .update_routes import router as update_router
from .version import VERSION
from .workspace_routes import router as workspace_router

STATIC = Path(__file__).parent / 'static'
VALID_CERTAINTY = {'confirmed', 'expected', 'estimated'}
VALID_BUDGET_MODES = {'reserved', 'limit', 'tracking_only'}


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: str = 'checking'
    current_balance_cents: int = 0
    currency: str = 'EUR'


class TransactionIn(BaseModel):
    account_id: int
    booking_date: date
    amount_cents: int
    label: str = Field(min_length=1, max_length=180)
    category: str | None = None
    transaction_type: str = 'expense'
    is_internal_transfer: bool = False


class PlannedIn(BaseModel):
    account_id: int
    due_date: date
    amount_cents: int
    label: str = Field(min_length=1, max_length=180)
    kind: str = 'commitment'
    certainty: str = 'confirmed'


class ReserveIn(BaseModel):
    safety_reserve_cents: int = Field(ge=0)


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    group_name: str = 'life'
    budget_mode: str = 'limit'


class RuleIn(BaseModel):
    pattern: str = Field(min_length=1, max_length=120)
    category: str
    transaction_type: str | None = None
    priority: int = 100


class RecurringIn(BaseModel):
    account_id: int
    label: str = Field(min_length=1, max_length=180)
    amount_cents: int
    day_of_month: int = Field(ge=1, le=31)
    category: str | None = None
    kind: str = 'commitment'
    certainty: str = 'expected'
    tolerance_cents: int = Field(default=0, ge=0)
    frequency: str = 'monthly'
    next_occurrence: date | None = None


class RecurringUpdate(BaseModel):
    account_id: int | None = None
    label: str | None = Field(default=None, min_length=1, max_length=180)
    amount_cents: int | None = None
    day_of_month: int | None = Field(default=None, ge=1, le=31)
    category: str | None = None
    kind: str | None = None
    certainty: str | None = None
    tolerance_cents: int | None = Field(default=None, ge=0)
    frequency: str | None = None
    next_occurrence: date | None = None
    is_active: bool | None = None


class BudgetLineIn(BaseModel):
    category: str
    planned_cents: int = Field(ge=0)
    mode: str = 'limit'


class GoalIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    target_cents: int = Field(gt=0)
    target_date: date | None = None
    priority: int = 100


class AllocationIn(BaseModel):
    account_id: int | None = None
    amount_cents: int = Field(gt=0)
    allocated_on: date
    note: str | None = Field(default=None, max_length=180)


class SimulationIn(BaseModel):
    amount_cents: int
    due_date: date
    label: str = 'Simulation'


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize()
    yield


app = FastAPI(title='Flow Finance', version=VERSION, lifespan=lifespan)
app.middleware('http')(protect)
app.mount('/static', StaticFiles(directory=STATIC), name='static')
app.include_router(workspace_router)
app.include_router(update_router)
app.include_router(operations)
app.include_router(transfers)


@app.get('/')
@app.get('/v7/')
def home():
    page = (STATIC / 'v7-lab.html').read_text(encoding='utf-8')
    return HTMLResponse(page.replace('data-lab="true"', 'data-lab="false"')
                        .replace('Flow V7 · Lab', 'Flow Finance')
                        .replace('Laboratoire sur copie indépendante. Aucun déploiement.', f'Flow Finance · {VERSION}')
                        .replace('/v7/manifest.webmanifest', '/manifest.webmanifest')
                        .replace('href="/"', 'href="/legacy/"')
                        .replace('Copie locale uniquement.', 'Import dans la base active.')
                        .replace('sur la copie', 'dans Flow')
                        .replace('/static/v7-lab.js', f'/static/v7-lab.js?v={VERSION}'))


@app.get('/legacy/')
def index():
    return FileResponse(STATIC / 'index.html')


@app.get('/manifest.webmanifest')
def manifest():
    return FileResponse(STATIC / 'manifest.webmanifest', media_type='application/manifest+json')


@app.get('/sw.js')
def service_worker():
    return FileResponse(STATIC / 'sw.js', media_type='application/javascript')


@app.get('/api/health')
def health():
    return {'status': 'ok', 'version': VERSION}


@app.get('/api/accounts')
def list_accounts():
    with connection() as conn:
        rows = conn.execute('SELECT * FROM accounts WHERE is_active=1 ORDER BY id').fetchall()
    return [dict(r) for r in rows]


@app.post('/api/accounts', status_code=201)
def create_account(payload: AccountIn):
    with connection() as conn:
        cur = conn.execute('INSERT INTO accounts(name,kind,current_balance_cents,currency) VALUES(?,?,?,?)', (payload.name,payload.kind,payload.current_balance_cents,payload.currency))
        row = conn.execute('SELECT * FROM accounts WHERE id=?', (cur.lastrowid,)).fetchone()
    return dict(row)


@app.get('/api/categories')
def list_categories():
    with connection() as conn:
        rows = conn.execute('SELECT * FROM categories WHERE is_active=1 ORDER BY group_name,name').fetchall()
    return [dict(r) for r in rows]


@app.post('/api/categories', status_code=201)
def create_category(payload: CategoryIn):
    if payload.budget_mode not in VALID_BUDGET_MODES:
        raise HTTPException(400, 'Invalid budget mode')
    try:
        with connection() as conn:
            cur = conn.execute('INSERT INTO categories(name,group_name,budget_mode) VALUES(?,?,?)', (payload.name,payload.group_name,payload.budget_mode))
            row = conn.execute('SELECT * FROM categories WHERE id=?', (cur.lastrowid,)).fetchone()
        return dict(row)
    except Exception as exc:
        if 'UNIQUE' in str(exc):
            raise HTTPException(409, 'Category already exists') from exc
        raise


@app.get('/api/rules')
def list_rules():
    with connection() as conn:
        rows = conn.execute('SELECT * FROM categorization_rules WHERE is_active=1 ORDER BY priority,id').fetchall()
    return [dict(r) for r in rows]


@app.post('/api/rules', status_code=201)
def create_rule(payload: RuleIn):
    with connection() as conn:
        cur = conn.execute('INSERT INTO categorization_rules(pattern,category,transaction_type,priority) VALUES(?,?,?,?)', (payload.pattern.upper(),payload.category,payload.transaction_type,payload.priority))
        row = conn.execute('SELECT * FROM categorization_rules WHERE id=?', (cur.lastrowid,)).fetchone()
    return dict(row)


@app.get('/api/transactions')
def list_transactions(limit: int = 100):
    limit = min(max(limit, 1), 500)
    with connection() as conn:
        rows = conn.execute('SELECT t.*,a.name account_name FROM transactions t JOIN accounts a ON a.id=t.account_id ORDER BY booking_date DESC,t.id DESC LIMIT ?', (limit,)).fetchall()
    return [dict(r) for r in rows]


@app.post('/api/transactions', status_code=201)
def create_transaction(payload: TransactionIn):
    with connection() as conn:
        if not conn.execute('SELECT 1 FROM accounts WHERE id=?', (payload.account_id,)).fetchone():
            raise HTTPException(404, 'Account not found')
        category = payload.category
        transaction_type = payload.transaction_type
        if not category:
            rules = conn.execute('SELECT * FROM categorization_rules WHERE is_active=1 ORDER BY priority,id').fetchall()
            label = payload.label.upper()
            match = next((r for r in rules if r['pattern'] in label), None)
            if match:
                category = match['category']
                transaction_type = match['transaction_type'] or transaction_type
        cur = conn.execute('INSERT INTO transactions(account_id,booking_date,amount_cents,label,category,transaction_type,is_internal_transfer) VALUES(?,?,?,?,?,?,?)', (payload.account_id,payload.booking_date.isoformat(),payload.amount_cents,payload.label,category,transaction_type,int(payload.is_internal_transfer)))
        conn.execute('UPDATE accounts SET current_balance_cents=current_balance_cents+? WHERE id=?', (payload.amount_cents,payload.account_id))
        row = conn.execute('SELECT * FROM transactions WHERE id=?', (cur.lastrowid,)).fetchone()
    return dict(row)


@app.get('/api/planned')
def list_planned():
    with connection() as conn:
        rows = conn.execute("SELECT p.*,a.name account_name FROM planned_transactions p JOIN accounts a ON a.id=p.account_id WHERE status='planned' ORDER BY due_date,p.id").fetchall()
    return [dict(r) for r in rows]


@app.post('/api/planned', status_code=201)
def create_planned(payload: PlannedIn):
    if payload.certainty not in VALID_CERTAINTY:
        raise HTTPException(400, 'Invalid certainty')
    with connection() as conn:
        if not conn.execute('SELECT 1 FROM accounts WHERE id=?', (payload.account_id,)).fetchone():
            raise HTTPException(404, 'Account not found')
        cur = conn.execute('INSERT INTO planned_transactions(account_id,due_date,amount_cents,label,kind,certainty) VALUES(?,?,?,?,?,?)', (payload.account_id,payload.due_date.isoformat(),payload.amount_cents,payload.label,payload.kind,payload.certainty))
        row = conn.execute('SELECT * FROM planned_transactions WHERE id=?', (cur.lastrowid,)).fetchone()
    return dict(row)


@app.get('/api/recurring')
def list_recurring(include_inactive: bool = False):
    with connection() as conn:
        where = '' if include_inactive else 'WHERE r.is_active=1'
        rows = conn.execute(
            f'''SELECT r.*, a.name AS account_name
                FROM recurring_transactions r
                JOIN accounts a ON a.id=r.account_id
                {where}
                ORDER BY r.is_active DESC, r.day_of_month, r.id'''
        ).fetchall()
    return [dict(r) for r in rows]


def _normalize_recurring_label(value: str | None) -> str:
    return ' '.join((value or '').upper().split())


def _recurring_occurrences_for_month(row, month_start: date, month_end: date) -> list[date]:
    keys = set(row.keys())
    frequency = str(row['frequency'] if 'frequency' in keys else 'monthly').lower()
    if frequency not in {'weekly', 'monthly', 'quarterly', 'yearly'}:
        frequency = 'monthly'
    day = int(row['day_of_month'] or 1)
    explicit = None
    if 'next_occurrence' in keys and row['next_occurrence']:
        explicit = row['next_occurrence']
    elif 'next_expected_date' in keys and row['next_expected_date']:
        explicit = row['next_expected_date']

    if explicit:
        try:
            occurrence = date.fromisoformat(explicit)
        except ValueError:
            occurrence = month_start
    else:
        occurrence = date(
            month_start.year,
            month_start.month,
            min(day, calendar.monthrange(month_start.year, month_start.month)[1]),
        )

    guard = 0
    while occurrence > month_start and guard < 240:
        if frequency == 'weekly':
            previous = occurrence - timedelta(days=7)
        else:
            months = {'monthly': 1, 'quarterly': 3, 'yearly': 12}.get(frequency, 1)
            month_index = occurrence.year * 12 + occurrence.month - 1 - months
            year, month_zero = divmod(month_index, 12)
            month = month_zero + 1
            previous = date(
                year,
                month,
                min(day, calendar.monthrange(year, month)[1]),
            )
        if previous < month_start:
            break
        occurrence = previous
        guard += 1

    while occurrence < month_start and guard < 480:
        occurrence = _shift_recurring_date(occurrence, frequency, day)
        guard += 1

    dates: list[date] = []
    while occurrence <= month_end and guard < 720:
        dates.append(occurrence)
        occurrence = _shift_recurring_date(occurrence, frequency, day)
        guard += 1
    return dates


@app.get('/api/recurring/status')
def recurring_status(month: str):
    try:
        year, month_number = (int(part) for part in month.split('-', 1))
        month_start = date(year, month_number, 1)
    except (ValueError, TypeError):
        raise HTTPException(400, 'Invalid month, expected YYYY-MM')
    month_end = date(year, month_number, calendar.monthrange(year, month_number)[1])
    today = date.today()

    with connection() as conn:
        recurring_rows = conn.execute(
            "SELECT * FROM recurring_transactions WHERE is_active=1 AND amount_cents<0 ORDER BY id"
        ).fetchall()
        tx_rows = conn.execute(
            """SELECT *
               FROM transactions
               WHERE booking_date BETWEEN ? AND ?
                 AND amount_cents<0
                 AND COALESCE(is_internal_transfer,0)=0
                 AND COALESCE(status,'confirmed')='confirmed'
               ORDER BY booking_date,id""",
            (
                (month_start - timedelta(days=5)).isoformat(),
                (month_end + timedelta(days=5)).isoformat(),
            ),
        ).fetchall()

    used_transaction_ids: set[int] = set()
    items: list[dict] = []
    paid_cents = 0
    remaining_cents = 0
    overdue_cents = 0

    for row in recurring_rows:
        expected_amount = abs(int(row['amount_cents'] or 0))
        tolerance = max(int(row['tolerance_cents'] or 0), max(100, int(expected_amount * 0.10)))
        expected_label = _normalize_recurring_label(row['label'])
        for due in _recurring_occurrences_for_month(row, month_start, month_end):
            candidates = []
            for transaction in tx_rows:
                transaction_id = int(transaction['id'])
                if transaction_id in used_transaction_ids:
                    continue
                if int(transaction['account_id']) != int(row['account_id']):
                    continue
                tx_date = date.fromisoformat(transaction['booking_date'])
                date_gap = abs((tx_date - due).days)
                if date_gap > 5:
                    continue
                tx_amount = abs(int(transaction['amount_cents'] or 0))
                amount_gap = abs(tx_amount - expected_amount)
                if amount_gap > tolerance:
                    continue
                tx_keys = set(transaction.keys())
                tx_label = _normalize_recurring_label((transaction['user_label'] if 'user_label' in tx_keys else None) or transaction['label'])
                label_match = bool(expected_label and tx_label and (
                    expected_label in tx_label or tx_label in expected_label
                ))
                if not label_match:
                    continue
                candidates.append((date_gap, amount_gap, transaction))

            candidates.sort(key=lambda item: item[:2])
            # Equal candidates cannot identify a payment with enough confidence.
            ambiguous = len(candidates) > 1 and candidates[0][:2] == candidates[1][:2]
            match = candidates[0][2] if candidates and not ambiguous else None
            if match:
                used_transaction_ids.add(int(match['id']))
                status = 'paid'
                paid_cents += expected_amount
            elif due < today and month_start <= today:
                status = 'overdue'
                overdue_cents += expected_amount
                remaining_cents += expected_amount
            else:
                status = 'upcoming'
                remaining_cents += expected_amount

            items.append({
                'recurring_id': int(row['id']),
                'label': row['label'],
                'category': row['category'],
                'frequency': row['frequency'] if 'frequency' in row.keys() else 'monthly',
                'due_date': due.isoformat(),
                'amount_cents': int(row['amount_cents']),
                'status': status,
                'matched_transaction_id': int(match['id']) if match else None,
                'matched_booking_date': match['booking_date'] if match else None,
            })

    items.sort(key=lambda item: (item['due_date'], item['label']))
    return {
        'month': month,
        'summary': {
            'expected_cents': paid_cents + remaining_cents,
            'paid_cents': paid_cents,
            'remaining_cents': remaining_cents,
            'overdue_cents': overdue_cents,
            'expected_count': len(items),
            'paid_count': sum(1 for item in items if item['status'] == 'paid'),
            'remaining_count': sum(1 for item in items if item['status'] != 'paid'),
        },
        'items': items,
    }


@app.post('/api/recurring', status_code=201)
def create_recurring(payload: RecurringIn):
    if payload.certainty not in VALID_CERTAINTY:
        raise HTTPException(400, 'Invalid certainty')
    if payload.frequency not in {'weekly', 'monthly', 'quarterly', 'yearly'}:
        raise HTTPException(400, 'Invalid frequency')
    with connection() as conn:
        if not conn.execute('SELECT 1 FROM accounts WHERE id=?', (payload.account_id,)).fetchone():
            raise HTTPException(404, 'Account not found')
        cur = conn.execute(
            '''INSERT INTO recurring_transactions(
                   account_id,label,amount_cents,day_of_month,category,kind,certainty,
                   tolerance_cents,frequency,next_occurrence
               ) VALUES(?,?,?,?,?,?,?,?,?,?)''',
            (
                payload.account_id, payload.label, payload.amount_cents, payload.day_of_month,
                payload.category, payload.kind, payload.certainty, payload.tolerance_cents,
                payload.frequency, payload.next_occurrence.isoformat() if payload.next_occurrence else None,
            ),
        )
        row = conn.execute(
            'SELECT r.*,a.name account_name FROM recurring_transactions r JOIN accounts a ON a.id=r.account_id WHERE r.id=?',
            (cur.lastrowid,),
        ).fetchone()
    return dict(row)


@app.patch('/api/recurring/{recurring_id}')
def update_recurring(recurring_id: int, payload: RecurringUpdate):
    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(400, 'No changes supplied')
    if data.get('certainty') is not None and data['certainty'] not in VALID_CERTAINTY:
        raise HTTPException(400, 'Invalid certainty')
    if data.get('frequency') is not None and data['frequency'] not in {'weekly', 'monthly', 'quarterly', 'yearly'}:
        raise HTTPException(400, 'Invalid frequency')
    if isinstance(data.get('next_occurrence'), date):
        data['next_occurrence'] = data['next_occurrence'].isoformat()
    if 'is_active' in data:
        data['is_active'] = int(bool(data['is_active']))
    allowed = {
        'account_id','label','amount_cents','day_of_month','category','kind','certainty',
        'tolerance_cents','frequency','next_occurrence','is_active'
    }
    updates = {key: value for key, value in data.items() if key in allowed}
    with connection() as conn:
        if not conn.execute('SELECT 1 FROM recurring_transactions WHERE id=?', (recurring_id,)).fetchone():
            raise HTTPException(404, 'Recurring transaction not found')
        if updates.get('account_id') is not None and not conn.execute('SELECT 1 FROM accounts WHERE id=?', (updates['account_id'],)).fetchone():
            raise HTTPException(404, 'Account not found')
        assignments = ','.join(f'{key}=?' for key in updates)
        conn.execute(
            f'UPDATE recurring_transactions SET {assignments} WHERE id=?',
            (*updates.values(), recurring_id),
        )
        row = conn.execute(
            'SELECT r.*,a.name account_name FROM recurring_transactions r JOIN accounts a ON a.id=r.account_id WHERE r.id=?',
            (recurring_id,),
        ).fetchone()
    return dict(row)


@app.delete('/api/recurring/{recurring_id}', status_code=204)
def disable_recurring(recurring_id: int):
    with connection() as conn:
        cursor = conn.execute(
            'UPDATE recurring_transactions SET is_active=0 WHERE id=? AND is_active=1',
            (recurring_id,),
        )
        if cursor.rowcount == 0:
            raise HTTPException(404, 'Recurring transaction not found')


@app.put('/api/settings/reserve')
def set_reserve(payload: ReserveIn):
    with connection() as conn:
        conn.execute("INSERT INTO settings(key,value) VALUES('safety_reserve_cents',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(payload.safety_reserve_cents),))
    return payload


@app.get('/api/budgets/{month}')
def get_budget(month: str):
    with connection() as conn:
        budget = conn.execute('SELECT * FROM budgets WHERE month=?', (month,)).fetchone()
        if not budget:
            return {'month': month, 'status': 'draft', 'lines': []}
        rows = conn.execute('SELECT * FROM budget_lines WHERE budget_id=? ORDER BY category', (budget['id'],)).fetchall()
        result = []
        for row in rows:
            spent = conn.execute("SELECT COALESCE(SUM(-amount_cents),0) total FROM transactions WHERE substr(booking_date,1,7)=? AND category=? AND amount_cents<0 AND is_internal_transfer=0", (month,row['category'])).fetchone()['total']
            result.append({'category': row['category'], **budget_status(row['planned_cents'],spent,row['mode'])})
    return {'month': month, 'status': budget['status'], 'lines': result}


@app.post('/api/budgets/{month}/lines')
def upsert_budget_line(month: str, payload: BudgetLineIn):
    if payload.mode not in VALID_BUDGET_MODES:
        raise HTTPException(400, 'Invalid budget mode')
    with connection() as conn:
        conn.execute('INSERT INTO budgets(month) VALUES(?) ON CONFLICT(month) DO NOTHING', (month,))
        budget_id = conn.execute('SELECT id FROM budgets WHERE month=?', (month,)).fetchone()['id']
        conn.execute('INSERT INTO budget_lines(budget_id,category,planned_cents,mode) VALUES(?,?,?,?) ON CONFLICT(budget_id,category) DO UPDATE SET planned_cents=excluded.planned_cents,mode=excluded.mode', (budget_id,payload.category,payload.planned_cents,payload.mode))
    return get_budget(month)


@app.get('/api/goals')
def list_goals():
    today = date.today()
    with connection() as conn:
        goals = conn.execute('SELECT * FROM financial_goals WHERE is_active=1 ORDER BY priority,id').fetchall()
        result = []
        for row in goals:
            allocated = conn.execute('SELECT COALESCE(SUM(amount_cents),0) total FROM goal_allocations WHERE goal_id=?', (row['id'],)).fetchone()['total']
            result.append(goal_summary(dict(row), allocated, today))
    return result


@app.post('/api/goals', status_code=201)
def create_goal(payload: GoalIn):
    with connection() as conn:
        cur = conn.execute('INSERT INTO financial_goals(name,target_cents,target_date,priority) VALUES(?,?,?,?)', (payload.name,payload.target_cents,payload.target_date.isoformat() if payload.target_date else None,payload.priority))
        row = conn.execute('SELECT * FROM financial_goals WHERE id=?', (cur.lastrowid,)).fetchone()
    return goal_summary(dict(row), 0, date.today())


@app.post('/api/goals/{goal_id}/allocations', status_code=201)
def allocate_goal(goal_id: int, payload: AllocationIn):
    with connection() as conn:
        if not conn.execute('SELECT 1 FROM financial_goals WHERE id=?', (goal_id,)).fetchone():
            raise HTTPException(404, 'Goal not found')
        if payload.account_id and not conn.execute('SELECT 1 FROM accounts WHERE id=?', (payload.account_id,)).fetchone():
            raise HTTPException(404, 'Account not found')
        cur = conn.execute('INSERT INTO goal_allocations(goal_id,account_id,amount_cents,allocated_on,note) VALUES(?,?,?,?,?)', (goal_id,payload.account_id,payload.amount_cents,payload.allocated_on.isoformat(),payload.note))
        row = conn.execute('SELECT * FROM goal_allocations WHERE id=?', (cur.lastrowid,)).fetchone()
    return dict(row)


def _shift_recurring_date(current: date, frequency: str, day_of_month: int) -> date:
    frequency = (frequency or 'monthly').lower()
    if frequency == 'weekly':
        return current + timedelta(days=7)

    months = {'monthly': 1, 'quarterly': 3, 'yearly': 12}.get(frequency, 1)
    month_index = current.year * 12 + (current.month - 1) + months
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    day = min(max(1, int(day_of_month or current.day)), calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _first_recurring_date(today: date, day_of_month: int, frequency: str, explicit_date: str | None) -> date:
    if explicit_date:
        try:
            occurrence = date.fromisoformat(explicit_date)
        except ValueError:
            occurrence = today
    else:
        day = min(max(1, int(day_of_month or 1)), calendar.monthrange(today.year, today.month)[1])
        occurrence = date(today.year, today.month, day)

    while occurrence < today:
        occurrence = _shift_recurring_date(occurrence, frequency, day_of_month)
    return occurrence


def _recurring_forecast_events(conn, today: date) -> list[PlannedEvent]:
    horizon_end = (today.replace(day=28) + timedelta(days=35)).replace(day=1)
    horizon_end = horizon_end + timedelta(days=calendar.monthrange(horizon_end.year, horizon_end.month)[1] - 1)

    recurring_columns = {row[1] for row in conn.execute('PRAGMA table_info(recurring_transactions)').fetchall()}
    legacy_next = ', next_expected_date' if 'next_expected_date' in recurring_columns else ''
    rows = conn.execute(f"""
        SELECT label, amount_cents, day_of_month, certainty,
               frequency, next_occurrence, source_type{legacy_next}
        FROM recurring_transactions
        WHERE is_active=1 AND amount_cents<>0
        ORDER BY id
    """).fetchall()

    events: list[PlannedEvent] = []
    for row in rows:
        frequency = (row['frequency'] or 'monthly').lower()
        if frequency not in {'weekly', 'monthly', 'quarterly', 'yearly'}:
            frequency = 'monthly'
        explicit_date = row['next_occurrence']
        if not explicit_date and 'next_expected_date' in recurring_columns:
            explicit_date = row['next_expected_date']
        occurrence = _first_recurring_date(
            today,
            int(row['day_of_month'] or 1),
            frequency,
            explicit_date,
        )
        while occurrence <= horizon_end:
            events.append(PlannedEvent(
                due_date=occurrence,
                amount_cents=int(row['amount_cents']),
                label=row['label'],
                certainty=row['certainty'] or 'expected',
                kind='commitment' if int(row['amount_cents']) < 0 else 'structuring_income',
                source='recurring',
            ))
            occurrence = _shift_recurring_date(
                occurrence,
                frequency,
                int(row['day_of_month'] or occurrence.day),
            )

    salary = conn.execute("""
        SELECT amount_cents, booking_date, label
        FROM transactions
        WHERE amount_cents>0
          AND COALESCE(transaction_type,'')='income'
          AND category='Salaire'
          AND COALESCE(is_internal_transfer,0)=0
          AND COALESCE(status,'confirmed')='confirmed'
        ORDER BY booking_date DESC, id DESC
        LIMIT 6
    """).fetchall()
    has_recurring_income = any(event.amount_cents > 0 and event.source == 'recurring' for event in events)
    if salary and not has_recurring_income:
        month_end_salaries = [
            row for row in salary
            if date.fromisoformat(row['booking_date']).day >= 25
        ]
        reference_salary = max(
            month_end_salaries or salary,
            key=lambda row: date.fromisoformat(row['booking_date']).day,
        )
        salary_date = date.fromisoformat(reference_salary['booking_date'])
        salary_amount = round(
            sum(int(row['amount_cents']) for row in (month_end_salaries or salary))
            / len(month_end_salaries or salary)
        )
        next_salary = salary_date
        while next_salary <= today:
            next_salary = _shift_recurring_date(next_salary, 'monthly', salary_date.day)
        if next_salary <= horizon_end:
            events.append(PlannedEvent(
                due_date=next_salary,
                amount_cents=salary_amount,
                label=reference_salary['label'],
                certainty='expected',
                kind='structuring_income',
                source='historical_salary_pattern',
            ))
    return events


def dashboard_data(extra_events: list[PlannedEvent] | None = None) -> dict:
    today = date.today()
    with connection() as conn:
        accounts = conn.execute('SELECT * FROM accounts WHERE is_active=1 ORDER BY id').fetchall()
        opening = sum(r['current_balance_cents'] for r in accounts if r['kind'] in {'checking','cash'})
        reserve_row = conn.execute("SELECT value FROM settings WHERE key='safety_reserve_cents'").fetchone()
        reserve = int(reserve_row['value']) if reserve_row else 0
        rows = conn.execute("SELECT due_date,amount_cents,label,certainty FROM planned_transactions WHERE status='planned' AND due_date>=? ORDER BY due_date", (today.isoformat(),)).fetchall()
        events = [PlannedEvent(date.fromisoformat(r['due_date']),r['amount_cents'],r['label'],r['certainty']) for r in rows]
        events.extend(_recurring_forecast_events(conn, today))
        events.extend(extra_events or [])
        allocated = conn.execute('SELECT COALESCE(SUM(amount_cents),0) total FROM goal_allocations').fetchone()['total']
        forecast = build_forecast(
            today=today,
            opening_balance_cents=opening,
            events=events,
            safety_reserve_cents=reserve,
            allocated_cents=allocated,
        )
        mk = month_key(today)
        spent = conn.execute("SELECT COALESCE(SUM(-amount_cents),0) total FROM transactions WHERE substr(booking_date,1,7)=? AND amount_cents<0 AND is_internal_transfer=0", (mk,)).fetchone()['total']
        income = conn.execute("SELECT COALESCE(SUM(amount_cents),0) total FROM transactions WHERE substr(booking_date,1,7)=? AND amount_cents>0 AND is_internal_transfer=0", (mk,)).fetchone()['total']
    return {'as_of': today.isoformat(), 'accounts': [dict(r) for r in accounts], 'month': {'spent_cents': spent, 'income_cents': income}, 'allocated_cents': allocated, 'forecast': forecast}


@app.get('/api/dashboard')
def dashboard():
    return dashboard_data()


@app.get('/api/safe-to-spend/explanation')
def safe_to_spend_explanation():
    """Return the same auditable decision inputs used by the dashboard."""
    with connection() as conn:
        return build_safe_to_spend_explanation(conn, stale_reference_date=date.today())


@app.get('/api/v6/safe-to-spend/explanation')
def legacy_safe_to_spend_explanation():
    return safe_to_spend_explanation()


@app.post('/api/simulations')
def simulate(payload: SimulationIn):
    baseline = dashboard_data()
    simulated = dashboard_data([PlannedEvent(payload.due_date,payload.amount_cents,payload.label,'confirmed')])
    return {
        'baseline': baseline['forecast'],
        'simulated': simulated['forecast'],
        'impact': {
            'safe_to_spend_delta_cents': simulated['forecast']['safe_to_spend_cents'] - baseline['forecast']['safe_to_spend_cents'],
            'low_point_delta_cents': simulated['forecast']['low_point']['balance_cents'] - baseline['forecast']['low_point']['balance_cents'],
        },
    }