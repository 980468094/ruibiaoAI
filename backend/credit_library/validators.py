import os
import re
from datetime import date
from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible


@deconstructible
class AllowedExtValidator:
    def __init__(self, allowed_exts):
        self.allowed_exts = {e.lower() for e in allowed_exts}

    def __call__(self, f):
        ext = os.path.splitext(f.name)[1].lower()
        if ext not in self.allowed_exts:
            raise ValidationError(f"仅支持文件类型: {', '.join(sorted(self.allowed_exts))}")


@deconstructible
class MaxSizeValidator:
    def __init__(self, max_mb: int):
        self.max_mb = int(max_mb)

    def __call__(self, f):
        if f.size > self.max_mb * 1024 * 1024:
            raise ValidationError(f"文件大小不能超过 {self.max_mb}MB")


# 简单版校验：18位大写字母数字
USCC_RE = re.compile(r"^[0-9A-Z]{18}$")
def validate_uscc(value: str):
    if not USCC_RE.match(value or ""):
        raise ValidationError("统一社会信用代码格式不正确（应为18位大写字母或数字）。")


ID_RE = re.compile(r"^\d{17}[\dXx]$")
def validate_cn_id(value: str):
    if not ID_RE.match(value or ""):
        raise ValidationError("身份证号格式不正确（18位，末位可为X）。")


PHONE_RE = re.compile(r"^1[3-9]\d{9}$")
def validate_cn_phone(value: str):
    if value and not PHONE_RE.match(value):
        raise ValidationError("手机号格式不正确。")


def validate_not_future(d):
    if d and d > date.today():
        raise ValidationError("日期不能晚于今天。")
