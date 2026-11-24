"""The 20,000 most common passwords of 8+ characters (NCSC list via SecLists), lower case."""

from functools import cache
from pathlib import Path

LIST = Path(__file__).with_name("common_passwords.txt")
# Kept even though they are not in the list file, so older checks still refuse them.
EXTRA = frozenset({"passwordpassword", "123456789012345", "qwertyuiopasdfgh", "dwellground"})


@cache
def _words() -> frozenset[str]:
    return frozenset(LIST.read_text(encoding="utf-8").split("\n")) - {""} | EXTRA


def common_password(password: str) -> bool:
    return password.strip().lower() in _words()
