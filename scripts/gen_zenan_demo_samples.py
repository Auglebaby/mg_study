"""生成 zenan 工作台演示样例数据（全部为虚构演示数据）。

用法（仓库根目录）：
    python scripts/gen_zenan_demo_samples.py

输出到 docs/样例数据/：
    - zenan_文本咨询样例.txt
    - zenan_批量导入样例.xlsx（17 列导入模板 + 4 行数据）
    - zenan_简历样例.pdf
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.cidfonts import UnicodeCIDFont  # noqa: E402
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer  # noqa: E402

from backend.zenan_service.services.profile_fields import TEMPLATE_COLUMNS  # noqa: E402

OUT = ROOT / "docs" / "样例数据"

TEXT_SAMPLE = """【咨询记录 · 演示样例（虚构）】

姓名：周予安
性别：男
年龄：21
手机号：13900001111
邮箱：zhouyuan@example.com
学历：本科
院校：南京信息工程大学
专业：软件工程
GPA：3.4/4.0
语言成绩：雅思 6.5
意向国家/地区：新加坡、德国
意向专业：人工智能/数据科学
意向学位：硕士
预算：20-30万人民币/年
时间线：2027年秋季
来源渠道：官网咨询

咨询备注：家长通过官网留下信息，孩子目前在南京信息工程大学读大三，
希望申请新加坡和德国的硕士，专业方向为人工智能或数据科学。
"""

EXCEL_ROWS = [
    {
        "姓名": "林知远", "手机号": "13912340011", "邮箱": "lin.zhiyuan@example.com",
        "性别": "男", "年龄": "22", "学历": "本科", "院校": "华南理工大学", "专业": "金融学",
        "GPA": "3.5/4.0", "语言成绩": "雅思 6.5", "意向国家/地区": "新加坡",
        "意向专业": "金融/商业分析", "意向学位": "硕士", "预算": "20-30万",
        "时间线": "2027年秋季", "来源渠道": "教育展",
        "原始描述": "大三在读，想申请新加坡国立大学或南洋理工大学的金融或商业分析硕士。",
    },
    {
        "姓名": "苏曼琪", "手机号": "13912340012", "邮箱": "su.manqi@example.com",
        "性别": "女", "年龄": "20", "学历": "大专", "院校": "深圳职业技术学院", "专业": "商务英语",
        "GPA": "3.2/4.0", "语言成绩": "德语 A2", "意向国家/地区": "德国",
        "意向专业": "双元制培训（酒店管理/零售）", "意向学位": "大专", "预算": "10万以内",
        "时间线": "2027年春季", "来源渠道": "官网咨询",
        "原始描述": "大专即将毕业，倾向德国双元制带薪培训，希望了解申请流程和德语要求。",
    },
    {
        "姓名": "陈嘉豪", "手机号": "13912340013", "邮箱": "chen.jiahao@example.com",
        "性别": "男", "年龄": "24", "学历": "本科", "院校": "武汉理工大学", "专业": "计算机科学与技术",
        "GPA": "3.6/4.0", "语言成绩": "雅思 7.0", "意向国家/地区": "新加坡/德国",
        "意向专业": "计算机科学/人工智能", "意向学位": "硕士", "预算": "15-25万",
        "时间线": "2027年秋季", "来源渠道": "朋友推荐",
        "原始描述": "已工作一年，想申请新加坡或德国的计算机硕士，偏好有实习资源的项目。",
    },
    {
        "姓名": "许若溪", "手机号": "13912340014", "邮箱": "xu.ruoxi@example.com",
        "性别": "女", "年龄": "25", "学历": "硕士", "院校": "华东师范大学", "专业": "英语教育",
        "GPA": "3.8/4.0", "语言成绩": "雅思 7.5", "意向国家/地区": "新加坡",
        "意向专业": "教育学/应用语言学", "意向学位": "硕士", "预算": "25-35万",
        "时间线": "2028年春季", "来源渠道": "小红书",
        "原始描述": "在职英语教师，计划申请新加坡教育学或应用语言学硕士，想了解奖学金。",
    },
]

RESUME_SECTIONS = [
    ("个人信息", [
        "姓名：林知远    性别：男    年龄：22岁",
        "电话：13912340011",
        "邮箱：lin.zhiyuan@example.com",
        "现居：广州    国籍：中国",
    ]),
    ("教育背景", [
        "2023.09 - 2027.06  华南理工大学  金融学  本科（大三在读）",
        "GPA 3.5/4.0；主修课程：公司金融、投资学、计量经济学、商业分析",
    ]),
    ("语言能力", [
        "雅思 6.5（听力 7.0 / 阅读 7.0 / 写作 6.0 / 口语 6.0）",
        "大学英语六级 560",
    ]),
    ("实习经历", [
        "2026.07 - 2026.08  某证券公司 财富管理部 实习生",
        "协助整理客户资产配置方案，参与行业研究报告的数据收集与整理。",
        "2025.07 - 2025.08  某商业银行 广州分行 实习",
        "参与零售客户调研，完成 120 份问卷的整理与初步分析。",
    ]),
    ("留学意向", [
        "意向国家/地区：新加坡",
        "意向专业：金融 / 商业分析",
        "意向学位：硕士",
        "目标入学时间：2027年秋季",
        "预算：20-30万人民币/年",
    ]),
]


def write_text() -> Path:
    path = OUT / "zenan_文本咨询样例.txt"
    path.write_text(TEXT_SAMPLE, encoding="utf-8")
    return path


def write_excel() -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "批量导入"
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1F4E79")
    for idx, name in enumerate(TEMPLATE_COLUMNS, start=1):
        cell = ws.cell(row=1, column=idx, value=name)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for r_idx, row in enumerate(EXCEL_ROWS, start=2):
        for c_idx, name in enumerate(TEMPLATE_COLUMNS, start=1):
            ws.cell(row=r_idx, column=c_idx, value=row.get(name, ""))
    widths = [10, 14, 26, 6, 6, 8, 16, 18, 10, 12, 16, 20, 10, 10, 12, 12, 40]
    for idx, width in enumerate(widths[:len(TEMPLATE_COLUMNS)], start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.freeze_panes = "A2"
    path = OUT / "zenan_批量导入样例.xlsx"
    wb.save(path)
    return path


def write_pdf() -> Path:
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    title_style = ParagraphStyle("title", fontName="STSong-Light", fontSize=20, leading=28, spaceAfter=4)
    sub_style = ParagraphStyle("sub", fontName="STSong-Light", fontSize=10.5, leading=16, textColor="#555555")
    h_style = ParagraphStyle("h", fontName="STSong-Light", fontSize=13, leading=20, spaceBefore=10, spaceAfter=4, textColor="#1F4E79")
    body_style = ParagraphStyle("body", fontName="STSong-Light", fontSize=11, leading=19)
    path = OUT / "zenan_简历样例.pdf"
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=22 * mm, rightMargin=22 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm, title="林知远 个人简历（演示样例）")
    story = [
        Paragraph("林知远", title_style),
        Paragraph("求职/留学方向：金融 / 商业分析硕士（演示样例，全部信息为虚构）", sub_style),
        Spacer(1, 6),
    ]
    for heading, lines in RESUME_SECTIONS:
        story.append(Paragraph(heading, h_style))
        for line in lines:
            story.append(Paragraph(line, body_style))
    doc.build(story)
    return path


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for path in (write_text(), write_excel(), write_pdf()):
        print(f"written: {path.relative_to(ROOT)} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
