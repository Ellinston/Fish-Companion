"""Local prosody for a single utterance. No Qt, network or conversation state."""
from dataclasses import dataclass
import re

SAMPLES = {
    "日常": "你回来啦，今天过得怎么样？",
    "开心": "太好了，折腾了这么久，终于成功了。",
    "安慰": "没关系，你已经很努力了，先休息一下吧。",
    "好奇": "真的吗，后来呢？我有点好奇。",
}


@dataclass(frozen=True)
class Delivery:
    text: str
    rate: float


_CARE = re.compile(r"辛苦了|难过|伤心|不开心|沮丧|焦虑|难受|失眠|失落|害怕|崩溃|撑不住|好累|很累|太累|有点累|累了|别急|别怕|抱抱|先休息|心疼|慢慢来|我陪你")
_EXPLAIN = re.compile(r"首先|其次|第一步|第二步|具体步骤|原理是|原因是|注意事项|关键在于|分为以下")
_JOY = re.compile(r"太好了|太棒了|真棒|好耶|恭喜|好厉害|真厉害|加油|终于成功|成功啦|做到了|好开心|太开心|继续保持")
_CURIOUS = re.compile(r"真的吗|居然|没想到|竟然|好奇|后来呢|怎么做到的|怎么回事|[诶咦哇][？?！!]")
_PROTECTED = re.compile(r'[a-zA-Z\d\x60=+*/\\%<>“”「」《》"‘’]|[：:]\S')


def delivery(reply: str, question: str = "") -> Delivery:
    """Use the last turn only as a hint. Never include the question in speech."""
    if _CARE.search(reply) or _CARE.search(question[-240:]):
        mood, rate = "care", .94
    elif _EXPLAIN.search(reply):
        mood, rate = "explain", .98
    elif _JOY.search(reply) or re.search(r"终于成功|成功啦|好开心|太开心", question[-240:]):
        mood, rate = "joy", 1.05
    elif _CURIOUS.search(reply):
        mood, rate = "curious", 1.03
    else:
        return Delivery(reply, 1.0)

    if _PROTECTED.search(reply):
        return Delivery(reply, rate)
    text = reply
    if mood == "care":
        text = re.sub(r"^(没关系|辛苦了|别急|别怕|加油|抱抱|慢慢来)[，！]", r"\1……", text)
        text = re.sub(r"，(?=先休息|先睡|不用急|别担心|我陪你)", "。", text, count=1)
    elif mood == "joy":
        text = re.sub(r"^(太好了|太棒了|好耶|恭喜你|真棒|加油)[，。]", r"\1！", text)
        text = re.sub(r"，(?=终于)", "……", text, count=1)
        text = re.sub(r"。$", "！", text)
    elif mood == "curious":
        text = re.sub(r"^(真的吗|后来呢|咦|诶)[，。]", r"\1？", text)
        text = re.sub(r"([吗呢])。$", r"\1？", text)
    else:
        text = re.sub(r"，(?=然后|其次|最后|第二步|第三步|关键在于)", "。", text)
    return Delivery(text if len(text) <= 240 else reply, rate)
