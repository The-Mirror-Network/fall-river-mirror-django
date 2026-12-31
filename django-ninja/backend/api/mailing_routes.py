from ninja import Router, Schema
from ninja.errors import HttpError

from api.mailing import (
    MailingError,
    answer_prompt,
    confirm_token,
    request_signup,
    status_for,
    unsubscribe_token,
)

router = Router(tags=["mailing"])


class JoinIn(Schema):
    email: str


class TokenIn(Schema):
    token: str


class AnswerIn(Schema):
    yes: bool


class MailingOut(Schema):
    status: str


class MailingMeOut(Schema):
    ask: bool
    subscribed: bool


def _raise(exc: MailingError) -> None:
    raise HttpError(exc.status, exc.message) from exc


@router.post("/join", response={200: MailingOut, 400: MailingOut})
def join(request, payload: JoinIn):
    try:
        status = request_signup(payload.email)
    except MailingError as exc:
        _raise(exc)
    return MailingOut(status=status)


@router.post("/confirm", response={200: MailingOut, 400: MailingOut, 404: MailingOut})
def confirm(request, payload: TokenIn):
    try:
        status = confirm_token(payload.token)
    except MailingError as exc:
        _raise(exc)
    return MailingOut(status=status)


@router.post("/unsubscribe", response={200: MailingOut, 400: MailingOut, 404: MailingOut})
def unsubscribe(request, payload: TokenIn):
    try:
        status = unsubscribe_token(payload.token)
    except MailingError as exc:
        _raise(exc)
    return MailingOut(status=status)


@router.get("/me", response=MailingMeOut)
def me(request):
    return status_for(request.user)


@router.post("/answer", response={200: MailingOut, 400: MailingOut, 401: MailingOut})
def answer(request, payload: AnswerIn):
    try:
        status = answer_prompt(request.user, yes=payload.yes)
    except MailingError as exc:
        _raise(exc)
    return MailingOut(status=status)
