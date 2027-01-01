"""Gives the tests settings of their own, before the app is imported.

A real .env is ignored, so no test can reach a real database or a paid model. Common
fixtures come from ``appkit_commons.testing``.
"""

import os

from cryptography.fernet import Fernet

os.environ.update(
    {
        "PYTHON_DOTENV_DISABLED": "1",
        "PROFILES": "local",
        "SECRET_PROVIDER": "local",
        "MN_DB_USER": "test",
        "MN_DB_PASSWORD": "test",
        "MN_DB_HOST": "database.invalid",
        "MN_DB_LISTEN_HOST": "database.invalid",
        "MN_DB_NAME": "test",
        "MN_DB_ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "MN_GEMINI_API_KEY": "test",
        "MN_OAUTH_ENDPOINT": "https://appkit.example.com/oauth",
        "MN_OAUTH_GITHUB_CLIENT_ID": "test",
        "MN_OAUTH_GITHUB_CLIENT_SECRET": "test",
        "MN_PASSKEY_RP_ID": "appkit.example.com",
        "MN_RESEND_API_KEY": "test",
        "MN_SERVER_ENDPOINT": "https://appkit.example.com",
    }
)

pytest_plugins = ["appkit_commons.testing"]
