"""
指标库管理模块 - 指标的增删改查与批量导入
"""
import sqlite3
import json
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple
from .database import get_connection, get_db_path


def migrate_add_is_active() -> None:
    """迁移：为 indicators 表添加 is_active 字段（如果不存在）"""
    conn = get_connection()
    cursor = conn.cursor()

    # 首先检查 indicators 表是否存在
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='indicators'")
    if not cursor.fetchone():
        conn.close()
        return  # 表还不存在，跳过迁移

    # 检查 is_active 列是否存在
    cursor.execute("PRAGMA table_info(indicators)")
    columns = [col[1] for col in cursor.fetchall()]

    if 'is_active' not in columns:
        cursor.execute("ALTER TABLE indicators ADD COLUMN is_active INTEGER DEFAULT 1")
        conn.commit()
        print("✓ 已添加 is_active 字段到 indicators 表")

    conn.close()


def list_dimensions() -> List[Dict[str, Any]]:
    """列出所有维度"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT id, name, weight, description FROM dimensions ORDER BY id")
    rows = cursor.fetchall()
    conn.close()

    return [dict(row) for row in rows]


def list_indicators(
    dimension_filter: Optional[int] = None,
    show_inactive: bool = False
) -> List[Dict[str, Any]]:
    """列出指标列表

    Args:
        dimension_filter: 按维度ID筛选
        show_inactive: 是否显示已停用的指标
    """
    migrate_add_is_active()

    conn = get_connection()
    cursor = conn.cursor()

    query = """
        SELECT i.id, i.code, i.name, i.standard, i.max_score, i.is_objective,
               i.data_type, i.dimension_id, i.is_active,
               d.name as dimension_name
        FROM indicators i
        JOIN dimensions d ON i.dimension_id = d.id
    """

    conditions = []
    params = []

    if dimension_filter is not None:
        conditions.append("i.dimension_id = ?")
        params.append(dimension_filter)

    if not show_inactive:
        conditions.append("i.is_active = 1")

    if conditions:
        query += " WHERE " + " AND ".join(conditions)

    query += " ORDER BY i.dimension_id, i.code"

    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()

    return [dict(row) for row in rows]


def get_indicator_by_code(code: str) -> Optional[Dict[str, Any]]:
    """根据代码获取指标"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT i.id, i.code, i.name, i.standard, i.max_score, i.is_objective,
               i.data_type, i.dimension_id, i.is_active,
               d.name as dimension_name
        FROM indicators i
        JOIN dimensions d ON i.dimension_id = d.id
        WHERE i.code = ?
    """, (code,))

    row = cursor.fetchone()
    conn.close()

    return dict(row) if row else None


def get_indicator_by_id(indicator_id: int) -> Optional[Dict[str, Any]]:
    """根据ID获取指标"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT i.id, i.code, i.name, i.standard, i.max_score, i.is_objective,
               i.data_type, i.dimension_id, i.is_active,
               d.name as dimension_name
        FROM indicators i
        JOIN dimensions d ON i.dimension_id = d.id
        WHERE i.id = ?
    """, (indicator_id,))

    row = cursor.fetchone()
    conn.close()

    return dict(row) if row else None


def add_indicator(
    code: str,
    name: str,
    dimension_id: int,
    standard: str = "",
    max_score: float = 100.0,
    is_objective: int = 0,
    data_type: str = "numeric"
) -> Tuple[bool, str, Optional[int]]:
    """添加新指标

    Returns:
        (success, message, indicator_id)
    """
    migrate_add_is_active()

    conn = get_connection()
    cursor = conn.cursor()

    # 检查 code 是否已存在
    cursor.execute("SELECT id FROM indicators WHERE code = ?", (code,))
    if cursor.fetchone():
        conn.close()
        return (False, f"指标代码 '{code}' 已存在", None)

    # 检查 dimension_id 是否存在
    cursor.execute("SELECT id FROM dimensions WHERE id = ?", (dimension_id,))
    if not cursor.fetchone():
        conn.close()
        return (False, f"维度ID '{dimension_id}' 不存在", None)

    # 验证 max_score
    if max_score <= 0:
        conn.close()
        return (False, "最高分必须大于0", None)

    try:
        cursor.execute("""
            INSERT INTO indicators (code, name, dimension_id, standard, max_score, is_objective, data_type, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1)
        """, (code, name, dimension_id, standard, max_score, is_objective, data_type))

        indicator_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return (True, f"指标 '{name}' 已添加 (ID: {indicator_id})", indicator_id)
    except sqlite3.Error as e:
        conn.close()
        return (False, f"添加失败: {e}", None)


def update_indicator(
    indicator_id: int,
    name: Optional[str] = None,
    standard: Optional[str] = None,
    max_score: Optional[float] = None,
    is_objective: Optional[int] = None,
    data_type: Optional[str] = None
) -> Tuple[bool, str]:
    """更新指标信息

    Returns:
        (success, message)
    """
    conn = get_connection()
    cursor = conn.cursor()

    # 检查指标是否存在
    cursor.execute("SELECT id FROM indicators WHERE id = ?", (indicator_id,))
    if not cursor.fetchone():
        conn.close()
        return (False, f"指标ID '{indicator_id}' 不存在")

    # 构建更新语句
    updates = []
    params = []

    if name is not None:
        updates.append("name = ?")
        params.append(name)

    if standard is not None:
        updates.append("standard = ?")
        params.append(standard)

    if max_score is not None:
        if max_score <= 0:
            conn.close()
            return (False, "最高分必须大于0")
        updates.append("max_score = ?")
        params.append(max_score)

    if is_objective is not None:
        updates.append("is_objective = ?")
        params.append(is_objective)

    if data_type is not None:
        updates.append("data_type = ?")
        params.append(data_type)

    if not updates:
        conn.close()
        return (False, "没有提供需要更新的字段")

    params.append(indicator_id)

    try:
        cursor.execute(f"UPDATE indicators SET {', '.join(updates)} WHERE id = ?", params)
        conn.commit()
        conn.close()
        return (True, f"指标 ID {indicator_id} 已更新")
    except sqlite3.Error as e:
        conn.close()
        return (False, f"更新失败: {e}")


def deactivate_indicator(indicator_id: int) -> Tuple[bool, str]:
    """停用指标（软删除）

    Returns:
        (success, message)
    """
    migrate_add_is_active()

    conn = get_connection()
    cursor = conn.cursor()

    # 检查指标是否存在
    cursor.execute("SELECT id, name FROM indicators WHERE id = ?", (indicator_id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return (False, f"指标ID '{indicator_id}' 不存在")

    try:
        cursor.execute("UPDATE indicators SET is_active = 0 WHERE id = ?", (indicator_id,))
        conn.commit()
        conn.close()
        return (True, f"指标 '{row[1]}' 已停用")
    except sqlite3.Error as e:
        conn.close()
        return (False, f"停用失败: {e}")


def reactivate_indicator(indicator_id: int) -> Tuple[bool, str]:
    """重新启用指标

    Returns:
        (success, message)
    """
    migrate_add_is_active()

    conn = get_connection()
    cursor = conn.cursor()

    # 检查指标是否存在
    cursor.execute("SELECT id, name FROM indicators WHERE id = ?", (indicator_id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return (False, f"指标ID '{indicator_id}' 不存在")

    try:
        cursor.execute("UPDATE indicators SET is_active = 1 WHERE id = ?", (indicator_id,))
        conn.commit()
        conn.close()
        return (True, f"指标 '{row[1]}' 已重新启用")
    except sqlite3.Error as e:
        conn.close()
        return (False, f"启用失败: {e}")


def import_indicators_json(json_path: str, mode: str = "append") -> Dict[str, Any]:
    """批量导入指标JSON

    Args:
        json_path: JSON文件路径
        mode: 'append' 追加或 'overwrite' 覆盖

    Returns:
        导入统计 {'added': int, 'updated': int, 'skipped': int, 'errors': list}
    """
    migrate_add_is_active()

    json_file = Path(json_path)
    if not json_file.exists():
        return {'error': f"文件不存在: {json_path}"}

    try:
        with open(json_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        return {'error': f"JSON解析失败: {e}"}

    if 'indicators' not in data:
        return {'error': "JSON中缺少 'indicators' 字段"}

    conn = get_connection()
    cursor = conn.cursor()

    # 维度名称->ID映射
    dimension_map = {}
    cursor.execute("SELECT id, name FROM dimensions")
    for row in cursor.fetchall():
        dimension_map[row[1]] = row[0]

    stats = {'added': 0, 'updated': 0, 'skipped': 0, 'errors': []}

    if mode == "overwrite":
        # 软删除所有现有指标
        cursor.execute("UPDATE indicators SET is_active = 0")
        conn.commit()

    for indicator in data['indicators']:
        # 验证必要字段
        if 'code' not in indicator or 'name' not in indicator:
            stats['errors'].append(f"缺少必要字段: {indicator}")
            stats['skipped'] += 1
            continue

        code = indicator['code']
        name = indicator['name']
        dimension_name = indicator.get('dimension', '')

        if dimension_name not in dimension_map:
            stats['errors'].append(f"维度 '{dimension_name}' 不存在，跳过指标 '{code}'")
            stats['skipped'] += 1
            continue

        dimension_id = dimension_map[dimension_name]

        # 检查是否已存在
        cursor.execute("SELECT id FROM indicators WHERE code = ?", (code,))
        existing = cursor.fetchone()

        if existing:
            # 更新已有指标
            try:
                cursor.execute("""
                    UPDATE indicators SET
                        name = ?,
                        dimension_id = ?,
                        standard = ?,
                        max_score = ?,
                        is_objective = ?,
                        data_type = ?,
                        is_active = 1
                    WHERE code = ?
                """, (
                    name,
                    dimension_id,
                    indicator.get('standard', ''),
                    indicator.get('max_score', 100),
                    indicator.get('is_objective', 0),
                    indicator.get('data_type', 'numeric'),
                    code
                ))
                stats['updated'] += 1
            except sqlite3.Error as e:
                stats['errors'].append(f"更新指标 '{code}' 失败: {e}")
                stats['skipped'] += 1
        else:
            # 添加新指标
            try:
                cursor.execute("""
                    INSERT INTO indicators (code, name, dimension_id, standard, max_score, is_objective, data_type, is_active)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                """, (
                    code,
                    name,
                    dimension_id,
                    indicator.get('standard', ''),
                    indicator.get('max_score', 100),
                    indicator.get('is_objective', 0),
                    indicator.get('data_type', 'numeric')
                ))
                stats['added'] += 1
            except sqlite3.Error as e:
                stats['errors'].append(f"添加指标 '{code}' 失败: {e}")
                stats['skipped'] += 1

    conn.commit()
    conn.close()

    return stats


def validate_indicator_data(
    code: str,
    name: str,
    dimension_id: int,
    max_score: float
) -> Tuple[bool, str]:
    """验证指标数据

    Returns:
        (is_valid, error_message)
    """
    if not code or not code.strip():
        return (False, "指标代码不能为空")

    if not name or not name.strip():
        return (False, "指标名称不能为空")

    if max_score <= 0:
        return (False, "最高分必须大于0")

    conn = get_connection()
    cursor = conn.cursor()

    # 检查 code 唯一性
    cursor.execute("SELECT id FROM indicators WHERE code = ?", (code.strip(),))
    if cursor.fetchone():
        conn.close()
        return (False, f"指标代码 '{code}' 已存在")

    # 检查 dimension_id 存在
    cursor.execute("SELECT id FROM dimensions WHERE id = ?", (dimension_id,))
    if not cursor.fetchone():
        conn.close()
        return (False, f"维度ID '{dimension_id}' 不存在")

    conn.close()
    return (True, "")


if __name__ == "__main__":
    # 测试迁移
    migrate_add_is_active()

    # 列出所有指标
    indicators = list_indicators()
    print(f"共有 {len(indicators)} 条指标")

    for ind in indicators[:5]:
        print(f"  [{ind['code']}] {ind['name']} ({ind['dimension_name']})")