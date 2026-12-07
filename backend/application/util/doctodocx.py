import subprocess
import os
import platform
import tempfile
import shutil
import threading
from pathlib import Path
import logging
logger = logging.getLogger(__name__)

# 并发限流：soffice 转换是重 CPU 操作，多个上传同时到达时排队执行，避免
# 进程数失控拖垮整机。信号量为进程内限流，多进程部署各自限流。
_SOFFICE_MAX_CONCURRENT = max(1, int(os.getenv("SOFFICE_MAX_CONCURRENT", "2")))
_soffice_semaphore = threading.BoundedSemaphore(_SOFFICE_MAX_CONCURRENT)


def _find_soffice_windows():
    """定位 Windows 上可用的 soffice.exe。

    bin/ 下若只拷贝了 soffice.exe 启动器（缺少 program 目录里的
    soffice.bin 等文件），运行时会报 "Cannot open shim file for read"，
    因此要求候选路径旁必须存在 soffice.bin 才视为有效安装。
    """
    candidates = []
    # 允许通过环境变量显式指定
    env_path = os.environ.get("LIBREOFFICE_PATH")
    if env_path:
        candidates.append(env_path)
    # 仓库自带 LibreOffice（相对本文件定位，不受启动目录影响）
    candidates.append(os.path.normpath(os.path.join(
        os.path.dirname(__file__), "..", "..", "..", "bin", "soffice.exe")))
    # 标准安装路径
    candidates.extend([
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    ])
    for candidate in candidates:
        if (os.path.isfile(candidate)
                and os.path.isfile(os.path.join(os.path.dirname(candidate), "soffice.bin"))):
            return candidate
    return shutil.which("soffice")

def doc_to_docx_libreoffice(doc_path, docx_path=None):
    """
    使用LibreOffice将.doc文件转换为.docx格式
    Args:
        doc_path: .doc文件的路径
        docx_path: 转换后.docx文件的保存路径（可选）

    Returns:
        转换后的.docx文件路径，如果转换失败则返回None
    """
    # 检查输入文件是否存在
    if not os.path.exists(doc_path):
        logger.error(f"转换失败：输入文件不存在: {doc_path}")
        return None

    if not docx_path:
        docx_path = os.path.splitext(doc_path)[0] + '.docx'

    # 根据操作系统选择LibreOffice命令
    system = platform.system()
    if system == 'Windows':
        libreoffice_cmd = _find_soffice_windows()
        if not libreoffice_cmd:
            logger.error("找不到可用的 LibreOffice：请安装 LibreOffice，"
                         "或通过环境变量 LIBREOFFICE_PATH 指定 soffice.exe 路径")
            return None
        logger.info(f"使用 LibreOffice: {libreoffice_cmd}")
    else:  # Linux, macOS等
        libreoffice_cmd = "soffice"

    # 为每次转换创建独立的 user profile 目录，避免并发时多个 soffice
    # 实例争抢 ~/.config/libreoffice 的 profile 锁导致退出码 1。
    # 这是容器内 LibreOffice 并发转换的标准做法。
    profile_dir = tempfile.mkdtemp(prefix="lo_profile_")
    try:
        # 构造LibreOffice转换命令
        cmd = [
            libreoffice_cmd,  # LibreOffice命令行工具
            "--headless",  # 无界面模式
            # 独立 user profile，避免并发锁冲突（必须是合法的 file:/// URI）
            Path(profile_dir).as_uri(),
            "--convert-to", "docx",  # 转换为docx格式
            "--outdir", os.path.dirname(docx_path),  # 输出目录
            doc_path  # 输入文件
        ]

        try:
            logger.info(f"开始转换文件: {doc_path}")
            # 信号量在 subprocess.run 外获取：排队等待不计入单次转换的
            # 60 秒超时，每个转换拿到限流名额后都有完整的转换窗口
            with _soffice_semaphore:
                result = subprocess.run(
                    cmd,
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=60
                )

            if result.stdout:
                logger.info(f"LibreOffice 输出: {result.stdout}")
            if not os.path.exists(docx_path):
                logger.error(f"转换失败：输出文件未生成: {docx_path}")
                return None

            logger.info(f"转换成功: {docx_path}")
            return docx_path
        except subprocess.TimeoutExpired:
            logger.error(f"转换超时（60秒）: {doc_path}")
            return None
        except subprocess.CalledProcessError as e:
            # javaldx 警告（failed to launch javaldx）是 stderr 上的无害提示，
            # 仅表示未安装 Java，不影响文档转换。日志里标注一下方便排查。
            stderr_text = e.stderr or ""
            if "javaldx" in stderr_text:
                logger.warning(f"LibreOffice 报告 javaldx 警告（不影响转换）: {stderr_text.strip()}")
            logger.error(f"转换失败: {stderr_text}")
            return None
        except FileNotFoundError:
            logger.error(f"找不到LibreOffice命令：{libreoffice_cmd}。请确保LibreOffice已安装并添加到系统环境变量中。")
            return None
        except Exception as e:
            logger.error(f"转换过程中发生错误：{str(e)}")
            return None
    finally:
        # 清理临时 profile 目录，避免 /tmp 堆积
        try:
            shutil.rmtree(profile_dir, ignore_errors=True)
        except Exception:
            logger.debug("临时 profile 目录清理失败: %s", profile_dir, exc_info=True)
