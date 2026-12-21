"""仅验证切块，输入为虚构的 Markdown 和条文。"""

import pytest

from api.core.config import settings
from api.services.markdown import chunk_markdown


@pytest.fixture(autouse=True)
def limits(monkeypatch):
    monkeypatch.setattr(settings.chunk, "min_size", 20)
    monkeypatch.setattr(settings.chunk, "max_size", 60)
    monkeypatch.setattr(settings.chunk, "overlap", 5)


def test_siblings_retain_headings_and_order():
    chunks = chunk_markdown("# 存款\n## 期限\n三个月。\n## 利率\n按挂牌利率。", "样例")
    (row,) = chunks
    assert row["parent_title"] == "存款"
    assert row["title"] == "期限、利率"
    assert row["content"] == row["vector_text"] == "## 期限\n三个月。\n\n## 利率\n按挂牌利率。"


def test_short_tail_merges_back_without_combining_normal_sections():
    text = "# 产品\n## 甲\n" + "甲" * 20 + "\n## 乙\n" + "乙" * 20 + "\n## 丙\n备注"
    rows = chunk_markdown(text, "样例")
    assert [r["title"] for r in rows] == ["甲", "乙、丙"]
    assert rows[-1]["content"].endswith("## 丙\n备注")


def test_combined_headings_count_towards_limit():
    rows = chunk_markdown("# 甲\n短文\n# 乙\n" + "长" * 54, "样例")
    assert [r["title"] for r in rows] == ["甲", "乙"]


def test_parent_identity_and_media_are_boundaries():
    rows = chunk_markdown(
        "# 银行\n## 甲\n一\n# 银行\n## 乙\n二\n\n"
        "> 表格摘要：金额\n\n|产品|金额|\n|---|---|\n|甲|100|\n\n"
        "## 丙\n三\n\n![图](s3://demo/1)\n> 图片摘要：图示\n\n## 丁\n四",
        "样例",
    )
    assert [r["title"] for r in rows] == ["甲", "乙", "乙", "丙", "丙", "丁"]
    assert [r["vector_text"] for r in rows] == ["一", "二", "金额", "三", "图示", "四"]


def test_plain_chapters_articles_and_references():
    rows = chunk_markdown(
        "# 细则\n公告第一章 总 则\n\n第一条 适用。\n第二条 参照第一条。\n"
        "## 第二章 支取\n第三条 参照第三章 内容。\n"
        "第三章 附则\n第四条 生效。\n第五条 公告。",
        "样例",
    )
    assert [r["parent_title"] for r in rows] == ["", "第一章 总 则", "第二章 支取", "第三章 附则"]
    assert [r["title"] for r in rows] == ["细则", "第一条、第二条", "第三条", "第四条、第五条"]
    assert rows[0]["content"] == "公告"
    assert rows[1]["content"] == "第一条 适用。\n\n第二条 参照第一条。"
    assert "参照第三章 内容。" in rows[2]["content"]


def test_code_and_references_do_not_become_headings():
    body = "依据第一章 总则\n第一条规定如下。\n\n```md\n# 样例\n第二章 测试\n第三条 示例\n```"
    (row,) = chunk_markdown(body, "样例")
    assert row["title"] == "样例" and row["content"] == body


def test_mixed_article_formats_are_siblings():
    rows = chunk_markdown(
        "## 第三章 利息\n### 第七条 计息。\n第八条 结息。\n### 第九条\n按月支付。", "样例"
    )
    (row,) = rows
    assert row["parent_title"] == "第三章 利息"
    assert row["title"] == "第七条、第八条、第九条"
    assert row["content"] == "第七条 计息。\n\n第八条 结息。\n\n第九条\n按月支付。"


def test_large_article_keeps_context_and_only_overlaps_with_itself():
    body = "第一条 " + "甲" * 28 + "\n\n" + "乙" * 24 + "。" + "丙" * 45
    rows = chunk_markdown("# 第一章 总则\n" + body + "\n第二条 例外。", "样例")
    pieces = [r["content"] for r in rows[:-1]]
    assert len(pieces) > 1 and all(20 <= len(p) <= 60 for p in pieces)
    assert pieces[0] == body.split("\n\n")[0]
    assert all(r["title"] == "第一条" and r["parent_title"] == "第一章 总则" for r in rows[:-1])
    assert rows[-1]["content"] == "第二条 例外。"
    assert pieces[0] + "".join(p[5:] for p in pieces[1:]) == body.replace("\n\n", "")


def test_small_tail_is_rebalanced_and_overlap_is_exact():
    body = "0123456789" * 6 + "尾"
    rows = chunk_markdown(body, "样例")
    assert [r["content"] for r in rows] == [body[:46], body[41:]]


def test_decimal_point_is_not_a_sentence_separator():
    body = "甲" * 25 + " 利率为2.75%" + "乙" * 50
    rows = chunk_markdown(body, "样例")
    assert rows[0]["content"] == "甲" * 25
    assert "2.75%" in rows[1]["content"]
