"""Public read-only Culture API (People)."""

from __future__ import annotations

from django.http import HttpResponse
from django.utils.http import http_date
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.responses import Response

from culture.models import Person, PersonSocialAccount

router = Router(tags=["culture"])


class SocialAccountOut(Schema):
    platform: str
    handle: str
    url: str
    follower_count: int | None = None
    follower_count_as_of: str | None = None


class PersonListItem(Schema):
    slug: str
    name: str
    category: str
    known_for: str
    connection: str
    connection_note: str = ""
    years: str = ""
    photo_url: str | None = None


class PersonDetail(PersonListItem):
    short_bio: str
    photo_credit: str = ""
    social_accounts: list[SocialAccountOut]


def _photo_url(person: Person) -> str | None:
    if not person.photo_data:
        return None
    url = f"/api/culture/people/{person.slug}/photo"
    if person.photo_updated_at:
        url = f"{url}?v={int(person.photo_updated_at.timestamp())}"
    return url


def _list_item(person: Person) -> dict:
    return {
        "slug": person.slug,
        "name": person.name,
        "category": person.category,
        "known_for": person.known_for,
        "connection": person.connection,
        "connection_note": person.connection_note,
        "years": person.years,
        "photo_url": _photo_url(person),
    }


def _social_out(account: PersonSocialAccount) -> dict:
    return {
        "platform": account.platform,
        "handle": account.handle,
        "url": account.url,
        "follower_count": account.follower_count,
        "follower_count_as_of": (
            account.follower_count_as_of.isoformat()
            if account.follower_count_as_of
            else None
        ),
    }


def _detail(person: Person) -> dict:
    payload = _list_item(person)
    payload["short_bio"] = person.short_bio
    payload["photo_credit"] = person.photo_credit
    payload["social_accounts"] = [
        _social_out(a) for a in person.social_accounts.all()
    ]
    return payload


def _cached(payload) -> Response:
    response = Response(payload)
    response["Cache-Control"] = "public, max-age=60"
    return response


@router.get(
    "/people",
    auth=None,
    summary="Published Culture people",
    response=list[PersonListItem],
)
def list_people(request, category: str | None = None):
    qs = (
        Person.objects.filter(is_published=True)
        .order_by("sort_order", "name")
    )
    if category:
        if category not in {c.value for c in Person.Category}:
            raise HttpError(400, "category must be famous or influencer")
        qs = qs.filter(category=category)
    return _cached([_list_item(p) for p in qs])


@router.get(
    "/people/{slug}",
    auth=None,
    summary="One published person",
    response=PersonDetail,
)
def person_detail(request, slug: str):
    person = (
        Person.objects.filter(slug=slug, is_published=True)
        .prefetch_related("social_accounts")
        .first()
    )
    if person is None:
        raise HttpError(404, "Person not found")
    return _cached(_detail(person))


@router.get(
    "/people/{slug}/photo",
    auth=None,
    summary="Published person photo",
)
def person_photo(request, slug: str):
    person = Person.objects.filter(slug=slug, is_published=True).first()
    if person is None or not person.photo_data:
        raise HttpError(404, "Photo not found")
    content_type = person.photo_content_type or "application/octet-stream"
    response = HttpResponse(bytes(person.photo_data), content_type=content_type)
    version_param = request.GET.get("v")
    if version_param is not None:
        response["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        response["Cache-Control"] = "public, max-age=300, must-revalidate"
    if person.photo_updated_at:
        response["Last-Modified"] = http_date(person.photo_updated_at.timestamp())
        response["ETag"] = (
            f'"{person.pk}-{int(person.photo_updated_at.timestamp())}"'
        )
    return response


@router.get(
    "/admin/people/{person_id}/photo",
    summary="Staff-only person photo (includes drafts)",
)
def admin_person_photo(request, person_id: int):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or not user.is_staff:
        raise HttpError(403, "Staff login required")
    person = Person.objects.filter(pk=person_id).first()
    if person is None or not person.photo_data:
        raise HttpError(404, "Photo not found")
    content_type = person.photo_content_type or "application/octet-stream"
    return HttpResponse(bytes(person.photo_data), content_type=content_type)
