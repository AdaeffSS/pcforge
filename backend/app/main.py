"""PCForge — серверная часть (FastAPI + SQLite)."""
import json
import sqlite3
import uuid
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Cookie, Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .compatibility import check_compatibility
from .config import COOKIE_SECURE, FRONTEND_DIR, SESSION_DAYS
from .database import get_db, init_db
from .schemas import (BuildCheck, BuildIn, BuildOut, BuildParts, BuildRename, CategoryOut,
                      ComponentOut, ComponentPage, FeedbackIn, LoginIn, PasswordChangeIn,
                      RegisterIn, RegisterOut, UserOut)
from .security import (SESSION_COOKIE, create_session, delete_user_sessions,
                       get_current_user, hash_password, logout_all_sessions, verify_password)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()  # создаём таблицы и наполняем базу при первом запуске
    yield


app = FastAPI(
    title="PCForge API",
    description="Подбор комплектующих и сборка компьютера. Вариант 1.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    fields = [str(error["loc"][-1]) for error in exc.errors()]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={"detail": "Некорректные данные в запросе", "fields": fields},
    )


# ---------- Каталог ----------

COMPONENT_SELECT = """
    SELECT components.*, categories.slug AS category, categories.name AS category_name
    FROM components JOIN categories ON categories.id = components.category_id
"""

SORT_ORDERS = {
    "default": "categories.position, components.price",
    "price-asc": "components.price",
    "price-desc": "components.price DESC",
    "name": "components.name",
}


def component_from_row(row: sqlite3.Row) -> ComponentOut:
    data = dict(row)
    data["specs"] = json.loads(data["specs"])
    return ComponentOut(**data)


@app.get("/api/categories", response_model=list[CategoryOut], tags=["Каталог"], summary="Список категорий")
def list_categories(db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute("SELECT slug, name FROM categories ORDER BY position").fetchall()
    return [dict(row) for row in rows]


@app.get("/api/components", response_model=ComponentPage, tags=["Каталог"], summary="Список комплектующих с фильтрами")
def list_components(
    category: list[str] = Query(default=[], max_length=8),
    ids: list[int] = Query(default=[], max_length=48),
    limit: int = Query(default=12, ge=1, le=48),
    offset: int = Query(default=0, ge=0),
    brand: str | None = None,
    q: str | None = Query(default=None, max_length=50),
    min_price: int | None = Query(default=None, ge=0),
    max_price: int | None = Query(default=None, ge=0),
    sort: Literal["default", "price-asc", "price-desc", "name"] = "default",
    db: sqlite3.Connection = Depends(get_db),
):
    """Список комплектующих с фильтрами. Условия добавляются в запрос
    готовыми фрагментами, а значения передаются отдельно в params."""
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Минимальная цена больше максимальной")

    conditions, params = [], []
    if category:
        marks = ", ".join("?" for _ in category)
        conditions.append(f"categories.slug IN ({marks})")
        params.extend(category)
    if ids:
        marks = ", ".join("?" for _ in ids)
        conditions.append(f"components.id IN ({marks})")
        params.extend(ids)
    if brand:
        conditions.append("components.brand = ?")
        params.append(brand)
    if q:
        conditions.append("components.name LIKE ?")
        params.append(f"%{q}%")
    if min_price is not None:
        conditions.append("components.price >= ?")
        params.append(min_price)
    if max_price is not None:
        conditions.append("components.price <= ?")
        params.append(max_price)

    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    total = db.execute(
        f"SELECT COUNT(*) FROM ({COMPONENT_SELECT}{where})", params
    ).fetchone()[0]
    sql = f"{COMPONENT_SELECT}{where} ORDER BY {SORT_ORDERS[sort]}, components.id LIMIT ? OFFSET ?"
    rows = db.execute(sql, [*params, limit, offset])
    return ComponentPage(items=[component_from_row(row) for row in rows], total=total)


@app.get("/api/components/{component_id}", response_model=ComponentOut, tags=["Каталог"], summary="Одно комплектующее по id")
def get_component(component_id: int, db: sqlite3.Connection = Depends(get_db)):
    row = db.execute(COMPONENT_SELECT + " WHERE components.id = ?", (component_id,)).fetchone()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Комплектующее не найдено")
    return component_from_row(row)


# ---------- Учётные записи ----------

@app.post("/api/auth/register", response_model=RegisterOut, status_code=201, tags=["Пользователи"], summary="Регистрация")
def register(data: RegisterIn, request: Request, db: sqlite3.Connection = Depends(get_db)):
    email = data.email.lower()
    full_name = " ".join(data.full_name.split())
    parts = full_name.split()
    short_name = parts[1] if len(parts) > 1 else full_name
    cursor = db.execute(
        """INSERT INTO users (name, full_name, email, password_hash) VALUES (?, ?, ?, ?)
           ON CONFLICT(email) DO NOTHING""",
        (short_name, full_name, email, hash_password(data.password)),
    )
    if cursor.rowcount == 0:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Пользователь с такой почтой уже зарегистрирован")

    code = str(uuid.uuid4())
    db.execute("INSERT INTO activation_codes (code, user_id) VALUES (?, ?)", (code, cursor.lastrowid))
    db.commit()

    # Письма пока не отправляются: ссылку подтверждения выводим в консоль сервера
    link = f"{str(request.base_url).rstrip('/')}/api/auth/activate/{code}"
    print(f"[PCForge] Ссылка для подтверждения аккаунта {email}: {link}", flush=True)
    return {"email": email, "message": "Аккаунт создан. Перейдите по ссылке подтверждения, чтобы войти."}


@app.get("/api/auth/activate/{code}", include_in_schema=False)
def activate(code: str, db: sqlite3.Connection = Depends(get_db)):
    """Подтверждение аккаунта по ссылке; после него перенаправляем в кабинет."""
    try:
        code = str(uuid.UUID(code, version=4))
    except ValueError:
        return RedirectResponse("/account.html?activated=0")
    row = db.execute("SELECT user_id FROM activation_codes WHERE code = ?", (code,)).fetchone()
    if row is None:
        return RedirectResponse("/account.html?activated=0")
    db.execute("UPDATE users SET is_active = 1 WHERE id = ?", (row["user_id"],))
    db.execute("DELETE FROM activation_codes WHERE user_id = ?", (row["user_id"],))
    db.commit()
    return RedirectResponse("/account.html?activated=1")


@app.post("/api/auth/login", response_model=UserOut, tags=["Пользователи"], summary="Вход")
def login(data: LoginIn, response: Response, db: sqlite3.Connection = Depends(get_db)):
    user = db.execute(
        "SELECT id, name, full_name, email, created_at, password_hash, is_active FROM users WHERE email = ?",
        (data.email.lower(),),
    ).fetchone()
    if user is None or not verify_password(data.password, user["password_hash"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверная почта или пароль")
    if not user["is_active"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Аккаунт не подтверждён: перейдите по ссылке подтверждения")

    set_session_cookie(response, create_session(db, user["id"], user["password_hash"]))
    return {key: user[key] for key in ("id", "name", "full_name", "email", "created_at")}


@app.post("/api/auth/logout", status_code=204, tags=["Пользователи"], summary="Выход на всех устройствах")
def logout(
    response: Response,
    pcforge_session: str | None = Cookie(default=None),
    db: sqlite3.Connection = Depends(get_db),
):
    if pcforge_session:
        logout_all_sessions(db, pcforge_session)
    response.delete_cookie(SESSION_COOKIE, **SESSION_COOKIE_OPTIONS)


@app.post("/api/auth/password", status_code=204, tags=["Пользователи"], summary="Смена пароля")
def change_password(
    data: PasswordChangeIn,
    response: Response,
    user: sqlite3.Row = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    current_hash = db.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()[0]
    if not verify_password(data.current_password, current_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Текущий пароль неверен")
    if data.current_password == data.new_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Новый пароль должен отличаться от текущего")

    cursor = db.execute(
        "UPDATE users SET password_hash = ? WHERE id = ? AND password_hash = ?",
        (hash_password(data.new_password), user["id"], current_hash),
    )
    if cursor.rowcount == 0:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Пароль уже изменился. Войдите заново.")
    delete_user_sessions(db, user["id"])
    db.commit()
    response.delete_cookie(SESSION_COOKIE, **SESSION_COOKIE_OPTIONS)


@app.get("/api/auth/me", response_model=UserOut, tags=["Пользователи"], summary="Текущий пользователь")
def me(user: sqlite3.Row = Depends(get_current_user)):
    return dict(user)


SESSION_COOKIE_OPTIONS = {"path": "/", "httponly": True, "samesite": "lax", "secure": COOKIE_SECURE}


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_DAYS * 24 * 3600,
        **SESSION_COOKIE_OPTIONS,
    )


# ---------- Сборки пользователя ----------

def load_build(db: sqlite3.Connection, build: sqlite3.Row) -> BuildOut:
    items = db.execute(
        """SELECT components.id, categories.name AS category_name, components.name, components.price
           FROM build_items
           JOIN components ON components.id = build_items.component_id
           JOIN categories ON categories.id = components.category_id
           WHERE build_items.build_id = ?
           ORDER BY categories.position""",
        (build["id"],),
    ).fetchall()
    return BuildOut(**dict(build), items=[dict(item) for item in items])


@app.get("/api/builds", response_model=list[BuildOut], tags=["Сборки"], summary="Мои сборки")
def list_my_builds(user: sqlite3.Row = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    builds = db.execute(
        "SELECT id, title, total_price, created_at FROM builds WHERE user_id = ? ORDER BY id DESC",
        (user["id"],),
    ).fetchall()
    return [load_build(db, build) for build in builds]


def resolve_build_parts(db: sqlite3.Connection, component_ids: list[int]) -> list[ComponentOut]:
    ids = list(dict.fromkeys(component_ids))
    placeholders = ", ".join("?" for _ in ids)
    rows = db.execute(COMPONENT_SELECT + f" WHERE components.id IN ({placeholders})", ids).fetchall()
    if len(rows) != len(ids):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "В сборке есть несуществующие комплектующие")
    if len({row["category"] for row in rows}) != len(rows):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "В сборке может быть только одна позиция каждой категории")
    return [component_from_row(row) for row in rows]


@app.post("/api/builds/check", response_model=BuildCheck, tags=["Сборки"], summary="Проверить совместимость")
def check_build(data: BuildParts, db: sqlite3.Connection = Depends(get_db)):
    return check_compatibility(resolve_build_parts(db, data.component_ids))


@app.post("/api/builds", response_model=BuildOut, status_code=201, tags=["Сборки"], summary="Сохранить сборку")
def create_build(
    data: BuildIn,
    user: sqlite3.Row = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    components = resolve_build_parts(db, data.component_ids)
    report = check_compatibility(components)
    if report.errors:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "; ".join(report.errors))

    cursor = db.execute(
        "INSERT INTO builds (user_id, title, total_price) VALUES (?, ?, ?)",
        (user["id"], data.title, report.total_price),
    )
    db.executemany(
        "INSERT INTO build_items (build_id, component_id) VALUES (?, ?)",
        [(cursor.lastrowid, item.id) for item in components],
    )
    db.commit()
    build = db.execute("SELECT id, title, total_price, created_at FROM builds WHERE id = ?",
                       (cursor.lastrowid,)).fetchone()
    return load_build(db, build)


@app.patch("/api/builds/{build_id}", response_model=BuildOut, tags=["Сборки"], summary="Переименовать сборку")
def rename_build(
    build_id: int,
    data: BuildRename,
    user: sqlite3.Row = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    build = db.execute(
        """UPDATE builds SET title = ? WHERE id = ? AND user_id = ?
           RETURNING id, title, total_price, created_at""",
        (data.title, build_id, user["id"]),
    ).fetchone()
    db.commit()
    if build is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Сборка не найдена")
    return load_build(db, build)


@app.delete("/api/builds/{build_id}", status_code=204, tags=["Сборки"], summary="Удалить свою сборку")
def delete_build(
    build_id: int,
    user: sqlite3.Row = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    # условие user_id = ? не даёт удалить чужую сборку
    cursor = db.execute("DELETE FROM builds WHERE id = ? AND user_id = ?", (build_id, user["id"]))
    db.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Сборка не найдена")


# ---------- Обратная связь ----------

@app.post("/api/feedback", status_code=201, tags=["Обратная связь"], summary="Отправить сообщение")
def send_feedback(data: FeedbackIn, db: sqlite3.Connection = Depends(get_db)):
    db.execute(
        "INSERT INTO feedback (name, email, phone, topic, message) VALUES (?, ?, ?, ?, ?)",
        (data.name.strip(), data.email.lower(), data.phone or None, data.topic, data.message.strip()),
    )
    db.commit()
    return {"detail": "Сообщение получено"}


# ---------- Страницы сайта ----------

@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    if request.url.path.startswith("/api/"):
        detail = getattr(exc, "detail", "Не найдено")
        return JSONResponse(status_code=404, content={"detail": detail})
    return FileResponse(FRONTEND_DIR / "404.html", status_code=404)


# Статические файлы (HTML, CSS, JS, изображения) отдаются из папки frontend
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
