"""导入流程状态定义。"""

from __future__ import annotations

from typing import Any, TypedDict

from api.services.markdown import SectionLink


class IngestState(TypedDict, total=False):
    # 任务标识
    task_id: str
    doc_id: str
    # 仅记录本次任务新建的对象，失败时据此清理
    image_keys: list[str]
    # 上传文件信息
    file_name: str
    file_ext: str
    # 路由层接到的上传临时文件，save_file 节点负责把它落到暂存目录
    temp_path: str
    raw_path: str
    # MinerU 转换产出的 md（上传本身就是 md 时与 raw_path 相同）
    md_path: str
    # 回填图片摘要与表格摘要后的新 md，后续节点都以它为准
    enriched_md_path: str
    # 领域：banking / securities / insurance / other
    domain: str
    # 切块结果
    chunks: list[dict[str, Any]]
    # 入库条数
    stored_count: int
    section_links: list[SectionLink]
    graph_error: str
    graph_count: int
    # 流程失败原因（领域不符等）
    error: str
