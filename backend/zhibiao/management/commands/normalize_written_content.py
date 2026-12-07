"""把正文 content 中残留的裸 markdown 统一归一为规范 HTML，并重建 content_json。

写入链（done 事件/改写/手动保存）落库前都会经 _normalize_content_to_html 归一，
但历史数据可能仍是"裸 markdown 段 + 零散 HTML 标签"的混合文本（markdown 段落没被
<p> 包住）。旧命令 migrate_task_catalogue_full_content_to_html 用 looks_like_html 判断，
遇到含 <table>/<p data-placeholder> 的混排文本会误判"已是 HTML"而跳过，正是脏数据来源。

本命令改用"顶层存在非空白裸文本"判定（混排文本必含裸 markdown 段），并按写入链同逻辑
markdown→HTML + 首尾元话语清洗 + 重建 content_json。幂等：已是完整 HTML 的行自动跳过。

另覆盖"整章塌陷成单个 <p>"的形态（顶层无裸文本，但清洗时会按内部软换行拆回多段）——
markdown 里单个换行不分段，模板型章节（如诚信承诺书）曾整章被 pandoc 并进一个 <p>。

用法:
    python manage.py normalize_written_content --dry-run        # 只统计不落库
    python manage.py normalize_written_content --ids 4252,4253  # 只处理指定节点
    python manage.py normalize_written_content                  # 全量处理
"""

import argparse
import logging

from bs4 import BeautifulSoup, NavigableString
from django.core.management.base import BaseCommand

from zhibiao.models import TaskCatalogueFull

logger = logging.getLogger(__name__)


def needs_normalize(content: str | None) -> bool:
    """content 顶层存在非空白裸文本（markdown 段未被 <p> 包裹）→ 需要归一。"""
    if not content or not content.strip():
        return False
    soup = BeautifulSoup(content, "html.parser")
    for child in soup.children:
        if isinstance(child, NavigableString):
            if child.strip():
                return True
    # 整章塌陷成单个 <p>（内含软换行）：顶层没有裸文本，但清洗阶段会把它按换行拆回多段。
    # 与清洗逻辑同源判定，避免这里漏判导致存量坏数据扫不到（node 4824 即此类）。
    # 另覆盖"多个项目符号条目（●■◆▶）压进单个 <p>"的形态（markdown 单换行不分段，
    # pandoc 并段后渲染塌成一行），清洗阶段会按符号拆回多段。
    from zhibiao.Util.html_content_cleaner import has_merged_bullet_paragraph, is_soft_break_blob

    return is_soft_break_blob(content) or has_merged_bullet_paragraph(content)


def normalize_row(obj) -> bool:
    """按写入链归一单行 content 并重建 content_json。返回是否改动。"""
    from zhibiao.Util.html_to_prosemirror import html_to_prosemirror_json
    from zhibiao.views.write_full_content import _normalize_content_to_html

    raw = obj.content
    if not raw or not raw.strip():
        return False
    html = _normalize_content_to_html(raw) or ""
    if html == raw:
        # 归一无变化（已是完整 HTML）：只兜底重建 content_json
        doc = html_to_prosemirror_json(raw)
        if doc and doc != obj.content_json:
            obj.content_json = doc
            obj.content_format = "json"
            obj.save(update_fields=["content_json", "content_format"])
            return True
        return False
    obj.content = html
    obj.content_format = "json"
    obj.content_json = html_to_prosemirror_json(html)
    obj.save(update_fields=["content", "content_format", "content_json"])
    return True


class Command(BaseCommand):
    help = "把 TaskCatalogueFull.content 残留裸 markdown 归一为规范 HTML 并重建 content_json(与写入链同逻辑)"

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--dry-run", action="store_true", help="只统计不落库")
        parser.add_argument(
            "--ids", type=str, default="",
            help="逗号分隔的节点 id 列表；缺省扫描全部行",
        )

    def handle(self, *args, **options):
        dry = options["dry_run"]
        ids = [int(x) for x in options["ids"].split(",") if x.strip().isdigit()]

        qs = TaskCatalogueFull.objects.filter(content__isnull=False)
        if ids:
            qs = qs.filter(id__in=ids)

        total = changed = skipped = 0
        for obj in qs.iterator(chunk_size=200):
            total += 1
            if not needs_normalize(obj.content):
                skipped += 1
                continue
            if dry:
                changed += 1
                continue
            try:
                if normalize_row(obj):
                    changed += 1
                else:
                    skipped += 1
            except Exception as e:  # noqa: BLE001
                logger.error("归一 ID=%s 失败: %s", obj.id, e)
                self.stderr.write(f"归一 ID={obj.id} 失败: {e}")

        mode = "dry-run" if dry else "done"
        self.stdout.write(
            self.style.SUCCESS(
                f"[{mode}] 扫描 {total} 行，需归一 {changed} 行，无需处理 {skipped} 行"
            )
        )
