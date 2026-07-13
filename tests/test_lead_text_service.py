from app.services.lead_text_service import (
    get_text_stats,
    find_keywords,
    need_professional_follow_up,
    get_non_empty_line_count,
)

from app.core.config import (
    KEYWORDS,
    PROFESSIONAL_KEYWORDS,
)


def test_get_text_stats():
    text = "第一行\n第二行"
    char_count, line_count = get_text_stats(text)
    assert char_count == 7
    assert line_count == 2


def test_find_keywords():
    text = "你好，我是看了你们那篇程序员久坐脖子酸的笔记来的。我平时一天坐电脑前八九个小时，最近脖子后面总是酸，下午会更明显，睡一觉也不太缓解。想先了解一下这种情况一般要从哪里注意？"
    matched_keywords = find_keywords(text, KEYWORDS)
    assert matched_keywords == ['久坐', '脖子酸']


def test_need_professional_follow_up_false():
    text = "你好，我是看了你们那篇程序员久坐脖子酸的笔记来的。我平时一天坐电脑前八九个小时，最近脖子后面总是酸，下午会更明显，睡一觉也不太缓解。想先了解一下这种情况一般要从哪里注意？"
    need_follow_up = need_professional_follow_up(text, PROFESSIONAL_KEYWORDS)
    assert need_follow_up is False


def test_need_professional_follow_up_true():
    text = "你好，我妈妈今年50多岁，最近说有时候脖子不舒服，还偶尔手麻、头晕。之前好像拍过片，但报告现在不在我身边。想问下这种情况是不是再找医生看看？"
    need_follow_up = need_professional_follow_up(text, PROFESSIONAL_KEYWORDS)
    assert need_follow_up is True


def test_get_non_empty_line_count_lines():
    text = "第一行\n第二行\n"
    non_empty_line_count = get_non_empty_line_count(text)
    assert non_empty_line_count == 2


def test_get_non_empty_line_count_ignores_blank_lines():
    text = "第一行\n第二行\n  \n第三行\n\n   \n第四行"
    non_empty_line_count = get_non_empty_line_count(text)
    assert non_empty_line_count == 4
