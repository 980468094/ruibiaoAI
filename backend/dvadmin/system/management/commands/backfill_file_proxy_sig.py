# -*- coding: utf-8 -*-
"""
存量数据回填：为正文 HTML 中无签名的文件代理 URL 追加 ?sig=<HMAC>

背景（2026-09 P1）：/api/system/file/{id}/proxy/ 改为强制验签（file_list.proxy），
存量正文（章节内容、业务模板等）里的 <img src="/api/system/file/{id}/proxy/">
没有 sig 参数，必须回填后部署强制校验的代码，否则存量正文图片全部裂开。

用法：
    # 审计模式（默认，只读）：统计哪些表/列还有无签名 proxy URL
    python manage.py backfill_file_proxy_sig

    # 实际回填（幂等，已带 sig 的 URL 原样保留）
    python manage.py backfill_file_proxy_sig --apply

部署顺序：先在旧代码上跑本命令 --apply 并审计归零，再发布强制验签的版本。
"""
import re

from django.core.management.base import BaseCommand
from django.db import connection

from dvadmin.utils.url_util import file_proxy_signature

# 回填范围：业务表；日志表里的 URL 不是被前端加载的，跳过
EXCLUDED_TABLES = {
    "zd_system_operation_log",
    "zd_system_login_log",
}

# 文本中内嵌的 proxy URL（可带既有 query），后面跟着引号/空白/标签等界定符
EMBEDDED_PROXY_RE = re.compile(r"/api/system/file/(\d+)/proxy/(\?[^\"'\s<>)*]*)?")


def transform_text(text: str):
    """为文本中所有无签名的 proxy URL 追加 sig；返回 (新文本, 替换次数)，无变化返回 (原文, 0)"""
    count = 0

    def _repl(match):
        nonlocal count
        file_id, query = match.group(1), match.group(2)
        if query and "sig=" in query:
            return match.group(0)
        count += 1
        sep = "&" if query else "?"
        return f"{match.group(0)}{sep}sig={file_proxy_signature(file_id)}"

    return EMBEDDED_PROXY_RE.sub(_repl, text), count


class Command(BaseCommand):
    help = "为存量正文里的无签名文件代理 URL 追加 sig（先审计默认只读，--apply 落库）"

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply", action="store_true",
            help="实际执行 UPDATE（默认只统计不修改）",
        )

    def handle(self, *args, **options):
        apply_changes = options["apply"]
        cur = connection.cursor()

        text_columns = []  # (table, column)
        for table in connection.introspection.table_names():
            if not table.startswith("zd_") or table in EXCLUDED_TABLES:
                continue
            cur.execute(
                "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s "
                "AND DATA_TYPE IN ('longtext', 'mediumtext', 'text')",
                (table,),
            )
            for (col,) in cur.fetchall():
                text_columns.append((table, col))

        total_urls = 0
        touched = []
        for table, col in text_columns:
            # 粗筛：只取包含 proxy URL 的行（含已签名的，正则层幂等跳过），避免全表拉取
            try:
                cur.execute(
                    f"SELECT id, `{col}` FROM `{table}` WHERE `{col}` LIKE %s",
                    ("%api/system/file/%proxy/%",),
                )
            except Exception:
                continue
            rows = cur.fetchall()
            if not rows:
                continue
            changed_rows = []
            url_count = 0
            for row_id, text in rows:
                if not text:
                    continue
                new_text, count = transform_text(text)
                if count:
                    url_count += count
                    changed_rows.append((row_id, new_text))
            if not changed_rows:
                continue
            touched.append(f"{table}.{col}({len(changed_rows)}行/{url_count}处)")
            total_urls += url_count
            if apply_changes:
                for row_id, new_text in changed_rows:
                    cur.execute(f"UPDATE `{table}` SET `{col}` = %s WHERE id = %s", (new_text, row_id))

        mode = "已回填" if apply_changes else "发现（审计模式，未修改）"
        if touched:
            self.stdout.write(f"{mode} 无签名 proxy URL 共 {total_urls} 处：")
            for item in touched:
                self.stdout.write(f"  - {item}")
        else:
            self.stdout.write(self.style.SUCCESS("全部文本列中未发现无签名的 proxy URL，可以部署强制验签版本。"))

        if apply_changes:
            self.stdout.write(self.style.SUCCESS("回填完成。请再跑一次（不带 --apply）确认审计归零后再发布强制验签代码。"))
        elif total_urls:
            self.stdout.write(self.style.WARNING("确认上表符合预期后，执行 `python manage.py backfill_file_proxy_sig --apply` 完成回填。"))
