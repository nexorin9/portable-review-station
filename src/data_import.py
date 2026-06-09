"""
数据导入模块 - 便携式等级评审自查站

支持从 JSON 文件导入自评记录（覆盖/追加模式），以及数据库整体备份。
"""
import json
import sqlite3
import shutil
import sys
from pathlib import Path
from typing import Optional, Dict, Any, List
from datetime import datetime

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.database import get_connection, get_db_path


def _get_department_id(db_path: str, department_name: str, auto_create: bool = True) -> Optional[int]:
    """根据科室名称获取或创建科室ID"""
    conn = get_connection(db_path)
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM departments WHERE name = ?", (department_name,))
    row = cursor.fetchone()

    if row:
        dept_id = row[0]
    elif auto_create:
        cursor.execute("INSERT INTO departments (name) VALUES (?)", (department_name,))
        dept_id = cursor.lastrowid
        conn.commit()
    else:
        dept_id = None

    conn.close()
    return dept_id


def _get_indicator_id(db_path: str, indicator_code: str) -> Optional[int]:
    """根据指标编码获取指标ID"""
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM indicators WHERE code = ?", (indicator_code,))
    row = cursor.fetchone()
    conn.close()
    return row[0] if row else None


def import_data(json_path: str, mode: str = "append") -> Dict[str, Any]:
    """
    从 JSON 文件导入自评记录

    Args:
        json_path: JSON 文件路径
        mode: 导入模式，'overwrite'（覆盖）或 'append'（追加）

    Returns:
        导入统计信息
    """
    db_path = get_db_path()
    json_file = Path(json_path)

    if not json_file.exists():
        raise FileNotFoundError(f"文件不存在: {json_path}")

    with open(json_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    # 兼容两种数据格式：单个科室或全院导出
    departments_data = []
    if "hospital_export" in data:
        departments_data = data["hospital_export"].get("departments", [])
    elif "department" in data:
        departments_data.append(data)
    else:
        raise ValueError("JSON 数据格式不正确，无法识别科室数据")

    conn = get_connection(db_path)
    cursor = conn.cursor()

    stats = {
        "departments_processed": 0,
        "records_imported": 0,
        "records_updated": 0,
        "records_skipped": 0
    }

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    for dept_data in departments_data:
        dept_info = dept_data.get("department", {})
        dept_name = dept_info.get("name")

        if not dept_name:
            continue

        dept_id = _get_department_id(db_path, dept_name, auto_create=True)
        if not dept_id:
            continue

        stats["departments_processed"] += 1

        for record in dept_data.get("records", []):
            indicator_code = record.get("indicator_code")
            if not indicator_code:
                stats["records_skipped"] += 1
                continue

            indicator_id = _get_indicator_id(db_path, indicator_code)
            if not indicator_id:
                stats["records_skipped"] += 1
                continue

            self_score = record.get("self_score")
            evidence = record.get("evidence", "")
            assessor = record.get("assessor", "")

            # 检查是否已有记录
            cursor.execute("""
                SELECT id FROM assessment_records
                WHERE indicator_id = ? AND department_id = ?
            """, (indicator_id, dept_id))
            existing = cursor.fetchone()

            if existing:
                if mode == "overwrite":
                    cursor.execute("""
                        UPDATE assessment_records
                        SET self_score = ?, evidence = ?, assessor = ?, updated_at = ?
                        WHERE id = ?
                    """, (self_score, evidence, assessor, now, existing[0]))
                    stats["records_updated"] += 1
                else:
                    stats["records_skipped"] += 1
            else:
                cursor.execute("""
                    INSERT INTO assessment_records
                    (indicator_id, department_id, self_score, evidence, assessor, assessed_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (indicator_id, dept_id, self_score, evidence, assessor, now, now))
                stats["records_imported"] += 1

                # 记录历史
                record_id = cursor.lastrowid
                if self_score is not None:
                    cursor.execute("""
                        INSERT INTO score_history (record_id, score, changed_at)
                        VALUES (?, ?, ?)
                    """, (record_id, self_score, now))

    conn.commit()
    conn.close()

    return stats


def backup_db(backup_path: str) -> None:
    """
    备份数据库到指定路径

    Args:
        backup_path: 备份文件路径（建议使用 .db 或 .sqlite3 后缀）
    """
    db_path = get_db_path()
    backup_file = Path(backup_path)

    # 如果备份路径是目录，自动生成文件名
    if backup_file.is_dir():
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_file = backup_file / f"review_backup_{timestamp}.db"

    # 确保父目录存在
    backup_file.parent.mkdir(parents=True, exist_ok=True)

    # 复制数据库文件
    shutil.copy2(db_path, str(backup_file))


def restore_db(backup_path: str) -> None:
    """
    从备份文件恢复数据库

    Args:
        backup_path: 备份文件路径
    """
    db_path = get_db_path()
    backup_file = Path(backup_path)

    if not backup_file.exists():
        raise FileNotFoundError(f"备份文件不存在: {backup_path}")

    # 关闭所有连接后复制
    conn = get_connection(db_path)
    conn.close()

    shutil.copy2(str(backup_file), db_path)


if __name__ == "__main__":
    # 测试导入功能
    import os

    test_json = Path(__file__).parent.parent / "data" / "test_export.json"
    if test_json.exists():
        try:
            print("测试追加模式导入...")
            stats = import_data(str(test_json), mode="append")
            print(f"✓ 导入完成: {stats}")

            print("\n测试覆盖模式导入...")
            stats = import_data(str(test_json), mode="overwrite")
            print(f"✓ 覆盖导入完成: {stats}")

        except Exception as e:
            print(f"测试失败: {e}")
    else:
        print(f"测试文件不存在: {test_json}")