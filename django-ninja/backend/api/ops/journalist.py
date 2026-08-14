from ninja import Router

from app.data.enum_classes import Journalist
from api.ops.bridge import call_handler

router = Router(tags=["journalist"])


@router.get("/journalist/{journalist_name}")
def journalist_profile(request, journalist_name: Journalist):
    from app.routers.journalist import get_journalist_profile

    return call_handler(get_journalist_profile, journalist_name=journalist_name)
