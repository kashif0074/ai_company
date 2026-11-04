import sqlite3, datetime
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from fastapi.responses import FileResponse
app = FastAPI(title='Booking API')
app.add_middleware(CORSMiddleware, allow_origins=['*'],
                   allow_methods=['*'], allow_headers=['*'])   # open for local testing only

DB = 'bookings.db'
SERVICES = [
    {'id': 1, 'name': 'Cut & Style', 'price': 30},
    {'id': 2, 'name': 'Color', 'price': 45},
    {'id': 3, 'name': 'Treatment', 'price': 25},
]
ALL_SLOTS = ['%02d:%02d' % (m // 60, m % 60) for m in range(9 * 60, 18 * 60, 30)]


def connect():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute('create table if not exists bookings ('
                'id integer primary key autoincrement, service_id integer, '
                'date text, time text, name text, phone text, '
                'created text, unique(date, time))')
    return con


class BookingIn(BaseModel):
    service_id: int
    date: str
    time: str
    name: str
    phone: str


def valid_date(text):
    try:
        d = datetime.date.fromisoformat(text)
    except ValueError:
        raise HTTPException(400, 'Date must look like 2026-12-31')
    if d < datetime.date.today():
        raise HTTPException(400, 'Date is in the past')
    return text


@app.get('/services')
def services():
    return SERVICES


@app.get('/slots')
def slots(date: str):
    valid_date(date)
    con = connect()
    taken = {r['time'] for r in con.execute('select time from bookings where date=?', (date,))}
    con.close()
    return [{'time': t, 'available': t not in taken} for t in ALL_SLOTS]


@app.post('/bookings', status_code=201)
def create_booking(b: BookingIn):
    valid_date(b.date)
    if b.service_id not in [s['id'] for s in SERVICES]:
        raise HTTPException(400, 'Unknown service')
    if b.time not in ALL_SLOTS:
        raise HTTPException(400, 'Invalid time')
    if not b.name.strip():
        raise HTTPException(400, 'Name is required')
    if not (b.phone.isdigit() and len(b.phone) == 10):
        raise HTTPException(400, 'Phone must be exactly 10 digits')
    con = connect()
    try:
        cur = con.execute(
            'insert into bookings (service_id, date, time, name, phone, created) values (?,?,?,?,?,?)',
            (b.service_id, b.date, b.time, b.name.strip(), b.phone, datetime.datetime.now().isoformat()))
        con.commit()
        return {'id': cur.lastrowid, 'message': 'Booked'}
    except sqlite3.IntegrityError:
        raise HTTPException(409, 'That date and time is already booked')
    finally:
        con.close()


@app.get('/bookings')
def list_bookings():
    con = connect()
    rows = [dict(r) for r in con.execute('select * from bookings order by date, time')]
    con.close()
    return rows


@app.delete('/bookings/{booking_id}')
def cancel_booking(booking_id: int):
    con = connect()
    cur = con.execute('delete from bookings where id=?', (booking_id,))
    con.commit()
    con.close()
    if cur.rowcount == 0:
        raise HTTPException(404, 'Booking not found')
    return {'message': 'Cancelled'}
@app.get('/')
def home():
    return FileResponse('site/index.html')


@app.get('/admin')
def admin_page():
    return FileResponse('site/admin.html')