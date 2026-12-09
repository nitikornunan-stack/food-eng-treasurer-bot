import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from receipt_storage import LocalReceipts, SupabaseReceipts, checked_image

PNG = b"\x89PNG\r\n\x1a\nexample"
KEY = hashlib.sha256(PNG).hexdigest()


class ReceiptStorageTest(unittest.TestCase):
    def test_new_storage_instance_reads_same_local_image(self):
        with tempfile.TemporaryDirectory() as root:
            LocalReceipts(Path(root)).put(KEY, PNG)
            self.assertEqual(checked_image(LocalReceipts(Path(root)), KEY), (PNG, "image/png"))

    @patch("receipt_storage.requests.post")
    @patch("receipt_storage.requests.get")
    def test_cloud_client_keeps_image_private(self, get, post):
        post.return_value.__enter__.return_value.status_code = 200
        reply = MagicMock(status_code=200)
        reply.iter_content.return_value = [PNG[:8], PNG[8:]]
        get.return_value.__enter__.return_value = reply
        args = ("https://example.supabase.co", "student-receipts", "sb_secret_fixture")
        SupabaseReceipts(*args).put(KEY, PNG)
        self.assertEqual(checked_image(SupabaseReceipts(*args), KEY), (PNG, "image/png"))
        self.assertEqual(post.call_args.args[0], f"{args[0]}/storage/v1/object/student-receipts/{KEY}")
        self.assertEqual(get.call_args.args[0], f"{args[0]}/storage/v1/object/authenticated/student-receipts/{KEY}")
        self.assertFalse(post.call_args.kwargs["allow_redirects"])
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertEqual(post.call_args.kwargs["headers"]["x-upsert"], "true")
        self.assertEqual(get.call_args.kwargs["headers"], {"apikey": args[2]})

    @patch("receipt_storage.requests.get")
    def test_storage_failure_is_not_reported_as_success(self, get):
        get.return_value.__enter__.return_value.status_code = 403
        with self.assertRaises(HTTPException) as caught:
            SupabaseReceipts("https://example.supabase.co", "student-receipts", "fixture").get(KEY)
        self.assertEqual(caught.exception.status_code, 503)
