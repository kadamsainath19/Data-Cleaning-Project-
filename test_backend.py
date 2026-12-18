import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import (
    authenticate_user,
    get_user_upload,
    init_db,
    list_admin_uploads,
    register_user,
    save_upload,
)


class BackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.db"
        self.environment = patch.dict(
            os.environ, {"ADMIN_EMAIL": "", "ADMIN_PASSWORD": ""}
        )
        self.environment.start()
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.environment.stop()
        self.temp_dir.cleanup()

    def test_registration_normalizes_email_and_authenticates_password(self) -> None:
        user_id = register_user(
            "  User@Example.com ", "correct-horse-battery", self.db_path
        )

        user = authenticate_user("user@example.com", "correct-horse-battery", self.db_path)

        self.assertEqual(user["id"], user_id)
        self.assertEqual(user["role"], "user")
        self.assertIsNone(
            authenticate_user("user@example.com", "incorrect-password", self.db_path)
        )

    def test_uploads_are_saved_and_admin_listing_excludes_contents(self) -> None:
        user_id = register_user("user@example.com", "correct-horse-battery", self.db_path)
        other_user_id = register_user(
            "other@example.com", "another-correct-password", self.db_path
        )
        content = b"private,csv\n1,2\n"
        upload_id = save_upload(user_id, "sample.csv", content, self.db_path)

        records = list_admin_uploads(self.db_path)

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["file_name"], "sample.csv")
        self.assertNotIn("content", records[0])
        self.assertEqual(
            get_user_upload(user_id, upload_id, self.db_path)["content"], content
        )
        self.assertIsNone(get_user_upload(other_user_id, upload_id, self.db_path))

    def test_admin_account_is_bootstrapped_from_environment(self) -> None:
        with patch.dict(
            os.environ,
            {
                "ADMIN_EMAIL": "admin@example.com",
                "ADMIN_PASSWORD": "admin-password-123",
            },
        ):
            init_db(self.db_path)

        admin = authenticate_user(
            "admin@example.com", "admin-password-123", self.db_path
        )

        self.assertEqual(admin["role"], "admin")


if __name__ == "__main__":
    unittest.main()
