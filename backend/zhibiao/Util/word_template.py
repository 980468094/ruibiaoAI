from docx import Document
from docx.oxml.shared import qn
from docx.shared import Pt, RGBColor, Inches, Cm
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.enum.text import WD_LINE_SPACING
from docx.oxml import OxmlElement
import datetime
import os


def set_style_font(style, style_config, style_name="", color=RGBColor(0, 0, 0)):
    """根据样式配置设置字体格式"""
    font_name = style_config.get("font", "宋体")
    font_size = style_config.get("font_size", 12)
    bold = style_config.get("bold", False)
    italic = style_config.get("italic", False)
    alignment = style_config.get("alignment", "left")

    # 设置字体名称和大小
    style.font.name = font_name
    style.font.size = Pt(font_size)
    style.font.color.rgb = color
    style.font.bold = bold
    style.font.italic = italic

    # 设置中文字体（重要！）
    try:
        rPr = style._element.find(qn('w:rPr'))
        if rPr is None:
            rPr = OxmlElement('w:rPr')
            style._element.append(rPr)

        # 移除现有的字体设置
        for rFonts_elem in rPr.findall(qn('w:rFonts')):
            rPr.remove(rFonts_elem)

        # 添加新的字体设置
        rFonts = OxmlElement('w:rFonts')
        rFonts.set(qn('w:ascii'), font_name)
        rFonts.set(qn('w:hAnsi'), font_name)
        rFonts.set(qn('w:eastAsia'), font_name)
        rFonts.set(qn('w:cs'), font_name)
        rPr.append(rFonts)
    except Exception as e:
        print(f"设置字体时出错 ({style_name}): {e}")

    # 设置对齐方式
    align_map = {
        "left": WD_PARAGRAPH_ALIGNMENT.LEFT,
        "center": WD_PARAGRAPH_ALIGNMENT.CENTER,
        "right": WD_PARAGRAPH_ALIGNMENT.RIGHT,
        "justify": WD_PARAGRAPH_ALIGNMENT.JUSTIFY
    }
    if alignment in align_map:
        style.paragraph_format.alignment = align_map[alignment]

    # 设置行间距
    line_spacing = style_config.get("line_spacing", 18)
    style.paragraph_format.line_spacing = Pt(line_spacing)

    # 显式设置所有缩进到0，确保没有默认缩进
    style.paragraph_format.left_indent = Pt(0)
    style.paragraph_format.right_indent = Pt(0)

    # 设置首行缩进
    first_line_indent = style_config.get("first_line_indent", 0)
    if first_line_indent > 0:
        # 首行缩进：2字符 ≈ 字体大小 * 2
        style.paragraph_format.first_line_indent = Pt(font_size * first_line_indent)
    else:
        # 明确设置为首行不缩进
        style.paragraph_format.first_line_indent = Pt(0)

    return style


def set_page_settings(doc, page_config):
    """设置页面属性"""
    # 设置页面大小
    sections = doc.sections
    for section in sections:
        # A4纸尺寸：21cm × 29.7cm
        section.page_height = Inches(11.69)  # 29.7cm
        section.page_width = Inches(8.27)  # 21cm

        # 设置页边距（默认按示例投标文件排版规范：上3.2 下2.5 左3 右3 cm）
        margin = page_config.get("margin", {})
        section.top_margin = Inches(margin.get("top", 3.2) / 2.54)  # 1英寸=2.54厘米
        section.bottom_margin = Inches(margin.get("bottom", 2.5) / 2.54)
        section.left_margin = Inches(margin.get("left", 3) / 2.54)
        section.right_margin = Inches(margin.get("right", 3) / 2.54)

        # 页眉顶端距离1.5cm、页码（页脚）底端距离1.7cm（排版规范 1.1.1 / 1.1.2）
        section.header_distance = Cm(1.5)
        section.footer_distance = Cm(1.7)

        # 设置页面方向
        orientation = page_config.get("orientation", "portrait")
        if orientation == "landscape":
            # 交换宽度和高度
            section.page_height, section.page_width = section.page_width, section.page_height


def _zero_para_indent(para):
    """显式把段落的首行/左/右缩进清零。

    页眉页脚段落使用 Word 内置的 Header / Footer 样式，这两个样式 basedOn=Normal；
    而 Normal 为了让正文"首行缩进 2 字符"带上了 w:ind @w:firstLine=480（0.85cm）。
    页眉页脚会**静默继承**这个缩进：段落虽然 jc=center，整行却整体右移 0.85cm，
    看上去就像"页眉/页脚前面多了一个空格、没有居中"。
    这里用直接格式覆盖样式继承（直接格式优先级高于样式），保证真正居中。

    注意：只清页眉页脚自身，不动 Normal，正文的首行缩进不受影响。
    """
    pf = para.paragraph_format
    pf.first_line_indent = Pt(0)
    pf.left_indent = Pt(0)
    pf.right_indent = Pt(0)


def _clear_header_footer_para(hf):
    """清空页眉/页脚的默认段落并设为居中、无缩进、单倍行距、段前后0，返回该段落。"""
    hf.is_linked_to_previous = False
    para = hf.paragraphs[0]
    for run in list(para.runs):
        run._element.getparent().remove(run._element)
    # 清掉段落里残留的图片等非 run 内容
    for child in list(para._element):
        if child.tag != qn('w:pPr'):
            para._element.remove(child)
    para.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
    _zero_para_indent(para)
    para.paragraph_format.line_spacing = 1.0
    para.paragraph_format.space_before = Pt(0)
    para.paragraph_format.space_after = Pt(0)
    return para


def add_page_number_footer(doc):
    """页眉页脚：页眉图片 + 页脚页码/页脚图片（排版规范 1.1.1 / 1.1.2 / 1.1.3）。

    - 页眉：示例电气横幅图片（彩色打印版本 header_color.png；
      黑白打印版本 header_bw.png 已生成在 assets 备用，需要时替换即可），
      宽度15cm与版心对齐、居中、单倍行距
    - 页脚：页码 -X- 格式、宋体小五(9pt)、单倍行距、居中，封面起从第1页计数；
      页码下方为页脚横版图片（footer.png），宽度15cm
    - 首页（封面）不同：不显示页码，仅保留页眉/页脚图片；页码仍从封面起算（第2页显示 -2-）
    - 页眉顶端距离1.5cm、页码底端距离1.7cm

    在美化阶段直接写入最终文档（pandoc 不会可靠地带入参考文档的页眉页脚）。
    """
    assets_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets')
    header_image = os.path.join(assets_dir, 'header_color.png')
    footer_image = os.path.join(assets_dir, 'footer.png')

    for section in doc.sections:
        # 页眉顶端距离1.5cm、页码（页脚）底端距离1.7cm（排版规范 1.1.1 / 1.1.2）
        section.header_distance = Cm(1.5)
        section.footer_distance = Cm(1.7)
        # 首页（封面）不同：封面不显示页码
        section.different_first_page_header_footer = True

        def _fill_header(hf):
            hpara = _clear_header_footer_para(hf)
            if os.path.exists(header_image):
                hpara.add_run().add_picture(header_image, width=Cm(15))

        def _fill_footer_image(f):
            if not os.path.exists(footer_image):
                return
            # 先移除已存在的图片段落，保证重复调用不会叠加出多张页脚图
            for p in list(f.paragraphs)[1:]:
                el = p._element
                if el.findall('.//' + qn('w:drawing')) or el.findall('.//' + qn('w:pict')):
                    el.getparent().remove(el)
            img_para = f.add_paragraph()
            img_para.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
            # 新建段落同样会继承 Normal 的首行缩进，必须一并清零
            _zero_para_indent(img_para)
            img_para.paragraph_format.line_spacing = 1.0
            img_para.paragraph_format.space_before = Pt(0)
            img_para.paragraph_format.space_after = Pt(0)
            img_para.add_run().add_picture(footer_image, width=Cm(15))

        # ---- 页眉：图片横幅（默认页 + 首页） ----
        _fill_header(section.header)
        _fill_header(section.first_page_header)

        # ---- 页脚：页码 + 横版图片 ----
        footer = section.footer
        para = _clear_header_footer_para(footer)

        def _styled_run(text=""):
            run = para.add_run(text)
            run.font.name = "宋体"
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(0, 0, 0)
            rPr = run._element.get_or_add_rPr()
            rFonts = rPr.find(qn('w:rFonts'))
            if rFonts is None:
                rFonts = OxmlElement('w:rFonts')
                rPr.append(rFonts)
            rFonts.set(qn('w:ascii'), "宋体")
            rFonts.set(qn('w:hAnsi'), "宋体")
            rFonts.set(qn('w:eastAsia'), "宋体")
            rFonts.set(qn('w:cs'), "宋体")
            return run

        _styled_run("- ")
        field_run = _styled_run()
        fld_begin = OxmlElement('w:fldChar')
        fld_begin.set(qn('w:fldCharType'), 'begin')
        instr = OxmlElement('w:instrText')
        instr.set(qn('xml:space'), 'preserve')
        instr.text = 'PAGE'
        fld_end = OxmlElement('w:fldChar')
        fld_end.set(qn('w:fldCharType'), 'end')
        field_run._r.append(fld_begin)
        field_run._r.append(instr)
        field_run._r.append(fld_end)
        _styled_run(" -")
        # 页脚横版图片（排版规范 1.1.2），位于页码下方
        _fill_footer_image(footer)

        # ---- 首页页脚：仅图片，无页码 ----
        first_footer = section.first_page_footer
        _clear_header_footer_para(first_footer)
        _fill_footer_image(first_footer)


def add_example_table(doc, table_text_config):
    """添加示例表格展示样式"""
    # 添加表格标题
    doc.add_paragraph('1.2 示例表格（带边框）', style='Heading 2')

    # 创建表格
    table = doc.add_table(rows=4, cols=3)

    # 应用表格样式
    table.style = 'Table Grid'

    # 设置表格宽度
    table.autofit = False
    for i in range(3):
        table.columns[i].width = Inches(2.0)

    # 设置表头
    header_cells = table.rows[0].cells
    headers = ['项目', '说明', '备注']
    for i, header in enumerate(headers):
        # 表头应用加粗
        for paragraph in header_cells[i].paragraphs:
            # 清空段落中的所有run
            for run in paragraph.runs:
                run._element.getparent().remove(run._element)
            
            # 添加新的run
            run = paragraph.add_run(header)
            run.bold = True
            # 设置字体
            r = run._element
            rPr = r.find(qn('w:rPr'))
            if rPr is None:
                rPr = OxmlElement('w:rPr')
                r.insert(0, rPr)

            # 设置中文字体
            rFonts = OxmlElement('w:rFonts')
            rFonts.set(qn('w:ascii'), table_text_config["font"])
            rFonts.set(qn('w:hAnsi'), table_text_config["font"])
            rFonts.set(qn('w:eastAsia'), table_text_config["font"])
            rFonts.set(qn('w:cs'), table_text_config["font"])
            rPr.append(rFonts)

            # 设置字号
            sz = OxmlElement('w:sz')
            sz.set(qn('w:val'), str(table_text_config["font_size"] * 2))  # 字号*2
            rPr.append(sz)

            # 设置对齐方式
            align_map = {
                "left": WD_PARAGRAPH_ALIGNMENT.LEFT,
                "center": WD_PARAGRAPH_ALIGNMENT.CENTER,
                "right": WD_PARAGRAPH_ALIGNMENT.RIGHT,
                "justify": WD_PARAGRAPH_ALIGNMENT.JUSTIFY
            }
            if table_text_config.get("alignment", "left") in align_map:
                paragraph.alignment = align_map[table_text_config["alignment"]]

    # 填充表格内容
    data = [
        ['标题1样式', '黑体，20号，加粗', '用于一级标题'],
        ['正文样式', '宋体，16号，首行缩进2字符', '用于普通段落'],
        ['表格文本', '宋体，14号', '用于表格内容']
    ]

    for row_idx, row_data in enumerate(data):
        row_cells = table.rows[row_idx + 1].cells
        for col_idx, cell_text in enumerate(row_data):
            # 设置单元格文本样式
            for paragraph in row_cells[col_idx].paragraphs:
                # 清空段落中的所有run
                for run in paragraph.runs:
                    run._element.getparent().remove(run._element)
                
                # 添加新的run
                run = paragraph.add_run(cell_text)

                # 设置字体
                r = run._element
                rPr = r.find(qn('w:rPr'))
                if rPr is None:
                    rPr = OxmlElement('w:rPr')
                    r.insert(0, rPr)

                # 设置中文字体
                rFonts = OxmlElement('w:rFonts')
                rFonts.set(qn('w:ascii'), table_text_config["font"])
                rFonts.set(qn('w:hAnsi'), table_text_config["font"])
                rFonts.set(qn('w:eastAsia'), table_text_config["font"])
                rFonts.set(qn('w:cs'), table_text_config["font"])
                rPr.append(rFonts)

                # 设置字号
                sz = OxmlElement('w:sz')
                sz.set(qn('w:val'), str(table_text_config["font_size"] * 2))
                rPr.append(sz)

                # 设置加粗
                b = OxmlElement('w:b')
                b.set(qn('w:val'), '1' if table_text_config.get("bold", False) else '0')
                rPr.append(b)

                # 设置斜体
                i = OxmlElement('w:i')
                i.set(qn('w:val'), '1' if table_text_config.get("italic", False) else '0')
                rPr.append(i)

                # 设置行间距
                paragraph.paragraph_format.line_spacing = Pt(table_text_config.get("line_spacing", 18))

                # 设置首行缩进
                first_line_indent = table_text_config.get("first_line_indent", 0)
                if first_line_indent > 0:
                    font_size = table_text_config.get("font_size", 14)
                    paragraph.paragraph_format.first_line_indent = Pt(font_size * first_line_indent)
                else:
                    paragraph.paragraph_format.first_line_indent = Pt(0)

                # 设置对齐方式
                align_map = {
                    "left": WD_PARAGRAPH_ALIGNMENT.LEFT,
                    "center": WD_PARAGRAPH_ALIGNMENT.CENTER,
                    "right": WD_PARAGRAPH_ALIGNMENT.RIGHT,
                    "justify": WD_PARAGRAPH_ALIGNMENT.JUSTIFY
                }
                if table_text_config.get("alignment", "left") in align_map:
                    paragraph.alignment = align_map[table_text_config["alignment"]]


def add_centered_image(doc, image_path, width_inches=5.0):
    """插入居中显示的图片，单倍行距"""
    # 创建段落
    paragraph = doc.add_paragraph()
    
    # 设置段落居中对齐
    paragraph.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
    
    # 设置单倍行距
    paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
    
    
    # 添加图片
    run = paragraph.add_run()
    run.add_picture(image_path, width=Inches(width_inches))


def gen_example(style_all):
    """主函数：生成参考文档"""
    print("🔄 开始生成Pandoc参考文档...")

    # 1. 创建空白文档
    doc = Document()
    config = style_all
    page_config = config["page"]

    # 2. 设置页面属性
    print("📄 设置页面属性...")
    set_page_settings(doc, config["page"])

    # 3. 创建正文样式（Normal）
    print("📝 创建正文样式...")
    normal_style = doc.styles['Normal']
    set_style_font(normal_style, config["paragraph"], "Normal")

    # 4. 创建标题样式
    print("🔤 创建标题样式...")

    # 标题1
    if 'Heading 1' in doc.styles:
        h1_style = doc.styles['Heading 1']
        set_style_font(h1_style, config["heading_1"], "Heading 1")

    # 标题2
    if 'Heading 2' in doc.styles:
        h2_style = doc.styles['Heading 2']
        set_style_font(h2_style, config["heading_2"], "Heading 2")

    # 标题3
    if 'Heading 3' in doc.styles:
        h3_style = doc.styles['Heading 3']
        set_style_font(h3_style, config["heading_3"], "Heading 3")
    
    # 标题4
    if 'Heading 4' in doc.styles:
        h4_style = doc.styles['Heading 4']
        set_style_font(h4_style, config["heading_4"], "Heading 4")

    # 标题5
    if 'Heading 5' in doc.styles:
        h5_style = doc.styles['Heading 5']
        set_style_font(h5_style, config["heading_5"], "Heading 5")


    # 7. 添加示例内容
    print("📋 添加示例内容...")

    # 空行
    doc.add_paragraph('')

    # 添加目录
    print("📑 添加目录...")
    toc_paragraph = doc.add_paragraph(style='Normal')
    run = toc_paragraph.add_run()
    
    # 添加目录域代码
    fldChar1 = OxmlElement('w:fldChar')
    fldChar1.set(qn('w:fldCharType'), 'begin')
    
    instrText = OxmlElement('w:instrText')
    instrText.set(qn('xml:space'), 'preserve')
    instrText.text = r'TOC \o "1-3" \h \z \u'
    
    fldChar2 = OxmlElement('w:fldChar')
    fldChar2.set(qn('w:fldCharType'), 'separate')
    
    fldChar3 = OxmlElement('w:fldChar')
    fldChar3.set(qn('w:fldCharType'), 'end')
    
    run._r.append(fldChar1)
    run._r.append(instrText)
    run._r.append(fldChar2)
    run._r.append(fldChar3)

    # 添加各级标题示例
    doc.add_paragraph('1. 一级标题示例', style='Heading 1')
    doc.add_paragraph('这是一级标题的示例文本，使用黑体20号字，加粗，左对齐。', style='Normal')

    doc.add_paragraph('1.1 二级标题示例', style='Heading 2')
    doc.add_paragraph('这是二级标题的示例文本，使用黑体18号字，加粗，左对齐。', style='Normal')

    doc.add_paragraph('1.1.1 三级标题示例', style='Heading 3')
    doc.add_paragraph('这是三级标题的示例文本，使用黑体16号字，加粗，左对齐。', style='Normal')

    doc.add_paragraph('1.1.1.1 四级标题示例', style='Heading 4')
    doc.add_paragraph('这是四级标题的示例文本，使用黑体16号字，加粗，左对齐。', style='Normal')

    doc.add_paragraph('1.1.1.1.1 五级标题示例', style='Heading 5')
    doc.add_paragraph('这是五级标题的示例文本，使用黑体16号字，加粗，左对齐。', style='Normal')

    # 添加正文示例
    doc.add_paragraph(
        '这是正文段落的示例文本，使用宋体16号字，首行缩进2字符，行间距18磅。这是正文段落的示例文本，使用宋体16号字，首行缩进2字符，行间距18磅。',
        style='Normal')
    doc.add_paragraph('这是另一个正文段落，展示了文档的正文样式效果。', style='Normal')

    # 添加示例表格
    add_example_table(doc, config["table_text"])

    # 添加示例图片（居中显示，单倍行距）
    print("🖼️ 添加示例图片...")
    try:
        # 尝试添加测试图片
        add_centered_image(doc, 'test_image.jpg', width_inches=5.0)
    except Exception as e:
        print(f"⚠️  添加图片失败: {e}")
        # 如果图片不存在，添加一个占位文本
        doc.add_paragraph('示例图片（居中显示，单倍行距）', style='Normal')

    date_now = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    # 8. 保存文档
    output_path = f'pandoc_reference_{date_now}.docx'
    doc.save(output_path)

    print("\n" + "=" * 60)
    print("✅ 参考文档生成完成:", output_path)
    print("\n📋 样式总结:")
    print(f"   页面设置: {config['page']['size']}纸，{config['page']['orientation']}方向")
    print(
        f"   页边距: 上{config['page']['margin']['top']}cm, 下{config['page']['margin']['bottom']}cm, 左{config['page']['margin']['left']}cm, 右{config['page']['margin']['right']}cm")
    print(f"   标题1-5: 黑体，{config['heading_1']['font_size']}-{config['heading_5']['font_size']}号")
    print(f"   正文: {config['paragraph']['font']}，{config['paragraph']['font_size']}号")
    print(f"   表格文本: {config['table_text']['font']}，{config['table_text']['font_size']}号")
    print(f"   表格边框: 已添加默认边框")
    print("=" * 60)
    return output_path

