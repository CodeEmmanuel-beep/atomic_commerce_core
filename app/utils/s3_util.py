from botocore.exceptions import ClientError
from fastapi import Depends, HTTPException, Request, status
from app.database.config import settings
from app.utils.logger import get_logger

logger = get_logger("s3 bucket")


def get_s3_client(request: Request):
    s3_client = getattr(request.app.state, "s3_client", None)
    if s3_client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="S3 client is not initialized",
        )
    return s3_client


def get_public_url(filename):
    return f"{settings.AWS_ENDPOINT_URL_S3}/{settings.BUCKET}/{filename}"


async def clean_up(client, filenames, context_1, context_2):
    if isinstance(filenames, str):
        filenames = [filenames]

    try:
        for i in range(0, len(filenames), 1000):
            batch = filenames[i : i + 1000]
            response = await client.delete_objects(
                Bucket=settings.BUCKET,
                Delete={"Objects": [{"Key": key} for key in batch], "Quiet": False},
            )
            logger.info("neon bucket delete response %s", response.get("Deleted", []))
            if response.get("Errors"):
                logger.error(
                    "Failed to delete some objects from S3: %s", response["Errors"]
                )
            elif not response.get("Deleted"):
                logger.error("%s, %s", context_1, batch)
            else:
                logger.info("%s, %s", context_2, batch)
    except ClientError as e:
        logger.error(f"Failed to delete {filenames} from S3: {e}")
    except Exception as e:
        logger.exception("CRITICAL STORAGE ERROR")
