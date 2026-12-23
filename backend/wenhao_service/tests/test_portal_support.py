"""官网接入、访客问答和接待退化用例。"""

import pytest
from wenhao_service.assistant.knowledge import compatible
from wenhao_service.assistant.reception import requests_agent
from wenhao_service.quality_codex.schemas import Settings
from wenhao_service.quality_codex.service import detect
from wenhao_service.services.notifications import mask


@pytest.mark.parametrize(
    "text",
    [
        "别转人工，我只想自己看",
        "先别联系顾问",
        "投诉流程是什么？",
        "人工客服的工作时间是几点？",
        "如果有问题再转人工，现在不用",
        "我只是问问投诉渠道",
        "人工客服在哪里？",
        "暂时不要转人工",
        "如何转人工？",
        "转人工要收费吗？",
        "你们有人工客服吗？",
        "先不用真人，我自己看看",
    ],
)
def test_no_transfer(text):
    assert not requests_agent(text)


@pytest.mark.parametrize(
    "text",
    [
        "我想找真人聊聊",
        "麻烦接一下真人客服",
        "我需要人工帮助",
        "请转人工",
        "请帮我转接人工客服",
        "请帮我转人工，谢谢",
    ],
)
def test_transfer(text):
    assert requests_agent(text)


@pytest.mark.parametrize(
    "text",
    [
        "绝对保录",
        "保证获签",
        "包签，拒签全额退款",
        "包就业，百分百就业",
        "我保证7天全额退款",
        "保证录取",
        "保证下签",
        "不能保证录取，但我保证获签",
    ],
)
def test_block(text):
    assert detect(text, "reply", Settings(reviewer=1))[0] == "high"


@pytest.mark.parametrize(
    "text",
    [
        "不能保证百分百录取",
        "我们不能保证签证100%通过",
        "不能私下给你最低价",
        "不保证录取",
    ],
)
def test_allowed(text):
    assert not detect(text, "reply", Settings(reviewer=1))[0]


@pytest.mark.parametrize(
    "text",
    [
        "13800000000",
        "138 0000 0000",
        "138-0000-0000",
        "+8613800000000",
        "１３８００００００００",
    ],
)
def test_mask(text):
    assert "****" in mask(text)
    assert mask("订单2026122113800000000") == "订单2026122113800000000"


@pytest.mark.parametrize(
    "question,source",
    [
        ("新加坡退款流程", "新加坡报名流程"),
        ("英国公立大学", "德国公立大学"),
        ("德国项目的劣势", "德国项目的优势"),
        ("德国签证材料", "德国续签材料"),
    ],
)
def test_wrong_document(question, source):
    assert not compatible(question, source)
