# -*- coding: utf-8 -*-
"""生成两份答辩 PPT：项目整体介绍（15 页）+ zenan 个人模块介绍（13 页）。

输出目录默认是脚本所在目录，可用环境变量 PPT_OUT 覆盖（用于先写到临时目录验证）。
"""
import os
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn

OUT = Path(os.environ.get("PPT_OUT") or Path(__file__).resolve().parent)

# ---------- 主题 ----------
NAVY = RGBColor(0x12, 0x31, 0x4F)
BLUE = RGBColor(0x2F, 0x7D, 0xD1)
TEAL = RGBColor(0x1F, 0x8A, 0x8A)
AMBER = RGBColor(0xE0, 0x9A, 0x2B)
RED = RGBColor(0xC0, 0x4A, 0x4A)
PURPLE = RGBColor(0x7B, 0x5C, 0xB5)
INK = RGBColor(0x22, 0x30, 0x3C)
MUTED = RGBColor(0x5A, 0x6B, 0x7B)
LIGHT = RGBColor(0xF2, 0xF6, 0xFA)
LINE = RGBColor(0xD8, 0xE2, 0xEC)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "微软雅黑"

W, H = 13.333, 7.5
M = 0.6
CW = W - 2 * M


def _font(run, size=14, bold=False, color=INK, italic=False):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    run.font.name = FONT
    rPr = run._r.get_or_add_rPr()
    ea = rPr.find(qn("a:ea"))
    if ea is None:
        ea = rPr.makeelement(qn("a:ea"), {})
        rPr.append(ea)
    ea.set("typeface", FONT)


def textbox(slide, x, y, w, h, lines, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
            space_after=4, line_spacing=1.12, margins=(0.04, 0.02, 0.04, 0.02)):
    """lines: list of (text, size, bold, color) 或 (text, size, bold, color, extra_dict)"""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = Inches(margins[0])
    tf.margin_right = Inches(margins[1])
    tf.margin_top = Inches(margins[2])
    tf.margin_bottom = Inches(margins[3])
    for i, item in enumerate(lines):
        text, size, bold, color = item[:4]
        extra = item[4] if len(item) > 4 else {}
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = extra.get("align", align)
        p.space_after = Pt(extra.get("space_after", space_after))
        p.space_before = Pt(extra.get("space_before", 0))
        p.line_spacing = extra.get("line_spacing", line_spacing)
        r = p.add_run()
        r.text = text
        _font(r, size, bold, color, extra.get("italic", False))
    return tb


def rect(slide, x, y, w, h, fill=LIGHT, line=None, radius=0.08, shadow=False):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    sp = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    if radius:
        sp.adjustments[0] = radius
    sp.fill.solid()
    sp.fill.fore_color.rgb = fill
    if line is None:
        sp.line.fill.background()
    else:
        sp.line.color.rgb = line
        sp.line.width = Pt(1)
    sp.shadow.inherit = False
    return sp


def dot(slide, x, y, d, fill=BLUE):
    sp = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
    sp.fill.solid()
    sp.fill.fore_color.rgb = fill
    sp.line.fill.background()
    sp.shadow.inherit = False
    return sp


def pill(slide, x, y, w, h, text, fill=LIGHT, color=NAVY, size=11, bold=True, line=None):
    rect(slide, x, y, w, h, fill=fill, line=line, radius=0.5)
    return textbox(slide, x, y, w, h, [(text, size, bold, color)], align=PP_ALIGN.CENTER,
                   anchor=MSO_ANCHOR.MIDDLE, margins=(0.02, 0.02, 0.02, 0.02))


def arrow(slide, x, y, w, h, color=MUTED, size=14):
    return textbox(slide, x, y, w, h, [("→", size, True, color)], align=PP_ALIGN.CENTER,
                   anchor=MSO_ANCHOR.MIDDLE, margins=(0, 0, 0, 0))


def card(slide, x, y, w, h, title, body, accent=BLUE, title_size=15, body_size=11.5,
         fill=LIGHT, num=None, body_lines=None):
    rect(slide, x, y, w, h, fill=fill, radius=0.07)
    rect(slide, x, y, 0.07, h, fill=accent, radius=0)
    tx = x + 0.24
    ty = y + 0.16
    if num is not None:
        textbox(slide, tx, ty - 0.02, 0.4, 0.32, [(str(num), 12, True, accent)])
        tx += 0.42
    textbox(slide, tx, ty, w - (tx - x) - 0.18, 0.34,
            [(title, title_size, True, NAVY)])
    lines = body_lines if body_lines is not None else [
        (b, body_size, False, MUTED, {"space_after": 3}) for b in body]
    textbox(slide, x + 0.24, y + 0.62, w - 0.44, h - 0.72, lines)


def row_card(slide, x, y, w, h, title, desc, accent=BLUE, title_size=12.5, desc_size=10.5):
    rect(slide, x, y, w, h, fill=LIGHT, radius=0.06)
    rect(slide, x, y, 0.06, h, fill=accent, radius=0)
    textbox(slide, x + 0.22, y + 0.07, w - 0.34, h - 0.12,
            [(title, title_size, True, NAVY, {"space_after": 1}),
             (desc, desc_size, False, MUTED, {"space_after": 0})])


def new_slide(prs):
    return prs.slides.add_slide(prs.slide_layouts[6])


def chrome(slide, kicker, title, idx, total, deck_name):
    # 顶部色条
    rect(slide, 0, 0, W, 0.09, fill=NAVY, radius=0)
    rect(slide, 0, 0, 2.2, 0.09, fill=BLUE, radius=0)
    textbox(slide, M, 0.34, CW, 0.3, [(kicker, 11, True, BLUE)])
    textbox(slide, M, 0.62, CW, 0.6, [(title, 26, True, NAVY)])
    rect(slide, M, 1.28, 0.9, 0.045, fill=AMBER, radius=0)
    # 页脚
    rect(slide, M, 7.06, CW, 0.012, fill=LINE, radius=0)
    textbox(slide, M, 7.12, 8, 0.26, [(deck_name, 9.5, False, MUTED)])
    textbox(slide, W - M - 1.2, 7.12, 1.2, 0.26,
            [(f"{idx} / {total}", 9.5, False, MUTED)], align=PP_ALIGN.RIGHT)


def cover(prs, kicker, title, subtitle, meta, accent=BLUE):
    s = new_slide(prs)
    rect(s, 0, 0, W, H, fill=NAVY, radius=0)
    rect(s, 0, 0, 0.18, H, fill=accent, radius=0)
    # 装饰几何
    rect(s, 9.6, 0, 3.733, H, fill=RGBColor(0x17, 0x3C, 0x5E), radius=0)
    rect(s, 9.6, 0, 0.06, H, fill=accent, radius=0)
    textbox(s, 0.9, 1.55, 8.4, 0.4, [(kicker, 14, True, RGBColor(0x8F, 0xC7, 0xFF))])
    textbox(s, 0.9, 2.05, 8.4, 1.9, [(title, 38, True, WHITE, {"line_spacing": 1.15})])
    rect(s, 0.9, 4.25, 1.1, 0.06, fill=AMBER, radius=0)
    textbox(s, 0.9, 4.55, 8.3, 0.9, [(subtitle, 15, False, RGBColor(0xC9, 0xDA, 0xEA))])
    textbox(s, 0.9, 6.35, 8.3, 0.4, [(meta, 12, False, RGBColor(0x9F, 0xB6, 0xCC))])
    # 右侧标签
    textbox(s, 9.95, 2.2, 3.0, 3.0,
            [("留学服务机构", 15, True, RGBColor(0x8F, 0xC7, 0xFF), {"space_after": 8}),
             ("AI 系统", 15, True, RGBColor(0x8F, 0xC7, 0xFF), {"space_after": 16}),
             ("答辩 PPT", 24, True, WHITE)])
    return s


def bar(slide, y, lines, h=0.8, fill=NAVY, x=M, w=CW, align=PP_ALIGN.LEFT):
    """底部结论条；lines 为 (text,size,bold,color) 列表"""
    rect(slide, x, y, w, h, fill=fill, radius=0.08)
    return textbox(slide, x + 0.28, y, w - 0.56, h, lines, align=align, anchor=MSO_ANCHOR.MIDDLE)


def apply_notes(prs, notes):
    for slide, note in zip(prs.slides, notes):
        slide.notes_slide.notes_text_frame.text = note


# ============================================================
# Deck 1：项目整体介绍（15 页）
# ============================================================
def build_overview():
    prs = Presentation()
    prs.slide_width = Inches(W)
    prs.slide_height = Inches(H)
    total = 15
    deck = "镁学助手 · 项目整体介绍"

    # 1 封面
    cover(prs, "项目答辩 · 团队汇报",
          "镁学助手\n留学咨询的贴身助手",
          "从获客到服务的一站式 AI 助手：\n客服 Agent · 企业智能助手 · 学生智能助手 · 智能报告",
          "天下无虫队  ·  第二次项目答辩  ·  2026-12")

    # 2 目录
    s = new_slide(prs)
    chrome(s, "目录", "今天讲四件事", 2, total, deck)
    toc = [
        ("01 · 团队与分工", "我们是谁；为什么按功能点分工，而不是按模块", BLUE),
        ("02 · 设计思想", "「镁学」是什么；面向潜在客户、学生、员工三类角色", TEAL),
        ("03 · 项目架构", "请求怎么走；Dify 与大模型在哪里、起什么作用", AMBER),
        ("04 · 全景与原则", "产品全景、六条设计原则、交付进展", PURPLE),
    ]
    for i, (t, d, c) in enumerate(toc):
        x = M + (i % 2) * 6.17
        y = 1.65 + (i // 2) * 2.1
        card(s, x, y, 5.96, 1.85, t, [d], accent=c, title_size=18, body_size=12.5)

    # 3 团队介绍
    s = new_slide(prs)
    chrome(s, "01 · 团队与分工", "我们是「天下无虫队」", 3, total, deck)
    rect(s, M, 1.5, CW, 0.72, fill=NAVY, radius=0.08)
    textbox(s, M + 0.28, 1.5, CW - 0.56, 0.72,
            [("组名：天下无虫队        口号：码上无虫，百战从容        6 人 · 6 个独立服务 · 1 个统一网关", 15, True, WHITE)],
            anchor=MSO_ANCHOR.MIDDLE)
    members = [
        ("杨泽楠 · 组长 · 8002", "客户研判 M1-01~10 · 意向客户 M3-01~03\n写操作安全 M3-12 · 独立模型审计 EX-01", BLUE),
        ("黄俊钦 · 8001", "系统集成适配 M0-05 · 学生业务综管 M3-08\n请假审批 M4-01 · 售后反馈 M4-03", TEAL),
        ("彭俊杰 · 8005", "操作审计 M0-04 · 日报与组织 M3-04~07\n智能报告 M5-01~08", AMBER),
        ("吴文浩 · 8004", "通知中心 M0-08 · FAQ / RAG M2-02/07/08\n会话质检 M2-12 · 主动待办 M3-10", PURPLE),
        ("刘齐镁 · 8006", "心理关怀 M4-02 · 考务/进度/生活/增值 M4-04~07\n学生隔离 / 通知触达 / 心理预警 M4-08~10", BLUE),
        ("吕庆 · 8003", "模型接入与监控 M0-06/10\n客服知识库与问答 M2-01/04/05/06/09/10/11/14", TEAL),
    ]
    for i, (t, b, c) in enumerate(members):
        x = M + (i % 3) * 4.08
        y = 2.45 + (i // 3) * 2.2
        card(s, x, y, 3.9, 2.0, t, b.split("\n"), accent=c, title_size=13.5, body_size=11)

    # 4 分工总览
    s = new_slide(prs)
    chrome(s, "01 · 团队与分工", "分工总览：66 张功能卡，按功能点认领", 4, total, deck)
    rows = [
        ("杨泽楠", "客户研判 M1-01~10 · 意向客户 M3-01~03 · 写操作安全 M3-12 · 独立模型审计 EX-01", "15"),
        ("黄俊钦", "系统集成适配 M0-05 · 学生业务综管 M3-08 · 请假审批 M4-01 · 售后反馈 M4-03", "4"),
        ("彭俊杰", "操作审计 M0-04 · 日报与组织 M3-04~07 · 智能报告 M5-01~08", "13"),
        ("吴文浩", "通知中心 M0-08 · FAQ M2-02 · RAG M2-07 · FAQ 秒回 M2-08 · 会话质检 M2-12 · 主动待办 M3-10", "6"),
        ("刘齐镁", "心理关怀 M4-02 · 考务/进度/生活/增值 M4-04~07 · 学生隔离/通知触达/心理预警 M4-08~10", "8"),
        ("吕庆", "模型接入与监控 M0-06/10 · 知识库/意图路由/问答/推荐/报名/闲聊/转人工/降级 M2-01/04/05/06/09/10/11/14", "10"),
    ]
    for i, (name, funcs, cnt) in enumerate(rows):
        y = 1.5 + i * 0.62
        rect(s, M, y, CW, 0.52, fill=LIGHT, radius=0.05)
        textbox(s, M + 0.15, y, 1.35, 0.52, [(name, 12.5, True, NAVY)], anchor=MSO_ANCHOR.MIDDLE)
        textbox(s, M + 1.55, y, 9.3, 0.52, [(funcs, 10.5, False, INK)], anchor=MSO_ANCHOR.MIDDLE)
        textbox(s, W - M - 1.35, y, 1.2, 0.52, [(cnt + " 张", 12, True, BLUE)], align=PP_ALIGN.RIGHT,
                anchor=MSO_ANCHOR.MIDDLE)
    rect(s, M, 5.42, CW, 0.95, fill=WHITE, line=LINE, radius=0.05)
    textbox(s, M + 0.22, 5.46, CW - 0.44, 0.9,
            [("另有 4 张按需分配：M2-03 课程/项目与活动数据库 · M3-09 NL2SQL · M3-11 指令式业务处理 · EX-02 读库校验", 11, False, INK, {"space_after": 2}),
             ("5 张未认领公共底座：M0-01/02/03/07/09（统一鉴权、主数据、账号角色等）        合计 66 张（原 64 + 新增 2）", 11, False, MUTED)],
            anchor=MSO_ANCHOR.MIDDLE)
    textbox(s, M, 6.45, CW, 0.3, [("注：吴文浩与吕庆共同认领 M2-13 渠道接入。", 10, False, MUTED)])

    # 5 为什么按功能点分工
    s = new_slide(prs)
    chrome(s, "01 · 团队与分工", "为什么按功能点分工，而不是按模块", 5, total, deck)
    card(s, M, 1.55, 5.9, 4.3, "如果按模块划分", [
        "三大助手本身关联不强，但交叉数据很多",
        "模块边界一画，每个人的工作量剧增",
        "接口、字段、口径要反复对齐，颗粒度对齐成本高",
        "一个人守一个模块，设计与开发压力集中",
    ], accent=RED, body_size=12.5)
    card(s, M + 6.23, 1.55, 5.9, 4.3, "我们按功能点优先级", [
        "每人认领自己擅长、想做的功能点，认领板公开透明",
        "一个人可以横跨多个模块（如俊钦横跨 M0 / M3 / M4）",
        "按优先级开发，先跑通主链路再补细节",
        "提高开发效率，减轻个人设计与开发压力",
    ], accent=TEAL, body_size=12.5)
    bar(s, 6.05, [("结论：模块是架构边界，分工跟着功能点走——提高开发效率，减轻个人设计与开发压力。", 14, True, WHITE)], h=0.75)

    # 6 镁学含义
    s = new_slide(prs)
    chrome(s, "02 · 设计思想", "「镁学」是什么意思", 6, total, deck)
    card(s, M, 1.55, 5.96, 2.3, "镁学 = 美学（谐音）", [
        "宣传真善美：真实的信息、善意的引导、美好的体验",
        "名字是谐音，也是态度",
    ], accent=BLUE, body_size=13)
    card(s, M + 6.17, 1.55, 5.96, 2.3, "镁：遇火发出耀眼白光", [
        "镁遇火剧烈反应，发出闪耀光芒",
        "类比：平台不是凭空给答案，而是激发学员自身优势",
    ], accent=AMBER, body_size=13)
    bar(s, 4.1, [("平台对学员的赋能不是凭空而来，", 19, True, WHITE, {"space_after": 2}),
                 ("而是激发学员自身优势，让它更闪耀。", 19, True, WHITE)], h=1.4)
    for i, (t, c) in enumerate([("真 · 证据与真实信息", BLUE), ("善 · 不乱写库、可审计", TEAL), ("美 · 让优势被看见", AMBER)]):
        pill(s, M + i * 4.11, 5.75, 3.9, 0.62, t, fill=LIGHT, color=NAVY, size=13, line=LINE)

    # 7 潜在客户
    s = new_slide(prs)
    chrome(s, "02 · 设计思想 · 潜在客户", "建在官网：打开即用，降低学习成本", 7, total, deck)
    card(s, M, 1.55, 6.0, 4.5, "设计要点", [
        "无需登录：官网、公众号、小程序都能直接问",
        "降低学习成本：会打字就能用，不用先学系统",
        "能做的主动列出来：打开先给功能清单 1/2/3/4/5",
        "场景：政策问答、课程推荐、活动报名、FAQ 秒回、日常闲聊",
    ], accent=BLUE, body_size=12.5)
    rect(s, M + 6.3, 1.55, 5.83, 4.5, fill=WHITE, line=LINE, radius=0.05)
    textbox(s, M + 6.55, 1.68, 5.3, 0.35, [("对话示例", 12.5, True, NAVY)])
    rect(s, M + 6.55, 2.15, 4.1, 0.55, fill=BLUE, radius=0.3)
    textbox(s, M + 6.65, 2.15, 3.9, 0.55, [("我想了解新加坡本科留学", 11.5, False, WHITE)], anchor=MSO_ANCHOR.MIDDLE)
    rect(s, M + 6.55, 2.9, 5.3, 1.95, fill=LIGHT, radius=0.12)
    textbox(s, M + 6.72, 2.98, 5.0, 1.8,
            [("你可以让我做这些：", 11.5, True, NAVY, {"space_after": 2}),
             ("1  查公司 / 业务 / 政策", 11, False, INK, {"space_after": 1}),
             ("2  推荐课程与项目", 11, False, INK, {"space_after": 1}),
             ("3  报名讲座活动", 11, False, INK, {"space_after": 1}),
             ("4  常见问题秒回", 11, False, INK)])
    textbox(s, M + 6.55, 5.05, 5.3, 0.4, [("不能做的，等你问到再说。", 11, False, MUTED)])
    bar(s, 6.2, [("目标：让潜在用户零门槛开始咨询，把线索留在系统里。", 13.5, True, WHITE)], h=0.6)

    # 8 在读学生
    s = new_slide(prs)
    chrome(s, "02 · 设计思想 · 在读学生", "小机器人引导：把「要做的事」变成对话", 8, total, deck)
    steps = [
        ("学生", "打开学生端 Web / 小程序", BLUE),
        ("小机器人", "主动说：我可以帮你做 1/2/3/4/5", TEAL),
        ("功能列表 + 意图识别", "点选即识别，或直接说话", AMBER),
        ("服务", "请假考务 · 进度追踪 · 心理关怀 · 海外生活 · 增值升学", PURPLE),
    ]
    y = 1.55
    for i, (t, d, c) in enumerate(steps):
        rect(s, M, y, 5.9, 0.78, fill=LIGHT, radius=0.07)
        rect(s, M, y, 0.07, 0.78, fill=c, radius=0)
        textbox(s, M + 0.25, y + 0.06, 5.5, 0.68,
                [(t, 13, True, NAVY, {"space_after": 1}), (d, 10.5, False, MUTED)], anchor=MSO_ANCHOR.MIDDLE)
        if i < 3:
            textbox(s, M + 2.6, y + 0.78, 0.6, 0.28, [("↓", 12, True, MUTED)], align=PP_ALIGN.CENTER,
                    margins=(0, 0, 0, 0))
        y += 1.06
    card(s, M + 6.3, 1.55, 5.83, 4.5, "设计要点", [
        "界面强调「助」：先告诉你能做什么，再一步步引导",
        "心理预警分级 + 人工接管：AI 不单独下结论",
        "身份与数据隔离：学生只能看到自己的数据",
        "通知与消息触达：待办主动提醒",
        "家长/老师只在授权范围内可见",
    ], accent=TEAL, body_size=12.5)
    bar(s, 6.3, [("小机器人不是装饰，是学生端的入口。", 13.5, True, WHITE)], h=0.55)

    # 9 员工
    s = new_slide(prs)
    chrome(s, "02 · 设计思想 · 员工", "简单好用的前端，清晰分辨功能", 9, total, deck)
    card(s, M, 1.55, 6.0, 4.4, "员工端的设计", [
        "简单好用的前端，功能之间清晰分辨",
        "请假审批、意向客户录入等操作走表单，不走聊天",
        "权限 = 隐藏接口：不同身份看到不同功能，不提示「无权访问」",
        "助手是按身份驯化的：有多少功能开放多少权限",
        "交互 = 功能列表 + 意图识别：点选或直接说",
    ], accent=TEAL, body_size=12.5)
    card(s, M + 6.3, 1.55, 5.83, 2.1, "销售 / 顾问可见", [
        "意向客户录入与查询 · 客户状态更新 · 口述日报 · 客户研判",
    ], accent=BLUE, body_size=11.5)
    card(s, M + 6.3, 3.85, 5.83, 2.1, "老师 / 班主任可见", [
        "学生业务综管 · 请假审批 · 售后工单 · 日报查阅",
    ], accent=AMBER, body_size=11.5)
    bar(s, 6.3, [("一个入口，不同身份看到不同的功能；不能做的，不会出现在界面上。", 13.5, True, WHITE)], h=0.55)

    # 10 助手定位与边界
    s = new_slide(prs)
    chrome(s, "02 · 设计思想", "助手定位与边界：简化流程、方便实用", 10, total, deck)
    cards = [
        ("降低学习成本", "建在官网，打开即用，不用先学系统", BLUE),
        ("简化操作", "请假流程、活动报名、意向客户录入，少填表、少跳转", TEAL),
        ("表现形式多样", "学生端小机器人引导，员工端简单前端，界面强调「助」", AMBER),
    ]
    for i, (t, d, c) in enumerate(cards):
        card(s, M + i * 4.08, 1.55, 3.9, 2.2, t, [d], accent=c, title_size=15, body_size=12)
    rect(s, M, 4.05, CW, 1.45, fill=NAVY, radius=0.08)
    textbox(s, M + 0.3, 4.15, CW - 0.6, 1.3,
            [("边界：严谨操作不进聊天", 16, True, WHITE, {"space_after": 4}),
             ("成绩录入、请假审批、投诉处理 → 专门界面 + 精确表单；写库前必过独立审计；AI 给建议，不乱写库。", 13, False, RGBColor(0xC9, 0xDA, 0xEA))],
            anchor=MSO_ANCHOR.MIDDLE)
    textbox(s, M, 5.85, CW, 0.4, [("能做的主动列出来，不能做的等问到再说。", 14, True, NAVY)])

    # 11 项目架构
    s = new_slide(prs)
    chrome(s, "03 · 项目架构", "先鉴权，再路由，再服务", 11, total, deck)

    def layer_label(y, h, text, color=NAVY):
        pill(s, M, y + 0.04, 1.3, h - 0.08, text, fill=color, color=WHITE, size=11)

    # 入口层
    layer_label(1.55, 0.6, "入口层")
    entries = ["官网", "员工端 Web", "微信小程序", "公众号"]
    for i, t in enumerate(entries):
        x = M + 1.45 + i * 2.71
        rect(s, x, 1.55, 2.56, 0.6, fill=LIGHT, line=LINE, radius=0.06)
        textbox(s, x, 1.55, 2.56, 0.6, [(t, 12, False, INK)], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    # 网关层
    layer_label(2.35, 0.62, "网关层", BLUE)
    rect(s, M + 1.45, 2.35, 10.68, 0.62, fill=RGBColor(0xE3, 0xEF, 0xFB), radius=0.06)
    textbox(s, M + 1.45, 2.35, 10.68, 0.62,
            [("统一网关 :8000 —— 统一鉴权（JWT / OpenID）· 路由分发 · 跨域", 12.5, True, NAVY)],
            align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    # 服务层
    layer_label(3.17, 0.75, "服务层", TEAL)
    svcs = ["8001 junqin", "8002 zenan", "8003 lvqing", "8004 wenhao", "8005 junjie", "8006 qimei"]
    for i, t in enumerate(svcs):
        x = M + 1.45 + i * 1.8
        pill(s, x, 3.17, 1.68, 0.75, t, fill=LIGHT, color=NAVY, size=11, line=LINE)
    # 能力层
    layer_label(4.12, 0.6, "能力层", AMBER)
    rect(s, M + 1.45, 4.12, 10.68, 0.6, fill=RGBColor(0xFB, 0xF1, 0xE0), radius=0.06)
    textbox(s, M + 1.45, 4.12, 10.68, 0.6,
            [("Dify 共享实例（工作流黑盒接口）· 大模型接入与配置（M0-06）", 12.5, True, NAVY)],
            align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    # 数据层
    layer_label(4.92, 0.6, "数据层", PURPLE)
    rect(s, M + 1.45, 4.92, 10.68, 0.6, fill=LIGHT, radius=0.06)
    textbox(s, M + 1.45, 4.92, 10.68, 0.6,
            [("MySQL 8.0 · education_service · 35 张业务表 · 无物理外键", 12.5, True, NAVY)],
            align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    for yy in (2.17, 2.99, 3.94, 4.74):
        textbox(s, W / 2 - 0.3, yy, 0.6, 0.18, [("▼", 9, True, MUTED)], align=PP_ALIGN.CENTER,
                margins=(0, 0, 0, 0))
    rect(s, M, 5.72, CW, 1.05, fill=WHITE, line=LINE, radius=0.05)
    textbox(s, M + 0.22, 5.76, CW - 0.44, 0.98,
            [("统一返回体 {code, message, data}：0 成功 / 4001 参数校验 / 4003 审计驳回 / 5000 服务异常", 11, False, INK, {"space_after": 2}),
             ("跨组调用支持 MOCK 降级并打 [MOCK] 日志；权限 = 隐藏接口，后端下发 visible_modules / capabilities。", 11, False, MUTED)],
            anchor=MSO_ANCHOR.MIDDLE)

    # 12 Dify 与大模型
    s = new_slide(prs)
    chrome(s, "03 · 项目架构", "Dify 与大模型：在哪里、做什么", 12, total, deck)
    rect(s, M, 1.5, CW, 0.85, fill=RGBColor(0xE3, 0xEF, 0xFB), radius=0.06)
    textbox(s, M + 0.25, 1.5, CW - 0.5, 0.85,
            [("位置：共享 Dify 实例，每个功能一个独立 App / 工作流，服务通过黑盒接口调用；模型统一接入与配置（M0-06）。", 12.5, True, NAVY)],
            anchor=MSO_ANCHOR.MIDDLE)
    textbox(s, M, 2.5, CW, 0.35, [("LLM 的三个用途（各举一个业务例子）", 14, True, NAVY)])
    llm = [
        ("模糊化场景 · 理解人话", ["客户一段自由描述或语音，", "抽取成 22 个标准字段", "→ M1-02 信息抽取"], BLUE),
        ("意图识别 · 判断要干什么", ["客服一句话判断：问政策 /", "要推荐 / 要报名 / 闲聊", "→ M2-04 多意图识别与路由"], TEAL),
        ("生成个性化结果", ["按画像与产品线生成", "Top-N 推荐和推荐理由", "→ M1-04 / M2-06"], AMBER),
    ]
    for i, (t, b, c) in enumerate(llm):
        card(s, M + i * 4.08, 2.9, 3.9, 2.75, t, b, accent=c, title_size=13.5, body_size=11.5)
    bar(s, 5.85, [("LLM 用在模糊处：理解人话、判断意图、生成个性化结果；确定性交给代码。", 13.5, True, WHITE)], h=0.7)

    # 13 为什么有些功能不用 Dify / LLM
    s = new_slide(prs)
    chrome(s, "03 · 项目架构", "为什么有些功能不用 Dify / LLM", 13, total, deck)
    card(s, M, 1.55, 4.6, 4.3, "Dify 的局限", [
        "它是工作流编排，不是事务引擎",
        "强一致写库、补偿、幂等不适合交给 LLM",
        "确定性规则、秒回场景要可预测",
        "确认键不能交给模型",
    ], accent=RED, body_size=12.5)
    ex = [
        ("请假申请与审批 M4-01", "表单 + 状态流转 + 审批链，不交给 LLM", TEAL),
        ("写操作安全 M3-12", "preview → confirm → 审计 → 事务写库 → 补偿；confirm/cancel 不注册为 LLM 工具", BLUE),
        ("画像研判规则引擎 M1-03", "14 维纯函数求值，可解释、可回测，不调 LLM", AMBER),
    ]
    for i, (t, d, c) in enumerate(ex):
        row_card(s, M + 4.9, 1.55 + i * 1.45, 7.23, 1.3, t, d, accent=c, title_size=13.5, desc_size=11)
    bar(s, 6.0, [("分工：LLM 负责模糊，代码负责确定。", 14, True, WHITE)], h=0.72)

    # 14 产品全景与六条原则
    s = new_slide(prs)
    chrome(s, "04 · 全景与原则", "四大板块与六条设计原则", 14, total, deck)
    textbox(s, M, 1.45, 5.3, 0.32, [("产品全景", 13, True, NAVY)])
    blocks = [
        ("对外客服 Agent", "官网 / 公众号，打开即用；政策问答、推荐、报名、FAQ", BLUE),
        ("企业智能助手", "内部管理 / 企微 / 小程序；研判、意向客户、日报、待办", TEAL),
        ("学生智能助手", "学生端 Web / 小程序；请假考务、心理关怀、工单、进度", AMBER),
        ("智能报告", "派生汇总层，按权限展示；员工 / 投诉 / 心理 / 客户经营", PURPLE),
    ]
    for i, (t, d, c) in enumerate(blocks):
        row_card(s, M, 1.82 + i * 1.14, 5.3, 1.02, t, d, accent=c, title_size=12.5, desc_size=10.5)
    textbox(s, M + 5.55, 1.45, 6.58, 0.32, [("六条设计原则", 13, True, NAVY)])
    rules = [
        ("① 权限 = 隐藏接口", "不同身份看到不同功能，不提示无权访问"),
        ("② 官网与内部隔离", "对外入口与内部系统分开部署"),
        ("③ 画像双不可见", "客户不可见、销售不暴露原始打分；潜在/正式画像分表"),
        ("④ 写库前必过独立审计", "独立模型 EX-01，写 ai_audit_log"),
        ("⑤ 严谨操作不进聊天", "成绩录入、请假审批、投诉处理走精确表单"),
        ("⑥ 数据库无物理外键", "表按 Owner 隔离，只有 Owner 可写，跨组走接口"),
    ]
    for i, (t, d) in enumerate(rules):
        row_card(s, M + 5.55, 1.82 + i * 0.76, 6.58, 0.66, t, d, accent=NAVY, title_size=12, desc_size=10)

    # 15 总结
    s = new_slide(prs)
    chrome(s, "04 · 全景与原则", "总结：把「AI 能做什么」和「AI 能改什么」分开设计", 15, total, deck)
    summary = [
        "六个服务 + 统一网关全部落地",
        "66 张功能卡全部有主",
        "核心服务 191 项单测全过",
        "真实 MySQL + 真实 Dify 联调",
        "每个功能点附「使用说明」文档",
    ]
    for i, t in enumerate(summary):
        y = 1.75 + i * 0.72
        dot(s, M, y + 0.08, 0.18, BLUE)
        textbox(s, M + 0.35, y, 5.7, 0.5, [(t, 14, False, INK)], anchor=MSO_ANCHOR.MIDDLE)
    rect(s, M + 6.5, 1.7, 5.63, 4.2, fill=NAVY, radius=0.08)
    textbox(s, M + 6.85, 1.95, 5.0, 3.8,
            [("镁学助手", 20, True, RGBColor(0x8F, 0xC7, 0xFF), {"space_after": 10}),
             ("不是替学员做决定，", 17, True, WHITE, {"space_after": 2}),
             ("而是把学员的优势点亮。", 17, True, WHITE, {"space_after": 18}),
             ("谢谢", 24, True, AMBER)])
    bar(s, 6.15, [("天下无虫队 · 码上无虫，百战从容", 13, True, WHITE)], h=0.55, fill=BLUE)

    apply_notes(prs, NOTES_OVERVIEW)
    out = OUT / "项目整体介绍_答辩PPT.pptx"
    prs.save(out)
    return out


# ============================================================
# Deck 2：杨泽楠个人模块介绍（13 页）
# ============================================================
def build_zenan():
    prs = Presentation()
    prs.slide_width = Inches(W)
    prs.slide_height = Inches(H)
    total = 13
    deck = "镁学助手 · 杨泽楠个人汇报"

    # 1 封面
    cover(prs, "个人答辩 · 客户研判与写操作安全",
          "客户研判与写操作安全\n让 AI 给建议，但不乱写库",
          "杨泽楠 · zenan_service（8002）· 15 个功能点",
          "天下无虫队  ·  第二次项目答辩  ·  2026-12")

    # 2 自我介绍
    s = new_slide(prs)
    chrome(s, "00 · 自我介绍", "我是杨泽楠", 2, total, deck)
    card(s, M, 1.55, 5.9, 4.7, "杨泽楠 · 97 年", [
        "2022 年毕业于华北电力大学科技学院 软件工程专业",
        "毕业后做了四年少儿编程老师",
        "把「讲清楚、拆步骤」带进系统设计 → 教育系统开发经验",
        "现在负责 zenan_service（8002）：客户研判 / 意向客户 / 写操作安全 / 独立审计",
    ], accent=BLUE, body_size=12.5)
    rect(s, M + 6.15, 1.55, 5.98, 4.7, fill=LIGHT, radius=0.07)
    dot(s, M + 6.6, 2.0, 1.25, BLUE)
    textbox(s, M + 6.6, 2.0, 1.25, 1.25, [("i", 44, True, WHITE)], align=PP_ALIGN.CENTER,
            anchor=MSO_ANCHOR.MIDDLE, margins=(0, 0, 0, 0))
    textbox(s, M + 8.05, 2.0, 3.9, 1.3,
            [("不太会说，", 18, True, NAVY, {"space_after": 2}),
             ("那就让系统把话说明白。", 18, True, NAVY)])
    textbox(s, M + 6.6, 3.55, 5.2, 2.4,
            [("能写进规则的，不靠发挥", 13, False, INK, {"space_after": 6}),
             ("必须让 AI 说的，要有证据、有审计", 13, False, INK, {"space_after": 6}),
             ("i 人做系统：少说一句，多留一条证据", 12, False, MUTED)])
    bar(s, 6.4, [("从讲台到代码：把「讲清楚、拆步骤」带进系统设计。", 13.5, True, WHITE)], h=0.55)

    # 3 三组模块
    s = new_slide(prs)
    chrome(s, "01 · 我做了什么", "三组模块，一条主线：让 AI 给出建议但不乱写库", 3, total, deck)
    groups = [
        ("客户研判 M1-01~10", ["多格式输入、抽取、画像、推荐", "复核、输出回写、查重、脱敏", "效果统计、批量任务", "10 个功能点"], BLUE),
        ("意向客户 + 写操作安全", ["M3-01 录入 / M3-02 查询", "M3-03 状态更新", "M3-12 preview → confirm → 写库", "4 个功能点"], TEAL),
        ("独立模型审计 EX-01", ["写库前的第二双眼睛", "独立模型 + 置信度门槛", "全程写 ai_audit_log", "1 个功能点"], AMBER),
    ]
    for i, (t, b, c) in enumerate(groups):
        card(s, M + i * 4.08, 1.6, 3.9, 3.6, t, b, accent=c, title_size=14, body_size=12)
    bar(s, 5.55, [("一条主线：输入 → 抽取 → 研判 → 推荐 → 复核 → 写库", 15, True, WHITE, {"space_after": 3}),
                  ("所有改库动作必经 EX-01 + M3-12；共 15 个功能点。", 12.5, False, RGBColor(0xC9, 0xDA, 0xEA))], h=1.0)

    # 4 业务链路
    s = new_slide(prs)
    chrome(s, "01 · 业务链路", "一条客户信息，怎么走到可执行线索", 4, total, deck)
    steps = [
        ("STEP 1", "多格式输入", "M1-01", BLUE),
        ("STEP 2", "信息抽取", "M1-02", BLUE),
        ("STEP 3", "画像研判", "M1-03", TEAL),
        ("STEP 4", "产品匹配", "M1-04", TEAL),
        ("STEP 5", "人工复核", "M1-05", AMBER),
        ("STEP 6", "结果输出 / 回写", "M1-06", AMBER),
    ]
    for i, (k, t, code, c) in enumerate(steps):
        x = M + i * 2.06
        rect(s, x, 1.7, 1.85, 1.35, fill=LIGHT, radius=0.07)
        rect(s, x, 1.7, 1.85, 0.07, fill=c, radius=0)
        textbox(s, x, 1.82, 1.85, 1.15,
                [(k, 8.5, True, c, {"space_after": 2}), (t, 11.5, True, NAVY, {"space_after": 2}),
                 (code, 10, False, MUTED)], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        if i < 5:
            arrow(s, x + 1.85, 2.05, 0.21, 0.5, size=12)
    textbox(s, M, 3.25, CW, 0.32, [("支撑能力", 13, True, NAVY)])
    sup = [
        ("合规底线", ["查重 M1-07：姓名 + 手机号 exact 才判重", "脱敏 M1-08：全局脱敏 + 授权 reveal"], BLUE),
        ("运营闭环", ["效果统计 M1-09：只读回测", "批量 M1-10：单条失败隔离"], TEAL),
        ("落地动作", ["意向客户 M3-01~03", "写操作安全 M3-12 + 独立审计 EX-01"], AMBER),
    ]
    for i, (t, b, c) in enumerate(sup):
        card(s, M + i * 4.08, 3.65, 3.9, 1.55, t, b, accent=c, title_size=13, body_size=11)
    bar(s, 5.45, [("所有改库动作统一走 M3-12 网关，写前必过 EX-01 独立审计。", 14, True, WHITE)], h=0.85)

    # 5 亮点一：用户画像
    s = new_slide(prs)
    chrome(s, "02 · 亮点一", "M1-03 用户画像：14 维、有证据、可回测", 5, total, deck)
    quad = [
        ("14 维画像", ["每维有分值、来源、时间"], BLUE),
        ("证据账本", ["profile_evidence", "每个结论都有出处"], TEAL),
        ("评估快照", ["profile_eval_snapshot", "可回测、可复盘"], AMBER),
        ("四态结论", ["符合 / 不符合", "待补充 / 无法判断"], PURPLE),
    ]
    for i, (t, b, c) in enumerate(quad):
        x = M + (i % 2) * 3.0
        y = 1.6 + (i // 2) * 2.05
        card(s, x, y, 2.85, 1.9, t, b, accent=c, title_size=13.5, body_size=10.5)
    card(s, M + 6.15, 1.6, 5.98, 3.95, "设计要点", [
        "14 维画像：每一维都有分值、来源、时间",
        "时间衰减：半衰期 90 天，最低 0.2",
        "证据账本 profile_evidence：结论可追溯到原始证据",
        "评估快照 profile_eval_snapshot：可回测",
        "四态：符合 / 不符合 / 待补充 / 无法判断",
        "纯函数、不调 LLM；规则 JSON 先校验再同步 profile_rule",
        "改字段走 M3-12，不直接写库",
    ], accent=BLUE, body_size=11)
    bar(s, 5.85, [("结论来自证据，不来自模型的自由发挥。", 14, True, WHITE)], h=0.72)

    # 6 亮点：潜在用户池
    s = new_slide(prs)
    chrome(s, "02 · 亮点", "潜在用户池：让销售「抢活」的池子（设计已定，前端待实现）", 6, total, deck)
    px, py, pw, ph = M, 1.7, 6.2, 4.3
    rect(s, px, py, pw, ph, fill=LIGHT, line=LINE, radius=0.05)
    textbox(s, px + 0.25, py + 0.12, pw - 0.5, 0.35, [("潜在用户池", 13, True, NAVY)])
    dots = [
        (0.4, 0.85, 0.32, BLUE), (0.95, 0.72, 0.22, TEAL), (1.5, 0.95, 0.4, AMBER), (2.25, 0.78, 0.26, RED),
        (2.85, 1.0, 0.34, BLUE), (3.55, 0.82, 0.28, PURPLE), (4.2, 0.95, 0.36, TEAL), (4.95, 0.8, 0.24, AMBER),
        (0.7, 1.65, 0.26, PURPLE), (1.25, 1.55, 0.34, BLUE), (1.95, 1.72, 0.24, TEAL), (2.6, 1.6, 0.3, AMBER),
        (3.3, 1.78, 0.22, RED), (3.95, 1.55, 0.34, BLUE), (4.6, 1.7, 0.26, TEAL), (5.15, 1.58, 0.3, PURPLE),
        (0.55, 2.35, 0.3, TEAL), (1.15, 2.45, 0.24, AMBER), (1.85, 2.3, 0.36, BLUE), (2.5, 2.48, 0.22, PURPLE),
        (3.15, 2.35, 0.3, RED), (3.8, 2.5, 0.24, TEAL), (4.45, 2.32, 0.34, AMBER), (5.0, 2.45, 0.22, BLUE),
        (0.8, 3.15, 0.24, RED), (1.45, 3.2, 0.3, BLUE), (2.15, 3.05, 0.24, TEAL), (2.8, 3.22, 0.34, PURPLE),
        (3.5, 3.1, 0.22, AMBER), (4.15, 3.25, 0.28, BLUE), (4.75, 3.08, 0.24, TEAL),
    ]
    for dx, dy, d, c in dots:
        dot(s, px + dx, py + dy, d, c)
    textbox(s, px + 0.25, py + ph - 0.42, pw - 0.5, 0.32,
            [("一个亮点 = 一个潜在客户；颜色 = 学员等级 / 类型", 10.5, False, MUTED)])
    card(s, M + 6.5, 1.7, 5.63, 4.3, "这个设计解决什么", [
        "一堆颜色不同的亮点 = 不同级别的潜在学员",
        "顾问在池子里挑：点进去看学员信息 → 认领",
        "仿游戏公会：星级评定 + 等级任务，激励销售抢活",
        "两种方式：主动选择（池子）+ 主动推送（个性化匹配）",
        "面向市场部整体，不是某个销售的私海",
    ], accent=TEAL, body_size=11.5)
    textbox(s, M, 6.2, CW, 0.5,
            [("当前状态：设计里有、本期未实现；时间允许最后在前端补上，本期用示意图。", 11.5, False, MUTED)])

    # 7 亮点二：EX-01
    s = new_slide(prs)
    chrome(s, "02 · 亮点二", "EX-01 独立模型审计：写库前的第二双眼睛", 7, total, deck)
    flow = [
        ("确定性校验", "同模型 / 注入 → 硬拒绝", BLUE),
        ("脱敏截断", "20000 字符上限", BLUE),
        ("Dify 独立审计", "独立模型 ≠ 生成模型", TEAL),
        ("置信度判定", "approved ≥ 0.85", AMBER),
        ("写 ai_audit_log", "回填 audit_log_id", PURPLE),
    ]
    for i, (t, d, c) in enumerate(flow):
        x = M + i * 2.483
        rect(s, x, 1.7, 2.2, 1.2, fill=LIGHT, radius=0.07)
        rect(s, x, 1.7, 2.2, 0.07, fill=c, radius=0)
        textbox(s, x + 0.1, 1.8, 2.0, 1.05,
                [(t, 12.5, True, NAVY, {"space_after": 2}), (d, 10, False, MUTED)],
                align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        if i < 4:
            arrow(s, x + 2.2, 2.05, 0.283, 0.5, size=13)
    res = [
        ("approved", "confidence ≥ 0.85 才放行，否则不写库", TEAL),
        ("rejected", "返回 4003，直接驳回", RED),
        ("pending", "需人工确认；超时降级 pending + 5000", AMBER),
    ]
    for i, (t, d, c) in enumerate(res):
        card(s, M + i * 4.08, 3.3, 3.9, 1.75, t, [d], accent=c, title_size=15, body_size=11.5)
    bar(s, 5.4, [("原则：审计模型 ≠ 生成模型；同模型、提示词注入 → 硬拒绝。", 14, True, WHITE)], h=0.8)

    # 8 亮点三：M3-12
    s = new_slide(prs)
    chrome(s, "02 · 亮点三", "M3-12 写操作安全网关：AI 可以提议，人必须确认", 8, total, deck)
    flow = [
        ("preview 只读预案", "一次性令牌 TTL 600s", BLUE),
        ("confirm 人工确认", "仅发起人可确认", BLUE),
        ("EX-01 审计", "独立模型", TEAL),
        ("事务写库", "幂等 + 写日志", AMBER),
        ("补偿", "1440 分钟内", PURPLE),
    ]
    for i, (t, d, c) in enumerate(flow):
        x = M + i * 2.483
        rect(s, x, 1.7, 2.2, 1.2, fill=LIGHT, radius=0.07)
        rect(s, x, 1.7, 2.2, 0.07, fill=c, radius=0)
        textbox(s, x + 0.1, 1.8, 2.0, 1.05,
                [(t, 12, True, NAVY, {"space_after": 2}), (d, 10, False, MUTED)],
                align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        if i < 4:
            arrow(s, x + 2.2, 2.05, 0.283, 0.5, size=13)
    card(s, M, 3.3, 5.9, 1.8, "模型碰不到确认键", [
        "confirm / cancel 不注册为 LLM 工具",
        "AI 可以提议，人必须确认",
    ], accent=RED, body_size=12)
    card(s, M + 6.23, 3.3, 5.9, 1.8, "状态机与权限", [
        "new → contacting → qualified → signed",
        "非终态 → lost 必填原因；幂等；员工只能操作本人线索",
    ], accent=TEAL, body_size=12)
    bar(s, 5.5, [("所有改库动作统一走这里，不散落在各个接口里。", 14, True, WHITE)], h=0.8)

    # 9 亮点四：输入、抽取与推荐
    s = new_slide(prs)
    chrome(s, "02 · 亮点四", "输入、抽取与推荐：LLM 是增强，不是单点依赖", 9, total, deck)
    inp = [
        ("M1-01 多格式输入", ["文本 / 文件 / Excel / 语音", "统一预处理后进入抽取"], BLUE),
        ("M1-02 信息抽取与标准化", ["关键词 + EX-02 LLM 双路合并", "22 个标准字段，每个字段带 evidence"], TEAL),
        ("M1-04 产品匹配与细分", ["新加坡 5 通道 / 德国 16 细分方向", "Top-N 推荐 + 推荐理由"], AMBER),
    ]
    for i, (t, b, c) in enumerate(inp):
        card(s, M + i * 4.08, 1.6, 3.9, 3.4, t, b, accent=c, title_size=13.5, body_size=11.5)
    bar(s, 5.4, [("设计：LLM 是增强不是单点依赖——失败自动回退规则或模板，主链路不中断。", 13.5, True, WHITE)], h=0.9)
    for i, t in enumerate(["输入文件不落盘", "音频不落盘", "语音走 Dify 内置 /v1/audio-to-text"]):
        pill(s, M + i * 4.08, 6.48, 3.9, 0.42, t, fill=LIGHT, color=MUTED, size=10.5, bold=False, line=LINE)

    # 10 亮点五：合规与可控
    s = new_slide(prs)
    chrome(s, "02 · 亮点五", "合规与可控：每一条都在主链路里", 10, total, deck)
    comp = [
        ("查重 M1-07", ["姓名 + 手机号 exact 才判重复", "phone_only / name_only 标「疑似」"], BLUE),
        ("脱敏 M1-08", ["全局脱敏", "reveal 需 admin/manager + 目的 + 授权", "写 compliance_access_log"], TEAL),
        ("人工复核 M1-05", ["抽样复核、改判", "EX-04 规则草案"], AMBER),
        ("效果统计 M1-09", ["效果统计与快照", "只读回测，不反写业务"], PURPLE),
        ("批量 M1-10", ["进程内后台线程", "单条失败隔离、失败清单导出"], BLUE),
        ("结果输出 M1-06", ["报告落库、多版本", "Excel 导出、CRM 回写"], TEAL),
    ]
    for i, (t, b, c) in enumerate(comp):
        x = M + (i % 3) * 4.08
        y = 1.55 + (i // 3) * 2.2
        card(s, x, y, 3.9, 2.05, t, b, accent=c, title_size=13.5, body_size=11)
    bar(s, 6.0, [("合规不是附加项：脱敏、查重、复核、回测、批量失败隔离都在主链路里。", 13, True, WHITE)], h=0.62)

    # 11 验证与交付
    s = new_slide(prs)
    chrome(s, "03 · 验证与交付", "跑通过，也修出过真问题", 11, total, deck)
    stats = [
        ("191 项", "pytest 全过"),
        ("2 套真实环境", "MySQL + Dify 工作流联调"),
        ("8 条 Dify DSL", "EX-01/02/04~09（语音走 Dify 内置）"),
    ]
    for i, (big, small) in enumerate(stats):
        y = 1.6 + i * 1.4
        rect(s, M, y, 4.2, 1.25, fill=LIGHT, radius=0.07)
        rect(s, M, y, 0.07, 1.25, fill=BLUE, radius=0)
        textbox(s, M + 0.28, y + 0.08, 3.8, 1.1,
                [(big, 20, True, NAVY, {"space_after": 2}), (small, 11, False, MUTED)],
                anchor=MSO_ANCHOR.MIDDLE)
    card(s, M + 4.5, 1.6, 7.63, 4.05, "真实联调修出的问题", [
        "模型名 deepseek-chat 不存在 → deepseek-v4-flash",
        "crm.lead.create 未回填 target_id",
        "update_status 缺 permission_check 被判 pending",
        "姓名被截断",
        "备注含「冒烟测试」被判 pending",
    ], accent=AMBER, body_size=12.5)
    bar(s, 5.9, [("演示前端 frontend/zenan_web 经网关 /zenan_web/ 挂载；冒烟数据已清理。", 12.5, True, WHITE)], h=0.62)

    # 12 取舍与边界
    s = new_slide(prs)
    chrome(s, "03 · 取舍与边界", "知道边界在哪，才知道下一步做什么", 12, total, deck)
    limits = [
        "批量任务为进程内后台线程：不跨进程、重启不续跑、历史不自动清理",
        "演示前端无登录态，操作人下拉选择；批量 / 推荐接口未接登录态鉴权",
        "PDF 仅支持文字版、不做 OCR；输入文件与音频不落盘",
        "多进程并发压测未做；聊天编排层的工具封装不在本服务",
        "潜在用户池：设计已定，前端待实现",
        "写操作安全网关只覆盖 zenan 服务内的写库动作",
    ]
    for i, c in enumerate(limits):
        rect(s, M, 1.65 + i * 0.58, 0.12, 0.12, fill=AMBER, radius=0)
        textbox(s, M + 0.3, 1.57 + i * 0.58, CW - 0.3, 0.42, [(c, 12, False, MUTED)])
    bar(s, 5.3, [("把「AI 能做什么」和「AI 能改什么」分开设计——", 15, True, WHITE, {"space_after": 2}),
                 ("研判尽力给结论，写库交给可审计的流程。", 15, True, WHITE)], h=1.0)

    # 13 谢谢
    s = new_slide(prs)
    rect(s, 0, 0, W, H, fill=NAVY, radius=0)
    rect(s, 0, 0, 0.18, H, fill=AMBER, radius=0)
    rect(s, 9.6, 0, 3.733, H, fill=RGBColor(0x17, 0x3C, 0x5E), radius=0)
    textbox(s, 0.9, 2.2, 8.4, 1.3, [("谢谢", 54, True, WHITE)])
    rect(s, 0.9, 3.7, 1.1, 0.06, fill=AMBER, radius=0)
    textbox(s, 0.9, 4.0, 8.3, 0.6, [("请老师和同学批评指正", 18, False, RGBColor(0xC9, 0xDA, 0xEA))])
    textbox(s, 0.9, 5.4, 8.3, 0.9,
            [("三组模块，一条主线：让 AI 给出建议但不乱写库。", 15, True, RGBColor(0x8F, 0xC7, 0xFF))])
    textbox(s, 0.9, 6.5, 8.3, 0.4, [("杨泽楠 · 天下无虫队 · 2026-12", 12, False, RGBColor(0x9F, 0xB6, 0xCC))])

    apply_notes(prs, NOTES_ZENAN)
    out = OUT / "个人模块介绍_zenan_答辩PPT.pptx"
    prs.save(out)
    return out


NOTES_OVERVIEW = [
    "开场：我们是天下无虫队，六个人做镁学助手；我讲整体，后面每位同学讲自己模块。",
    "今天四件事：团队与分工、设计思想、项目架构、产品全景与原则。",
    "团队：六个人、六个独立服务、一个统一网关，每人认领自己的功能点。",
    "分工：66 张功能卡全部有主，按功能点而不是按模块。",
    "为什么按功能点：三个助手关联不强但交叉数据多，按模块会让个人工作量剧增、对齐成本高；按功能点优先级开发提高效率、减轻压力。",
    "镁学 = 美学 + 镁燃烧发光：平台不是凭空给答案，而是激发学员自身优势。",
    "潜在客户：建在官网，打开即用，降低学习成本；能做的主动列出来。",
    "学生：小机器人引导，把要做的事变成对话；心理预警分级 + 人工接管。",
    "员工：简单好用的前端，清晰分辨功能；权限=隐藏接口。",
    "定位与边界：简化流程、方便实用；严谨操作不进聊天，写库前必过独立审计。",
    "架构：先鉴权后路由，网关 8000 分发六个服务，Dify 共享实例，MySQL 35 张表。",
    "LLM 三个用途：模糊化场景、意图识别、生成个性化结果，各举一个业务例子。",
    "不用 Dify 的三个例子：请假审批、写操作安全、画像规则引擎。",
    "四大板块 + 六条红线，重点讲权限、画像双不可见、独立审计、严谨操作不进聊天。",
    "总结：全部落地，191 项单测，真实联调；镁学助手是把学员的优势点亮。谢谢。",
]

NOTES_ZENAN = [
    "开场：我是杨泽楠，负责 zenan_service，15 个功能点，主线是让 AI 给建议但不乱写库。",
    "自我介绍：97 年，22 年软件工程毕业，四年少儿编程老师，i 人。",
    "三组模块：客户研判十项、意向客户三项加写操作安全、独立审计。",
    "业务链路：输入→抽取→研判→推荐→复核→回写，所有改库动作走 M3-12。",
    "画像：14 维、证据账本、快照、四态，纯函数不调 LLM。",
    "潜在用户池：设计里有、前端待实现；颜色代表不同级别学员，顾问挑选。",
    "EX-01：写库前第二双眼睛，独立模型，置信度 0.85，写 ai_audit_log。",
    "M3-12：preview 令牌、人工确认、审计、事务写库、补偿；confirm/cancel 不给模型。",
    "输入抽取推荐：多格式、双路抽取 22 字段、两条产品线 Top-N，LLM 失败回退。",
    "合规可控：查重、脱敏、复核、统计、批量、输出。",
    "验证：191 项单测，真实 MySQL 和 Dify，修出几个真问题。",
    "边界：批量任务、演示前端登录态、PDF OCR、压测、潜在用户池。",
    "谢谢。",
]


if __name__ == "__main__":
    print(build_overview())
    print(build_zenan())
