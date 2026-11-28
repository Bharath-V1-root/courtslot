from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Field, Session, SQLModel, create_engine, select

engine = create_engine("sqlite:///courtslot.db", connect_args={"check_same_thread": False})

COURTS = [1, 2]
OPEN_HOUR = 6    # your court's real opening hour
CLOSE_HOUR = 22  # and closing hour
ACTIVE = ("pending", "approved")


class Booking(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    court: int
    day: date
    start_hour: int
    player_name: str
    phone: str
    status: str = "pending"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class BookingRequest(SQLModel):
    court: int
    day: date
    start_hour: int
    player_name: str
    phone: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    SQLModel.metadata.create_all(engine)
    # The database itself refuses two active bookings for the same slot.
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS one_active_booking_per_slot "
            "ON booking (court, day, start_hour) "
            "WHERE status IN ('pending', 'approved')"
        ))
    yield


app = FastAPI(title="CourtSlot API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/slots")
def list_slots(day: date):
    with Session(engine) as session:
        taken = session.exec(
            select(Booking).where(Booking.day == day, Booking.status.in_(ACTIVE))
        ).all()
    status_by_slot = {(b.court, b.start_hour): b.status for b in taken}
    slots = []
    for court in COURTS:
        for hour in range(OPEN_HOUR, CLOSE_HOUR):
            slots.append({
                "court": court,
                "date": day.isoformat(),
                "start": f"{hour:02d}:00",
                "end": f"{hour + 1:02d}:00",
                "status": status_by_slot.get((court, hour), "free"),
            })
    return slots


@app.get("/bookings")
def list_bookings(status: Optional[str] = None):
    with Session(engine) as session:
        query = select(Booking).order_by(Booking.day, Booking.start_hour)
        if status:
            query = query.where(Booking.status == status)
        return session.exec(query).all()


def set_status(booking_id: int, new_status: str):
    with Session(engine) as session:
        booking = session.get(Booking, booking_id)
        if booking is None:
            raise HTTPException(404, "Booking not found")
        if booking.status != "pending":
            raise HTTPException(409, f"Booking is already {booking.status}")
        booking.status = new_status
        session.add(booking)
        session.commit()
        session.refresh(booking)
        return booking


@app.post("/bookings/{booking_id}/approve")
def approve(booking_id: int):
    return set_status(booking_id, "approved")


@app.post("/bookings/{booking_id}/reject")
def reject(booking_id: int):
    return set_status(booking_id, "rejected")
@app.post("/bookings", status_code=201)
def create_booking(req: BookingRequest):
    if req.court not in COURTS:
        raise HTTPException(400, "Unknown court")
    if not OPEN_HOUR <= req.start_hour < CLOSE_HOUR:
        raise HTTPException(400, "Outside opening hours")
    booking = Booking(**req.model_dump())
    with Session(engine) as session:
        session.add(booking)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise HTTPException(409, "Slot already requested or booked")
        session.refresh(booking)
        return booking
