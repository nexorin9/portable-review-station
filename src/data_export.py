"""
数据导出模块 - 便携式等级评审自查站

支持将科室或全院自评数据导出为 JSON 或 CSV 格式。
"""
import csv
import json
import sys
from pathlib import Path
from typing import Optional, Dict, Any, List
from datetime import datetime

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.database import get_connection, get_db_path


def _get_department_id(db_path: str, department: str) -> Optional[int]:
    """根据科室名称获取科室ID"""
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM departments WHERE name = ?", (department,))
    row = cursor.fetchone()
    conn.close()
    return row["id"] if row else None


def _get_all_departments(db_path: str) -> List[Dict[str, Any]]:
    """获取所有科室列表"""
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT id, name, created_at FROM departments ORDER BY name")
    rows = cursor.fetchall()
    conn.close()
    return [{"id": row[0], "name": row[1], "created_at": row[2]} for row in rows]


def _collect_department_data(db_path: str, department_id: int) -> Dict[str, Any]:
    """收集指定科室的所有自评数据"""
    conn = get_connection(db_path)
    cursor = conn.cursor()

    # 获取科室信息
    cursor.execute("SELECT id, name, created_at FROM departments WHERE id = ?", (department_id,))
    dept_row = cursor.fetchone()

    # 获取该科室所有自评记录
    cursor.execute("""
        SELECT
            r.id as record_id,
            r.indicator_id,
            r.self_score,
            r.evidence,
            r.assessor,
            r.assessed_at,
            r.updated_at,
            i.code,
            i.name as indicator_name,
            i.standard,
            i.max_score,
            i.dimension_id,
            d.name as dimension_name,
            d.weight as dimension_weight
        FROM assessment_records r
        JOIN indicators i ON r.indicator_id = i.id
        JOIN dimensions d ON i.dimension_id = d.id
        WHERE r.department_id = ?
        ORDER BY d.id, i.code
    """, (department_id,))

    records = []
    for row in cursor.fetchall():
        records.append({
            "record_id": row[0],
            "indicator_id": row[1],
            "self_score": row[2],
            "evidence": row[3],
            "assessor": row[4],
            "assessed_at": row[5],
            "updated_at": row[6],
            "indicator_code": row[7],
            "indicator_name": row[8],
            "standard": row[9],
            "max_score": row[10],
            "dimension_id": row[11],
            "dimension_name": row[12],
            "dimension_weight": row[13]
        })

    # 获取评分历史
    history = []
    if records:
        record_ids = [r["record_id"] for r in records]
        placeholders = ",".join(["?"] * len(record_ids))
        cursor.execute(f"""
            SELECT record_id, score, changed_at
            FROM score_history
            WHERE record_id IN ({placeholders})
            ORDER BY changed_at
        """, record_ids)
        for row in cursor.fetchall():
            history.append({
                "record_id": row[0],
                "score": row[1],
                "changed_at": row[2]
            })

    conn.close()

    return {
        "department": {
            "id": dept_row[0],
            "name": dept_row[1],
            "created_at": dept_row[2]
        },
        "records": records,
        "history": history,
        "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }


def export_department_data(department: str, output_format: str, output_path: str) -> None:
    """
    导出指定科室的自评数据

    Args:
        department: 科室名称
        output_format:导出格式，'json' 或 'csv'
        output_path: 输出文件路径
    """
    db_path = get_db_path()
    dept_id = _get_department_id(db_path, department)

    if not dept_id:
        raise ValueError(f"科室 '{department}' 不存在")

    data = _collect_department_data(db_path, dept_id)

    if output_format == "json":
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    elif output_format == "csv":
        _export_department_csv(data, output_path)
    else:
        raise ValueError(f"不支持的格式: {output_format}")


def _export_department_csv(data: Dict[str, Any], output_path: str) -> None:
    """导出科室数据为 CSV格式"""
    with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)

        # 写入表头
        writer.writerow([
            "科室名称",
            "指标编码",
            "指标名称",
            "维度",
            "标准分",
            "自评分",
            "差距分",
            "举证材料",
            "评估人",
            "评估时间"
        ])

        # 写入数据行
        for record in data["records"]:
            gap = record["max_score"] - (record["self_score"] or 0)
            writer.writerow([
                data["department"]["name"],
                record["indicator_code"],
                record["indicator_name"],
                record["dimension_name"],
                record["max_score"],
                record["self_score"] if record["self_score"] is not None else "",
                gap,
                record["evidence"] or "",
                record["assessor"] or "",
                record["assessed_at"] or ""
            ])


def export_all_departments(output_format: str, output_path: str) -> None:
    """
    导出全院所有科室的自评数据

    Args:
        output_format: 导出格式，'json' 或 'csv'
        output_path: 输出文件路径
    """
    db_path = get_db_path()
    departments = _get_all_departments(db_path)

    if not departments:
        raise ValueError("系统中没有科室数据")

    if output_format == "json":
        all_data = {
            "hospital_export": {
                "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "departments": []
            }
        }

        for dept in departments:
            dept_data = _collect_department_data(db_path, dept["id"])
            all_data["hospital_export"]["departments"].append(dept_data)

        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(all_data, f, ensure_ascii=False, indent=2)

    elif output_format == "csv":
        _export_all_departments_csv(db_path, output_path)
    else:
        raise ValueError(f"不支持的格式: {output_format}")


def _export_all_departments_csv(db_path: str, output_path: str) -> None:
    """导出全院数据为 CSV 格式"""
    departments = _get_all_departments(db_path)

    with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)

        # 写入表头
        writer.writerow([
            "科室名称",
            "指标编码",
            "指标名称",
            "维度",
            "标准分",
            "自评分",
            "差距分",
            "举证材料",
            "评估人",
            "评估时间"
        ])

        for dept in departments:
            dept_data = _collect_department_data(db_path, dept["id"])
            for record in dept_data["records"]:
                gap = record["max_score"] - (record["self_score"] or 0)
                writer.writerow([
                    dept["name"],
                    record["indicator_code"],
                    record["indicator_name"],
                    record["dimension_name"],
                    record["max_score"],
                    record["self_score"] if record["self_score"] is not None else "",
                    gap,
                    record["evidence"] or "",
                    record["assessor"] or "",
                    record["assessed_at"] or ""
                ])


if __name__ == "__main__":
    # 测试导出功能
    import os

    test_output = Path(__file__).parent.parent / "data" / "test_export.json"
    try:
        # 测试科室导出
        print("测试 JSON导出...")
        export_department_data("内科", "json", str(test_output))
        print(f"✓ 导出成功: {test_output}")

        # 测试 CSV 导出
        test_csv = Path(__file__).parent.parent / "data" / "test_export.csv"
        export_department_data("内科", "csv", str(test_csv))
        print(f"✓ CSV 导出成功: {test_csv}")

    except Exception as e:
        print(f"测试失败: {e}")