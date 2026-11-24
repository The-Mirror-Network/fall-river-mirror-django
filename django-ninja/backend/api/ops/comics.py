from ninja import Field, Router, Schema
from ninja.errors import HttpError
from pydantic import ConfigDict

from api.comics import ComicPublishError, publish_rats_and_chickens

router = Router(tags=["comics"])

CREATE_COMIC_EXAMPLE = {"no_image": False}


class CreateComicIn(Schema):
    """Optional inputs for generating this week's Rats and Chickens strip."""

    model_config = ConfigDict(json_schema_extra={"example": CREATE_COMIC_EXAMPLE})

    from_id: int | None = Field(
        default=None,
        examples=[None],
        description="Build from one news article by database id instead of recent anchors.",
    )
    from_slug: str | None = Field(
        default=None,
        examples=[None],
        description="Build from one news article by slug instead of recent anchors.",
    )
    no_image: bool = Field(
        default=False,
        examples=[False],
        description="Skip drawing panel images (text-only strip; much faster).",
    )


class CreateComicOut(Schema):
    id: int
    slug: str
    title: str
    url: str
    image: bool
    panel_count: int = 0
    comic_meta: dict | None = None
    comic_panels: list[dict] | None = None


def _create_comic(payload: CreateComicIn) -> CreateComicOut:
    try:
        return publish_rats_and_chickens(
            from_id=payload.from_id,
            from_slug=payload.from_slug,
            no_image=payload.no_image,
        )
    except ComicPublishError as exc:
        raise HttpError(exc.status, str(exc)) from exc


@router.post(
    "/comics",
    response={200: CreateComicOut, 400: dict, 404: dict, 503: dict},
    summary="Create this week's comic",
)
def create_comic(request, payload: CreateComicIn):
    """Generate a new Rats and Chickens strip from recent meeting anchors (or one article).

    Full run draws four panel images and can take several minutes. Pass ``{"no_image": true}``
    for a text-only strip in seconds.
    """
    return _create_comic(payload)


@router.post(
    "/comics/rats-and-chickens",
    response={200: CreateComicOut, 400: dict, 404: dict, 503: dict},
    summary="Create Rats and Chickens strip (alias)",
    include_in_schema=False,
)
def create_rats_and_chickens(request, payload: CreateComicIn):
    """Alias for ``POST /api/comics``."""
    return _create_comic(payload)
