#!/usr/bin/env python3
"""在学员授权目录中保存、查询日语口语训练复盘记录，并支持零依赖导出标准 Excel (.xlsx)。"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
import zipfile
from datetime import date, datetime
from pathlib import Path
from xml.sax.saxutils import escape


编号格式 = re.compile(r"^[A-Za-z0-9._-]+$")
非法XML控制字符 = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

EXCEL表头 = [
    "训练日期",
    "训练编号",
    "话题",
    "口语卡点",
    "说得好的表达",
    "语法最小修正",
    "中式→日式升级",
    "逐题原回答与自然表达",
    "个人语料",
    "下次复习安排",
    "复习状态",
]

EXCEL列宽 = [13, 18, 22, 18, 30, 32, 36, 42, 42, 34, 12]


def 读取(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as file:
        value = json.load(file)
    if not isinstance(value, dict):
        raise ValueError("训练记录必须是 JSON 对象")
    return value


def 检查(record: dict) -> None:
    for field in ("训练编号", "训练时间", "话题编号", "逐题自然整理", "复习安排"):
        if field not in record:
            raise ValueError(f"缺少字段：{field}")
    if not isinstance(record["训练编号"], str) or not 编号格式.fullmatch(record["训练编号"]):
        raise ValueError("训练编号只能使用字母、数字、点、下划线和连字符")
    datetime.fromisoformat(record["训练时间"])
    if not isinstance(record["话题编号"], str) or not record["话题编号"]:
        raise ValueError("话题编号必须是非空文本")
    if not isinstance(record["逐题自然整理"], list) or not record["逐题自然整理"]:
        raise ValueError("逐题自然整理至少应包含一道已回答的问题")
    for item in record["逐题自然整理"]:
        if not isinstance(item, dict) or not all(item.get(k) for k in ("问题", "原回答", "自然表达")):
            raise ValueError("逐题自然整理需要问题、原回答和自然表达")
    if not isinstance(record["复习安排"], list):
        raise ValueError("复习安排必须是列表")
    for item in record["复习安排"]:
        if not isinstance(item, dict) or not item.get("日期") or not item.get("问题"):
            raise ValueError("每条复习安排需要日期和问题")
        date.fromisoformat(item["日期"])
    completed = record.get("已完成复习", [])
    if not isinstance(completed, list):
        raise ValueError("已完成复习必须是列表")
    for item in completed:
        if not isinstance(item, dict) or not all(item.get(k) for k in ("原训练编号", "日期", "问题")):
            raise ValueError("已完成复习需要原训练编号、日期和问题")
    for list_field in ("口语卡点", "说得好的表达", "语法最小修正", "中式转日式升级"):
        if list_field in record and not isinstance(record[list_field], list):
            raise ValueError(f"{list_field}必须是列表")


def 记录列表(data_dir: Path, reverse: bool = True) -> list[dict]:
    sessions_dir = data_dir / "sessions"
    if not sessions_dir.exists():
        return []
    result = []
    for path in sessions_dir.glob("*.json"):
        record = 读取(path)
        检查(record)
        result.append(record)
    return sorted(result, key=lambda item: (item["训练时间"], item["训练编号"]), reverse=reverse)


def 保存(input_path: Path, data_dir: Path, export_xlsx_path: Path | None = None) -> dict:
    record = 读取(input_path)
    检查(record)
    sessions_dir = data_dir / "sessions"
    sessions_dir.mkdir(parents=True, exist_ok=True)
    destination = sessions_dir / f"{record['训练编号']}.json"
    status = "已保存"
    if destination.exists():
        existing = 读取(destination)
        if existing != record:
            raise ValueError("同一训练编号已有不同内容；请使用新编号，避免覆盖历史")
        status = "已存在"
    else:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=sessions_dir, delete=False, suffix=".tmp") as file:
            json.dump(record, file, ensure_ascii=False, indent=2)
            file.write("\n")
            temp_path = Path(file.name)
        try:
            os.replace(temp_path, destination)
        finally:
            temp_path.unlink(missing_ok=True)

    output = {"状态": status, "路径": str(destination)}
    if export_xlsx_path is not None:
        xlsx_result = 导出表格(data_dir, export_xlsx_path)
        output["Excel路径"] = xlsx_result["路径"]
        output["Excel行数"] = xlsx_result["记录数"]
    return output


def 已完成复习集合(records: list[dict]) -> set[tuple[str, str, str]]:
    return {
        (item["原训练编号"], item["日期"], item["问题"])
        for record in records
        for item in record.get("已完成复习", [])
    }


def 到期(records: list[dict], today: date) -> list[dict]:
    completed = 已完成复习集合(records)
    result = []
    for record in records:
        for item in record["复习安排"]:
            key = (record["训练编号"], item["日期"], item["问题"])
            if date.fromisoformat(item["日期"]) <= today and key not in completed:
                result.append({
                    "训练编号": record["训练编号"],
                    "话题编号": record["话题编号"],
                    "话题标题": record.get("话题标题", record["话题编号"]),
                    **item,
                })
    return result


def _清理文本(value: str) -> str:
    return escape(非法XML控制字符.sub("", value))


def _列标(index: int) -> str:
    chars = []
    n = index
    while n > 0:
        n, rem = divmod(n - 1, 26)
        chars.append(chr(65 + rem))
    return "".join(reversed(chars))


def _格式化修正列表(items: list, primary_key: str, target_key: str, note_key: str) -> str:
    lines = []
    for item in items:
        if isinstance(item, str):
            lines.append(item)
        elif isinstance(item, dict):
            src = item.get(primary_key, "")
            dst = item.get(target_key, "")
            note = item.get(note_key, "")
            line = f"{src} → {dst}" if src or dst else ""
            if note:
                line = f"{line}（{note}）" if line else note
            if line:
                lines.append(line)
    return "\n".join(lines)


def _记录转行(record: dict, completed: set[tuple[str, str, str]]) -> list[str]:
    train_date = datetime.fromisoformat(record["训练时间"]).date().isoformat()
    topic = record.get("话题标题") or record["话题编号"]
    bottlenecks = "、".join(str(x) for x in record.get("口语卡点", []))
    good_exprs = "\n".join(str(x) for x in record.get("说得好的表达", []))
    grammar_fixes = _格式化修正列表(record.get("语法最小修正", []), "原句", "修正", "说明")
    jp_upgrades = _格式化修正列表(record.get("中式转日式升级", []), "原句", "升级", "思维说明")
    qa_lines = []
    for idx, item in enumerate(record["逐题自然整理"], start=1):
        angle = f"[{item['角度']}] " if item.get("角度") else ""
        qa_lines.append(f"{idx}. {angle}{item['问题']}\n原：{item['原回答']}\n改：{item['自然表达']}")
    qa_text = "\n\n".join(qa_lines)
    corpus = str(record.get("个人语料") or "")
    review_items = record["复习安排"]
    review_text = "\n".join(
        f"{item['日期']} [{item.get('阶段', '复习')}] {item['问题']}"
        for item in review_items
    )
    if not review_items:
        review_status = "无安排"
    else:
        done_count = sum(
            1
            for item in review_items
            if (record["训练编号"], item["日期"], item["问题"]) in completed
        )
        if done_count == len(review_items):
            review_status = "已完成"
        elif done_count > 0:
            review_status = f"进行中({done_count}/{len(review_items)})"
        else:
            review_status = "待复习"
    return [
        train_date,
        record["训练编号"],
        topic,
        bottlenecks,
        good_exprs,
        grammar_fixes,
        jp_upgrades,
        qa_text,
        corpus,
        review_text,
        review_status,
    ]


def _生成工作表XML(rows: list[list[str]]) -> str:
    cols_xml = "".join(
        f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>'
        for i, width in enumerate(EXCEL列宽, start=1)
    )
    row_xmls = []
    for row_idx, row in enumerate(rows, start=1):
        style_id = "1" if row_idx == 1 else "2"
        cells = []
        for col_idx, value in enumerate(row, start=1):
            ref = f"{_列标(col_idx)}{row_idx}"
            text = _清理文本(str(value))
            cells.append(f'<c r="{ref}" t="inlineStr" s="{style_id}"><is><t xml:space="preserve">{text}</t></is></c>')
        row_xmls.append(f'<row r="{row_idx}">{"".join(cells)}</row>')
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>'
        f'<cols>{cols_xml}</cols>'
        f'<sheetData>{"".join(row_xmls)}</sheetData>'
        '</worksheet>'
    )


def 导出表格(data_dir: Path, output_path: Path | None = None) -> dict:
    records = 记录列表(data_dir, reverse=False)
    completed = 已完成复习集合(records)
    rows = [EXCEL表头] + [_记录转行(record, completed) for record in records]
    target = (output_path or (data_dir / "口语复盘记录.xlsx")).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="口语复盘记录" sheetId="1" r:id="rId1"/></sheets>'
        '</workbook>'
    )
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        '</Relationships>'
    )
    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2">'
        '<font><sz val="11"/><name val="Arial"/></font>'
        '<font><b/><sz val="11"/><name val="Arial"/></font>'
        '</fonts>'
        '<fills count="3">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFEAF2F8"/><bgColor indexed="64"/></patternFill></fill>'
        '</fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="3">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1">'
        '<alignment vertical="center" wrapText="1"/></xf>'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1">'
        '<alignment vertical="top" wrapText="1"/></xf>'
        '</cellXfs>'
        '</styleSheet>'
    )
    sheet_xml = _生成工作表XML(rows)

    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False, suffix=".xlsx.tmp") as tmp:
        temp_path = Path(tmp.name)
    try:
        with zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types.encode("utf-8"))
            zf.writestr("_rels/.rels", rels.encode("utf-8"))
            zf.writestr("xl/workbook.xml", workbook.encode("utf-8"))
            zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels.encode("utf-8"))
            zf.writestr("xl/styles.xml", styles.encode("utf-8"))
            zf.writestr("xl/worksheets/sheet1.xml", sheet_xml.encode("utf-8"))
        os.replace(temp_path, target)
    finally:
        temp_path.unlink(missing_ok=True)
    return {"状态": "已导出Excel", "路径": str(target), "记录数": len(records)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True, type=Path, help="学员明确授权的记录目录")
    commands = parser.add_subparsers(dest="command", required=True)

    archive = commands.add_parser("archive", help="保存一条复盘记录，可选同步更新 Excel")
    archive.add_argument("--input", required=True, type=Path)
    archive.add_argument("--export-xlsx", action="store_true", help="保存后自动追加导出到 口语复盘记录.xlsx")
    archive.add_argument("--xlsx-output", type=Path, default=None, help="自定义 Excel 输出路径")

    export_cmd = commands.add_parser("export-xlsx", help="将全部已保存的复盘记录导出为标准 Excel (.xlsx)")
    export_cmd.add_argument("--output", type=Path, default=None, help="默认导出至 <data-dir>/口语复盘记录.xlsx")

    commands.add_parser("latest", help="读取最近一条训练记录")
    commands.add_parser("history", help="读取全部训练记录，用于成长对比")
    due = commands.add_parser("due", help="读取今天及之前到期的复习问题")
    due.add_argument("--date", type=date.fromisoformat, default=date.today())

    args = parser.parse_args()
    data_dir = args.data_dir.expanduser().resolve()

    if args.command == "archive":
        xlsx_path = None
        if args.export_xlsx or args.xlsx_output is not None:
            xlsx_path = args.xlsx_output or (data_dir / "口语复盘记录.xlsx")
        print(json.dumps(保存(args.input, data_dir, xlsx_path), ensure_ascii=False))
        return
    if args.command == "export-xlsx":
        print(json.dumps(导出表格(data_dir, args.output), ensure_ascii=False))
        return

    records = 记录列表(data_dir)
    if args.command == "latest":
        print(json.dumps(records[0] if records else None, ensure_ascii=False, indent=2))
    elif args.command == "history":
        print(json.dumps(records, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(到期(records, args.date), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
