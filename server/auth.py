import base64
import hashlib
import io
import json
import os
import re
import secrets
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from PIL import Image
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from server.db import (
    CATS,
    LANG,
    NAMES,
    activity,
    engine,
    notifications,
    now,
    preferences,
    select,
    sessions,
    sqlite,
    users,
    write_transaction,
)
from server.recommend import a, base, decorate

router = APIRouter(prefix="/api")
ph = PasswordHasher()
dummy = ph.hash(secrets.token_hex())


def digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def identity(req: Request):
    token = req.cookies.get("nb_session", "")
    if token:
        with engine.connect() as c:
            return c.scalar(
                select(sessions.c.user).where(
                    sessions.c.token == digest(token), sessions.c.expires > now()
                )
            )


def required(uid=Depends(identity)):
    if not uid:
        raise HTTPException(401, "Please sign in.")
    return uid


def admin(uid=Depends(required)):
    with engine.connect() as c:
        if not c.scalar(select(users.c.admin).where(users.c.id == uid)):
            raise HTTPException(403, "Administrator access required.")
    return uid


def new_session(c, uid, response):
    raw = secrets.token_urlsafe(40)
    c.execute(
        sessions.insert().values(user=uid, token=digest(raw), expires=now() + 2592000)
    )
    response.set_cookie(
        "nb_session",
        raw,
        httponly=True,
        secure=os.getenv("SECURE_COOKIE", "0") == "1",
        samesite="lax",
        max_age=2592000,
    )


def check(h, p):
    try:
        ph.verify(h, p)
    except VerifyMismatchError:
        raise HTTPException(400, "Email or password is incorrect.")


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=10, max_length=160)
    name: str = Field(default="", max_length=60)


@router.post("/auth/{action}")
def auth(action: Literal["register", "login"], x: Credentials, response: Response):
    email = x.email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(400, "Enter a valid email address.")
    with engine.begin() as c:
        if action == "register":
            try:
                uid = c.execute(
                    users.insert().values(
                        email=email,
                        password=ph.hash(x.password),
                        name=x.name.strip() or email.split("@")[0],
                        created=now(),
                    )
                ).inserted_primary_key[0]
                c.execute(preferences.insert().values(user=uid, settings="{}"))
            except IntegrityError:
                raise HTTPException(409, "This email is already registered.")
        else:
            row = c.execute(select(users).where(users.c.email == email)).first()
            check(row.password if row else dummy, x.password)
            if not row:
                raise HTTPException(400, "Account not found.")
            uid = row.id
        new_session(c, uid, response)
    return {"id": uid}


@router.post("/logout")
def logout(req: Request, response: Response):
    with engine.begin() as c:
        c.execute(
            sessions.delete().where(
                sessions.c.token == digest(req.cookies.get("nb_session", ""))
            )
        )
    response.delete_cookie("nb_session")
    return {}


def profile(c, uid, full=False):
    row = (
        c.execute(
            select(
                users.c.id,
                users.c.email,
                users.c.name,
                users.c.avatar,
                users.c.admin,
                users.c.created,
            ).where(users.c.id == uid)
        )
        .mappings()
        .one()
    )
    pref = json.loads(
        c.scalar(select(preferences.c.settings).where(preferences.c.user == uid))
    )
    info = dict(
        row,
        settings=pref,
        notifications=[
            dict(r)
            for r in c.execute(
                select(notifications)
                .where(notifications.c.user == uid)
                .order_by(notifications.c.created.desc())
            ).mappings()
        ],
    )
    for key, column in [("saved", activity.c.saved), ("history", activity.c.opened)]:
        q = (
            base()
            .join(activity, activity.c.article == a.id)
            .where(activity.c.user == uid, column > 0)
            .order_by(column.desc())
        )
        info[key] = decorate(c, c.execute(q if full else q.limit(500)).mappings())
    if full:
        info["activity"] = [
            dict(r)
            for r in c.execute(
                select(activity).where(activity.c.user == uid)
            ).mappings()
        ]
    return info


@router.get("/me")
def me(uid=Depends(identity)):
    if uid:
        with engine.connect() as c:
            return profile(c, uid)
    return None


@router.get("/export")
def export(uid=Depends(required)):
    with engine.connect() as c:
        return Response(
            json.dumps(profile(c, uid, True), ensure_ascii=False, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": "attachment; filename=notibond.json"},
        )


class Settings(BaseModel):
    countries: list[str] = Field(default=[], max_length=250)
    categories: list[str] = Field(default=[], max_length=12)
    ui: Literal["en", "fr", "es"] = "en"
    translate: str = Field(default="en", max_length=3)
    theme: Literal["dark", "light", "system"] = "dark"
    remember: bool = True
    notify: bool = False


@router.put("/settings")
def settings(p: Settings, uid=Depends(required)):
    if (
        set(p.countries) - NAMES.keys()
        or set(p.categories) - set(CATS)
        or p.translate not in LANG
    ):
        raise HTTPException(400, "Invalid preference")
    with engine.begin() as c:
        c.execute(
            preferences.update()
            .where(preferences.c.user == uid)
            .values(settings=p.model_dump_json())
        )
        if not p.remember:
            clear(c, uid)
    return p


class Profile(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    avatar: str | None = Field(default=None, max_length=400000)


@router.put("/profile")
def update_profile(x: Profile, uid=Depends(required)):
    if x.avatar:
        try:
            im = Image.open(
                io.BytesIO(base64.b64decode(x.avatar.split(",")[1], validate=True))
            )
            if im.width * im.height > 1000000 or im.format not in (
                "PNG",
                "JPEG",
                "WEBP",
            ):
                raise ValueError()
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=85)
            x.avatar = (
                "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
            )
        except Exception:
            raise HTTPException(400, "Please choose a small JPG, WebP or PNG.")
    with engine.begin() as c:
        c.execute(users.update().where(users.c.id == uid).values(**x.model_dump()))
    return x


class Secret(BaseModel):
    password: str = Field(max_length=160)
    new_password: str = Field(default="", max_length=160)


@router.post("/security/{action}")
def security(
    action: Literal["password", "delete", "revoke"],
    x: Secret,
    response: Response,
    uid=Depends(required),
):
    with engine.begin() as c:
        check(c.scalar(select(users.c.password).where(users.c.id == uid)), x.password)
        c.execute(sessions.delete().where(sessions.c.user == uid))
        if action == "delete":
            c.execute(users.delete().where(users.c.id == uid))
            response.delete_cookie("nb_session")
        else:
            if action == "password":
                if len(x.new_password) < 10:
                    raise HTTPException(400, "Use at least 10 characters.")
                c.execute(
                    users.update()
                    .where(users.c.id == uid)
                    .values(password=ph.hash(x.new_password))
                )
            new_session(c, uid, response)
    return {}


class Action(BaseModel):
    ids: list[int] = Field(max_length=100)
    action: Literal["save", "unsave", "opened", "seen", "clear", "read"]


def clear(c, uid):
    c.execute(activity.delete().where(activity.c.user == uid, activity.c.saved == 0))
    c.execute(activity.update().where(activity.c.user == uid).values(opened=0, seen=0))


@router.post("/activity")
def record(x: Action, uid=Depends(required)):
    from sqlalchemy.dialects.postgresql import insert as pg
    from sqlalchemy.dialects.sqlite import insert as lite

    with write_transaction() as c:
        if x.action == "clear":
            clear(c, uid)
        elif x.action == "read":
            c.execute(
                notifications.update().where(notifications.c.user == uid).values(read=1)
            )
        else:
            if x.action in ("opened", "seen") and not json.loads(
                c.scalar(
                    select(preferences.c.settings).where(preferences.c.user == uid)
                )
            ).get("remember", True):
                return {}
            vals = {
                "save": dict(saved=now()),
                "unsave": dict(saved=0),
                "opened": dict(opened=now(), seen=now()),
                "seen": dict(seen=now()),
            }[x.action]
            ids = c.scalars(select(a.id).where(a.id.in_(x.ids))).all()
            if ids:
                q = (lite if sqlite else pg)(activity).values(
                    [dict(user=uid, article=aid, **vals) for aid in ids]
                )
                c.execute(
                    q.on_conflict_do_update(
                        index_elements=["user", "article"], set_=vals
                    )
                )
    return {}
