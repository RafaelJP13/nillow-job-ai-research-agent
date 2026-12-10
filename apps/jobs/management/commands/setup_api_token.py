import os
import re
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from rest_framework.authtoken.models import Token


class Command(BaseCommand):
    help = "Create or reuse a REST API token and store it in .env."

    def add_arguments(self, parser):
        parser.add_argument(
            "--username",
            default="powerbi_reader",
            help="Username for the API token (default: powerbi_reader).",
        )
        parser.add_argument(
            "--env-file",
            default=settings.BASE_DIR / ".env",
            type=Path,
            help="Environment file to update (default: <project>/.env).",
        )
        parser.add_argument(
            "--rotate",
            action="store_true",
            help="Replace an existing token instead of reusing it.",
        )

    def handle(self, *args, **options):
        username = options["username"]
        env_file = options["env_file"]

        if not env_file.exists():
            raise CommandError(f"Environment file does not exist: {env_file}")

        user, _ = get_user_model().objects.get_or_create(
            username=username,
            defaults={"is_staff": False, "is_superuser": False},
        )

        if options["rotate"]:
            Token.objects.filter(user=user).delete()

        token, _ = Token.objects.get_or_create(user=user)
        self._update_env_file(env_file, token.key)
        self.stdout.write(
            self.style.SUCCESS(
                f"API token saved to {env_file} for user '{username}'."
            )
        )

    @staticmethod
    def _update_env_file(env_file, token):
        contents = env_file.read_text(encoding="utf-8")
        line_pattern = re.compile(r"^POWERBI_API_TOKEN\s*=.*$", re.MULTILINE)
        replacement = f"POWERBI_API_TOKEN={token}"

        if line_pattern.search(contents):
            contents = line_pattern.sub(replacement, contents, count=1)
        else:
            if contents and not contents.endswith("\n"):
                contents += "\n"
            contents += f"{replacement}\n"

        env_file.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=env_file.parent,
            delete=False,
        ) as temporary_file:
            temporary_file.write(contents)
            temporary_path = Path(temporary_file.name)

        try:
            os.replace(temporary_path, env_file)
        except Exception:
            temporary_path.unlink(missing_ok=True)
            raise
