"""Validation errors with stable codes independent of the input data."""


class TableError(ValueError):
    def __init__(self, code: str, *, side: str = "", record: int | None = None):
        self.code = code
        self.side = side
        detail = code.replace("_", " ")
        if record is not None:
            detail = f"record {record}: {detail}"
        super().__init__(f"{side}: {detail}" if side else detail)
