"""修复内部 zip 条目名使用反斜杠的异常 docx。

某些投标平台导出的 .docx 用 `word\\document.xml` 而非 `word/document.xml` 作为
zip 条目名，违反 OPC 规范，python-docx/markitdown/mammoth 会报
"Could not find main document part. Are you sure this is a valid .docx file?"。
此处把条目名统一替换为正斜杠后原地重写，修复后再次调用为幂等空操作。

从 zhibiao/services/docx_repair.py 下沉到此处：docx 解析入口统一收敛到
application.util.document_parsing，避免底层服务反向依赖业务 app。
"""
import logging
import os
import zipfile

logger = logging.getLogger(__name__)


def repair_docx(path: str) -> str:
    """若 docx 的 zip 条目名含反斜杠则原地规范化为正斜杠；否则原样返回。

    任何异常都不阻断主流程：修复失败时记录日志并按原文件继续（由上层
    转换器抛出原始错误）。
    """
    try:
        if not os.path.isfile(path) or not zipfile.is_zipfile(path):
            return path
        with zipfile.ZipFile(path) as zin:
            names = zin.namelist()
            if not any('\\' in n for n in names):
                return path
            entries = [(n.replace('\\', '/'), zin.read(n)) for n in names]
        tmp_path = path + '.repair'
        with zipfile.ZipFile(tmp_path, 'w', zipfile.ZIP_DEFLATED) as zout:
            for name, data in entries:
                zout.writestr(name, data)
        os.replace(tmp_path, path)
        logger.info(f"[docx_repair] 已修复 zip 条目名反斜杠: {os.path.basename(path)}")
        return path
    except Exception as e:
        logger.warning(f"[docx_repair] 修复失败（按原文件继续）: {e}")
        return path
