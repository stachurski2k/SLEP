"""Wzorce ćwiczeń (filmy i obrazy) w MinIO.

Bucket ma publiczny odczyt, a nginx frontendu przekazuje /media/ do MinIO, więc adres zapisany
w ćwiczeniu (/media/<klucz>) działa bez wygasania i z zapytaniami o zakres (przewijanie wideo).
"""
import json
import logging
import os
import uuid

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

S3_URL = os.getenv("S3_URL", "http://localhost:9000")
S3_USER = os.getenv("S3_USER", "minioadmin")
S3_PASSWORD = os.getenv("S3_PASSWORD", "minioadmin")
S3_MEDIA_BUCKET = os.getenv("S3_MEDIA_BUCKET", "language-learning-media")
MEDIA_URL_PREFIX = "/media/"


class S3MediaStorage:
    def __init__(self) -> None:
        self._client = boto3.client(
            "s3",
            endpoint_url=S3_URL,
            region_name="us-east-1",
            aws_access_key_id=S3_USER,
            aws_secret_access_key=S3_PASSWORD,
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )
        self._bucket = S3_MEDIA_BUCKET
        self._bucket_ready = False

    def _ensure_bucket(self) -> None:
        """Bucket z polityką publicznego odczytu, zakładany przy pierwszym wgraniu."""
        if self._bucket_ready:
            return
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except ClientError:
            self._client.create_bucket(Bucket=self._bucket)
            logger.info("Created bucket s3://%s", self._bucket)
        policy = {
            "Version": "2012-10-17",
            "Statement": [{
                "Effect": "Allow",
                "Principal": {"AWS": ["*"]},
                "Action": ["s3:GetObject"],
                "Resource": [f"arn:aws:s3:::{self._bucket}/*"],
            }],
        }
        self._client.put_bucket_policy(Bucket=self._bucket, Policy=json.dumps(policy))
        self._bucket_ready = True

    def save(self, data: bytes, content_type: str, extension: str) -> str:
        """Zapisuje plik pod losową nazwą i zwraca adres względny do zapisania w ćwiczeniu."""
        self._ensure_bucket()
        key = f"exercise-media/{uuid.uuid4().hex}.{extension}"
        self._client.put_object(Bucket=self._bucket, Key=key, Body=data, ContentType=content_type)
        return f"{MEDIA_URL_PREFIX}{key}"
