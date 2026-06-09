"""
评分引擎与差距计算模块
计算各维度加权总分、差距分（max_score - self_score）、整改优先级（差距分*权重归一化）
"""
from dataclasses import dataclass, asdict
from typing import Optional
from .database import get_connection, get_db_path

# 确保 indicators 表的 is_active 字段存在（迁移）
try:
    from .indicator_manager import migrate_add_is_active
    migrate_add_is_active()
except ImportError:
    pass  # indicator_manager 可能尚未安装


@dataclass
class IndicatorScore:
    """单指标得分数据结构"""
    indicator_id: int
    code: str
    name: str
    dimension_id: int
    dimension_name: str
    max_score: float
    self_score: Optional[float]
    gap: float
    priority: float


@dataclass
class DimensionScore:
    """维度得分数据结构"""
    dimension_id: int
    dimension_name: str
    weight: float
    total_max_score: float
    self_score: float
    gap: float
    pass_rate: float


@dataclass
class DepartmentSummary:
    """科室自评摘要数据结构"""
    department_id: int
    department_name: str
    total_score: float
    total_max_score: float
    overall_gap: float
    pass_rate: float
    dimensions: list
    top_gaps: list


def _get_department_id(db_path: str, department: str) -> Optional[int]:
    """根据科室名称获取科室ID"""
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM departments WHERE name = ?", (department,))
    row = cursor.fetchone()
    conn.close()
    return row["id"] if row else None


def _get_dimension_weights(db_path: str) -> dict:
    """获取所有维度的权重映射 {dimension_id: weight}"""
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT id, weight FROM dimensions")
    weights = {row["id"]: row["weight"] for row in cursor.fetchall()}
    conn.close()
    return weights


def _get_sum_weights(db_path: str) -> float:
    """获取所有维度的权重总和"""
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT SUM(weight) as total FROM dimensions")
    row = cursor.fetchone()
    conn.close()
    return row["total"] if row["total"] else 1.0


def calculate_dimension_score(department: str, dimension_id: int, db_path: Optional[str] = None) -> float:
    """
    计算某科室某维度的总分（该维度所有指标的自评分求和）

    Args:
        department: 科室名称
        dimension_id: 维度ID
        db_path: 数据库路径（可选）

    Returns:
        该科室该维度的总分
    """
    if db_path is None:
        db_path = get_db_path()

    dept_id = _get_department_id(db_path, department)
    if not dept_id:
        return 0.0

    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT COALESCE(SUM(ar.self_score), 0) as score
        FROM assessment_records ar
        JOIN indicators i ON ar.indicator_id = i.id
        WHERE ar.department_id = ? AND i.dimension_id = ?
    """, (dept_id, dimension_id))
    row = cursor.fetchone()
    conn.close()
    return row["score"] if row else 0.0


def calculate_total_score(department: str, db_path: Optional[str] = None) -> float:
    """
    计算某科室的总分（所有维度所有指标的自评分求和）

    Args:
        department: 科室名称
        db_path: 数据库路径（可选）

    Returns:
        该科室的总分
    """
    if db_path is None:
        db_path = get_db_path()

    dept_id = _get_department_id(db_path, department)
    if not dept_id:
        return 0.0

    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT COALESCE(SUM(ar.self_score), 0) as score
        FROM assessment_records ar
        WHERE ar.department_id = ?
    """, (dept_id,))
    row = cursor.fetchone()
    conn.close()
    return row["score"] if row else 0.0


def calculate_gap(department: str, db_path: Optional[str] = None) -> list:
    """
    计算某科室所有指标的差距分（max_score - self_score）

    Args:
        department: 科室名称
        db_path: 数据库路径（可选）

    Returns:
        包含各指标差距分信息的列表
    """
    if db_path is None:
        db_path = get_db_path()

    dept_id = _get_department_id(db_path, department)
    if not dept_id:
        return []

    weights = _get_dimension_weights(db_path)
    sum_weights = _get_sum_weights(db_path)

    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT
            i.id as indicator_id,
            i.code,
            i.name,
            i.dimension_id,
            d.name as dimension_name,
            i.max_score,
            ar.self_score,
            (i.max_score - COALESCE(ar.self_score, 0)) as gap,
            ((i.max_score - COALESCE(ar.self_score, 0)) * d.weight / ?) as priority
        FROM indicators i
        JOIN dimensions d ON i.dimension_id = d.id
        LEFT JOIN assessment_records ar ON ar.indicator_id = i.id AND ar.department_id = ?
        ORDER BY gap DESC
    """, (sum_weights, dept_id))
    rows = cursor.fetchall()
    conn.close()

    gaps = []
    for row in rows:
        gaps.append(IndicatorScore(
            indicator_id=row["indicator_id"],
            code=row["code"],
            name=row["name"],
            dimension_id=row["dimension_id"],
            dimension_name=row["dimension_name"],
            max_score=row["max_score"],
            self_score=row["self_score"],
            gap=row["gap"],
            priority=row["priority"]
        ))
    return gaps


def calculate_priority(department: str, db_path: Optional[str] = None) -> list:
    """
    计算某科室所有指标的整改优先级 = gap * dimension_weight / sum(weights)

    优先级数值越大表示越需要优先整改

    Args:
        department: 科室名称
        db_path: 数据库路径（可选）

    Returns:
        按优先级降序排列的指标列表
    """
    gaps = calculate_gap(department, db_path)
    # 已按 priority 降序排列（来自 calculate_gap 的 SQL）
    return sorted(gaps, key=lambda x: x.priority, reverse=True)


def get_top_gaps(department: str, top_n: int = 10, db_path: Optional[str] = None) -> list:
    """
    返回差距最大的N项指标

    Args:
        department: 科室名称
        top_n: 返回前N项
        db_path: 数据库路径（可选）

    Returns:
        差距最大的N项指标列表
    """
    gaps = calculate_gap(department, db_path)
    return gaps[:top_n]


def get_department_summary(department: str, db_path: Optional[str] = None) -> Optional[DepartmentSummary]:
    """
    返回科室自评摘要（各维度得分、差距、优先级）

    Args:
        department: 科室名称
        db_path: 数据库路径（可选）

    Returns:
        科室自评摘要对象，如果科室不存在则返回None
    """
    if db_path is None:
        db_path = get_db_path()

    dept_id = _get_department_id(db_path, department)
    if not dept_id:
        return None

    weights = _get_dimension_weights(db_path)
    sum_weights = _get_sum_weights(db_path)

    conn = get_connection(db_path)
    cursor = conn.cursor()

    # 获取科室名称
    cursor.execute("SELECT name FROM departments WHERE id = ?", (dept_id,))
    dept_row = cursor.fetchone()
    department_name = dept_row["name"] if dept_row else department

    # 获取各维度得分
    cursor.execute("""
        SELECT
            d.id as dimension_id,
            d.name as dimension_name,
            d.weight,
            COALESCE(SUM(ar.self_score), 0) as self_score,
            SUM(i.max_score) as total_max_score,
            SUM(i.max_score) - COALESCE(SUM(ar.self_score), 0) as gap
        FROM dimensions d
        LEFT JOIN indicators i ON i.dimension_id = d.id
        LEFT JOIN assessment_records ar ON ar.indicator_id = i.id AND ar.department_id = ?
        GROUP BY d.id
    """, (dept_id,))
    dim_rows = cursor.fetchall()

    # 计算总分和总差距
    cursor.execute("""
        SELECT
            COALESCE(SUM(ar.self_score), 0) as total_score,
            SUM(i.max_score) as total_max_score
        FROM indicators i
        LEFT JOIN assessment_records ar ON ar.indicator_id = i.id AND ar.department_id = ?
    """, (dept_id,))
    total_row = cursor.fetchone()
    total_score = total_row["total_score"] if total_row else 0.0
    total_max_score = total_row["total_max_score"] if total_row else 0.0
    overall_gap = total_max_score - total_score
    pass_rate = (total_score / total_max_score * 100) if total_max_score > 0 else 0.0

    #统计已评估指标数
    cursor.execute("""
        SELECT COUNT(*) as assessed FROM assessment_records WHERE department_id = ?
    """, (dept_id,))
    assessed_row = cursor.fetchone()
    total_indicators = assessed_row["assessed"] if assessed_row else 0

    conn.close()

    # 构建维度得分列表
    dimension_scores = []
    for row in dim_rows:
        dim_max = row["total_max_score"] if row["total_max_score"] else 0
        dim_score = row["self_score"]
        dim_gap = row["gap"] if row["gap"] else 0
        dim_pass_rate = (dim_score / dim_max * 100) if dim_max > 0 else 0.0
        dimension_scores.append(DimensionScore(
            dimension_id=row["dimension_id"],
            dimension_name=row["dimension_name"],
            weight=row["weight"],
            total_max_score=dim_max,
            self_score=dim_score,
            gap=dim_gap,
            pass_rate=dim_pass_rate
        ))

    # 获取差距最大的指标
    top_gaps = get_top_gaps(department, 10, db_path)

    return DepartmentSummary(
        department_id=dept_id,
        department_name=department_name,
        total_score=total_score,
        total_max_score=total_max_score,
        overall_gap=overall_gap,
        pass_rate=pass_rate,
        dimensions=dimension_scores,
        top_gaps=top_gaps
    )


def calculate_pass_rate(department: str, dimension_id: Optional[int] = None, db_path: Optional[str] = None) -> dict:
    """
    计算科室某维度的达标率

    达标标准：自评分 >= 最高分 * pass_threshold（默认90%）
    从配置中读取 pass_threshold，默认90.0

    Args:
        department: 科室名称
        dimension_id: 维度ID（不指定则计算全科室）
        db_path: 数据库路径（可选）

    Returns:
        包含达标率信息的字典
    """
    from src.config_manager import get_config_value

    if db_path is None:
        db_path = get_db_path()

    dept_id = _get_department_id(db_path, department)
    if not dept_id:
        return {"error": f"科室 '{department}' 不存在"}

    # 从配置获取达标阈值
    pass_threshold_pct = get_config_value("assessment.pass_threshold", 90.0)
    pass_threshold = pass_threshold_pct / 100.0

    conn = get_connection(db_path)
    cursor = conn.cursor()

    if dimension_id is not None:
        # 计算特定维度的达标率
        cursor.execute("""
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN COALESCE(ar.self_score, 0) >= i.max_score * ? THEN 1 ELSE 0 END) as passed
            FROM indicators i
            LEFT JOIN assessment_records ar ON ar.indicator_id = i.id AND ar.department_id = ?
            WHERE i.dimension_id = ? AND i.is_active = 1
        """, (pass_threshold, dept_id, dimension_id))

        row = cursor.fetchone()
        total = row["total"] if row else 0
        passed = row["passed"] if row else 0
        pass_rate = (passed / total * 100) if total > 0 else 0.0

        # 获取该维度信息
        cursor.execute("SELECT name FROM dimensions WHERE id = ?", (dimension_id,))
        dim_row = cursor.fetchone()
        dimension_name = dim_row["name"] if dim_row else "未知"

        conn.close()

        return {
            "department": department,
            "dimension_id": dimension_id,
            "dimension_name": dimension_name,
            "total_indicators": total,
            "passed_indicators": passed,
            "pass_rate": pass_rate,
            "pass_threshold_pct": pass_threshold_pct
        }
    else:
        # 计算全科室各维度的达标率
        cursor.execute("""
            SELECT
                d.id as dimension_id,
                d.name as dimension_name,
                COUNT(i.id) as total,
                SUM(CASE WHEN COALESCE(ar.self_score, 0) >= i.max_score * ? THEN 1 ELSE 0 END) as passed
            FROM dimensions d
            LEFT JOIN indicators i ON i.dimension_id = d.id AND i.is_active = 1
            LEFT JOIN assessment_records ar ON ar.indicator_id = i.id AND ar.department_id = ?
            GROUP BY d.id
        """, (pass_threshold, dept_id))

        rows = cursor.fetchall()
        conn.close()

        results = []
        for row in rows:
            total = row["total"] if row["total"] else 0
            passed = row["passed"] if row["passed"] else 0
            pass_rate = (passed / total * 100) if total > 0 else 0.0
            results.append({
                "dimension_id": row["dimension_id"],
                "dimension_name": row["dimension_name"],
                "total_indicators": total,
                "passed_indicators": passed,
                "pass_rate": pass_rate
            })

        # 计算全科室总体达标率
        total_all = sum(r["total_indicators"] for r in results)
        passed_all = sum(r["passed_indicators"] for r in results)
        overall_pass_rate = (passed_all / total_all * 100) if total_all > 0 else 0.0

        return {
            "department": department,
            "overall_pass_rate": overall_pass_rate,
            "dimensions": results,
            "pass_threshold_pct": pass_threshold_pct
        }


def get_unpassed_indicators(department: str, dimension_id: Optional[int] = None, db_path: Optional[str] = None) -> list:
    """
    获取某科室未达标的指标列表

    Args:
        department: 科室名称
        dimension_id: 维度ID（可选）
        db_path: 数据库路径（可选）

    Returns:
        未达标指标列表
    """
    from src.config_manager import get_config_value

    if db_path is None:
        db_path = get_db_path()

    dept_id = _get_department_id(db_path, department)
    if not dept_id:
        return []

    pass_threshold_pct = get_config_value("assessment.pass_threshold", 90.0)
    pass_threshold = pass_threshold_pct / 100.0

    conn = get_connection(db_path)
    cursor = conn.cursor()

    query = """
        SELECT
            i.id as indicator_id,
            i.code,
            i.name,
            i.dimension_id,
            d.name as dimension_name,
            i.max_score,
            COALESCE(ar.self_score, 0) as self_score,
            (i.max_score * ?) as pass_score_threshold
        FROM indicators i
        JOIN dimensions d ON i.dimension_id = d.id
        LEFT JOIN assessment_records ar ON ar.indicator_id = i.id AND ar.department_id = ?
        WHERE COALESCE(ar.self_score, 0) < i.max_score * ?
        AND i.is_active = 1
    """
    params = [pass_threshold, dept_id, pass_threshold]

    if dimension_id is not None:
        query += " AND i.dimension_id = ?"
        params.append(dimension_id)

    query += " ORDER BY (i.max_score - COALESCE(ar.self_score, 0)) DESC"

    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()

    unpassed = []
    for row in rows:
        gap_from_pass = row["pass_score_threshold"] - row["self_score"]
        unpassed.append({
            "indicator_id": row["indicator_id"],
            "code": row["code"],
            "name": row["name"],
            "dimension_id": row["dimension_id"],
            "dimension_name": row["dimension_name"],
            "max_score": row["max_score"],
            "self_score": row["self_score"],
            "pass_threshold": row["pass_score_threshold"],
            "gap_from_pass": gap_from_pass
        })

    return unpassed


def hospital_pass_rate_summary(db_path: Optional[str] = None) -> dict:
    """
    全院各维度达标率汇总

    Args:
        db_path: 数据库路径（可选）

    Returns:
        全院达标率汇总字典
    """
    from src.config_manager import get_config_value

    if db_path is None:
        db_path = get_db_path()

    pass_threshold_pct = get_config_value("assessment.pass_threshold", 90.0)
    pass_threshold = pass_threshold_pct / 100.0

    conn = get_connection(db_path)
    cursor = conn.cursor()

    # 获取各科室各维度的达标情况
    cursor.execute("""
        SELECT
            dept.id as department_id,
            dept.name as department_name,
            d.id as dimension_id,
            d.name as dimension_name,
            COUNT(i.id) as total,
            SUM(CASE WHEN COALESCE(ar.self_score, 0) >= i.max_score * ? THEN 1 ELSE 0 END) as passed
        FROM departments dept
        CROSS JOIN dimensions d
        LEFT JOIN indicators i ON i.dimension_id = d.id AND i.is_active = 1
        LEFT JOIN assessment_records ar ON ar.indicator_id = i.id AND ar.department_id = dept.id
        GROUP BY dept.id, d.id
        ORDER BY dept.name, d.id
    """, (pass_threshold,))

    rows = cursor.fetchall()
    conn.close()

    # 按科室汇总
    dept_data = {}
    for row in rows:
        dept_name = row["department_name"]
        if dept_name not in dept_data:
            dept_data[dept_name] = {
                "department_name": dept_name,
                "dimensions": {},
                "overall_total": 0,
                "overall_passed": 0
            }

        total = row["total"] if row["total"] else 0
        passed = row["passed"] if row["passed"] else 0
        pass_rate = (passed / total * 100) if total > 0 else 0.0

        dept_data[dept_name]["dimensions"][row["dimension_name"]] = {
            "total": total,
            "passed": passed,
            "pass_rate": pass_rate
        }
        dept_data[dept_name]["overall_total"] += total
        dept_data[dept_name]["overall_passed"] += passed

    # 计算各科室总体达标率
    result = []
    for dept_name, data in sorted(dept_data.items()):
        overall_rate = (data["overall_passed"] / data["overall_total"] * 100) if data["overall_total"] > 0 else 0.0
        result.append({
            "department_name": dept_name,
            "overall_pass_rate": overall_rate,
            "dimensions": data["dimensions"],
            "overall_total": data["overall_total"],
            "overall_passed": data["overall_passed"]
        })

    # 全院汇总
    total_all = sum(r["overall_total"] for r in result)
    passed_all = sum(r["overall_passed"] for r in result)
    hospital_pass_rate = (passed_all / total_all * 100) if total_all > 0 else 0.0

    return {
        "hospital_pass_rate": hospital_pass_rate,
        "departments": result,
        "pass_threshold_pct": pass_threshold_pct
    }


if __name__ == "__main__":
    # 测试代码
    import sys
    if len(sys.argv) > 1:
        dept = sys.argv[1]
        summary = get_department_summary(dept)
        if summary:
            print(f"科室: {summary.department_name}")
            print(f"总分: {summary.total_score}/{summary.total_max_score}")
            print(f"差距: {summary.overall_gap}")
            print(f"达标率: {summary.pass_rate:.1f}%")
            print("\n各维度得分:")
            for dim in summary.dimensions:
                print(f"  {dim.dimension_name}: {dim.self_score}/{dim.total_max_score} (差距: {dim.gap}, 达标率: {dim.pass_rate:.1f}%)")
            print("\n差距最大指标:")
            for gap in summary.top_gaps[:5]:
                print(f"  {gap.code} {gap.name}: {gap.gap}分 (优先级: {gap.priority:.4f})")
        else:
            print(f"科室 '{dept}' 不存在")
    else:
        print("用法: python scoring_engine.py <科室名称>")