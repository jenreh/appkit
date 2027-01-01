"""API endpoints for serving generated images."""

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from appkit_auth.fastapi import RequiredSession
from appkit_commons.database.session import get_asyncdb_session
from appkit_imagecreator.backend.repository import image_repo
from appkit_imagecreator.configuration import ImageCreatorPaths

logger = logging.getLogger(__name__)

type ContentDisposition = Literal["inline", "attachment"]


async def get_image(
    image_id: int,
    user: RequiredSession,
    content_disposition: Annotated[ContentDisposition, Query()] = "inline",
) -> Response:
    """Serve a generated image by ID.

    Args:
        image_id: The database ID of the image to retrieve.
        user: The authenticated user resolved from the session.
        content_disposition: Response content disposition.

    Returns:
        The image binary data with appropriate content type.

    Raises:
        HTTPException: 401 without a valid session, 404 if the image
            is not found or not owned by the user.
    """
    logger.debug("Serving image %d to user %d", image_id, user.user_id)

    async with get_asyncdb_session() as session:
        result = await image_repo.find_image_data(
            session, image_id, user_id=user.user_id
        )

    if result is None:
        logger.warning("Image not found: %d", image_id)
        raise HTTPException(status_code=404, detail="Image not found")

    image_data, content_type = result

    return Response(
        content=image_data,
        media_type=content_type,
        headers={
            # Session-authenticated, so: "private" keeps it out of shared and
            # proxy caches, and the short lifetime bounds how long a *later*
            # user of the same browser profile could be served it straight from
            # cache without this endpoint's session check running at all.
            "Cache-Control": "private, max-age=300, must-revalidate",
            "Content-Disposition": (
                f'{content_disposition}; filename="image_{image_id}.png"'
            ),
        },
    )


def create_image_router(prefix: str = ImageCreatorPaths().api) -> APIRouter:
    """The route that returns an image to its owner.

    Args:
        prefix: Where the route starts. If the browser calls it at another path,
            register ``ImageCreatorPaths`` too.
    """
    router = APIRouter(prefix=prefix, tags=["images"])
    router.get("/{image_id}")(get_image)
    return router


router = create_image_router()
