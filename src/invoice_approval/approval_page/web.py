import asyncio
import secrets
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from typing import Annotated, NamedTuple
lazy from collections.abc import Callable, Mapping
lazy from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, RedirectResponse
from jinja2 import Environment, PackageLoader, StrictUndefined
from pydantic import RootModel
from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles
lazy from pydantic import JsonValue

from invoice_approval.approval_page import words
from invoice_approval.approval_page.answers import (
    CELLS,
    HEADER,
    Decided,
    Invoice,
    Page,
    RefusedFiles,
    WaitingInvoice,
)
from invoice_approval.approval_page.core import (
    Core,
    NoAnswerError,
    RefusedError,
    SignInEndedError,
    read,
)
from invoice_approval.approval_page.correction import Draft, proposals_of
from invoice_approval.approval_page.forms import Form, FormError, whole_number
from invoice_approval.approval_page.guard import NOT_FROM_THIS_PAGE, guard
from invoice_approval.approval_page.sessions import Session, Sessions
from invoice_approval.approval_page.view import page_with_marks, shown_values
from invoice_approval.caller import Right
from invoice_approval.local_issuer import USERS

LOCAL = "local"
MOST_FORM_BYTES = 1_000_000
SIGN_IN_ENDED = "Your sign-in has ended. Choose who you are again."
NOT_LOCAL = (
    "The core service is not in local mode, and this page only works with local mode."
)
APPROVED = "The invoice is approved."
ONE_MORE_PERSON = "Your approval is saved. Another person has to approve it too."
REJECTED = "The invoice is rejected."
CORRECTED_AND_APPROVED = (
    "Your correction is saved. The invoice now goes through and is approved."
)
CORRECTED_AND_WAITS = "Your correction is saved. The invoice still waits."
NO_LONGER_YOURS = "Somebody else is now responsible for it, or nobody is."
WRITE_WHY = (
    "Write why you reject it, with at most 200 characters on one line. Text that you"
    " paste can have hidden control characters, so type it instead."
)
OPEN_IT_AGAIN = " Open it again."
CHANGED_MEANWHILE = "The invoice has changed since you opened it."

type SignIn = Callable[[str], str]


class Waiting(RootModel[tuple[WaitingInvoice, ...]]):
    pass


class NobodySignedInError(Exception):
    pass


class NotFromThisPageError(Exception):
    pass


class Desk(NamedTuple):
    core: Core
    sign_in: SignIn
    sessions: Sessions
    cookie: str


class Visit(NamedTuple):
    core: Core
    session: Session

    async def get(self, path: str, query: Mapping[str, str] | None = None) -> bytes:
        return await self.core.get(path, self.session.token, query)

    async def invoice(self, invoice_id: UUID) -> Invoice:
        return read(Invoice, await self.get(f"/invoices/{invoice_id}"))

    async def sees(self, invoice_id: UUID) -> bool:
        try:
            await self.invoice(invoice_id)
        except RefusedError as error:
            return error.status != HTTPStatus.NOT_FOUND
        except NoAnswerError:
            return True
        return True

    async def page(self, invoice_id: UUID, number: int) -> Page | str:
        try:
            body = await self.get(f"/invoices/{invoice_id}/pages/{number}")
            return read(Page, body)
        except (RefusedError, NoAnswerError) as error:
            return str(error)

    async def decide(self, path: str, body: Mapping[str, JsonValue]) -> Decided:
        answer = await self.core.post(f"/invoices/{path}", self.session.token, body)
        return read(Decided, answer)


routes = APIRouter()
templates = Environment(
    loader=PackageLoader("invoice_approval.approval_page"),
    autoescape=True,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)
templates.filters["person"] = words.person


def the_desk(request: Request) -> Desk:
    return request.app.state.desk


type TheDesk = Annotated[Desk, Depends(the_desk)]


def session_of(request: Request) -> Session | None:
    desk = the_desk(request)
    return desk.sessions.find(request.cookies.get(desk.cookie))


def signed_in(request: Request) -> Session:
    session = session_of(request)
    if session is None:
        raise NobodySignedInError
    return session


type SignedIn = Annotated[Session, Depends(signed_in)]


def visit_of(session: SignedIn, desk: TheDesk) -> Visit:
    return Visit(desk.core, session)


type TheVisit = Annotated[Visit, Depends(visit_of)]


async def read_form(request: Request) -> Form:
    return Form.read(await request.body())


type AnyForm = Annotated[Form, Depends(read_form)]


def own_form(session: SignedIn, form: AnyForm) -> Form:
    given = form.one("form_token").encode()
    if not secrets.compare_digest(given, session.form_token.encode()):
        raise NotFromThisPageError
    return form


type OwnForm = Annotated[Form, Depends(own_form)]
type PageNumber = Annotated[int, Query(ge=1)]


def show(
    template: str,
    session: Session | None,
    status: int = HTTPStatus.OK,
    place: str = "",
    **shown: object,
) -> HTMLResponse:
    text = templates.get_template(template).render(
        session=session,
        notice=session.notices.pop(place, None) if session else None,
        words=words,
        header=HEADER,
        cells=CELLS,
        **shown,
    )
    return HTMLResponse(text, status)


def message(
    request: Request,
    status: int,
    text: str,
    invoice_id: str | None = None,
) -> HTMLResponse:
    return show(
        "message.html",
        session_of(request),
        status,
        request.url.path,
        text=text,
        invoice_id=invoice_id,
    )


def go_to(path: str) -> RedirectResponse:
    return RedirectResponse(path, HTTPStatus.SEE_OTHER)


def tell_at(path: str, visit: Visit, notice: str) -> RedirectResponse:
    visit.session.notices[path] = notice
    return go_to(path)


def place_of(invoice_id: UUID) -> str:
    return f"/invoices/{invoice_id}"


@routes.get("/sign-in")
def get_sign_in(request: Request) -> Response:
    return sign_in_page(session_of(request))


def sign_in_page(
    session: Session | None,
    status: int = HTTPStatus.OK,
    problem: str | None = None,
) -> Response:
    return show("sign_in.html", session, status, users=USERS, problem=problem)


@routes.post("/sign-in")
async def post_sign_in(request: Request, form: AnyForm, desk: TheDesk) -> Response:
    user = form.one("user")
    if user not in USERS:
        raise FormError
    if await desk.core.mode() != LOCAL:
        return sign_in_page(None, HTTPStatus.CONFLICT, NOT_LOCAL)
    desk.sessions.end(request.cookies.get(desk.cookie))
    sees_all = Right.READ_ALL_INVOICES in USERS[user].rights
    key = desk.sessions.start(Session(user, desk.sign_in(user), sees_all))
    answer = go_to("/")
    answer.set_cookie(desk.cookie, key, httponly=True, samesite="strict")
    return answer


@routes.post("/sign-out")
def post_sign_out(request: Request, _form: OwnForm, desk: TheDesk) -> Response:
    desk.sessions.end(request.cookies.get(desk.cookie))
    return go_to("/sign-in")


@routes.get("/")
async def get_waiting(visit: TheVisit) -> Response:
    waiting = read(Waiting, await visit.get("/invoices/waiting"))
    now = datetime.now(UTC)
    return show(
        "waiting.html",
        visit.session,
        place="/",
        invoices=waiting.root,
        now=now,
    )


@routes.get("/not-accepted")
async def get_not_accepted(visit: TheVisit, before: UUID | None = None) -> Response:
    query = {} if before is None else {"before": str(before)}
    files = read(RefusedFiles, await visit.get("/attachments/not-accepted", query))
    return show("not_accepted.html", visit.session, files=files, before=before)


@routes.get("/invoices/{invoice_id}")
async def get_invoice(
    invoice_id: UUID,
    visit: TheVisit,
    page: PageNumber = 1,
) -> Response:
    return await invoice_page(visit, invoice_id, page)


def why_refused(refusal: RefusedError) -> str:
    return words.spelled_out(refusal.detail).removesuffix(OPEN_IT_AGAIN)


async def invoice_page(
    visit: Visit,
    invoice_id: UUID,
    number: int = 1,
    refusal: RefusedError | None = None,
) -> Response:
    invoice, page = await asyncio.gather(
        visit.invoice(invoice_id),
        visit.page(invoice_id, number),
    )
    values = shown_values(invoice)
    left_on_order = invoice.review.left_on_order if invoice.review else ()
    return show(
        "invoice.html",
        visit.session,
        refusal.status if refusal else HTTPStatus.OK,
        place_of(invoice_id),
        problem=why_refused(refusal) if refusal else None,
        invoice=invoice,
        values=values,
        left={line.line_number: line.quantity_left for line in left_on_order},
        page=page_with_marks(page, values) if isinstance(page, Page) else None,
        no_page=page if isinstance(page, str) else None,
        events=[words.event(change) for change in reversed(invoice.history)],
    )


@routes.get("/invoices/{invoice_id}/file")
async def get_file(invoice_id: UUID, visit: TheVisit) -> Response:
    return Response(
        await visit.get(f"/invoices/{invoice_id}/file"),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{invoice_id}.pdf"'},
    )


@routes.get("/invoices/{invoice_id}/correct")
async def get_correction(
    invoice_id: UUID,
    visit: TheVisit,
    page: PageNumber = 1,
) -> Response:
    invoice = await visit.invoice(invoice_id)
    if invoice.review is None:
        return go_to(place_of(invoice_id))
    return await correction_page(visit, invoice, Draft.of_invoice(invoice), page)


async def correction_page(
    visit: Visit,
    invoice: Invoice,
    draft: Draft,
    number: int,
    refusal: RefusedError | None = None,
) -> Response:
    page = await visit.page(invoice.id, number)
    is_as_seen = invoice.version == draft.invoice_version
    values = shown_values(invoice) if is_as_seen else None
    return show(
        "correct.html",
        visit.session,
        refusal.status if refusal else HTTPStatus.OK,
        problem=words.spelled_out(refusal.detail) if refusal else None,
        faults=draft.faults(refusal.problems) if refusal else {},
        invoice=invoice,
        draft=draft,
        proposals=proposals_of(invoice) if is_as_seen else {},
        page=page_with_marks(page, values) if isinstance(page, Page) else None,
        no_page=page if isinstance(page, str) else None,
        shown_page=number,
    )


@routes.post("/invoices/{invoice_id}/correct")
async def post_correction(
    invoice_id: UUID,
    form: OwnForm,
    visit: TheVisit,
) -> Response:
    draft = Draft.of_form(form)
    number = form.whole_number("shown_page")
    refusal = None
    used = None
    match form.one("do").split():
        case ["save"]:
            try:
                return await save_correction(visit, invoice_id, draft)
            except RefusedError as error:
                refusal = error
        case ["add-lines"]:
            draft = draft.with_empty_lines()
        case ["use", name]:
            used = name
        case ["page", chosen]:
            number = whole_number(chosen)
        case _:
            raise FormError
    invoice = await visit.invoice(invoice_id)
    if used is not None and invoice.version == draft.invoice_version:
        draft = draft.with_proposal(used, proposals_of(invoice))
    elif used is not None:
        refusal = RefusedError(HTTPStatus.CONFLICT, CHANGED_MEANWHILE, ())
    return await correction_page(visit, invoice, draft, number, refusal)


async def save_correction(visit: Visit, invoice_id: UUID, draft: Draft) -> Response:
    decided = await visit.decide(f"{invoice_id}/corrections", draft.to_send())
    is_approved = decided.state == "approved"
    saved = CORRECTED_AND_APPROVED if is_approved else CORRECTED_AND_WAITS
    if await visit.sees(invoice_id):
        return tell_at(place_of(invoice_id), visit, saved)
    return tell_at("/", visit, f"{saved} {NO_LONGER_YOURS}")


@routes.post("/invoices/{invoice_id}/approve")
async def post_approval(invoice_id: UUID, form: OwnForm, visit: TheVisit) -> Response:
    versions = ("invoice", "purchase_order", "supplier", "rules")
    body: dict[str, JsonValue] = {
        f"{name}_version": form.whole_number(f"{name}_version") for name in versions
    }
    body["accepted_reasons"] = [*form.all("accept")]
    try:
        decided = await visit.decide(f"{invoice_id}/approvals", body)
    except RefusedError as error:
        return await invoice_page(visit, invoice_id, refusal=error)
    is_approved = decided.state == "approved"
    notice = APPROVED if is_approved else ONE_MORE_PERSON
    return tell_at(place_of(invoice_id), visit, notice)


@routes.post("/invoices/{invoice_id}/reject")
async def post_rejection(invoice_id: UUID, form: OwnForm, visit: TheVisit) -> Response:
    body: dict[str, JsonValue] = {
        "invoice_version": form.whole_number("invoice_version"),
        "reason": form.one("reason"),
    }
    try:
        await visit.decide(f"{invoice_id}/rejections", body)
    except RefusedError as error:
        if error.problems:
            error = RefusedError(error.status, WRITE_WHY, ())
        return await invoice_page(visit, invoice_id, refusal=error)
    return tell_at(place_of(invoice_id), visit, REJECTED)


async def nobody_signed_in(request: Request, _error: NobodySignedInError) -> Response:
    if request.method == "GET" and request.url.path == "/":
        return go_to("/sign-in")
    return sign_in_page(None, HTTPStatus.UNAUTHORIZED, SIGN_IN_ENDED)


async def sign_in_ended(request: Request, _error: SignInEndedError) -> Response:
    desk = the_desk(request)
    desk.sessions.end(request.cookies.get(desk.cookie))
    return sign_in_page(None, HTTPStatus.UNAUTHORIZED, SIGN_IN_ENDED)


async def refused(request: Request, error: RefusedError) -> Response:
    return message(request, error.status, words.spelled_out(error.detail))


async def no_answer(request: Request, error: NoAnswerError) -> Response:
    return message(
        request,
        HTTPStatus.SERVICE_UNAVAILABLE,
        str(error),
        request.path_params.get("invoice_id"),
    )


async def not_from_this_page(request: Request, _error: Exception) -> Response:
    return message(request, HTTPStatus.FORBIDDEN, NOT_FROM_THIS_PAGE)


async def no_such_page(request: Request, _error: Exception) -> Response:
    return message(request, HTTPStatus.NOT_FOUND, "There is no such page.")


async def not_possible(request: Request, error: HTTPException) -> Response:
    if error.status_code == HTTPStatus.NOT_FOUND:
        return await no_such_page(request, error)
    text = f"This is not possible here: {HTTPStatus(error.status_code).phrase}."
    return message(request, error.status_code, text)


def create_page(core: Core, sign_in: SignIn, port: int) -> FastAPI:
    app = FastAPI(
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        max_body_size=MOST_FORM_BYTES,
        exception_handlers={
            NobodySignedInError: nobody_signed_in,
            SignInEndedError: sign_in_ended,
            RefusedError: refused,
            NoAnswerError: no_answer,
            NotFromThisPageError: not_from_this_page,
            FormError: not_from_this_page,
            RequestValidationError: no_such_page,
            HTTPException: not_possible,
        },
    )
    app.state.desk = Desk(core, sign_in, Sessions(), f"approval_page_{port}")
    app.include_router(routes)
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"))
    app.middleware("http")(guard(port))
    return app
