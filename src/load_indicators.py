"""
评审指标数据加载模块

将 indicators.json 中的指标体系数据导入 SQLite 数据库

用法:
    python -m src.load_indicators [--reload]

--reload: 重新加载数据，先清空现有指标数据
"""
import json
import sys
import argparse
from pathlib import Path
from typing import Dict, List, Any

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.database import get_connection, init_db


def load_json(json_path: Path) -> Dict[str, Any]:
    """加载指标JSON文件"""
    with open(json_path, encoding='utf-8') as f:
        return json.load(f)


def validate_indicators(data: Dict[str, Any]) -> tuple[bool, List[str]]:
    """
    验证指标数据的合法性

    Returns:
        (is_valid, error_messages)
    """
    errors = []

    # 检查维度
    dimension_names = {d['code']: d['name'] for d in data.get('dimensions', [])}
    if not dimension_names:
        errors.append("缺少维度定义")

    # 检查指标
    codes = set()
    for idx, ind in enumerate(data.get('indicators', [])):
        code = ind.get('code', '')
        if not code:
            errors.append(f"指标 #{idx+1}: 缺少code")
            continue

        if code in codes:
            errors.append(f"指标code重复: {code}")
        codes.add(code)

        if 'max_score' not in ind:
            errors.append(f"指标 {code}: 缺少max_score")
        elif ind['max_score'] <= 0:
            errors.append(f"指标 {code}: max_score必须为正数")

        dimension = ind.get('dimension', '')
        if dimension not in dimension_names.values():
            errors.append(f"指标 {code}: 维度 '{dimension}' 未在维度表中定义")

    return len(errors) == 0, errors


def clear_indicators_data(conn) -> None:
    """清空现有指标数据（保留表结构）"""
    cursor = conn.cursor()
    cursor.execute("DELETE FROM score_history")
    cursor.execute("DELETE FROM assessment_records")
    cursor.execute("DELETE FROM indicators")
    cursor.execute("DELETE FROM dimensions")
    cursor.execute("DELETE FROM assessment_cycles")
    conn.commit()


def load_dimensions(conn, dimensions: List[Dict]) -> Dict[str, int]:
    """
    加载维度数据

    Returns:
        dimension_name -> dimension_id 映射
    """
    cursor = conn.cursor()
    name_to_id = {}

    for dim in dimensions:
        cursor.execute(
            "INSERT INTO dimensions (name, weight, description) VALUES (?, ?, ?)",
            (dim['name'], dim.get('weight', 1.0), dim.get('description', ''))
        )
        dim_id = cursor.lastrowid
        name_to_id[dim['name']] = dim_id

    conn.commit()
    return name_to_id


def load_indicators(conn, indicators: List[Dict], dimension_map: Dict[str, int]) -> int:
    """
    加载指标数据

    Returns:
        成功加载的指标数量
    """
    cursor = conn.cursor()
    loaded_count = 0

    for ind in indicators:
        dimension_name = ind.get('dimension', '')
        dimension_id = dimension_map.get(dimension_name)

        if dimension_id is None:
            print(f"警告: 指标 {ind.get('code')} 的维度 '{dimension_name}' 不存在，跳过", file=sys.stderr)
            continue

        cursor.execute(
            """INSERT INTO indicators
               (dimension_id, code, name, standard, max_score, is_objective, data_type)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                dimension_id,
                ind['code'],
                ind['name'],
                ind.get('standard', ''),
                ind.get('max_score', 100),
                ind.get('is_objective', 0),
                ind.get('data_type', 'numeric')
            )
        )
        loaded_count += 1

    conn.commit()
    return loaded_count


def print_statistics(conn) -> None:
    """打印加载统计"""
    cursor = conn.cursor()

    # 维度统计
    cursor.execute("SELECT COUNT(*) FROM dimensions")
    dim_count = cursor.fetchone()[0]

    cursor.execute("SELECT name, weight FROM dimensions ORDER BY id")
    dims = cursor.fetchall()

    # 指标统计
    cursor.execute("SELECT COUNT(*) FROM indicators")
    ind_count = cursor.fetchone()[0]

    cursor.execute("""
        SELECT d.name, COUNT(i.id) as cnt
        FROM dimensions d
        LEFT JOIN indicators i ON i.dimension_id = d.id
        GROUP BY d.id
        ORDER BY d.id
    """)
    dim_indicators = cursor.fetchall()

    print("\n" + "=" * 50)
    print("指标数据加载完成")
    print("=" * 50)
    print(f"维度数量: {dim_count}")
    for name, weight in dims:
        print(f"  - {name} (权重: {weight})")
    print(f"\n指标总数: {ind_count}")
    for dim_name, cnt in dim_indicators:
        print(f"  - {dim_name}: {cnt} 项")
    print("=" * 50)


def main():
    parser = argparse.ArgumentParser(description='加载评审指标数据到SQLite数据库')
    parser.add_argument('--reload', action='store_true', help='重新加载，先清空现有数据')
    args = parser.parse_args()

    # 获取数据文件路径
    project_root = Path(__file__).parent.parent
    json_path = project_root / "data" / "indicators.json"

    if not json_path.exists():
        print(f"错误: 找不到指标数据文件 {json_path}", file=sys.stderr)
        sys.exit(1)

    # 加载JSON数据
    print(f"读取指标数据: {json_path}")
    data = load_json(json_path)

    # 初始化数据库
    init_db()

    # 获取数据库连接
    conn = get_connection()

    # 验证数据
    print("验证指标数据...")
    is_valid, errors = validate_indicators(data)
    if not is_valid:
        print("数据验证失败:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        sys.exit(1)
    print("数据验证通过")

    # 清空现有数据
    if args.reload:
        print("清空现有指标数据...")
        clear_indicators_data(conn)

    # 加载维度
    print("加载维度数据...")
    dimension_map = load_dimensions(conn, data.get('dimensions', []))
    print(f"已加载 {len(dimension_map)} 个维度")

    # 加载指标
    print("加载指标数据...")
    loaded_count = load_indicators(conn, data.get('indicators', []), dimension_map)
    print(f"已加载 {loaded_count} 个指标")

    # 打印统计
    print_statistics(conn)

    conn.close()
    print("\n指标数据加载成功!")


if __name__ == "__main__":
    main()