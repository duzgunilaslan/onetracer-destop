"""OneTracker login dialog for aw-qt."""
import json
import logging
import sys
from pathlib import Path
from typing import Optional, Tuple

import requests
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
)

import aw_core.dirs

logger = logging.getLogger(__name__)

AUTH_BASE_URL = "https://karar-arama-auth-preprod.onedocs.ai"
_AUTH_FILE_NAME = "onetracker_auth.json"


def _auth_file() -> Path:
    return Path(aw_core.dirs.get_config_dir("aw-qt")) / _AUTH_FILE_NAME


# ---------------------------------------------------------------------------
# Persistence helpers
# ---------------------------------------------------------------------------

def save_auth(email: str, token: str) -> None:
    path = _auth_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"email": email, "token": token}), encoding="utf-8")
    logger.info("OneTracker auth saved for %s", email)


def load_auth() -> Tuple[Optional[str], Optional[str]]:
    """Return (email, token) or (None, None) if not saved."""
    path = _auth_file()
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            return data.get("email"), data.get("token")
    except Exception as exc:
        logger.warning("Could not load OneTracker auth: %s", exc)
    return None, None


def clear_auth() -> None:
    path = _auth_file()
    try:
        if path.exists():
            path.unlink()
            logger.info("OneTracker auth cleared")
    except Exception as exc:
        logger.warning("Could not clear OneTracker auth: %s", exc)


# ---------------------------------------------------------------------------
# Token verification
# ---------------------------------------------------------------------------

def verify_token(token: str) -> bool:
    """Return True if the stored token is still valid."""
    try:
        resp = requests.get(
            f"{AUTH_BASE_URL}/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        return resp.status_code == 200
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Login API call
# ---------------------------------------------------------------------------

def do_login(email: str, password: str) -> Optional[str]:
    """POST credentials, return access_token or raise on failure."""
    resp = requests.post(
        f"{AUTH_BASE_URL}/api/v1/auth/login",
        json={"email": email, "password": password},
        timeout=15,
    )
    if resp.status_code == 401:
        raise ValueError("Geçersiz email veya şifre.")
    resp.raise_for_status()
    return resp.json()["access_token"]


# ---------------------------------------------------------------------------
# Dialog
# ---------------------------------------------------------------------------

class LoginDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("OneTracker Giriş")
        self.setModal(True)
        self.setMinimumWidth(340)

        self._email: Optional[str] = None
        self._token: Optional[str] = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("OneTracker hesabınızla giriş yapın."))

        form = QFormLayout()
        self._email_edit = QLineEdit()
        self._email_edit.setPlaceholderText("ornek@sirket.com")
        self._password_edit = QLineEdit()
        self._password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Email:", self._email_edit)
        form.addRow("Şifre:", self._password_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _on_accept(self) -> None:
        email = self._email_edit.text().strip()
        password = self._password_edit.text()

        if not email or not password:
            QMessageBox.warning(self, "Giriş", "Email ve şifre zorunludur.")
            return

        try:
            token = do_login(email, password)
            self._email = email
            self._token = token
            self.accept()
        except ValueError as exc:
            QMessageBox.warning(self, "Giriş Başarısız", str(exc))
        except Exception as exc:
            logger.error("OneTracker login error: %s", exc)
            QMessageBox.critical(self, "Bağlantı Hatası", str(exc))

    def credentials(self) -> Tuple[Optional[str], Optional[str]]:
        return self._email, self._token


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def get_or_login(parent=None) -> Tuple[Optional[str], Optional[str]]:
    """
    Return (email, token).
    - Saved token geçerliyse direkt döner.
    - Geçersizse veya yoksa login dialog açar.
    - macOS'ta klavye focus düzeltmesi yapılır.
    """
    # macOS focus fix
    if sys.platform == "darwin":
        try:
            from AppKit import NSApplication  # type: ignore
            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        except Exception:
            pass

    email, token = load_auth()
    if email and token and verify_token(token):
        logger.info("OneTracker: saved session valid for %s", email)
        return email, token

    # Token yok veya süresi dolmuş → dialog göster
    dlg = LoginDialog(parent)
    if dlg.exec() == QDialog.DialogCode.Accepted:
        email, token = dlg.credentials()
        if email and token:
            save_auth(email, token)
            return email, token

    return None, None
