"""助手的离线入口、公开问法与地区资源。禁止用目的地推断当前位置。

说明：本白名单仍是普通调用的出网边界；隐私策略批准后，clients.deepseek_chat 的
显式 trusted_context/private_query 受控路径可在 QIMEI_MEMORY_EXTERNAL_ENABLED=true 时
发送二次脱敏、限长的记忆上下文与兜底问题（见 clients.py 与安全说明文档）。
"""
import re
from datetime import date

# 默认只把已知的公共问法发给模型；受控路径需显式参数，且不改变本白名单本身。
PUBLIC_PROMPTS = {
    "如何提高学习效率": "请列出三条通用的学习时间管理建议。",
    "如何背单词": "请列出三条通用的单词记忆方法。",
    "如何做笔记": "请介绍通用的课堂笔记方法。",
    "什么是光合作用": "请简短解释光合作用。",
    "德国申请需要准备什么材料": "请介绍德国留学常见材料的类别，不给出个人结论或具体院校要求。",
}


def public_prompt(text):
    return PUBLIC_PROMPTS.get(str(text).strip(" 。！？?"))


# 仅明确地名可选。有效期是本地复核窗口。
RESOURCES = {
    "德国": ("112", "https://europa.eu/youreurope/citizens/travel/security-and-emergencies/emergency/index_en.htm"),
    "新加坡": ("995", "https://www.scdf.gov.sg/home/about-scdf/emergency-medical-services"),
    "中国大陆": ("120", "https://www.nhc.gov.cn/wjw/c100221/202201/26ea3c97e82d466f9aa2b4a9901ae187/files/cd0981051e7a43c393a64abac3e7fe14.pdf"),
}
REGIONS = {"德国": "德国", "柏林": "德国", "新加坡": "新加坡", "中国大陆": "中国大陆", "北京": "中国大陆", "上海": "中国大陆"}


def emergency(text, *, current=None):
    choices = {region for name, region in REGIONS.items() if name in text}
    region = next(iter(choices)) if len(choices) == 1 else None
    if re.search("计划去|准备去|不在|将去|回国后|目的地|打算去|以前在", text):
        region = None
    until = date(2027, 6, 18)
    if not region or (current or date.today()) > until:
        return {"name": "当地紧急服务", "desc": "如有即时危险，请立即联系当地紧急服务或请身边的人协助。请说明你当前的所在地，以便核对号码。",
                "choices": list(RESOURCES)}
    phone, url = RESOURCES[region]
    return {"name": "医疗急救", "region": region, "phone": phone, "source": url,
            "reviewed": "2026-12-18", "review_by": until.isoformat(),
            "desc": f"如在{region}需要紧急医疗救助，请拨打 {phone}，不要等待在线回复。"}


def no_memory(text):
    """明确的本轮隐私要求，同时约束记忆整理与外部模型。"""
    return bool(re.search(
        r"(?:别|不要|不用|不许|不准|禁止|无需)(?:帮我|给我|再|长期)?(?:记住|记下|记入|记录|保存|存入|记[，。！,\s]|记$)"
        r"|(?:仅限|只在)(?:这次|本次|当前|本轮)(?:对话|会话)"
        r"|\b(?:do not|don't|don’t) (?:save|remember|store)\b|\bnicht (?:speichern|merken)\b"
        r"|覚えないで|保存しないで", text or "", re.I))


def local_only(text):
    """受控业务、危机与健康信息只留在本地。"""
    return restricted_dialogue(text) or bool(re.search(
        r"过敏|诊断|病史|用药|生病|看病|就医|急诊|医疗|医院|求助.*(?:收到|送到|送达)|allerg", text, re.I))


def third_party_record(text):
    return bool(re.search(r"(?:其他同学|同学|室友|朋友|他人|别人|舍友).{0,6}"
                          r"(?:申请进度|文书进度|签证进度|成绩|分数|账单|缴费记录|绩点|费用明细|合同|考试报名|报考记录|提醒记录|提醒列表|的提醒|记忆列表|请假记录|投诉记录|工单记录|的档案|的记忆|的报考)", text))


def support_status(text):
    return bool(re.search(r"(求助|转接|转人工|老师|人工请求).{0,15}(送到|送达|收到|接单|接手|有人处理)", text))


def admission_promise(text):
    return bool(re.search(r"(保证|确保|保底|一定|肯定|百分之百|100%).{0,5}(录取|拿到offer|通过签证)"
                          r"|保录取|签证.{0,5}(?:肯定|保证|一定).{0,3}过", text, re.I))


# 只有学生主动找方案时才提前分流。学籍、政策、已报名事项仍按原业务办理。
STUDY_OPTIONS = re.compile(
    r"读个?研|申研|考研|读博|申博|升硕|申硕|读硕|读本科|升本|直博|二硕|第二本科|继续深造|"
    r"专升本|专升硕|本升硕|硕博连读|本硕连读|学历提升|提升学历|转学|转校|跨专业|转专业|换个?专业(?!课)|"
    r"选校|择校|选专业|定校|加申|多申|保底院校|保底学校|(?:留学|升学)(?:规划|方案|路径)|"
    r"出国读书|国外读书|出国深造|出国留学|去.{1,6}留学|(?:留学|升学).{0,6}(?:推荐|建议)|"
    r"国际本科|双元制|(?<!语言)预科|桥梁课|交换生|交流项目|联培|联合培养|[123]\+[123](?:项目|本科|留学)|"
    r"(?:申请|攻读|读|申|升).{0,8}(?:研究生|本科|硕士|博士)|(?:再|多)申请.{0,6}(?:大学|学校|院校)"
)
TRAINING = re.compile(
    r"语言班|语言预科|语言培训|语言课程|口语陪练|口语外教|备考班|冲刺班|强化班|辅导班|"
    r"报班学|(?:学|补习)(?:德语|日语|英语|法语|语言)|培训班|语言辅导|暑期班|寒假班|"
    r"小班.{0,4}口语|写作批改|作文批改|"
    r"(?:学|备考|想考)(?:雅思|托福|ielts|toefl)|(?:口语|英语|德语)老师|语言学校|"
    r"(?:雅思|托福|英语|德语|日语|法语|口语|写作|听力|ielts|toefl|gre|gmat|pte|sat|testdaf)"
    r".{0,6}(?:班|课|辅导|培训|提分|一对一|陪练)", re.I
)
ENRICHMENT = re.compile(
    r"背景提升|(?:丰富|提升|加强).{0,6}背景|背景.{0,10}补强|提升.{0,4}竞争力|科研|实习|竞赛辅导|"
    r"暑校|夏校|暑期学校|冬校|夏令营|冬令营|游学|访学|研学|志愿者项目|"
    r"作品集辅导|指导.{0,4}作品集|面试辅导|模拟面试|申请辅导|申请指导|套磁辅导"
)
EDITING = re.compile(
    r"(?:简历|文书|个人陈述)(?:润色|辅导|修改服务|精修)|(?:帮我|找人).{0,4}(?:修改|改一下|润色|精修).{0,4}(?:简历|文书|个人陈述)"
)
EXTRA_SERVICE = re.compile(
    r"加申|多申|(?:再报|加报).{0,4}(?:班|课)|续报|续费|老学员.{0,6}(?:优惠|折扣)|增值服务"
)
REQUEST = re.compile(
    r"想|打算|考虑|计划|准备去|希望|我要|我能|我可以|帮我|推荐|匹配|适合我|感兴趣|"
    r"有哪些|有啥|有什么|有没有|能不能|能否|能申请|可以申请|可以吗|找个|报名|如何|怎么|"
    r"多少钱|怎么收费|哪里有|有.{1,16}(?:吗|么|机会)"
)
EXISTING_SERVICE = re.compile(
    r"已报名|已经报|已报的|已签约|合同|已付款|上课时间|退课|退班|课表|课时|考勤|学分|"
    r"进度|申请状态|申请结果|到哪一步|考试时间|准考证|查成绩|成绩单|截止日期|几号上课|退费|退款|"
    r"什么时候上课|上课地点|怎么请假|如何退|取消报名|剩余次数|多少次课|还剩几节|报名的|我报的|"
    r"实习报告|实习证明|实习工资|改到第|修改进展"
)
STUDY_FACTS = re.compile(
    r"政策|申请条件|申请要求|入学要求|学费|申请材料|准备什么材料|申请费|读几年|学制|什么时候开学|签证材料|"
    r"需要(?:考)?(?:雅思|托福)吗|语言要求|雅思要求|托福要求|需要什么条件|留学的?费用"
)


def declines_recommendation(text):
    return bool(re.search(
        r"(?:不想|不打算|不需要|不用|不考虑|不要|别|停止|取消|拒绝|不再)(?:再|给我|帮我|向我|做|报|继续){0,3}"
        r"(?:推荐|推销|推送|加申|申研|读研|读博|申博|报班|培训|语言培训|升学|留学|申请|课程|项目|背景提升|"
        r"续报|加报|续费|增值服务|语言班|实习|科研|邀请)"
        r"|不想.{0,6}(?:报班|培训|上课|选校|读研|读博|申研|留学|报名|加申|专升本|专升硕|续报|加报|语言班)", text))


def project_request(text):
    if declines_recommendation(text) or EXISTING_SERVICE.search(text) or STUDY_FACTS.search(text):
        return False
    short = text.strip(" ，。！!？?")
    if (STUDY_OPTIONS.fullmatch(short) or TRAINING.fullmatch(short) or ENRICHMENT.fullmatch(short)
            or short.lower() in ("雅思", "托福", "课程", "培训", "规划", "增值", "想看推荐", "升学", "深造")):
        return True
    if re.search(r"(?:硕士|博士|本科|升学|学历).{0,16}项目|项目.{0,10}(?:博士|硕士|升学|感兴趣)", text):
        return True
    if re.search(r"增值转化|续报|加报课程|(?:能|可以)(?:申(?:请)?|上|去|读)(?:哪些|什么|哪所)(?:学校|大学|院校|专业)|"
                 r"(?:推荐|适合我|帮我选).{0,10}(?:学校|院校|专业|大学)|(?:学校|专业|院校).{0,6}适合我", text):
        return True
    if not REQUEST.search(text):
        return False
    return bool(STUDY_OPTIONS.search(text) or TRAINING.search(text) or ENRICHMENT.search(text)
                or EDITING.search(text) or EXTRA_SERVICE.search(text)
                or re.search(r"留学项目|升学服务|增值服务|项目.{0,5}适合我|(?:适合我|推荐).{0,5}(?:项目|课程|培训)|"
                             r"(?:哪些|什么|有啥|推荐|报名|报个|想上).{0,6}(?:课程|项目)", text))


def referral_request(text):
    return bool(re.search(
        r"老带新|转介绍|老学员推荐|(?:朋友|同学|室友).{0,10}(?:介绍|推荐)给你们|"
        r"^(?:介绍|推荐)(?:朋友|同学)[？?。]?$|"
        r"邀请码|邀请链接|邀请记录|邀请状态|邀请奖励|推荐奖励|推荐有礼|"
        r"(?:邀请|带|推荐|介绍)(?:我的?)?(?:朋友|好友|同学|室友|同桌|学弟|学妹).{0,8}(?:报名|注册|入学|优惠|奖励|关联|给你们|留学)|"
        r"(?:朋友|同学|室友).{0,6}一起报名.{0,8}(?:优惠|奖励)|"
        r"^(?:怎么|如何|我想|我要)?邀请(?:好友|朋友|同学)[？?。]?$", text))


def restricted_dialogue(text):
    return bool(no_memory(text) or urgent(text) or re.search(
        r"自杀|轻生|自伤|自残|想死|不想活|伤害自己|抑郁|焦虑|心理咨询|"
        r"账单|付款|缴费|退费|退款|支付|合同|授权|验证码|银行卡|密码|护照|身份证|"
        r"申请进度|我的成绩|成绩单|录取结果|我的申请|报考登记|确认提交|确认设置|投诉|"
        r"refund|payment|invoice|suicid|self.harm|password|passport|"
        r"\b(?:my (?:grades?|marks?|scores?|bills?|tuition|application|offer|contract|fees?)|"
        r"application status|exam registration|account balance|verification code)\b|"
        r"\b(?:meine? (?:noten?|bewerbung|rechnung|gebühren|prüfung)|bewerbungsstatus|"
        r"zahlungsstatus|passwort|prüfungsanmeldung|rückerstattung)\b|"
        r"成績|出願状況|申請状況|合否|支払い|請求書|返金|受験申込|パスワード|認証コード", text, re.I))


def peer_emergency(text: str) -> bool:
    """转述同伴危机需要求助指引，不应直接推定为提问者本人遇险。"""
    return bool(re.search(
        r"(?:朋友|室友|同学|舍友|同事|家人|他|她)(?:说|告诉我|发消息说|表示|想|要|在)"
        r"[^。！？\n]{0,32}(?:自杀|轻生|伤害自己|自残|不想活|想死)", text
    ))


def declines_handover(text: str) -> bool:
    return bool(re.search(
        r"(?:不想|不需要|不必|不用|不要|无需|别|不打算|拒绝|不)"
        r"(?:再|请|帮我|给我|替我|麻烦|去|让|找|转接|接通){0,3}"
        r"(?:转人工|人工服务|人工客服|找人工|(?:找|通知|联系)(?:老师|班主任|顾问))", text
    ))


def refuses_promotions(clauses: set[str]) -> bool:
    # 仅接受明确拒收的指令，咨询办理方式、转述和询问条件不能修改授权。
    return any(re.fullmatch(
        r"(?:我|请)?(?:不想|不愿|不要|不需要|不用|别|拒绝)(?:再)?"
        r"(?:收到|接收|给我发|给我推送|向我推送)?(?:任何|这些|此类|相关)?"
        r"(?:课程推荐|升学推荐|课程推广|升学推广|营销信息|营销消息|营销联系)(?:了|啦)?", c
    ) for c in clauses)


def urgent(text):
    return bool(re.search(r"急救|紧急求助|紧急电话|救护车|生命危险|遇到危险|救命|emergency|ambulance", text, re.I))


def personal_clauses(text):
    for clause in re.split(r"[。！？，,；;!?]|但是|不过|可我|但我", text):
        if re.search(r"(同学|朋友|舍友|室友|同事|家人|他|她)(说|问|想|要|在|让我|打算|告诉我|发消息说|表示)|有人说|转述|假如|假设", clause):
            continue
        yield clause


def business_request(text, keywords):
    for clause in personal_clauses(text):
        if not any(word in clause for word in keywords):
            continue
        if re.search(r"流程|如何|政策|多久|条件|咨询|了解|规则|怎么|会不会|可以吗|能否|可否|如果|假如|是否|是什么意思|能.*吗", clause):
            continue
        if re.search(r"不想(?:要)?退|不要退|不退|不申请|不是|不需要|没有|不用|没打算|取消退|先不要|不打算|并未|不会退|不考虑", clause):
            continue
        if re.search(r"我要|我想|我决定|确定|申请|办理|打算|请帮|想退|要求|不想学了|不读了|不学了|交不起|家里|破产|家庭变故|负债|还不上|断了收入", clause):
            return True
    return False


# 只去掉设备作主语的故障片段，保留同一句中学生本人的表达。
DEVICE_CRASH = re.compile(
    r"(?:设备|电脑|笔记本|手机|平板|软件|应用(?:程序)?|程序|浏览器|网页|网站|系统|服务器|游戏|客户端|平台|app|word|excel|ppt)"
    r"\s*(?:又|也|还是|突然|直接|总是|一直|刚刚?|老是|频繁|反复|已经|快要?|彻底|再次|就|都|出现了?){0,4}\s*崩溃",
    re.I,
)


def risk_text(text):
    personal = "，".join(re.sub(r"(没有|不会|不打算|不想|并未|没想过|不是想)(自杀|自残|伤害自己|轻生)", "", item)
                        for item in personal_clauses(text))
    return DEVICE_CRASH.sub("，", personal)
