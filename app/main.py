from collections import defaultdict
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from app.core.content import (
    NOTES_ROOT,
    existing_note_path,
    existing_storage_path,
    list_notes,
    list_storage_files,
    save_note,
    update_note,
    upload_note,
    upload_storage_file,
)
from app.core.monitoring import get_system_snapshot
from app.core.security import (
    clear_login_failures,
    create_csrf_token,
    is_login_limited,
    record_login_failure,
    require_csrf,
    require_login,
    verify_password,
)
from app.core.services import (
    get_service_settings,
    get_service_logs,
    get_service_status,
    list_service_statuses,
    run_service_action,
    save_service_settings,
    summarize_services,
)
from app.core.settings import settings


app = FastAPI(title="ManageBoard")
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    max_age=settings.session_max_age,
    same_site="lax",
    https_only=settings.secure_cookie,
)
app.mount("/static", StaticFiles(directory="static"), name="static")

templates = Jinja2Templates(directory="templates")


def _context(request: Request, **extra: object) -> dict:
    csrf_token = create_csrf_token(request) if request.session.get("user") else ""
    return {"request": request, "csrf_token": csrf_token, "user": request.session.get("user"), **extra}


def _redirect(location: str) -> RedirectResponse:
    return RedirectResponse(location, status_code=status.HTTP_303_SEE_OTHER)


def _group_by_folder(items: list) -> dict[str, list]:
    groups: dict[str, list] = defaultdict(list)
    for item in items:
        groups[item.folder or "根目录"].append(item)
    return dict(groups)


def _note_tree(notes: list) -> dict:
    root = {"folders": {}, "files": []}
    for note in notes:
        node = root
        if note.folder:
            for part in note.folder.split("/"):
                node = node["folders"].setdefault(part, {"folders": {}, "files": []})
        node["files"].append(note)
    return root


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request) -> HTMLResponse:
    if request.session.get("user"):
        return _redirect("/")
    return templates.TemplateResponse(request, "login.html", _context(request, error=None))


@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...)) -> RedirectResponse:
    client_host = request.client.host if request.client else "unknown"
    if is_login_limited(client_host):
        return templates.TemplateResponse(
            request,
            "login.html",
            _context(request, error="登录失败次数过多，稍后再试。"),
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )
    if username == settings.username and verify_password(password):
        clear_login_failures(client_host)
        request.session["user"] = username
        create_csrf_token(request)
        return _redirect("/")
    record_login_failure(client_host)
    return templates.TemplateResponse(
        request,
        "login.html",
        _context(request, error="用户名或密码错误。"),
        status_code=status.HTTP_401_UNAUTHORIZED,
    )


@app.post("/logout")
def logout(request: Request, csrf_token: str = Form(...)) -> RedirectResponse:
    require_login(request)
    require_csrf(request, csrf_token)
    request.session.clear()
    return _redirect("/login")


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    require_login(request)
    services = list_service_statuses()
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        _context(
            request,
            snapshot=get_system_snapshot(),
            services=services[:4],
            service_summary=summarize_services(services),
            active_nav="dashboard",
        ),
    )


@app.get("/partials/metrics", response_class=HTMLResponse)
def metrics_partial(request: Request) -> HTMLResponse:
    require_login(request)
    return templates.TemplateResponse(
        request,
        "partials/metrics.html",
        _context(request, snapshot=get_system_snapshot()),
    )


@app.get("/partials/service-summary", response_class=HTMLResponse)
def service_summary_partial(request: Request) -> HTMLResponse:
    require_login(request)
    services = list_service_statuses()
    return templates.TemplateResponse(
        request,
        "partials/service_summary.html",
        _context(request, service_summary=summarize_services(services), services=services[:4]),
    )


@app.get("/functions", response_class=HTMLResponse)
def functions_page(request: Request) -> HTMLResponse:
    require_login(request)
    groups: dict[str, list] = defaultdict(list)
    for service in list_service_statuses():
        groups[service.category].append(service)
    return templates.TemplateResponse(
        request,
        "functions.html",
        _context(request, groups=dict(groups), active_nav="functions"),
    )


@app.get("/notes", response_class=HTMLResponse)
def notes_page(request: Request) -> HTMLResponse:
    require_login(request)
    notes = list_notes()
    return templates.TemplateResponse(
        request,
        "notes.html",
        _context(request, groups=_group_by_folder(notes), tree=_note_tree(notes), active_nav="notes"),
    )


@app.get("/notes/new", response_class=HTMLResponse)
def new_note_page(request: Request) -> HTMLResponse:
    require_login(request)
    return templates.TemplateResponse(
        request,
        "note_editor.html",
        _context(request, note=None, content="", active_nav="notes"),
    )


@app.get("/notes/edit", response_class=HTMLResponse)
def edit_note_page(request: Request, path: str) -> HTMLResponse:
    require_login(request)
    target = existing_note_path(path)
    return templates.TemplateResponse(
        request,
        "note_editor.html",
        _context(
            request,
            note={"path": path, "name": target.name, "folder": target.parent.name if target.parent else ""},
            content=target.read_text(encoding="utf-8"),
            active_nav="notes",
        ),
    )


@app.post("/notes/create")
def create_note(
    request: Request,
    csrf_token: str = Form(...),
    title: str = Form(...),
    folder: str = Form(""),
    content: str = Form(""),
) -> RedirectResponse:
    require_login(request)
    require_csrf(request, csrf_token)
    target = save_note(folder, title, content)
    relative = target.relative_to(NOTES_ROOT).as_posix()
    return _redirect(f"/notes/edit?path={quote(relative)}")


@app.post("/notes/update")
def save_existing_note(
    request: Request,
    csrf_token: str = Form(...),
    path: str = Form(...),
    content: str = Form(""),
) -> RedirectResponse:
    require_login(request)
    require_csrf(request, csrf_token)
    update_note(path, content)
    return _redirect(f"/notes/edit?path={quote(path)}")


@app.post("/notes/upload")
async def upload_markdown_note(
    request: Request,
    csrf_token: str = Form(...),
    folder: str = Form(""),
    file: UploadFile = File(...),
) -> RedirectResponse:
    require_login(request)
    require_csrf(request, csrf_token)
    target = await upload_note(folder, file)
    relative = target.relative_to(NOTES_ROOT).as_posix()
    return _redirect(f"/notes/edit?path={quote(relative)}")


@app.get("/storage", response_class=HTMLResponse)
def storage_page(request: Request) -> HTMLResponse:
    require_login(request)
    return templates.TemplateResponse(
        request,
        "storage.html",
        _context(request, groups=_group_by_folder(list_storage_files()), active_nav="storage"),
    )


@app.post("/storage/upload")
async def upload_storage(
    request: Request,
    csrf_token: str = Form(...),
    folder: str = Form(""),
    file: UploadFile = File(...),
) -> RedirectResponse:
    require_login(request)
    require_csrf(request, csrf_token)
    await upload_storage_file(folder, file)
    return _redirect("/storage")


@app.get("/storage/download")
def download_storage_file(request: Request, path: str) -> FileResponse:
    require_login(request)
    target = existing_storage_path(path)
    return FileResponse(target, filename=target.name)


@app.get("/functions/{service_id}", response_class=HTMLResponse)
def service_detail(request: Request, service_id: str) -> HTMLResponse:
    require_login(request)
    service = get_service_status(service_id)
    if not service:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return templates.TemplateResponse(
        request,
        "service_detail.html",
        _context(
            request,
            service=service,
            service_settings=get_service_settings(service_id) or {},
            logs=get_service_logs(service_id),
            active_nav="functions",
        ),
    )


@app.post("/functions/{service_id}/config")
async def save_service_config(request: Request, service_id: str) -> RedirectResponse:
    require_login(request)
    form = await request.form()
    require_csrf(request, str(form.get("csrf_token", "")))
    values = {key: value for key, value in form.items() if key != "csrf_token"}
    ok, message = save_service_settings(service_id, values)
    if not ok and "not found" in message.lower():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=message)
    if not ok:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=message)
    return _redirect(f"/functions/{service_id}")


@app.post("/api/services/{service_id}/{action}", response_class=HTMLResponse)
def service_action(
    request: Request,
    service_id: str,
    action: str,
    csrf_token: str = Form(...),
) -> HTMLResponse:
    require_login(request)
    require_csrf(request, csrf_token)
    ok, message = run_service_action(service_id, action)
    service = get_service_status(service_id)
    if not service:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    if not ok and ("not allowed" in message.lower() or "invalid" in message.lower()):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=message)
    return templates.TemplateResponse(
        request,
        "partials/service_card.html",
        _context(request, service=service, flash=message, ok=ok),
    )


@app.get("/api/services/{service_id}/logs", response_class=HTMLResponse)
def service_logs(request: Request, service_id: str) -> HTMLResponse:
    require_login(request)
    logs = get_service_logs(service_id)
    if logs is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return templates.TemplateResponse(request, "partials/logs.html", _context(request, logs=logs))
