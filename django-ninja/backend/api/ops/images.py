from typing import Optional

from ninja import Router

from app.data.enum_classes import Artist, ImageModel, TextModel
from api.ops.bridge import call_handler

router = Router(tags=["images"])


@router.post("/image/generate/batch/{artist_name}/{amount}")
def image_generate_batch(
    request,
    artist_name: Artist,
    amount: int,
    model: ImageModel = ImageModel.GPT_IMAGE_2_6_FLARE,
    snippet_text_model: Optional[TextModel] = None,
):
    from api.routes.images import bulk_generate_images

    return call_handler(
        bulk_generate_images,
        amount=amount,
        artist_name=artist_name,
        model=model,
        snippet_text_model=snippet_text_model,
    )


@router.post("/image/generate/{artist_name}/{article_id}")
def image_generate(
    request,
    artist_name: Artist,
    article_id: int,
    model: ImageModel = ImageModel.GPT_IMAGE_2_6_FLARE,
    snippet_text_model: Optional[TextModel] = None,
):
    from api.routes.images import generate_image

    return call_handler(
        generate_image,
        artist_name=artist_name,
        article_id=article_id,
        model=model,
        snippet_text_model=snippet_text_model,
    )


@router.delete("/image/delete/{art_id}")
def image_delete(request, art_id: int):
    from api.routes.images import delete_art_endpoint

    return call_handler(delete_art_endpoint, art_id=art_id)


@router.delete("/art/delete-all")
def art_delete_all(request):
    from api.routes.images import delete_all_art_endpoint

    return call_handler(delete_all_art_endpoint)


@router.patch("/image/{art_id}/regenerate")
def image_regenerate(
    request,
    art_id: int,
    artist_name: Artist = Artist.SPECTRA_VERITAS,
    model: ImageModel = ImageModel.GPT_IMAGE_2_6_FLARE,
    snippet_text_model: Optional[TextModel] = None,
):
    from api.routes.images import regenerate_art_image

    return call_handler(
        regenerate_art_image,
        art_id=art_id,
        artist_name=artist_name,
        model=model,
        snippet_text_model=snippet_text_model,
    )


@router.delete("/art/cleanup-duplicates")
def art_cleanup_duplicates(request):
    from api.routes.images import cleanup_duplicate_art

    return call_handler(cleanup_duplicate_art)
