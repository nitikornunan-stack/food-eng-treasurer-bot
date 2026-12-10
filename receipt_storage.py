"""Private storage for student receipt images."""
import hashlib
import os
import re
import tempfile
from pathlib import Path

import requests
from fastapi import HTTPException

MAX_IMAGE = 2 * 1024 * 1024
STORAGE_ERROR = "ติดต่อพื้นที่เก็บภาพสลิปไม่ได้ กรุณาลองอีกครั้ง"


def media_type(image):
    if image.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if image.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    raise ValueError("กรุณาเลือกภาพ JPG หรือ PNG")


class LocalReceipts:
    def __init__(self, root):
        self.root = root

    def put(self, key, image):
        try:
            with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as file:
                path = Path(file.name)
                file.write(image)
            try:
                os.replace(path, self.root / key)
            finally:
                path.unlink(missing_ok=True)
        except OSError as exc:
            raise HTTPException(503, STORAGE_ERROR) from exc

    def get(self, key):
        try:
            with (self.root / key).open("rb") as file:
                return file.read(MAX_IMAGE + 1)
        except FileNotFoundError as exc:
            raise HTTPException(404, "ไม่พบภาพสลิป") from exc
        except OSError as exc:
            raise HTTPException(503, STORAGE_ERROR) from exc


class SupabaseReceipts:
    def __init__(self, url, bucket, key):
        self.base = f"{url}/storage/v1/object"
        self.bucket = bucket
        self.headers = {"apikey": key}
        if not key.startswith("sb_secret_"):
            self.headers["Authorization"] = f"Bearer {key}"

    def put(self, key, image):
        headers = {**self.headers, "Content-Type": media_type(image), "x-upsert": "true"}
        try:
            with requests.post(f"{self.base}/{self.bucket}/{key}", headers=headers,
                               data=image, timeout=(5, 20), allow_redirects=False) as response:
                if not 200 <= response.status_code < 300:
                    raise HTTPException(503, STORAGE_ERROR)
        except requests.RequestException as exc:
            raise HTTPException(503, STORAGE_ERROR) from exc

    def get(self, key):
        url = f"{self.base}/authenticated/{self.bucket}/{key}"
        try:
            with requests.get(url, headers=self.headers, stream=True,
                              timeout=(5, 20), allow_redirects=False) as response:
                if response.status_code == 404:
                    raise HTTPException(404, "ไม่พบภาพสลิป")
                if not 200 <= response.status_code < 300:
                    raise HTTPException(503, STORAGE_ERROR)
                image = bytearray()
                for chunk in response.iter_content(65536):
                    image.extend(chunk)
                    if len(image) > MAX_IMAGE:
                        raise HTTPException(503, STORAGE_ERROR)
                return bytes(image)
        except requests.RequestException as exc:
            raise HTTPException(503, STORAGE_ERROR) from exc


def configured_receipts():
    url = os.getenv("RECEIPT_SUPABASE_URL", "").rstrip("/")
    bucket = os.getenv("RECEIPT_SUPABASE_BUCKET", "")
    secret = os.getenv("RECEIPT_SUPABASE_KEY", "")
    if url or bucket or secret:
        if (not re.fullmatch(r"https://[a-z0-9]+(?:\.storage)?\.supabase\.co", url)
                or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", bucket) or not secret):
            raise HTTPException(503, STORAGE_ERROR)
        return SupabaseReceipts(url, bucket, secret)
    root = os.getenv("STUDENT_RECEIPT_DIR")
    if root and Path(root).is_absolute() and Path(root).is_dir():
        return LocalReceipts(Path(root))
    raise HTTPException(503, "กรุณาให้ผู้ดูแลตั้งค่าพื้นที่เก็บสลิปถาวร")


def checked_image(store, key):
    image = store.get(key)
    if len(image) > MAX_IMAGE or hashlib.sha256(image).hexdigest() != key:
        raise HTTPException(503, "ไฟล์สลิปไม่ตรงกับรายการ กรุณาแจ้งผู้ดูแล")
    try:
        return image, media_type(image)
    except ValueError as exc:
        raise HTTPException(503, STORAGE_ERROR) from exc
