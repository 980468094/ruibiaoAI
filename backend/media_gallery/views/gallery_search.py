import logging
import re

from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from dvadmin.utils.json_response import ErrorResponse, SuccessResponse
from dvadmin.utils.url_util import append_file_proxy_sig, build_public_url
from ..models import GalleryImage

logger = logging.getLogger(__name__)

# 打分上限：图库规模（几百张）远小于该值，Python 侧逐条打分足够快
_SCORE_POOL_LIMIT = 500
_RESULT_LIMIT = 200


def _ngrams(text: str) -> set[str]:
    """检索 n-gram 集合：ASCII 词按小写整词，CJK 段按 2-gram（单字段保留原字）。"""
    grams: set[str] = set()
    for token in re.findall(r"[A-Za-z0-9]+|[一-鿿]+", text or ""):
        if not re.search(r"[一-鿿]", token):
            grams.add(token.lower())
        elif len(token) == 1:
            grams.add(token)
        else:
            grams.update(token[i : i + 2] for i in range(len(token) - 1))
    return grams


def _match_score(keyword: str, text: str) -> float:
    """关键词与图库文本（标题/描述/文件名）的匹配分：|关键词 n-gram ∩ 文本 n-gram| / |关键词 n-gram|。

    占位符描述（如"污水处理厂现场照片"）与图库标题（"污水处理现场"）措辞不必
    完全一致——2-gram 重叠天然容忍词序/后缀差异（"照片"这类泛化后缀只占一格），
    比 icontains 整词匹配的召回高得多；分值同时用作结果排序。
    """
    kw = _ngrams(keyword)
    if not kw:
        # 单 ASCII 字符等退化输入：退回子串判断
        return 1.0 if keyword and keyword.lower() in (text or "").lower() else 0.0
    hit = kw & _ngrams(text)
    return len(hit) / len(kw)


class GallerySearchView(APIView):
    """
    图库图片检索（方案B：占位符 + 人工检索插入正文）

    GET /api/gallery/search/?gallery_ids=7,6,5&keyword=现场
      - gallery_ids: 逗号分隔的图库 ID（来自任务 picture_id，仅搜索任务关联图库）
      - keyword: 可选，按 标题/描述/文件名 做 n-gram 重叠打分（2-gram 匹配，
        容忍占位符描述与图库标题措辞差异），分值降序；不走向量。

    返回每张图片的 id/title/description/代理 URL。代理 URL 指向
    /api/system/file/{file_list_id}/proxy/ 端点，长期有效不过期，正文显示与导出均可用。
    """

    # 新接口不在任何角色菜单按钮权限中，用 IsAuthenticated 放行已登录用户；
    # 数据范围由视图内 gallery__creator 过滤兜底（超管看全部）
    permission_classes = [IsAuthenticated]

    def get(self, request):
        gallery_ids_raw = request.query_params.get('gallery_ids', '')
        keyword = (request.query_params.get('keyword') or '').strip()

        gallery_ids = [int(g) for g in gallery_ids_raw.split(',') if g.strip().isdigit()]
        if not gallery_ids:
            return ErrorResponse(msg="请传入任务关联的图库 ID (gallery_ids)")

        qs = GalleryImage.objects.filter(gallery_id__in=gallery_ids).select_related('file_list', 'gallery')
        # 仅本人图库（超管除外），与 GalleryImageViewSet.get_queryset 保持一致
        if not request.user.is_superuser:
            qs = qs.filter(gallery__creator=request.user)

        if keyword:
            images = list(qs.order_by('-update_datetime')[:_SCORE_POOL_LIMIT])
            scored = []
            for img in images:
                if not img.file_list_id:
                    continue
                text = " ".join((img.title or '', img.description or '', img.file_list.name or ''))
                score = _match_score(keyword, text)
                if score > 0:
                    scored.append((score, img))
            scored.sort(key=lambda pair: -pair[0])
            picked = [img for _, img in scored[:_RESULT_LIMIT]]
        else:
            picked = [
                img for img in qs.order_by('-update_datetime')[:_RESULT_LIMIT]
                if img.file_list_id
            ]

        results = []
        for img in picked:
            proxy_url = build_public_url(
                append_file_proxy_sig(f"/api/system/file/{img.file_list_id}/proxy/"), request
            )
            results.append({
                "id": img.id,
                "gallery_id": img.gallery_id,
                "title": img.title or '',
                "name": img.file_list.name or '',
                "description": img.description or '',
                "parse_status": img.parse_status,
                "url": proxy_url,
            })
        return SuccessResponse(data=results, msg="获取成功")
