"""统一业务异常。"""
from __future__ import annotations


class AppError(Exception):
    def __init__(self, message: str, code: int = 40000, http_status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status
