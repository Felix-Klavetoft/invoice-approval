import asyncio
import logging
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from enum import StrEnum
from typing import Annotated, Any, override
lazy from collections.abc import AsyncGenerator, Callable, Coroutine, Generator
lazy from uuid import UUID

import psycopg
from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
)
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from invoice_approval.approval import (
    Approval,
    Correction,
    Decided,
    OpenedInvoice,
    Rejection,
    WaitingInvoice,
    approve_invoice,
    correct_invoice,
    list_waiting,
    open_invoice,
    read_file,
    reject_invoice,
)
from invoice_approval.caller import Caller, Right
from invoice_approval.database import NotUpgradedError, require_upgraded, transaction
from invoice_approval.emails import (
    MAX_REQUEST_BYTES,
    Email,
    RefusedAttachments,
    SavedEmail,
    list_refused,
    save_email,
)
from invoice_approval.reading.page_view import PageView, view_page
from invoice_approval.reading.reader import NotReadError
from invoice_approval.records import (
    NotAcceptedError,
    PurchaseOrder,
    SavedPurchaseOrder,
    SavedSupplier,
    Supplier,
    Viewer,
    load_purchase_order,
    load_supplier,
)
from invoice_approval.sign_in import (
    NoKeysError,
    NotSignedInError,
    SettingError,
    SignIn,
    read_delivery_key,
)
from invoice_approval.status import (
    Found,
    FoundInvoice,
    InvoiceSearch,
    InvoiceStatus,
    NumberSearch,
    find_invoices,
    show_status,
)
lazy from invoice_approval.live_mode import live_token_check
lazy from invoice_approval.local_mode import local_token_check

MODE = "CORE_MODE"
PAGES_DRAWN_AT_ONCE = 2
TRANSACTIONS_AT_ONCE = 20
LONGEST_WAIT_FOR_A_LOCK = "5s"

logger = logging.getLogger(__name__)


class Mode(StrEnum):
    LOCAL = "local"
    LIVE = "live"


def open_to(*needs: frozenset[Right]) -> type[APIRoute]:
    class RouteThatChecksTheCallerFirst(APIRoute):
        @override
        def get_route_handler(
            self,
        ) -> Callable[[Request], Coroutine[Any, Any, Response]]:
            answer = super().get_route_handler()

            async def answer_a_caller_with_a_right(request: Request) -> Response:
                sign_in: SignIn = request.app.state.sign_in
                caller = await run_in_threadpool(sign_in.caller, request.headers)
                if any(caller.rights.isdisjoint(rights) for rights in needs):
                    raise HTTPException(403, "You do not have the right to do this.")
                request.state.caller = caller
                response = await answer(request)
                response.headers["Cache-Control"] = "no-store"
                return response

            return answer_a_caller_with_a_right

    return RouteThatChecksTheCallerFirst


READS_INVOICES = frozenset({Right.READ_OWN_INVOICES, Right.READ_ALL_INVOICES})
APPROVES_INVOICES = frozenset({Right.APPROVE_INVOICES})

delivery = APIRouter(route_class=open_to(frozenset({Right.HAND_IN_EMAILS})))
work = APIRouter(route_class=open_to(READS_INVOICES))
overview = APIRouter(route_class=open_to(frozenset({Right.READ_ALL_INVOICES})))
decisions = APIRouter(route_class=open_to(READS_INVOICES, APPROVES_INVOICES))
setup = APIRouter(route_class=open_to(frozenset({Right.LOAD_ORDERS})))
ROUTERS = {
    Mode.LOCAL: (delivery, work, overview, decisions, setup),
    Mode.LIVE: (delivery, work, overview, decisions),
}


def current_caller(request: Request) -> Caller:
    return request.state.caller


type SignedInCaller = Annotated[Caller, Depends(current_caller)]


def current_viewer(caller: SignedInCaller) -> Viewer:
    return Viewer(caller.user_id, Right.READ_ALL_INVOICES in caller.rights)


type CurrentViewer = Annotated[Viewer, Depends(current_viewer)]


async def wait_for_a_free_transaction(request: Request) -> AsyncGenerator[None]:
    async with request.app.state.transactions:
        yield


type FreeTransaction = Annotated[
    None,
    Depends(wait_for_a_free_transaction, scope="function"),
]


def open_transaction(
    caller: SignedInCaller,
    _free: FreeTransaction,
) -> Generator[psycopg.Connection]:
    with transaction(caller.name) as connection:
        connection.execute(
            "SELECT set_config('lock_timeout', %s, true)",
            [LONGEST_WAIT_FOR_A_LOCK],
        )
        yield connection


type Transaction = Annotated[
    psycopg.Connection,
    Depends(open_transaction, scope="function"),
]


async def not_signed_in(_request: Request, _error: NotSignedInError) -> JSONResponse:
    return JSONResponse(
        {"detail": "Send a valid token or delivery key."},
        status_code=401,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def no_keys(_request: Request, _error: NoKeysError) -> JSONResponse:
    return JSONResponse(
        {"detail": "The sign-in cannot be checked now."},
        status_code=503,
    )


async def not_readable(
    _request: Request,
    error: RequestValidationError,
) -> JSONResponse:
    detail = [
        {key: value for key, value in problem.items() if key != "input"}
        for problem in error.errors()
    ]
    return JSONResponse({"detail": jsonable_encoder(detail)}, status_code=422)


async def not_accepted(_request: Request, error: NotAcceptedError) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=409)


async def not_drawn(_request: Request, error: NotReadError) -> JSONResponse:
    detail = f"The page cannot be drawn. {error.why.message}"
    return JSONResponse({"detail": detail}, status_code=409)


async def no_database(
    _request: Request,
    error: psycopg.OperationalError,
) -> JSONResponse:
    logger.error("The database does not answer: %s", error)
    return JSONResponse({"detail": "The database does not answer."}, status_code=503)


async def not_upgraded(_request: Request, error: NotUpgradedError) -> JSONResponse:
    logger.error("%s", error)
    return JSONResponse({"detail": str(error)}, status_code=503)


async def locked_too_long(
    _request: Request,
    _error: psycopg.errors.LockNotAvailable,
) -> JSONResponse:
    detail = "Somebody else is working with the same records. Try again in a moment."
    return JSONResponse({"detail": detail}, status_code=503)


def healthz(request: Request) -> dict[str, str]:
    return {"status": "ok", "mode": request.app.state.mode}


@setup.post("/suppliers")
def post_supplier(
    supplier: Supplier,
    connection: Transaction,
    *,
    keep_saved: bool = False,
) -> SavedSupplier:
    return load_supplier(connection, supplier, keep_saved=keep_saved)


@setup.post("/purchase-orders")
def post_purchase_order(
    order: PurchaseOrder,
    connection: Transaction,
    same_product: Annotated[frozenset[int], Query()] = frozenset(),
    *,
    keep_saved: bool = False,
) -> SavedPurchaseOrder:
    return load_purchase_order(
        connection,
        order,
        keep_saved=keep_saved,
        same_product=same_product,
    )


@delivery.post("/emails", status_code=202)
def post_email(email: Email, connection: Transaction) -> SavedEmail:
    return save_email(connection, email)


def or_not_found[Found](found: Found | None) -> Found:
    if found is None:
        raise HTTPException(404, "There is no such invoice.")
    return found


@work.get("/invoices")
def get_invoices(
    search: Annotated[InvoiceSearch, Query()],
    viewer: CurrentViewer,
    connection: Transaction,
) -> Found[FoundInvoice]:
    return find_invoices(connection, viewer, search)


@work.get("/invoices/status")
def get_status(
    search: Annotated[NumberSearch, Query()],
    viewer: CurrentViewer,
    connection: Transaction,
) -> Found[InvoiceStatus]:
    return show_status(connection, viewer, search)


@work.get("/invoices/waiting")
def get_waiting_invoices(
    viewer: CurrentViewer,
    connection: Transaction,
) -> list[WaitingInvoice]:
    return list_waiting(connection, viewer)


@work.get("/invoices/{invoice_id}")
def get_invoice(
    invoice_id: UUID,
    viewer: CurrentViewer,
    connection: Transaction,
) -> OpenedInvoice:
    return or_not_found(open_invoice(connection, invoice_id, viewer))


@work.get("/invoices/{invoice_id}/file")
def get_file(
    invoice_id: UUID,
    viewer: CurrentViewer,
    connection: Transaction,
) -> Response:
    return Response(
        or_not_found(read_file(connection, invoice_id, viewer)),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{invoice_id}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@work.get("/invoices/{invoice_id}/pages/{number}")
async def get_page(
    invoice_id: UUID,
    number: Annotated[int, Path(ge=1)],
    viewer: CurrentViewer,
    request: Request,
) -> PageView:
    def draw() -> PageView | None:
        with transaction(current_caller(request).name) as connection:
            pdf = or_not_found(read_file(connection, invoice_id, viewer))
        return view_page(pdf, number)

    drawing: ThreadPoolExecutor = request.app.state.drawing
    page = await asyncio.get_running_loop().run_in_executor(drawing, draw)
    if page is None:
        raise HTTPException(404, "The invoice has no such page.")
    return page


@overview.get("/attachments/not-accepted")
def get_refused_attachments(
    connection: Transaction,
    before: UUID | None = None,
) -> RefusedAttachments:
    return list_refused(connection, before)


@decisions.post("/invoices/{invoice_id}/corrections")
def post_correction(
    invoice_id: UUID,
    correction: Correction,
    viewer: CurrentViewer,
    connection: Transaction,
) -> Decided:
    return or_not_found(correct_invoice(connection, invoice_id, viewer, correction))


@decisions.post("/invoices/{invoice_id}/approvals")
def post_approval(
    invoice_id: UUID,
    approval: Approval,
    viewer: CurrentViewer,
    connection: Transaction,
) -> Decided:
    return or_not_found(approve_invoice(connection, invoice_id, viewer, approval))


@decisions.post("/invoices/{invoice_id}/rejections")
def post_rejection(
    invoice_id: UUID,
    rejection: Rejection,
    viewer: CurrentViewer,
    connection: Transaction,
) -> Decided:
    return or_not_found(reject_invoice(connection, invoice_id, viewer, rejection))


def create_app(mode: Mode, sign_in: SignIn) -> FastAPI:
    app = FastAPI(
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        max_body_size=MAX_REQUEST_BYTES,
        exception_handlers={
            NotSignedInError: not_signed_in,
            NoKeysError: no_keys,
            RequestValidationError: not_readable,
            NotAcceptedError: not_accepted,
            NotReadError: not_drawn,
            psycopg.OperationalError: no_database,
            NotUpgradedError: not_upgraded,
            psycopg.errors.LockNotAvailable: locked_too_long,
        },
    )
    app.state.mode = mode
    app.state.sign_in = sign_in
    app.state.transactions = asyncio.Semaphore(TRANSACTIONS_AT_ONCE)
    app.state.drawing = ThreadPoolExecutor(PAGES_DRAWN_AT_ONCE)
    app.add_api_route("/healthz", healthz)
    for router in ROUTERS[mode]:
        app.include_router(router)
    return app


def start() -> FastAPI:
    try:
        mode = read_mode(os.environ.get(MODE))
        token_check = (
            live_token_check(os.environ)
            if mode is Mode.LIVE
            else local_token_check(os.environ)
        )
        sign_in = SignIn(token_check, read_delivery_key(os.environ))
        look_for_the_new_columns()
    except (SettingError, NotUpgradedError) as error:
        sys.exit(f"The core service did not start. {error}")
    return create_app(mode, sign_in)


def look_for_the_new_columns() -> None:
    try:
        require_upgraded("core service")
    except psycopg.OperationalError as error:
        logger.warning("The database does not answer yet: %s", error)


def read_mode(chosen: str | None) -> Mode:
    try:
        return Mode(chosen)
    except ValueError:
        message = f"Set {MODE} to {Mode.LOCAL} or {Mode.LIVE}."
        raise SettingError(message) from None
