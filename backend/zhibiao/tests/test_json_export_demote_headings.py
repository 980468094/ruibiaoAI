# -*- coding: utf-8 -*-
"""导出时去掉正文里与节标题重复的“正文标题”测试（见 json_export._remove_dup_section_title）。"""
from zhibiao.Util.json_export import _remove_dup_section_title, _is_section_title_duplicate


def test_exact_leading_dup_removed():
    html = '<h2 id="应急响应机制">应急响应机制</h2>\n<p>正文内容</p>'
    out = _remove_dup_section_title(html, '应急响应机制')
    assert '应急响应机制</h2>' not in out
    assert out.startswith('<p>正文内容</p>')


def test_prefixed_dup_removed():
    html = '<h2>12.投标函</h2><p>我公司…</p>'
    out = _remove_dup_section_title(html, '投标函')
    assert '<h2>' not in out
    assert out.startswith('<p>我公司…</p>')


def test_dup_after_intro_removed_keeps_subheadings():
    html = ('<p>引言段</p>\n<hr/>\n'
            '<h1 id="2-技术规范响应情况">2 技术规范响应情况</h1>\n'
            '<h2>2.1总则与响应声明</h2>\n'
            '<h2>2.3.1额定容量</h2>')
    out = _remove_dup_section_title(html, '技术规范响应情况')
    assert '<h1' not in out          # 与节标题重复的 h1 被去掉
    assert '<h2>2.1总则与响应声明</h2>' in out  # 真正的内部小节保留
    assert '<h2>2.3.1额定容量</h2>' in out


def test_internal_subheading_not_treated_as_dup():
    html = '<h2>12.投标函</h2><h3>格式与签署要求</h3>'
    out = _remove_dup_section_title(html, '投标函')
    assert '<h2>' not in out
    assert '<h3>格式与签署要求</h3>' in out


def test_nonduplicate_heading_kept():
    html = '<h2>商务技术标</h2><p>…</p>'
    out = _remove_dup_section_title(html, '价格标')
    assert out == html


def test_dup_after_nondup_heading_removed():
    # 正文先有别的真小节标题、再出现对节标题的重复，也应删掉那条重复
    html = '<h2>商务偏差表</h2><h3 id="4-技术规范响应情况">4 技术规范响应情况</h3><h3>2.1总则</h3>'
    out = _remove_dup_section_title(html, '技术规范响应情况')
    assert '技术规范响应情况</h3>' not in out
    assert '<h2>商务偏差表</h2>' in out
    assert '<h3>2.1总则</h3>' in out


def test_plain_content_untouched():
    html = '<p>普通段落</p>'
    assert _remove_dup_section_title(html, '某节') == html


def test_dup_judgement_ignores_number_prefix():
    assert _is_section_title_duplicate('12.投标函', '投标函')
    assert _is_section_title_duplicate('2 技术规范响应情况', '技术规范响应情况')
    assert _is_section_title_duplicate('4.2.生产工艺及流程', '生产工艺及流程')
    assert _is_section_title_duplicate('应急响应机制', '应急响应机制')
    assert not _is_section_title_duplicate('商务技术标', '价格标')
    assert not _is_section_title_duplicate('110kV中性点成套装置', '110kV变压器本体')
