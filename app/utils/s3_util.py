from botocore.exceptions import ClientError
from fastapi import Depends, HTTPException, Request, status
from app.database.config import settings


def get_s3_client(request: Request):
    s3_client = getattr(request.app.state, "s3_client", None)
    if s3_client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="S3 client is not initialized",
        )
    return s3_client
