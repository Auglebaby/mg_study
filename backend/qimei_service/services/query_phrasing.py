"""仅识别完整的学生查询短句。不要用去前缀后的文字执行写入或替换聊天原文。"""
import re

_LEAD = re.compile(
    r"^(?:麻烦|请问|请)?(?:你)?(?:我想|我要|我能|我可以)?(?:帮我|给我|替我)?"
    r"(?:查看|查询|查一查|查一下|查下|查查|看看|看一看|看一下|看下|浏览|搜索|列出|显示|查|看)"
    r"(?:一下|下)?"
)
_WHAT = re.compile(r"^(?:我)?(?:还有哪些|还有什么|有哪些|有什么|有没有|有啥)")
_END = re.compile(r"(?:还有哪些|有哪些|有什么|有没有|是什么|怎么样|有吗|吗|呢|吧|呀|啊)$")


def without_lead(text):
    """保留表达式内部空格，避免把两段数字拼接起来。"""
    return _LEAD.sub("", text.strip())


def subject(text):
    raw = re.sub(r"\s+", "", text or "").strip("。！？?!，,~～")
    return _END.sub("", _WHAT.sub("", _LEAD.sub("", raw)))


def explicit(text):
    return bool(_LEAD.match(text.strip()) or _WHAT.match(text.strip()))


def reminder_day(text):
    key = subject(text).removeprefix("我的")
    match = re.fullmatch(r"(今天|明天|后天)(?:的|有哪些|有什么|有什么要做的)?(?:自定义)?(?:提醒|闹钟)(?:列表|记录)?", key)
    return match[1] if match else None


def project_topic(text):
    """仅目录浏览；个性化推荐、报名、申请进度等仍由对应流程处理。"""
    if not explicit(text) and not re.search("项目(?:有哪些|列表|清单)", text):
        return None
    match = re.fullmatch(
        r"(?:最近|全部|所有|目前|公开|官网|在招)?(?:的)?"
        r"(德国|新加坡|英国|美国|澳大利亚|加拿大|法国|日本|韩国|马来西亚|中国香港|双元制|国际本科|学历提升|专升本)?"
        r"的?(?:留学|课程|招生)?项目(?:列表|清单|目录)?", subject(text)
    )
    return (match[1] or "") if match else None


def record_list(text):
    if reminder_day(text):
        return "reminders"
    key = subject(text)
    if re.fullmatch(r"(?:我的?|我设置的|已设置的?)?(?:自定义|考试|个人)?(?:提醒|闹钟)(?:事项|记录|列表|清单|安排)?", key):
        if explicit(text) or "我的" in key or key.endswith(("列表", "记录", "清单")) or "哪些" in text or "设置的" in text or "有什么" in text:
            return "reminders"
    if re.fullmatch(r"(?:我的?|已)?(?:报考|报名|申请|报)(?:过|了)?的考试", key):
        return "exams"
    if re.fullmatch(
        r"(?:我的?|已)?(?:雅思|托福|德福|IELTS|TOEFL|TestDaF)?(?:考试|考务)?"
        r"(?:报考|报名|申请|报考申请|报名申请)(?:记录|登记|列表|状态|情况|进度|结果|清单|成功了?)?", key, re.I
    ) and re.search(r"报考|考试报名|考试申请|考务申请|(?:雅思|托福|德福|IELTS|TOEFL|TestDaF)报名", key, re.I):
        if explicit(text) or key == "我的报考" or "成功" in key or key.endswith(("记录", "列表", "状态", "情况", "进度", "结果", "清单")):
            return "exams"
    return None


def support_query(text):
    if explicit(text) and subject(text) in ("人工客服", "人工服务", "转人工", "转接人工", "人工转接", "求助"):
        return True
    return bool(re.fullmatch(
        r"(?:我的?)?(?:上次|之前|最近|刚才|刚刚)?(?:申请)?的?"
        r"(?:求助|人工求助|转接|转人工|人工转接|转接人工|人工客服|人工服务|人工请求)"
        r"(?:的)?(?:请求|申请|处理|跟进|处理的|服务)?(?:的)?"
        r"(?:进度|进展|状态|结果|情况|记录|回执|到哪了|到哪一步了|有人接单|有人处理|送达了|接单了|有人接了|有回复|怎么样了|了|有消息了|处理了吗|处理了)",
        subject(text)
    ))


def refund_status(text):
    return bool(re.fullmatch(
        r"(?:我的?|上次的?|之前的?)?(?:退款|退费)(?:的)?(?:申请|咨询|转接|处理|跟进)?(?:的)?"
        r"(?:进度|进展|状态|记录|处理情况|到哪了|谁在跟进)", subject(text)
    ))


def memory_list(text):
    # “你记住了什么”与“你记住我喜欢简短回答”共享前缀，整句问法只允许读取。
    question = re.fullmatch(
        r"(?:请问)?(?:你)?(?:还|都|已经|现在|之前|刚才|到底){0,3}记住"
        r"(?:了?(?:我|关于我)?的?(?:些?什么|哪些|啥)(?:关于我的?)?"
        r"(信息|内容|事情|事|记忆|偏好|目标|计划|习惯)?(?:呢|呀|吗|啊)?"
        r"|(?:我的(偏好|目标|计划|习惯))?了?(?:吗|没|没有))[。？?！!]*",
        re.sub(r"\s+", "", text or ""),
    )
    if question:
        topic = question[1] or question[2]
        return {"偏好": "preference", "习惯": "preference", "目标": "goal", "计划": "goal"}.get(topic, "all")
    key = subject(text)
    if not explicit(text) and not key.startswith("我的"):
        return None
    return {"记忆": "all", "长期记忆": "all", "记忆列表": "all", "偏好": "preference",
            "学习偏好": "preference", "目标": "goal", "申请目标": "goal"}.get(key.removeprefix("我的"))


def forum_keyword(text, country):
    """地点与话题分开筛选。只处理简单浏览请求，不把发帖指令当关键词。"""
    key = subject(text)
    if not re.search("帖子|留学圈|同学社区|贴吧", key):
        return None
    for word in ("留学圈", "同学社区", "帖子", "贴吧", "推荐", "关于", "相关", "最新", "最近", "公开", "热门"):
        key = key.replace(word, "")
    if country:
        key = key.replace(country, "")
    key = _WHAT.sub("", key.strip("的里"))
    if key in ("同学", "同学们", "大家", "其他同学", "所有", "全部"):
        return None
    return key if re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9]{2,18}", key) else None


def list_exam_dates(text):
    return bool(explicit(text) or re.search(r"考试(?:时间表|列表|安排)|有哪些考试|有什么考试", text))


# 只提供已存在的本人页面，不在聊天里拼接档案、私信或通知正文。
_PAGES = {
    "overview": ("我的待办|待办|待办事项|今日待办|待办列表|站内通知|我的通知|通知|通知列表|我的消息|消息通知|我的服务团队|服务团队",
                 "请打开学生概览，查看「我的待办」「站内通知」或「我的服务团队」。"),
    "applications": ("我的档案|个人档案|我的个人档案|我的申请档案|申请档案|申请院校|我的申请院校|我的任务|我的材料|已提交的材料|我的项目",
                     "请打开「申请与文书」，按需查看个人档案、申请院校、任务和材料。"),
    "forum": ("我的帖子|我发的帖子|自己发的帖子|我发布的帖子|我的留学圈帖子|我的私信|私信",
              "请打开「留学圈」，勾选「只看我的」筛选本人帖子，或进入私信。"),
}


def portal_page(text):
    key = subject(text)
    for page, (titles, hint) in _PAGES.items():
        if key in titles.split("|") and (explicit(text) or key.startswith("我")):
            return page, hint
    return None


def exam_schedule(text):
    return bool(re.search(
        r"(?:考试|考务|雅思|托福|德福).{0,6}(?:报名|报考).{0,4}(?:时间|日期|截止|几号|哪天|什么时候)"
        r"|(?:什么时候|几号|哪天).{0,6}(?:报名|报考).{0,6}(?:考试|雅思|托福|德福)", text
    ))


def account_intent(text):
    """只读入口优先于相似的人工转接、报考或档案更新。"""
    key = subject(text)
    if support_query(text):
        return "support_status"
    if project_topic(text) is not None:
        return "project_query"
    if portal_page(text):
        return "portal_query"
    if record_list(text) or exam_schedule(text):
        return "academic_query"
    if re.fullmatch(r"(?:我的)?(?:费用明细|费用清单|缴费明细|付费记录|支付记录|缴费情况|服务合同|合同列表|合同记录|账单明细)", key):
        return "fees_query"
    if key in ("我的费用", "我的合同", "我的账单") or (explicit(text) and key in ("费用", "合同", "透明收费")):
        return "fees_query"
    if key in ("我的申请", "我的院校申请", "我的申请列表", "申请列表", "我的签证") or (explicit(text) and key in ("申请", "院校申请")):
        return "progress_query"
    if key in ("我的顾问", "顾问", "主顾问", "申请负责人", "我的申请负责人", "我的主顾问") and explicit(text):
        return "consultant_query"
    if key in ("同学邀请", "我的邀请", "我的邀请记录"):
        return "referral"
    if memory_list(text):
        return "memory_recall"
    return None
