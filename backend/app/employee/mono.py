"""Per-call addressee detection and extractive meeting notes. Never invokes tools."""

import re
import time
import unicodedata
from dataclasses import dataclass

_NAME = r"(?:mo[ \-]?no(?![a-z0-9_])|莫诺|莫諾|摩诺|莫挪)"
_PREFIX = re.compile(rf"^(?:(?:喂|嗨|嘿|你好|那个|hey|hi|hello)[,！!\s]*)?{_NAME}")
_SUFFIX = re.compile(rf"[,?!。!\s]+{_NAME}$")
_REQUEST = re.compile(
    r"^(?:请|麻烦|帮|给我|把|你|能否|可以|查|看下|看一下|搜|说说|总结|整理|分析|"
    r"记一下|提取|提醒|发给|翻译|算|找|记录|记下|记住|列出|生成|写|做|创建|打开|安排|发送|告诉|解释|回答|继续|停止|"
    r"please\b|can you\b|could you\b|check\b|find\b|summari[sz]e\b|tell me\b)"
)
_QUESTION = re.compile(
    r"多少|什么|怎么|如何|哪[个里天些位]|几[点号天]|谁|为何|为什么|何时|是否|"
    r"[吗呢么嘛]$|^(?:who|when|where|what|how|why|is|are|do|did)\b"
)
_MENTION = re.compile(
    r"^(?:的|说过|说了|刚才说|之前说|已经|被|有什么功能|好用|支持|怎么用|是(?:谁|什么)|"
    r"帮我查了|帮我做了|帮我查的|做的|说的|查的|was\b|said\b|has\b)|^(?:请)?(?:你)?(?:不用|不要|别|无需|算了)"
)
_LONG = re.compile(
    r"深入|详细|全面|调研|报告|方案|多[个份表]|跨表|批量|对比|分析|排查|趋势|"
    r"联网|全网|导出|生成|并且|然后|再帮|research|report|compare|analy[sz]e",
    re.I,
)


@dataclass(frozen=True)
class Turn:
    request: str = ""
    wake: bool = False


class MonoCall:
    def __init__(self):
        self.until = -1
        self.speaker = None

    def route(self, text, *, at=None, end=None, speaker=None):
        now = time.monotonic() if at is None else at
        follow = now <= self.until and speaker == self.speaker
        self.until = -1  # Only the very next stable utterance can continue a wake.
        line = unicodedata.normalize("NFKC", text).strip()
        lower = line.casefold().rstrip(" ,。.!?~")
        prefix, suffix = _PREFIX.match(lower), _SUFFIX.search(lower)
        if prefix:
            tail = lower[prefix.end() :]
            body = tail.lstrip(" ,:。!?~")
            if tail == body and re.match(r"^(?:会|是|能用|也|有多|刚才帮|能做什么)", body):
                return Turn()
            if body in {"", "在吗", "在不在", "你好", "听得到吗", "are you there"}:
                self.until, self.speaker = (end if end is not None else now) + 4, speaker
                return Turn(wake=True)
        elif suffix:
            body = lower[: suffix.start()]
            if re.search(r"(?:问|叫|找|喊|让|用|是|说|请|交给|关于|讨论)(?:一下|问)?$", body):
                return Turn()
        elif follow:
            body = lower
        else:
            return Turn()
        if not body or body in {"请", "帮", "帮我", "你", "能不能", "麻烦", "我想问"}:
            return Turn()
        if _MENTION.search(body) or re.match(r"^(?:他说|她说|大家|小[\u3400-\u9fff][, ])", body):
            return Turn()
        question = _QUESTION.search(body) or line.endswith("?")
        if not (_REQUEST.search(body) or question):
            return Turn()
        if (
            body.startswith("你")
            and not question
            and not re.match(
                r"^你(?:来|帮|给|把|看|说|查|搜|做|记|整理|总结|分析|回答|觉得|认为)", body
            )
        ):
            return Turn()
        start = lower.find(body, prefix.end() if prefix else 0)
        return Turn(line[start : start + len(body)])


def estimate_seconds(text, busy=False):
    if busy or len(text) > 70 or _LONG.search(text):
        return 25
    return 8 if re.search(r"查|搜|数据|check|find", text, re.I) else 4


# Each prediction is paired with a verbatim candidate, never a fabricated answer.
_TOPICS = (
    ("决定", r"决定|定了|敲定|确定|结论|通过|采用", "刚才定了什么？"),
    ("待办", r"负责|跟进|需要|待办|完成|交付|安排", "谁负责，接下来要做什么？"),
    ("时间", r"截止|上线|发布|周[一二三四五六日天]|明天|\d+[日号点月]", "什么时候交付或上线？"),
    ("数据", r"\d+(?![\d日号点月年])|增长|下降|收入|销量|预算", "刚才提到的数据是多少？"),
    ("风险", r"风险|阻塞|卡在|延期|困难|问题", "有哪些风险或阻塞？"),
)


def notes(text):
    cards = []
    for clause in re.split(r"[。！!；;\n]", text):
        clause = clause.strip()
        if not clause:
            continue
        if clause.endswith(("?", "？")) or _QUESTION.search(clause):
            cards.append({"topic": "待确认", "question": clause[:160], "draft": ""})
        else:
            for topic, pattern, question in _TOPICS:
                if re.search(pattern, clause):
                    cards.append({"topic": topic, "question": question, "draft": clause[:300]})
        if len(cards) >= 6:
            break
    return cards[:6]


def prepared_context(history, query):
    """Retrieve from visible history only, newest evidence first."""
    topics = {t for t, pattern, _ in _TOPICS if re.search(pattern, query)}
    for keyword, topic in (
        ("谁", "待办"),
        ("什么时候", "时间"),
        ("多少", "数据"),
        ("定了", "决定"),
        ("风险", "风险"),
    ):
        if keyword in query:
            topics.add(topic)

    def terms(text):
        text = re.sub(r"[\W_]+", "", text.casefold())
        return {text[i : i + 2] for i in range(len(text) - 1)}

    query_terms = terms(query)
    candidates = {}
    for item in reversed(history):
        if item["role"] != "participant" or item.get("withdrawn"):
            continue
        for card in item["metadata"].get("notes", []):
            draft = card["draft"]
            if not draft:
                continue
            similarity = len(query_terms & terms(card["question"] + draft))
            if card["topic"] in topics or similarity:
                score = similarity + int(card["topic"] in topics)
                if draft not in candidates or candidates[draft][0] < score:
                    candidates[draft] = (score, card["question"])
    ranked = sorted(candidates, key=lambda draft: -candidates[draft][0])
    return "\n".join(f"{candidates[d][1]} 候选原话：{d}" for d in ranked[:4])
