# -*- coding: utf-8 -*-
"""正文标题降级测试：正文内部 <h1>-<h6> 统一降级为加粗正文段，导航/目录只保留目录树标题。

覆盖：
- demote_headings_to_paragraphs 的降级/样式保留/幂等行为（html_content_cleaner）；
- 导出链路 generate_html_from_json：目录树标题保留为 <hN>，正文内部标题降级；
- _remove_dup_section_title 对"加粗段形态"重复节标题的识别（写入链降级后的形态）。
"""
import pytest

from zhibiao.Util.html_content_cleaner import demote_headings_to_paragraphs
from zhibiao.Util.json_export import _remove_dup_section_title, generate_html_from_json


# ---------- demote_headings_to_paragraphs 基础行为 ----------


def test_basic_demotion_to_bold_paragraph():
    html = '<p>正文段</p><h2>(1) 设计依据与项目特征</h2><p>细节…</p>'
    out = demote_headings_to_paragraphs(html)
    assert '<h2>' not in out
    assert '<p><strong>(1) 设计依据与项目特征</strong></p>' in out
    assert '<p>正文段</p>' in out


def test_all_levels_demoted():
    html = ''.join(f'<h{i}>小标题{i}</h{i}>' for i in range(1, 7))
    out = demote_headings_to_paragraphs(html)
    assert '<h' not in out
    assert out.count('<p><strong>小标题') == 6


def test_style_attr_preserved():
    html = '<h2 style="text-align: center">信用承诺书</h2>'
    out = demote_headings_to_paragraphs(html)
    assert out == '<p style="text-align: center"><strong>信用承诺书</strong></p>'


def test_partial_bold_inner_nested_and_full_bold_inner_no_double_wrap():
    # 部分加粗：整段加粗语义（标题内既有普通文本又有加粗片段），允许嵌套 strong
    html = '<h3>结论：<strong>十分重要</strong></h3>'
    out = demote_headings_to_paragraphs(html)
    assert '<h3>' not in out
    assert '<p><strong>结论：<strong>十分重要</strong></strong></p>' in out
    # 整体加粗：不再二次包裹
    html2 = '<h3><strong>十分重要</strong></h3>'
    out2 = demote_headings_to_paragraphs(html2)
    assert out2 == '<p><strong>十分重要</strong></p>'


def test_already_bold_paragraph_untouched():
    html = '<p><strong>（1) 已加粗小标题</strong></p>'
    assert demote_headings_to_paragraphs(html) == html


def test_empty_heading_dropped():
    html = '<h2></h2><h4>  </h4><p>正文</p>'
    out = demote_headings_to_paragraphs(html)
    assert '<h' not in out
    assert out == '<p>正文</p>'


def test_idempotent():
    html = '<h2>(1) 标题</h2><p>正文</p>'
    once = demote_headings_to_paragraphs(html)
    assert demote_headings_to_paragraphs(once) == once


def test_no_heading_untouched():
    html = '<p>普通段落</p><table><tr><td>x</td></tr></table>'
    assert demote_headings_to_paragraphs(html) == html


def test_heading_inside_table_cell_demoted():
    html = '<table><tr><td><h3>8.3.1 ISO14001证书</h3></td></tr></table>'
    out = demote_headings_to_paragraphs(html)
    assert '<h' not in out
    assert '<td><p><strong>8.3.1 ISO14001证书</strong></p></td>' in out


def test_none_and_empty_passthrough():
    assert demote_headings_to_paragraphs(None) is None
    assert demote_headings_to_paragraphs('') == ''
    assert demote_headings_to_paragraphs('<p>无标题</p>') == '<p>无标题</p>'


# ---------- 导出链路：目录树标题保留，正文标题降级 ----------


def _children_map(content):
    return {
        None: [{
            'id': 1, 'parent_id': None, 'sort_order': 1,
            'catalogue_title': '投标保证金', 'title': '投标保证金',
            'content': content,
        }],
    }


def test_export_keeps_tree_heading_demotes_content_headings():
    content = ('<p>保证金缴纳说明</p>'
               '<h2>一、投标保证金缴纳基本情况</h2><p>情况描述</p>'
               '<h4>（一）投标保证金缴纳回执</h4><p>回执说明</p>')
    out = generate_html_from_json(_children_map(content), [1])
    # 目录树标题保留为 h1（含章节编号）
    assert '<h1>一、投标保证金</h1>' in out
    # 正文内部标题全部降级，无 <hN> 残留
    assert '<h2>' not in out and '<h4>' not in out
    assert '<p><strong>一、投标保证金缴纳基本情况</strong></p>' in out
    assert '<p><strong>（一）投标保证金缴纳回执</strong></p>' in out


def test_export_demotes_prosemirror_json_headings():
    children_map = {
        None: [{
            'id': 2, 'parent_id': None, 'sort_order': 1,
            'catalogue_title': '章节', 'title': '章节',
            'content': '',
            'content_json': {
                'type': 'doc',
                'content': [
                    {'type': 'heading', 'attrs': {'level': 2},
                     'content': [{'type': 'text', 'text': '(1) 小标题'}]},
                    {'type': 'paragraph',
                     'content': [{'type': 'text', 'text': '正文'}]},
                ],
            },
        }],
    }
    out = generate_html_from_json(children_map, [2])
    assert '<h2>' not in out
    assert '<p><strong>(1) 小标题</strong></p>' in out


# ---------- 重复节标题：标题标签与加粗段两种形态 ----------


def test_bold_paragraph_dup_title_removed():
    # 写入链降级后，模型复写的节标题变成 <p><strong>…</strong></p>
    html = '<p><strong>12.投标函</strong></p><p>我公司…</p>'
    out = _remove_dup_section_title(html, '投标函')
    assert '<strong>12.投标函</strong>' not in out
    assert out.startswith('<p>我公司…</p>')


def test_bold_paragraph_with_style_dup_removed():
    html = '<p style="text-align: center"><strong>法定代表人授权委托书</strong></p><p>委托内容…</p>'
    out = _remove_dup_section_title(html, '法定代表人授权委托书')
    assert '授权委托书</strong>' not in out
    assert out.startswith('<p>委托内容…</p>')


def test_bold_paragraph_nonduplicate_kept():
    html = '<p><strong>（五）本人承诺与电子签名</strong></p><p>承诺内容</p>'
    assert _remove_dup_section_title(html, '投标函') == html


def test_heading_dup_still_removed_before_demotion():
    # 存量数据：重复节标题仍是 <hN> 形态，导出时先去重、其余标题降级
    content = '<h2>12.投标保证金</h2><h2>一、基本情况</h2><p>正文</p>'
    out = generate_html_from_json(_children_map(content), [1])
    assert '12.投标保证金' not in out      # 重复节标题被去掉
    assert '<h2>' not in out               # 其余正文标题降级
    assert '<p><strong>一、基本情况</strong></p>' in out
