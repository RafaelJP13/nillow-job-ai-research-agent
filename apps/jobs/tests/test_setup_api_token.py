from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from rest_framework.authtoken.models import Token


class SetupApiTokenCommandTests(TestCase):
    def test_creates_token_and_writes_env_file(self):
        with TemporaryDirectory() as temporary_directory:
            env_file = Path(temporary_directory) / ".env"
            env_file.write_text("DJANGO_SECRET_KEY=test-secret\n", encoding="utf-8")

            call_command("setup_api_token", env_file=env_file)

            token = Token.objects.get(user__username="powerbi_reader")
            self.assertIn(
                f"POWERBI_API_TOKEN={token.key}\n",
                env_file.read_text(encoding="utf-8"),
            )

    def test_reuses_token_and_updates_existing_env_value(self):
        user = get_user_model().objects.create_user(username="powerbi_reader")
        token = Token.objects.create(user=user)

        with TemporaryDirectory() as temporary_directory:
            env_file = Path(temporary_directory) / ".env"
            env_file.write_text(
                "POWERBI_API_TOKEN=old-token\nDJANGO_SECRET_KEY=test-secret\n",
                encoding="utf-8",
            )

            call_command("setup_api_token", env_file=env_file)

            self.assertEqual(
                Token.objects.get(user=user).key,
                token.key,
            )
            self.assertIn(
                f"POWERBI_API_TOKEN={token.key}\n",
                env_file.read_text(encoding="utf-8"),
            )

    def test_rotate_replaces_token(self):
        user = get_user_model().objects.create_user(username="powerbi_reader")
        old_token = Token.objects.create(user=user)

        with TemporaryDirectory() as temporary_directory:
            env_file = Path(temporary_directory) / ".env"
            env_file.write_text("POWERBI_API_TOKEN=old-token\n", encoding="utf-8")

            call_command("setup_api_token", env_file=env_file, rotate=True)

            new_token = Token.objects.get(user=user)
            self.assertNotEqual(new_token.key, old_token.key)
            self.assertIn(
                f"POWERBI_API_TOKEN={new_token.key}\n",
                env_file.read_text(encoding="utf-8"),
            )
