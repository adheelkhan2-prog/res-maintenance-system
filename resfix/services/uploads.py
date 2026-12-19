"""Photo uploads. Files are checked by their content (magic bytes), not just the extension, and stored in the
database (not the static folder), so they survive restarts and only authorised users can view them."""
import os
import secrets

from flask import current_app
from werkzeug.utils import secure_filename

from ..models import Attachment

SIGNATURES = {
    b"\xff\xd8\xff": ("image/jpeg", ".jpg"),
    b"\x89PNG\r\n\x1a\n": ("image/png", ".png"),
    b"GIF87a": ("image/gif", ".gif"),
    b"GIF89a": ("image/gif", ".gif"),
}
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}


class UploadError(ValueError):
    pass


def sniff(head):
    for signature, info in SIGNATURES.items():
        if head.startswith(signature):
            return info
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return None


def save_photo(file_storage, request_obj, user):
    original = secure_filename(file_storage.filename or "") or "photo"
    ext = os.path.splitext(original)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise UploadError(f"{original}: only JPG, PNG, GIF or WebP photos are allowed.")
    head = file_storage.stream.read(16)
    kind = sniff(head)
    if kind is None:
        raise UploadError(f"{original}: the file is not a valid image.")
    file_storage.stream.seek(0, os.SEEK_END)
    size = file_storage.stream.tell()
    file_storage.stream.seek(0)
    if size > current_app.config["MAX_CONTENT_LENGTH"]:
        raise UploadError(f"{original}: photos must be smaller than 5 MB.")

    mime, safe_ext = kind
    stored = secrets.token_hex(16) + safe_ext
    return Attachment(request=request_obj, uploaded_by_id=user.id, stored_name=stored,
                      original_name=original[:255], mime_type=mime, size_bytes=size, data=file_storage.stream.read())


def delete_file(stored_name):
    """Photos uploaded before they were kept in the database lived in UPLOAD_FOLDER."""
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], stored_name)
    if os.path.exists(path):
        os.remove(path)
