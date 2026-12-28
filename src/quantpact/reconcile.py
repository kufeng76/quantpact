"""Classified local failures."""


class QualityError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def reconcile(expected_codes: frozenset[str], actual_codes: list[str]) -> None:
    actual = set(actual_codes)
    if len(actual) != len(actual_codes):
        raise QualityError("DUPLICATE_SYMBOL")
    missing = expected_codes - actual
    extra = actual - expected_codes
    if missing and extra:
        raise QualityError("WRONG_SYMBOL")
    if missing:
        raise QualityError("MISSING_SYMBOL")
    if extra:
        raise QualityError("EXTRA_SYMBOL")
