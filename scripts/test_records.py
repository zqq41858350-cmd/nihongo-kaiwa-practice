#!/usr/bin/env python3
"""训练记录归档与 Excel (.xlsx) 导出脚本的离线验证。"""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from pathlib import Path


脚本路径 = Path(__file__).with_name("records.py")
规范 = importlib.util.spec_from_file_location("训练记录", 脚本路径)
模块 = importlib.util.module_from_spec(规范)
规范.loader.exec_module(模块)


def 示例记录(编号: str, 日期时间: str = "2026-11-27T21:30:00+08:00") -> dict:
    问题 = "最近買ってよかったと思う物は何ですか？"
    return {
        "训练编号": 编号,
        "训练时间": 日期时间,
        "话题编号": "shopping",
        "话题标题": "買ってよかった物・失敗した物",
        "口语卡点": ["地道度", "用词精准度"],
        "说得好的表达": ["値段はちょっと高かったんですけど、毎日使うものだから買いました"],
        "语法最小修正": [{"原句": "計画が作らないといけない", "修正": "計画を作らないといけない", "说明": "他动词宾语用を"}],
        "中式转日式升级": [{"原句": "独自に住む", "升级": "一人暮らしをする", "思维说明": "日语习惯用固定状态名词"}],
        "逐题自然整理": [
            {
                "角度": "買ってよかった物を具体化する",
                "问题": 问题,
                "原回答": "最近買った一番いい物は寝具です。",
                "自然表达": "最近買ってよかったと思うのは、質のいい寝具です。",
            }
        ],
        "个人语料": "最近買ってよかったと思うのは、質のいい寝具です。",
        "复习安排": [{"日期": "2026-11-28", "问题": 问题, "阶段": "次日二次输出"}],
        "已完成复习": [],
    }


class 记录与表格测试(unittest.TestCase):
    def test_保存读取完成复习并导出Excel(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            data_dir = folder / "记录"
            input_path = folder / "input.json"
            first = 示例记录("2026-11-27-001")
            input_path.write_text(json.dumps(first, ensure_ascii=False), encoding="utf-8")

            xlsx_path = data_dir / "口语复盘记录.xlsx"
            res = 模块.保存(input_path, data_dir, export_xlsx_path=xlsx_path)
            self.assertEqual(res["状态"], "已保存")
            self.assertTrue(xlsx_path.exists())

            records = 模块.记录列表(data_dir)
            self.assertEqual(len(records), 1)
            self.assertEqual(len(模块.到期(records, date(2026, 11, 27))), 0)
            self.assertEqual(len(模块.到期(records, date(2026, 11, 28))), 1)

            # 相同内容重复保存幂等
            retry = 模块.保存(input_path, data_dir)
            self.assertEqual(retry["状态"], "已存在")
            self.assertEqual(len(模块.记录列表(data_dir)), 1)

            # 次日完成二次输出并更新 Excel
            follow_up = 示例记录("2026-11-28-001", "2026-11-28T21:00:00+08:00")
            follow_up["复习安排"] = []
            follow_up["已完成复习"] = [
                {
                    "原训练编号": first["训练编号"],
                    "日期": "2026-11-28",
                    "问题": first["逐题自然整理"][0]["问题"],
                }
            ]
            input_path.write_text(json.dumps(follow_up, ensure_ascii=False), encoding="utf-8")
            模块.保存(input_path, data_dir, export_xlsx_path=xlsx_path)
            self.assertEqual(模块.到期(模块.记录列表(data_dir), date(2026, 11, 28)), [])

            # 校验生成的 .xlsx 是合法 OOXML 且包含完整中日文数据与更新后的复习状态
            with zipfile.ZipFile(xlsx_path, "r") as zf:
                names = set(zf.namelist())
                self.assertTrue(
                    {"[Content_Types].xml", "_rels/.rels", "xl/workbook.xml", "xl/styles.xml", "xl/worksheets/sheet1.xml"}
                    <= names
                )
                sheet_root = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))
            ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
            rows = sheet_root.findall(".//s:sheetData/s:row", ns)
            self.assertEqual(len(rows), 3)  # 表头 + 2条训练记录
            first_data_cells = [t.text or "" for t in rows[1].findall(".//s:t", ns)]
            self.assertEqual(first_data_cells[0], "2026-11-27")
            self.assertIn("一人暮らしをする", first_data_cells[6])
            self.assertEqual(first_data_cells[10], "已完成")

    def test_不同内容不能覆盖同一编号(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            input_path = folder / "input.json"
            record = 示例记录("2026-11-27-001")
            input_path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            模块.保存(input_path, folder / "记录")
            record["话题编号"] = "ai"
            input_path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(ValueError):
                模块.保存(input_path, folder / "记录")


if __name__ == "__main__":
    unittest.main()
