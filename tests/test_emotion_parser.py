"""StreamParser 单元测试：跨 chunk 标签、未知括号、中文分句与 flush。"""

from backend.brain.emotion import StreamParser


def test_split_tag_across_chunks():
    parser = StreamParser()
    events = []
    for chunk in ["[ha", "pp", "y]太", "棒啦！", "明天见。"]:
        events.extend(parser.feed(chunk))
    events.extend(parser.flush())

    emotions = [e["emotion"] for e in events if e["type"] == "emotion"]
    full_text = "".join(e["text"] for e in events if e["type"] == "text_delta")
    sentences = [e["text"] for e in events if e["type"] == "sentence"]

    assert emotions == ["happy"]
    assert full_text == "太棒啦！明天见。"
    assert "[happy]" not in full_text
    assert sentences == ["太棒啦！", "明天见。"]


def test_unknown_brackets_preserved():
    parser = StreamParser()
    events = parser.feed("这是[示例]和[unkno") + parser.feed("wn]文本。")
    events.extend(parser.flush())

    emotions = [e for e in events if e["type"] == "emotion"]
    full_text = "".join(e["text"] for e in events if e["type"] == "text_delta")

    assert emotions == []
    assert full_text == "这是[示例]和[unknown]文本。"


def test_soft_punctuation_splits_long_clause():
    parser = StreamParser()
    text = "真是拿你没办法呀都凌晨一点半啦，快把代码保存好去睡觉吧"
    events = parser.feed(text) + parser.flush()
    sentences = [e["text"] for e in events if e["type"] == "sentence"]

    assert len(sentences) == 2
    assert sentences[0].endswith("，")
    assert sentences[1] == "快把代码保存好去睡觉吧"


def test_flush_incomplete_tag_does_not_drop_text():
    parser = StreamParser()
    events = parser.feed("你好 [unclosed") + parser.flush()
    full_text = "".join(e["text"] for e in events if e["type"] == "text_delta")
    assert full_text == "你好 [unclosed"
