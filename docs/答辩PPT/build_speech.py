# -*- coding: utf-8 -*-
"""生成两份答辩演讲稿 docx：项目整体介绍（15 页）+ zenan 个人模块介绍（13 页）。"""
import os
from pathlib import Path

from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn

OUT = Path(os.environ.get("PPT_OUT") or Path(__file__).resolve().parent)
FONT = "微软雅黑"
NAVY = RGBColor(0x12, 0x31, 0x4F)
BLUE = RGBColor(0x2F, 0x7D, 0xD1)
MUTED = RGBColor(0x5A, 0x6B, 0x7B)


def set_font(run, size=11, bold=False, color=None, name=FONT):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = name
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = rPr.makeelement(qn("w:rFonts"), {})
        rPr.append(rFonts)
    rFonts.set(qn("w:eastAsia"), name)
    rFonts.set(qn("w:ascii"), name)
    rFonts.set(qn("w:hAnsi"), name)
    if color is not None:
        run.font.color.rgb = color


def para(doc, text="", size=11, bold=False, color=None, align=None, space_after=4,
         space_before=0, indent_first=False, line_spacing=1.35):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_after = Pt(space_after)
    pf.space_before = Pt(space_before)
    pf.line_spacing = line_spacing
    if align is not None:
        p.alignment = align
    if indent_first:
        pf.first_line_indent = Pt(22)
    if text:
        r = p.add_run(text)
        set_font(r, size, bold, color)
    return p


def heading(doc, text, level=1):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(14 if level == 1 else 8)
    pf.space_after = Pt(6)
    pf.keep_with_next = True
    r = p.add_run(text)
    set_font(r, 15 if level == 1 else 12, True, NAVY if level == 1 else BLUE)
    return p


def bullet(doc, text, size=10.5, color=None):
    p = doc.add_paragraph(style="List Bullet")
    pf = p.paragraph_format
    pf.space_after = Pt(3)
    pf.line_spacing = 1.3
    r = p.add_run(text)
    set_font(r, size, False, color)
    return p


def add_script(doc, no, title, seconds, speech, notes=None, qa=None):
    heading(doc, f"第 {no} 页 · {title}", 1)
    p = para(doc, "", space_after=2)
    r = p.add_run(f"建议时长：约 {seconds} 秒")
    set_font(r, 9.5, True, MUTED)
    for line in speech:
        para(doc, line, 11, indent_first=True, space_after=6)
    if notes:
        heading(doc, "讲的时候留意", 2)
        for n in notes:
            bullet(doc, n)
    if qa:
        heading(doc, "可能的追问与答法", 2)
        for q, a in qa:
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.line_spacing = 1.3
            r1 = p.add_run(f"问：{q}  ")
            set_font(r1, 10.5, True, NAVY)
            r2 = p.add_run(f"答：{a}")
            set_font(r2, 10.5, False)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def cover_page(doc, title, subtitle, meta):
    para(doc, "", space_after=40)
    p = para(doc, title, 26, True, NAVY, WD_ALIGN_PARAGRAPH.CENTER, space_after=8)
    para(doc, subtitle, 14, False, MUTED, WD_ALIGN_PARAGRAPH.CENTER, space_after=30)
    para(doc, meta, 11, False, MUTED, WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
    doc.add_page_break()


def style_doc(doc):
    sec = doc.sections[0]
    sec.page_width = Cm(21)
    sec.page_height = Cm(29.7)
    sec.left_margin = Cm(2.4)
    sec.right_margin = Cm(2.4)
    sec.top_margin = Cm(2.2)
    sec.bottom_margin = Cm(2.2)
    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(11)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)


def time_table(doc, rows, summary):
    tbl = doc.add_table(rows=1, cols=3)
    tbl.style = "Light Grid Accent 1"
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = tbl.rows[0].cells
    for i, t in enumerate(["页码", "内容", "建议时长"]):
        hdr[i].text = ""
        r = hdr[i].paragraphs[0].add_run(t)
        set_font(r, 10.5, True)
    for row in rows:
        cells = tbl.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            r = cells[i].paragraphs[0].add_run(v)
            set_font(r, 10, False)
    para(doc, "", space_after=4)
    para(doc, summary, 10.5, False, MUTED)


def qa_list(doc, items):
    for q, a in items:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.line_spacing = 1.3
        r1 = p.add_run(f"问：{q}  ")
        set_font(r1, 10.5, True, NAVY)
        r2 = p.add_run(f"答：{a}")
        set_font(r2, 10.5, False)


# ============================================================
# Deck 1：项目整体介绍 演讲稿（15 页）
# ============================================================
def build_overview_speech():
    doc = Document()
    style_doc(doc)
    cover_page(
        doc,
        "镁学助手",
        "项目整体介绍 · 答辩演讲稿",
        "对应 PPT：docs/答辩PPT/项目整体介绍_答辩PPT.pptx（15 页）\n"
        "建议总时长：约 8 分钟（可压缩至 4 分钟，见文末）\n"
        "天下无虫队 · 2026-12",
    )

    para(doc, "使用说明", 13, True, NAVY, space_after=4)
    bullet(doc, "每页先写「建议时长」，讲稿按口语节奏写，可直接照读，也可只看加粗页标题下的第一句提示。")
    bullet(doc, "时间紧就按文末「压缩版讲法」：只讲第 3、5、6、10、11、12、15 页，其余页一句话带过。")
    bullet(doc, "每页后的「可能的追问与答法」用于答辩提问环节，不必主动念。")

    add_script(doc, 1, "封面", 15, [
        "各位老师好。我们是天下无虫队，做的是镁学助手——一个留学咨询的贴身助手。先由我讲整体，后面每位同学再讲自己负责的模块。",
    ], notes=["站定再开口，报出组名、口号和主题即可，不要念 PPT 上的小字。"])

    add_script(doc, 2, "目录", 15, [
        "今天讲四件事：团队与分工、设计思想、项目架构、产品全景与原则。",
    ], notes=["目录页一句话带过，不要逐条念。"])

    add_script(doc, 3, "团队介绍", 30, [
        "我们组六个人，六个独立服务，一个统一网关。我是组长杨泽楠，另外五位是黄俊钦、彭俊杰、吴文浩、刘齐镁、吕庆。",
        "口号「码上无虫，百战从容」，也是我们对代码质量的态度。",
    ], notes=["让听众对上号：六个人、六张面孔、六个服务。"])

    add_script(doc, 4, "分工总览", 40, [
        "分工是按功能点认领的，一共 66 张功能卡，全部有主。",
        "我负责客户研判 M1 的十项、意向客户 M3-01 到 03、写操作安全 M3-12，加独立模型审计 EX-01，一共 15 张。俊钦负责系统集成、学生综管、请假审批和售后工单；俊杰负责操作审计、日报和智能报告；文浩负责通知、FAQ、RAG 和会话质检；齐镁负责心理关怀和学生业务后半段；吕庆负责模型接入和客服 Agent 的主体。",
        "另外有 4 张按需分配，5 张公共底座还没认领，由需要的人顺手补。",
    ], notes=["不要逐行念功能点，重点让听众知道「谁大概负责哪块」。"])

    add_script(doc, 5, "为什么按功能点分工", 40, [
        "为什么不按模块分？因为三大助手本身关联不强，但交叉数据很多。按模块一画边界，每个人的工作量会剧增，接口、字段、口径都要反复对齐，颗粒度对齐成本很高。",
        "所以我们按功能点优先级开发：每人认领自己擅长、想做的功能点，认领板公开透明，一个人可以横跨多个模块，比如俊钦就横跨 M0、M3、M4。这样提高开发效率，也减轻个人设计与开发压力。",
    ], notes=["强调「模块是架构边界，分工跟着功能点走」，这一页很容易被追问。"])

    add_script(doc, 6, "镁学含义", 40, [
        "「镁学」是一个谐音，也对应美学：宣传真善美——真实的信息、善意的引导、美好的体验。",
        "同时镁这个元素遇火会剧烈反应、发出耀眼的白光。我们想类比的是：平台对学员的赋能不是凭空给答案，而是激发学员自身的优势，让它更闪耀。",
        "所以系统里我们反复强调三件事：真，证据与真实信息；善，不乱写库、可审计；美，让优势被看见。",
    ], notes=["这一页是设计思想的根，语速可以慢一点，把「激发优势」讲出来。"])

    add_script(doc, 7, "潜在客户", 35, [
        "面向潜在客户，我们把它建在官网：打开即用，不用先学系统，降低学习成本。",
        "打开之后先主动列功能：查政策、推荐课程、报名活动、FAQ 秒回，能做的主动列出来，不能做的等问到再说。",
        "目标很直接：让潜在用户零门槛开始咨询，把线索留在系统里。",
    ], notes=["强调「打开即用、能做的主动列出来」这两点。"])

    add_script(doc, 8, "在读学生", 35, [
        "面向在读学生，我们做的是小机器人引导，把「要做的事」变成对话。",
        "学生打开学生端，机器人先说我可以帮你做哪些事，点选或者直接说都行。背后是请假考务、进度追踪、心理关怀、海外生活、增值升学。",
        "有两个底线：心理预警分级加人工接管，AI 不单独下结论；学生身份与数据隔离，学生只能看到自己的数据。",
    ], notes=["强调「界面强调助」和「AI 不单独下结论」。"])

    add_script(doc, 9, "员工", 35, [
        "面向员工，我们做的是简单好用的前端，功能之间清晰分辨。",
        "请假审批、意向客户录入这类操作走表单，不走聊天。权限等于隐藏接口：不同身份看到不同功能，不提示无权访问，不能做的不会出现在界面上。",
        "销售顾问看到意向客户和研判，老师班主任看到学生综管、审批和工单。",
    ], notes=["把「权限=隐藏接口」再说一次，后面架构页还会呼应。"])

    add_script(doc, 10, "助手定位与边界", 25, [
        "总结一下定位：简化流程、方便实用。降低学习成本、简化操作、表现形式多样，但界面始终强调「助」。",
        "边界也很清楚：严谨操作不进聊天。成绩录入、请假审批、投诉处理走专门界面和精确表单；写库前必过独立审计。AI 给建议，不乱写库。",
    ], notes=["这一页是承上启下，把设计思想收束到「边界」上。"])

    add_script(doc, 11, "项目架构", 45, [
        "架构上是先鉴权，再路由，再服务。入口有官网、员工端、小程序、公众号；统一网关跑在 8000 端口，负责统一鉴权、路由分发和跨域。",
        "网关后面是六个服务，8001 到 8006，对应刚才六位同学。再往下是共享的 Dify 实例和大模型接入，最底层是 MySQL 8.0，35 张业务表，没有物理外键。",
        "统一返回体是 code、message、data：0 成功、4001 参数校验、4003 审计驳回、5000 服务异常；跨组调用可以开 Mock 降级，保证单模块独立开发不互相阻塞。",
    ], notes=["这一页信息密度高，只念层次和一句职责，不要念端口细节。"])

    add_script(doc, 12, "Dify 与大模型", 40, [
        "Dify 在架构里的位置是共享实例，每个功能一个独立 App 或工作流，服务通过黑盒接口调用，模型统一接入和配置。",
        "大模型主要用在三个地方：一是模糊化场景，比如客户一段自由描述或语音，抽成 22 个标准字段；二是意图识别，客服一句话判断是问政策、要推荐、要报名还是闲聊；三是生成个性化结果，比如按画像和产品线生成 Top-N 推荐和理由。",
        "总结一句：LLM 用在模糊处，确定性交给代码。",
    ], notes=["三个用途各举一个业务例子，不要只念标题。"])

    add_script(doc, 13, "为什么有些功能不用 Dify / LLM", 35, [
        "反过来，有些功能我们刻意不用 Dify 和 LLM。原因是 Dify 是工作流编排，不是事务引擎：强一致写库、补偿、幂等不适合交给模型，确定性规则和秒回场景要可预测，确认键更不能交给模型。",
        "举三个例子：请假审批是表单加状态流转加审批链；写操作安全是 preview、confirm、审计、事务写库、补偿，confirm 和 cancel 不注册成 LLM 工具；画像研判规则引擎是 14 维纯函数求值，可解释、可回测，不调 LLM。",
    ], notes=["这一页最能体现「知道 LLM 的边界」，讲清楚三个反例。"])

    add_script(doc, 14, "产品全景与六条原则", 45, [
        "产品全景是四大板块：对外客服 Agent、企业智能助手、学生智能助手，加一个派生的智能报告汇总层，按权限展示。",
        "六条设计原则是全组共同遵守的红线，重点讲三条：权限等于隐藏接口，不同身份看到不同功能；画像双不可见，客户不可见、销售也不暴露原始打分，潜在画像和正式画像分表；写库前必过独立审计，独立模型，写 ai_audit_log。",
        "另外三条：官网与内部隔离部署；严谨操作不进聊天；数据库无物理外键，表按 Owner 隔离，跨组走接口。",
    ], notes=["六条不要全展开，讲完重点三条，剩下三条一句话带过。"])

    add_script(doc, 15, "总结", 25, [
        "最后总结：六个服务加统一网关全部落地，66 张功能卡全部有主，核心服务 191 项单测全过，做了真实 MySQL 和真实 Dify 联调，每个功能点都附了使用说明。",
        "镁学助手不是替学员做决定，而是把学员的优势点亮。我的整体介绍到这里，接下来请各位同学讲自己的模块。谢谢。",
    ], notes=["结尾要有交接句，把话筒交给下一位同学。"])

    doc.add_page_break()
    heading(doc, "附：时间分配与压缩版讲法", 1)
    time_table(doc, [
        ("1", "封面", "15 秒"), ("2", "目录", "15 秒"), ("3", "团队介绍", "30 秒"),
        ("4", "分工总览", "40 秒"), ("5", "为什么按功能点分工", "40 秒"), ("6", "镁学含义", "40 秒"),
        ("7", "潜在客户", "35 秒"), ("8", "在读学生", "35 秒"), ("9", "员工", "35 秒"),
        ("10", "助手定位与边界", "25 秒"), ("11", "项目架构", "45 秒"), ("12", "Dify 与大模型", "40 秒"),
        ("13", "为什么有些功能不用 Dify / LLM", "35 秒"), ("14", "产品全景与六条原则", "45 秒"),
        ("15", "总结", "25 秒"),
    ], "总时长约 8 分钟。若只有 4 分钟：讲第 1、3、5、6、10、11、12、15 页，其余页一句话带过或跳过。")
    para(doc, "提问环节的常见追问：", 12, True, NAVY, space_before=10, space_after=4)
    qa_list(doc, [
        ("为什么按功能点分工，而不是按模块？", "三个助手关联不强但交叉数据多；按模块会让个人工作量剧增、颗粒度对齐成本高；按功能点优先级开发提高效率、减轻个人设计与开发压力。"),
        ("六条红线是谁定的？怎么落地？", "全组在设计阶段约定的统一口径，落在各服务的实现里，比如权限由后端下发、写库必须过独立审计。"),
        ("为什么有些功能不用 Dify / LLM？", "Dify 是工作流编排，不是事务引擎；强一致写库、补偿、幂等、确定性规则和确认键不适合交给模型，这些用代码和表单实现。"),
        ("没有物理外键，数据一致性怎么保证？", "关联在应用层维护，写操作走事务和状态机，跨组调用走接口做校验，这是全组统一的红线。"),
        ("真实联调做到什么程度？", "本地 MySQL 8.0 执行了 DDL 和种子数据，Dify 工作流实际导入发布并调用，冒烟数据已清理。"),
        ("整体进度有风险吗？", "主要风险在真实环境联调和多进程压测；模块层面单测和冒烟都已通过，下一步按计划补压测和持久化。"),
    ])

    out = OUT / "项目整体介绍_答辩演讲稿.docx"
    doc.save(out)
    return out


# ============================================================
# Deck 2：zenan 个人模块 演讲稿（13 页）
# ============================================================
def build_zenan_speech():
    doc = Document()
    style_doc(doc)
    cover_page(
        doc,
        "客户研判与写操作安全",
        "zenan_service 个人模块介绍 · 答辩演讲稿",
        "对应 PPT：docs/答辩PPT/个人模块介绍_zenan_答辩PPT.pptx（13 页）\n"
        "建议总时长：约 8 分钟（可压缩至 4 分钟，见文末）\n"
        "答辩人：杨泽楠（zenan）    ·    2026-12",
    )

    para(doc, "使用说明", 13, True, NAVY, space_after=4)
    bullet(doc, "每页先写「建议时长」，讲稿按口语节奏写，可直接照读；时间紧用文末「压缩版讲法」。")
    bullet(doc, "重点页是第 5、7、8 页（M1-03 画像、EX-01、M3-12），这三页决定「设计亮点」的印象，其他页可快讲。")
    bullet(doc, "「可能的追问与答法」用于提问环节，尤其要准备好「为什么这么设计、边界在哪」。")

    add_script(doc, 1, "封面", 15, [
        "各位老师好，我是杨泽楠，负责 zenan_service，端口 8002，一共 15 个功能点。我的主线可以概括成一句话：让 AI 给出建议，但不让它乱写库。",
    ], notes=["报清姓名、服务名、端口和一句话主线即可。"])

    add_script(doc, 2, "自我介绍", 40, [
        "简单介绍一下自己：我 97 年，2022 年毕业于华北电力大学科技学院软件工程专业，之后做了四年少儿编程老师。",
        "这段经历带给我的是「讲清楚、拆步骤」的习惯，也算是教育系统开发经验；做系统设计时，我会先想怎么让人一眼看懂、怎么把步骤拆开。",
        "另外我是个 i 人，不太会说，那就让系统把话说明白：能写进规则的不靠发挥，必须让 AI 说的，要有证据、有审计。",
    ], notes=["i 人这个点可以自嘲一下，气氛会轻松；但别讲成段子，收回到「证据」上。"])

    add_script(doc, 3, "三组模块，一条主线", 30, [
        "我负责的东西分三组：客户研判 M1 的十项，从输入、抽取、画像、推荐到复核、回写、查重、脱敏、统计、批量；意向客户 M3-01 到 03 加写操作安全 M3-12；还有一个独立模型审计 EX-01。",
        "一条主线：输入、抽取、研判、推荐、复核、写库，所有改库动作必经 EX-01 加 M3-12。",
    ], notes=["这一页快速过，让听众先有全景，细节留给后面亮点页。"])

    add_script(doc, 4, "业务链路", 35, [
        "一条客户信息怎么走到可执行线索：多格式输入、信息抽取、画像研判、产品匹配、人工复核、结果输出和回写。",
        "下面有三类支撑：合规底线是查重和脱敏；运营闭环是效果统计和批量；落地动作是意向客户三项加写操作安全。所有改库动作统一走 M3-12 网关，写前必过 EX-01。",
    ], notes=["这是个人介绍的「总纲页」，把后面几页亮点串起来。"])

    add_script(doc, 5, "亮点一：M1-03 用户画像", 50, [
        "第一个亮点是 M1-03 用户画像，特点是 14 维、有证据、可回测。",
        "14 个维度包括基础信息、学历、预算、时间线、意向国家等；渠道先验置信度和证据合并，时间衰减半衰期 90 天、最低衰减 0.2。",
        "证据账本 profile_evidence 记录每条信息的来源和时间；评估快照 profile_eval_snapshot 保存评估结果，支持事后回测。规则求值输出四种状态：符合、不符合、待补充、无法判断。",
        "引擎是纯函数，不调 Dify 也不调 LLM，计算可复现；规则 JSON 先校验再同步 profile_rule；员工改字段、潜在画像转正式都走 M3-12 网关。",
    ], notes=["「纯函数 + 证据账本 + 快照回测」是核心，可以点一下为什么用纯函数：可复现、可测试。"])

    add_script(doc, 6, "亮点：潜在用户池", 40, [
        "第二个设计亮点是潜在用户池。这个设计已经定了，前端本期还没实现，时间允许的话最后补上。",
        "画面里一堆颜色不同的亮点，每个亮点代表一个潜在客户，颜色代表学员等级或类型；顾问在池子里挑选，点进去看学员信息，然后认领。",
        "它模仿游戏公会的星级评定和等级任务，激励销售抢活；两种方式并存：主动选择是池子，主动推送是个性化匹配；面向市场部整体，不是某个销售的私海。",
    ], notes=["诚实说明「设计里有、本期未实现」，别把示意图讲成已上线功能。"])

    add_script(doc, 7, "亮点二：EX-01 独立模型审计", 50, [
        "第三个亮点是 EX-01 独立模型审计，也就是写库前的「第二双眼睛」。",
        "流程五步：先做确定性校验，审计模型和被审模型相同、或者检测到提示词注入，直接硬拒绝，连模型都不调；然后脱敏截断，默认截断到两万字符；再调 Dify 的 EX-01 工作流，用独立审计模型和独立提示词；最后做判定：approved 要求置信度不低于 0.85，rejected 返回 4003，pending 需要人工处理；每次审计都写入 ai_audit_log 并回填 audit_log_id。",
        "为什么这么做：同一个模型很难给出不同视角，所以审计模型必须和被审模型不同；Dify 超时或异常时降级成 pending 加 5000，宁可不写也不乱写。",
    ], notes=["强调「同模型直接硬拒绝、不调 LLM」和「approved 需要 0.85 置信度」这两个具体点。"])

    add_script(doc, 8, "亮点三：M3-12 写操作安全网关", 55, [
        "第四个亮点是 M3-12 写操作安全网关，把「AI 不直接写库」做成机制。",
        "流程是：preview 只读地做权限、状态机、必填校验，生成改动前和改动后的预案，返回一次性确认令牌，TTL 600 秒；用户确认后，confirm 在事务里锁住操作日志和目标行，做漂移检测，再调 EX-01 审计；通过后事务写库、写日志；1440 分钟内的可逆操作可以走补偿，同样要过审计。",
        "三条铁律：LLM 永不直接写库；confirm 和 cancel 不注册为 LLM 工具，由编排层在用户明确确认后调用；所有修改型操作统一走网关。状态机是 new 到 contacting 到 qualified 到 signed，非终态可以转 lost 但必须填原因；同一请求重复确认不会重复执行，只有发起人能确认，员工只能操作本人线索。",
    ], notes=["「confirm/cancel 不注册为 LLM 工具」是最容易被追问的设计点，要讲清楚为什么。"])

    add_script(doc, 9, "亮点四：输入、抽取与推荐", 40, [
        "输入层 M1-01 支持文本粘贴、文件上传、Excel 批量导入和语音输入，语音走 Dify 内置的语音转文字接口。",
        "抽取层 M1-02 是关键词规则加 EX-02 的大模型抽取，两路结果比对合并，输出 22 个标准字段，每个字段带证据；冲突时保留候选并标成 ambiguous。",
        "推荐层 M1-04 有两条产品线：新加坡 5 条通道、德国 16 个细分方向；Top-N 排序，还加了按线索查适配产品的接口。",
        "设计取舍是：LLM 是增强，不是单点依赖。没配置、超时或输出非法就自动回退规则或模板，不阻断主流程；权限和可见范围始终在服务端强制。",
    ], notes=["重点讲「LLM 是增强不是单点依赖」，这是稳定性的体现。"])

    add_script(doc, 10, "亮点五：合规与可控", 40, [
        "合规与可控这块有六项：查重 M1-07，口径是姓名加手机号完全匹配才判重复，只匹配手机号或姓名算疑似、需人工确认；脱敏 M1-08 全局开启，明文只有管理员或经理、且带处理目的和有效授权时才能通过 reveal 接口查看，并且留痕。",
        "人工复核 M1-05 支持抽样复核、改判和 EX-04 规则草案；效果统计 M1-09 用快照只读回测，不反写业务；批量 M1-10 是进程内后台线程，单条失败隔离、失败清单导出；结果输出 M1-06 落库多版本，支持 Excel 导出和 CRM 回写。",
        "合规不是附加项，每一条都在主链路里。",
    ], notes=["这一页信息多，挑查重口径、脱敏留痕、批量失败隔离三个点讲即可。"])

    add_script(doc, 11, "验证与交付", 45, [
        "验证这块：191 项单测全过，用 SQLite 隔离夹具，覆盖审计、写操作、抽取、规则、推荐、查重、脱敏、批量、线索。",
        "不是只有单测：本地 MySQL 8.0 的 education_service_demo 库执行了建表和种子数据，写操作在真实表上验证；Dify 工作流实际导入发布，8 条 DSL，语音走 Dify 内置转写接口；真实审计驱动确认流程。",
        "演示前端 frontend/zenan_web 有线索列表、批量导入、操作记录和状态更新确认卡片，网关已经挂载了 /zenan_web/。",
        "真实联调还修出几个真问题：模型名不存在、crm.lead.create 没回填 target_id、权限依据缺失、姓名被截断、测试数据理由被判 pending。这些都是 Mock 测不出来的。",
    ], notes=["「真实联调修出的问题」是加分项，说明不是 Mock 演示。"])

    add_script(doc, 12, "取舍与边界", 40, [
        "也说明已知边界：批量任务是进程内后台线程，不跨进程、重启不续跑、历史不自动清理；演示前端没有登录态，操作人是下拉选择；PDF 只支持文字版不做 OCR；输入文件和音频不落盘；多进程并发压测还没做；聊天编排层的工具封装不在我这个服务。",
        "还有两条：潜在用户池设计已定、前端待实现；写操作安全网关只覆盖 zenan 服务内的写库动作。",
        "一句话总结：把「AI 能做什么」和「AI 能改什么」分开设计——研判尽力给结论，写库交给可审计的流程。我的介绍到这里，谢谢。",
    ], notes=["主动讲边界会显得更可信，但别把边界讲成「没做完」，要说「已在文档中明示、留作下一步」。"]) 

    add_script(doc, 13, "谢谢", 10, [
        "我的介绍就到这里，请老师和同学批评指正。",
    ], notes=["站定、停顿、看老师，等提问。"])

    doc.add_page_break()
    heading(doc, "附：时间分配与压缩版讲法", 1)
    time_table(doc, [
        ("1", "封面", "15 秒"), ("2", "自我介绍", "40 秒"), ("3", "三组模块", "30 秒"),
        ("4", "业务链路", "35 秒"), ("5", "亮点一 M1-03 用户画像", "50 秒"),
        ("6", "亮点 潜在用户池", "40 秒"), ("7", "亮点二 EX-01 独立模型审计", "50 秒"),
        ("8", "亮点三 M3-12 写操作安全", "55 秒"), ("9", "亮点四 输入、抽取与推荐", "40 秒"),
        ("10", "亮点五 合规与可控", "40 秒"), ("11", "验证与交付", "45 秒"),
        ("12", "取舍与边界", "40 秒"), ("13", "谢谢", "10 秒"),
    ], "总时长约 8 分钟。若只有 4 分钟：讲第 1、3、4、5、7、8、12 页，其余页一句话带过。")
    para(doc, "提问环节的常见追问：", 12, True, NAVY, space_before=10, space_after=4)
    qa_list(doc, [
        ("为什么不让 LLM 直接写库？", "LLM 不可控，可能误改或越权；网关强制权限、状态机、审计和日志，出问题能追溯和补偿。"),
        ("审计模型和被审模型是同一个会怎样？", "确定性校验直接硬拒绝，返回 4003 并给出 AUDIT_MODEL_SAME_AS_PRIMARY，根本不调用模型。"),
        ("为什么 confirm 不做成 LLM 工具？", "如果做成工具，模型可以在用户没明确确认时自己触发写库；由编排层在下一轮用户确认后调用，才能保证「用户真的确认过」。"),
        ("画像规则引擎为什么不调 LLM？", "纯函数保证可复现、可回测、可单测；LLM 只做增强，失败时规则兜底，结论不受影响。"),
        ("潜在用户池现在能用吗？", "设计已经定了，本期前端还没实现；画面是示意图，时间允许最后补上。"),
        ("脱敏和明文查看怎么平衡？", "默认全局掩码；只有管理员或经理、带处理目的和有效授权时通过 reveal 接口返回明文，并写合规访问日志。"),
        ("批量任务重启会丢吗？", "会。当前是进程内后台线程，重启不续跑，这一点在文档里明示，下一步做持久化。"),
        ("191 项单测和真实联调哪个更重要？", "两者互补：单测保证逻辑回归，真实联调发现了 Mock 测不出的模型名、target_id 回填等问题。"),
    ])

    out = OUT / "个人模块介绍_zenan_答辩演讲稿.docx"
    doc.save(out)
    return out


if __name__ == "__main__":
    print(build_overview_speech())
    print(build_zenan_speech())
