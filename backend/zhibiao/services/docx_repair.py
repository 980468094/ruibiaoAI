"""兼容 shim：docx_repair 已下沉到 application/util/docx_repair.py。

docx 解析入口统一收敛到 application.util.document_parsing，本模块仅保留
既有 import 路径（zhibiao.services.docx_repair）不破坏旧引用。
"""
from application.util.docx_repair import repair_docx  # noqa: F401
