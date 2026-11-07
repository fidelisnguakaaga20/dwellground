"""Change the key that protects staff authenticator secrets (F30, decision 162).

During a change the settings hold the new key as current and the old one as previous,
so every stored secret stays readable. Re-encryption then rewrites every secret under the
current key in one transaction; only after that may the previous key be removed.
"""

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.auth import StaffMfa


def _keys(settings: Settings):
    if settings.mfa_encryption_key is None:
        raise RuntimeError("Configure the current MFA key first.")
    current = Fernet(settings.mfa_encryption_key.get_secret_value().encode("ascii"))
    previous = None
    if settings.mfa_previous_encryption_key is not None:
        previous = Fernet(settings.mfa_previous_encryption_key.get_secret_value().encode("ascii"))
    return current, previous


def _readable(key, token: str) -> bytes | None:
    if key is None:
        return None
    try:
        return key.decrypt(token.encode("ascii"))
    except InvalidToken, ValueError, UnicodeError:
        return None


async def key_status(database: AsyncSession, settings: Settings) -> dict:
    """Counts only: how many stored secrets each key can read. Changes nothing."""
    current, previous = _keys(settings)
    counts = {"secrets": 0, "current_key": 0, "previous_key_only": 0, "unreadable": 0}
    for token in (await database.execute(select(StaffMfa.secret_ciphertext))).scalars():
        counts["secrets"] += 1
        if _readable(current, token) is not None:
            counts["current_key"] += 1
        elif _readable(previous, token) is not None:
            counts["previous_key_only"] += 1
        else:
            counts["unreadable"] += 1
    return counts


async def reencrypt(database: AsyncSession, settings: Settings) -> dict:
    """Rewrite every secret the previous key still protects under the current key.

    Locks the rows, refuses (changing nothing) if any secret is unreadable with both
    keys, and checks every rewritten secret before the caller commits.
    """
    current, previous = _keys(settings)
    rows = (await database.execute(select(StaffMfa).with_for_update())).scalars().all()
    pending = []
    for row in rows:
        if _readable(current, row.secret_ciphertext) is not None:
            continue
        plain = _readable(previous, row.secret_ciphertext)
        if plain is None:
            raise RuntimeError(
                "Some authenticator secrets are unreadable with both keys; nothing changed."
            )
        pending.append((row, plain))
    for row, plain in pending:
        token = current.encrypt(plain).decode("ascii")
        if _readable(current, token) != plain:
            raise RuntimeError("Re-encryption check failed; nothing changed.")
        row.secret_ciphertext = token
    return {"secrets": len(rows), "rewritten": len(pending)}
