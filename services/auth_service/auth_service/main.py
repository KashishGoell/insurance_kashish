import os
from contextlib import asynccontextmanager

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from insurance_common.app import create_app
from insurance_common.db import Database
from insurance_common.security import Principal, create_token, get_current_user, require_roles

from .models import Base, User
from .passwords import hash_password, verify_password
from .schemas import LoginIn, RegisterIn, TokenOut, UserOut

db = Database(os.getenv("DATABASE_URL", "sqlite:///./auth.db"))


def seed_admin(session: Session) -> None:
    email = os.getenv("ADMIN_EMAIL", "admin@insure.local").lower()
    if session.scalar(select(User).where(User.email == email)):
        return
    session.add(User(email=email, name="Administrator", role="admin",
                     password_hash=hash_password(os.getenv("ADMIN_PASSWORD", "Admin123!"))))
    session.commit()


@asynccontextmanager
async def lifespan(_app):
    db.create_all(Base)
    with db.SessionLocal() as session:
        seed_admin(session)
    yield


app = create_app("auth-service", lifespan=lifespan)


def _token_for(user: User) -> TokenOut:
    token = create_token(user.id, user.email, user.name, user.role)
    return TokenOut(access_token=token, user=UserOut.model_validate(user))


@app.post("/api/auth/register", response_model=TokenOut, status_code=201)
def register(body: RegisterIn, session: Session = Depends(db.session)):
    email = body.email.lower()
    if session.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "Email already registered")
    user = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password), role="client")
    session.add(user)
    session.commit()
    return _token_for(user)


@app.post("/api/auth/login", response_model=TokenOut)
def login(body: LoginIn, session: Session = Depends(db.session)):
    user = session.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    return _token_for(user)


@app.get("/api/auth/me", response_model=UserOut)
def me(principal: Principal = Depends(get_current_user), session: Session = Depends(db.session)):
    user = session.get(User, principal.id)
    if not user:
        raise HTTPException(404, "User not found")
    return user


@app.get("/api/auth/users", response_model=list[UserOut])
def list_users(_: Principal = Depends(require_roles("admin")), session: Session = Depends(db.session)):
    return session.scalars(select(User).order_by(User.id)).all()
