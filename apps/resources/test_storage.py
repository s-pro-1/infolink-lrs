from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings

from . import storage

S3 = dict(PRIVATE_STORAGE="s3", R2_BUCKET="lrs-private", R2_ENDPOINT_URL="https://acct.r2.cloudflarestorage.com",
          R2_ACCESS_KEY_ID="key", R2_SECRET_ACCESS_KEY="secret")


class StorageChoiceTests(SimpleTestCase):
    def setUp(self):
        storage._storage = None
        self.addCleanup(setattr, storage, "_storage", None)

    def test_default_is_the_local_private_folder(self):
        with override_settings(PRIVATE_STORAGE="local"):
            self.assertIsInstance(storage.get_private_storage(), storage.PrivateFileSystemStorage)

    def test_s3_needs_all_four_settings(self):
        for missing in ("R2_BUCKET", "R2_ENDPOINT_URL", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"):
            with override_settings(**{**S3, missing: ""}):
                with self.assertRaises(ImproperlyConfigured) as ctx:
                    storage.build_s3_storage()
                self.assertIn(missing, str(ctx.exception))

    def test_s3_storage_is_private_and_never_overwrites(self):
        with override_settings(**S3):
            st = storage.build_s3_storage()
        self.assertEqual(st.bucket_name, "lrs-private")
        self.assertFalse(st.file_overwrite)
        self.assertIsNone(st.default_acl)
        with self.assertRaises(ValueError):
            st.url("resources/abc/file.pdf")

    def test_local_storage_has_no_public_url_either(self):
        with self.assertRaises(ValueError):
            storage.PrivateFileSystemStorage().base_url
