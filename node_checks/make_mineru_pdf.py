"""使用本地 ReportLab 生成单页虚构样本，无需联网。"""

import os
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas


def main():
    path = Path(__file__).parent / "data" / "mineru_demo.pdf"
    font = Path(os.environ["WINDIR"]) / "Fonts" / "msyh.ttc"
    pdfmetrics.registerFont(TTFont("YaHei", str(font)))
    pdf = Canvas(str(path), pagesize=A4, invariant=True)
    pdf.setTitle("云帆银行定期存款说明（虚构样本）")
    pdf.setFillColorRGB(0.06, 0.21, 0.34)
    pdf.setFont("YaHei", 23)
    pdf.drawString(48, 754, "云帆银行定期存款说明")
    pdf.setFont("YaHei", 12)
    pdf.drawString(48, 718, "样本编号 YF7286　　本文仅供文档解析测试，所列数据均为虚构。")
    pdf.drawString(48, 668, "下表列出两种人民币定期存款方案，金额单位为元。")
    pdf.setFillColorRGB(0.88, 0.94, 0.98)
    pdf.rect(48, 590, 498, 40, fill=1, stroke=0)
    pdf.setStrokeColorRGB(0.35, 0.48, 0.59)
    pdf.grid([48, 214, 380, 546], [510, 550, 590, 630])
    pdf.setFillColorRGB(0.06, 0.21, 0.34)
    rows = [
        ("方案名称", "起存金额（元）", "存款期限"),
        ("晨帆计划", "3700", "18 个月"),
        ("远帆计划", "8600", "24 个月"),
    ]
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            pdf.drawCentredString(131 + j * 166, 605 - i * 40, value)
    pdf.drawString(48, 468, "两种方案均在到期时一次性还本付息，不自动续存。")
    pdf.save()


if __name__ == "__main__":
    main()
