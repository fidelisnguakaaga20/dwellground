"""Decision 214: a confirmed phone is required only while real texts can be sent.

Until Termii sends real codes, nobody can confirm a real phone, so listing a house and
sending enquiries must not wait for it. Once texts are on, the rule returns by itself:
listings of owners without a confirmed phone are hidden on the next check. Set once per
API process from its settings; the default fails closed.
"""

_required = True


def configure(settings) -> None:
    global _required
    _required = bool(settings.sms_enabled)


def required() -> bool:
    return _required


def confirmed(user) -> bool:
    return user.phone_verified_at is not None or not _required
