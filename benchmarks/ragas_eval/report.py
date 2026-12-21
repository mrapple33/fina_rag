"""生成 GitHub Markdown 和独立 HTML 评估报告。模型输出和文档一律按纯文本展示。"""

import argparse
import json
from html import escape
from pathlib import Path
from statistics import mean

from .prepare import key, pairs, read

METRICS = {
    "faithfulness": "忠实度",
    "answer_relevancy": "回答相关性",
    "context_precision": "上下文精确率",
    "context_recall": "上下文召回率",
    "answer_correctness": "回答正确性",
}


def averages(rows, groups):
    for group in groups:
        items = [score for s, _, score in rows if group in (s["domain"], s["type"], "全部")]
        yield group, len(items), [f"{mean(score[k] for score in items):.4f}" for k in METRICS]


def table(rows, groups):
    heading = "".join(
        f"<th>{label}<small>{'Answer Correctness' if k == 'answer_correctness' else k}</small></th>"
        for k, label in METRICS.items()
    )
    lines = []
    for group, count, values in averages(rows, groups):
        cells = "".join(f"<td>{value}</td>" for value in values)
        lines.append(f"<tr><td>{escape(group)}</td><td>{count}</td>{cells}</tr>")
    return (
        f'<div class="scroll"><table><thead><tr><th>分组</th><th>题数</th>{heading}</tr></thead>'
        f"<tbody>{''.join(lines)}</tbody></table></div>"
    )


def evidence(s, j, *, markdown=False):
    def block(text):
        # GitHub 的 Markdown 解析器会在空行处结束 HTML 块。
        if markdown:
            return "<p>" + escape(text).replace("\n", "<br>") + "</p>"
        return f"<pre>{escape(text)}</pre>"

    blocks = []
    for i, (text, cite, used) in enumerate(
        zip(s["context"], s["citations"], j["context_useful"], strict=True), 1
    ):
        source = "知识库" if cite["source"] == "local" else "网页"
        tag = "相关" if used else "未直接支持参考答案"
        blocks.append(
            f"<h4>#{i} · {source} · {tag} · 原始重排分 {cite['score']:.4f}</h4>{block(text)}"
        )
    notes = []
    for claim in j["reference"] + j["additional"]:
        label = (
            "补充或偏差 FP"
            if "matched" not in claim
            else ("命中 TP" if claim["matched"] else "缺失 FN")
        )
        evidence = " ".join(f"[{n}]" for n in claim["support"]) or "无充分支持"
        notes.append(f"<li>{label} · {escape(claim['claim'])} <b>{evidence}</b></li>")
    reversals = "".join(f"<li>{escape(q)}</li>" for q in j["reverse_questions"])
    return f"""<details><summary>标准答案 ground_truth　/　模型原答 answer</summary>
        <h4>ground_truth</h4>{block(s["ground_truth"])}
        <h4>answer</h4>{block(s["answer"])}
      </details>
      <details><summary>实际生成上下文 context　·　{len(blocks)} 段</summary>
        {"".join(blocks)}</details>
      <details><summary>逐项判定与反向问题</summary>
        <h4>事实匹配与支持片段编号</h4><ul>{"".join(notes)}</ul>
        <h4>从回答反推的三个问题</h4><ol>{reversals}</ol>
      </details>"""


def item(s, j, score):
    code = escape(s["id"])
    vals = "".join(f"<div><small>{v}</small>{score[k]:.4f}</div>" for k, v in METRICS.items())
    missed = any(not c["matched"] for c in j["reference"])
    return f"""
    <article id="{code}" data-domain="{escape(s["domain"])}" data-miss="{int(missed)}"
        data-score="{score["answer_correctness"]}">
      <header>{code}　{escape(s["domain"])} / {escape(s["type"])}　·　question</header>
      <h3>{escape(s["question"])}</h3>
      <div class="vals">{vals}</div>
      <p class="note">{escape(j["note"])}</p>
      {evidence(s, j)}
    </article>"""


def markdown_report(meta, rows, groups):
    cfg = meta["config"]
    labels = " | ".join(METRICS.values())
    separator = "| --- | --- |" + " ---: |" * len(METRICS)
    lines = [
        f"# 金融知识库评估 · {meta['started'][:10]}",
        "",
        f"共 {len(rows)} 题，按题等权平均。生成模型 `{cfg['llm']}`，"
        f"重排模型 `{cfg['rerank']['model']}`。本轮由出题的 Codex 助手裁判，未做盲评。",
        "",
        "[评估方法与指标说明](../../ragas_eval/README.md) · [运行配置](run.json) · "
        "[HTML 版（下载后可筛选和排序）](report.html)",
        "",
        "## 总体、领域与题型均分",
        "",
        f"| 分组 | 题数 | {labels} |",
        separator,
    ]
    for group, count, values in averages(rows, groups):
        lines.append(f"| {group} | {count} | {' | '.join(values)} |")
    lines.append("\n## 逐题得分\n\n点击题号查看问题、回答、检索原文和判定依据。\n")
    lines.extend([f"| 题号 | 题型 | {labels} |", separator])
    for s, _, score in rows:
        code = s["id"]
        values = " | ".join(f"{score[k]:.4f}" for k in METRICS)
        lines.append(f"| [{code}](#{code.lower()}) | {s['type']} | {values} |")
    for s, j, _ in rows:
        lines.append(
            f"\n### {s['id']}\n\n"
            f"<p><strong>{s['domain']} · {s['type']}</strong>　{escape(s['question'])}</p>\n"
            f"<p>裁判评语：{escape(j['note'])}</p>\n\n"
            f"{evidence(s, j, markdown=True)}\n\n[返回逐题得分](#逐题得分)"
        )
    return "\n".join(lines) + "\n"


def render(run):
    meta = json.loads((run / "run.json").read_text(encoding="utf-8"))
    cfg = meta["config"]
    rows = []
    for (sample, judge), score in zip(pairs(run), read(run / "scores.jsonl"), strict=True):
        if (
            score["id"] != sample["id"]
            or score["sample_sha256"] != judge["sample_sha256"]
            or score["judge_sha256"] != key(json.dumps(judge, sort_keys=True))
        ):
            raise ValueError("分数与裁判记录不匹配")
        rows.append((sample, judge, score))
    domains = list(dict.fromkeys(s["domain"] for s, _, _ in rows))
    kinds = list(dict.fromkeys(s["type"] for s, _, _ in rows))
    cites = [c for s, _, _ in rows for c in s["citations"]]
    web = sum(c["source"] == "web" for c in cites)
    first = sum(s["citations"][0]["source"] == "local" for s, _, _ in rows)
    primary = sum(any(c.get("primary") for c in s["citations"]) for s, _, _ in rows)
    degraded = sum(bool(s["errors"]) for s, _, _ in rows)
    missing = [s["id"] for s, _, r in rows if r["context_recall"] < 1]
    unsupported = [s["id"] for s, _, r in rows if r["faithfulness"] < 1]
    gaps = [s["id"] for s, j, _ in rows if any(not c["matched"] for c in j["reference"])]

    def links(ids):
        return "、".join(f'<a href="#{escape(i)}">{escape(i)}</a>' for i in ids) or "无"

    def options(values):
        return "".join(f"<option>{escape(v)}</option>" for v in values)

    size = len(rows)
    summary = f"""
    <div class="hero"><small>FINA　 /　 RAGAS 0.4.4　 /　{escape(meta["started"][:10])}</small>
    <h1>金融知识库评估</h1>
    <p>{size} 道独立问答　·　{escape(cfg["llm"])}　·　{escape(cfg["rerank"]["model"])}
    <br>BGE-M3　/　{escape(cfg["device"])}　·　联网检索{"开启" if cfg["web"] else "关闭"}
    　·　分支降级 {degraded} 题　·　裁判 Codex</p></div>
    <h2>各领域表现</h2>
    {table(rows, ["全部", *domains])}
    <details class="kinds"><summary>按题型查看均值</summary>{table(rows, kinds)}</details>
    <h2>优先复核</h2>
    <section>
      <p>上下文未覆盖全部标准要点的题目为 {links(missing)}。回答遗漏标准要点的题目为
      {links(gaps)}。出现未获充分支持主张的题目为 {links(unsupported)}。</p>
      <p>首条材料来自知识库的有 <b>{first}/{size}</b> 题，标记知识库主要依据的有
      <b>{primary}/{size}</b> 题。共 {len(cites)} 段，其中知识库 {len(cites) - web} 段，
      网页 {web} 段（{web / len(cites):.1%}）。精确率衡量相关片段是否排在前面，
      重复的相关材料也可能得高分。</p>
      <p>建议先检查缺失事实所在的定义、附则及跨文件条款，再比较关闭联网后的结果。单次评估不证明调权带来的收益。</p>
    </section>
    <details class="kinds"><summary>评估口径与运行参数</summary>
      <p>复用生产检索图，使用空历史，跳过会话读写。只向应用传入问题。
      各指标是逐题等权平均，按四位小数显示。题集只覆盖可回答问题。
      原文与裁判记录保留本次语料版本，不代表当前法规核验。</p>
      <p>由同一 Codex 助手编写题集并裁判，知晓题目与参考答案，未做盲评。
      下列评分由 RAGAS 官方指标读取逐题判定后计算。</p>
      <ul>
        <li>忠实度衡量回答事实中有上下文支持的比例，允许基于题设作直接推导。</li>
        <li>回答相关性取三个反向问题与原问题的 BGE-M3 余弦相似度均值。</li>
        <li>上下文精确率取相关片段所在名次的累计精确率均值，依据为能否支持参考答案要点。</li>
        <li>上下文召回率为有检索依据的参考事实占比。片段编号列示代表性支持，允许同一事实有其他依据。</li>
        <li>回答正确性由 75% 事实 F1 和 25% 回答与标准答案的语义相似度组成。
        判定合并同义重复，独立新增且未被标准答案涵盖的事实计作 FP，
        即使能从上下文得到支持。FP 不等于幻觉。</li>
      </ul>
      <pre>{escape(json.dumps(cfg, ensure_ascii=False, indent=2))}</pre>
    </details>
    <h2>逐题证据</h2>
    <nav><select id="domain" aria-label="领域"><option value="">全部领域</option>
    {options(domains)}</select><label><input id="miss" type="checkbox">只看遗漏要点</label>
    <label><input id="order" type="checkbox">正确性从低到高</label>
    <button id="expand">展开全部证据</button><span id="count">{size} 题</span></nav>
    """
    template = Path(__file__).with_name("template.html").read_text(encoding="utf-8")
    page = summary + "<main>" + "".join(item(*row) for row in rows) + "</main>"
    (run / "report.html").write_text(template.replace("<!-- report -->", page), encoding="utf-8")
    markdown = markdown_report(meta, rows, ["全部", *domains, *kinds])
    (run / "report.md").write_text(markdown, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    render(parser.parse_args().run)
