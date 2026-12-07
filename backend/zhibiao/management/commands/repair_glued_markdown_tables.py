# backend/zhibiao/management/commands/repair_glued_markdown_tables.py
"""一次性数据修复：修复 TaskCatalogueFull.content 里没转成 <table> 的胶连表格。

背景：写作模型（MiniMax-M3 实测）偶发把整张 Markdown 表格压扁输出——表名与
表头挤一行、分隔行与全部数据行挤一行。pandoc gfm 无法识别，落库后整表退化为
带竖线的普通 <p> 段落（表现：正文里表格显示成一长串 | 文本）。
生成链路的修复已前移到 credit_library.services.docx_to_html.markdown_to_html
（repair_markdown_tables），本命令只负责用同一修复器回填存量坏节点。

识别方式：content 里存在内文含"分隔行形态"（|---|）的 <p> 段落。
修复方式：取出段落内文 → 合并 pandoc 软换行 → repair_markdown_tables 重排 →
markdown_to_html 重转 <table> → 回填 content，并同步重建 content_json。

用法：
    python manage.py repair_glued_markdown_tables              # dry-run，只预览
    python manage.py repair_glued_markdown_tables --apply      # 写库（先备份到 backups/）
    python manage.py repair_glued_markdown_tables --apply --ids 6668,6658
"""
import json
import logging
import os
import re
from datetime import datetime

from django.core.management.base import BaseCommand

from credit_library.services.docx_to_html import markdown_to_html, repair_markdown_tables
from zhibiao.models import TaskCatalogueFull

logger = logging.getLogger(__name__)

# 含"分隔行形态"内文的 <p> 段落（tempered dot 防止跨段落贪吃）
_BAD_P_RE = re.compile(r"<p>((?:(?!</p>).)*?\|\s*:?-{2,}:?\s*\|(?:(?!</p>).)*?)</p>", re.S)


def _repair_content(content: str) -> tuple[str, int]:
    """修复 content 里所有胶连表格段落，返回 (新content, 修复段落数)。

    某段落修复后仍转不出 <table> 时保持原样（fail-safe）。
    """
    repaired = 0

    def _repl(m):
        nonlocal repaired
        block, inner = m.group(0), m.group(1)
        # pandoc 软换行（段落内的真实换行）按空格合并，还原成模型输出的胶连单行
        glued = re.sub(r"\s*\n\s*", " ", inner)
        fixed_md = repair_markdown_tables(glued)
        if fixed_md == glued:
            return block  # 修复器没动（解析不可靠），保持原样
        fragment = markdown_to_html(fixed_md)
        if "<table>" not in fragment:
            return block
        repaired += 1
        return fragment.strip()

    return _BAD_P_RE.sub(_repl, content), repaired


class Command(BaseCommand):
    help = "修复 TaskCatalogueFull.content 里没转成 <table> 的胶连表格（dry-run 默认，--apply 写库）"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="实际写库（默认只预览）")
        parser.add_argument("--ids", type=str, default="", help="只处理指定节点 id（逗号分隔）")

    def handle(self, *args, **options):
        apply_mode = options["apply"]
        id_filter = {int(x) for x in options["ids"].split(",") if x.strip()}

        rows = TaskCatalogueFull.objects.all()
        if id_filter:
            rows = rows.filter(id__in=id_filter)

        candidates = []
        for row in rows.iterator():
            content = row.content or ""
            if "|" not in content or "-" not in content:
                continue  # 快速路径：连竖线/分隔符都没有，不可能是坏表格
            if not _BAD_P_RE.findall(content):
                continue
            candidates.append(row)

        if not candidates:
            self.stdout.write(self.style.SUCCESS("未发现需要修复的节点"))
            return

        self.stdout.write(f"发现 {len(candidates)} 个含胶连表格的节点：")
        fixed_rows = []
        for row in candidates:
            new_content, n = _repair_content(row.content or "")
            ok = n > 0 and "<table>" in new_content
            self.stdout.write(
                f"  [{'可修复' if ok else '跳过'}] id={row.id} task={row.task_id} "
                f"{row.catalogue_title!r} 坏段落={len(_BAD_P_RE.findall(row.content or ''))} 可修复段落={n}"
            )
            if ok:
                fixed_rows.append((row, new_content))

        if not apply_mode:
            self.stdout.write(self.style.WARNING(f"dry-run 结束：可修复 {len(fixed_rows)} 条。加 --apply 写库"))
            return

        # 写库前备份原 content，便于回滚
        backup_dir = os.path.join("backups")
        os.makedirs(backup_dir, exist_ok=True)
        backup_path = os.path.join(
            backup_dir, f"repair_glued_tables_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        with open(backup_path, "w", encoding="utf-8") as f:
            json.dump({str(row.id): row.content for row, _ in fixed_rows}, f, ensure_ascii=False)

        from zhibiao.Util.html_to_prosemirror import html_to_prosemirror_json

        updated = 0
        for row, new_content in fixed_rows:
            try:
                row.content = new_content
                row.content_json = html_to_prosemirror_json(new_content)
                row.content_format = "json"
                row.save(update_fields=["content", "content_json", "content_format"])
                updated += 1
            except Exception:
                logger.error("节点 %s 修复写库失败", row.id, exc_info=True)
                self.stdout.write(self.style.ERROR(f"  节点 {row.id} 写库失败，见日志"))
        self.stdout.write(self.style.SUCCESS(
            f"修复完成：{updated}/{len(fixed_rows)} 条已写库，原内容备份于 {backup_path}"))
