"""
数据库模块 - 医院等级评审指标数据库
"""
import sqlite3
import os
from pathlib import Path
from typing import Optional


def get_db_path() -> str:
    """返回数据库文件路径 data/review.db"""
    project_root = Path(__file__).parent.parent
    db_dir = project_root / "data"
    db_dir.mkdir(exist_ok=True)
    return str(db_dir / "review.db")


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """获取数据库连接"""
    if db_path is None:
        db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Optional[str] = None) -> None:
    """
    初始化数据库，创建评审指标体系所需表结构

    表结构：
    - dimensions: 评审维度（医疗质量、患者安全、护理管理等）
    - indicators: 指标项（具体评审指标）
    - departments: 科室表
    - assessment_records: 自评记录
    - score_history: 评分历史
    """
    if db_path is None:
        db_path = get_db_path()

    conn = get_connection(db_path)
    cursor = conn.cursor()

    # 维度表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS dimensions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            weight REAL NOT NULL DEFAULT 1.0,
            description TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 指标项表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS indicators (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dimension_id INTEGER NOT NULL,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            standard TEXT,
            max_score REAL NOT NULL DEFAULT 100.0,
            is_objective INTEGER DEFAULT 0,
            data_type TEXT DEFAULT 'numeric',
            FOREIGN KEY (dimension_id) REFERENCES dimensions(id)
        )
    """)

    # 科室表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS departments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 自评记录表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS assessment_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            indicator_id INTEGER NOT NULL,
            department_id INTEGER NOT NULL,
            self_score REAL,
            evidence TEXT,
            assessor TEXT,
            assessed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (indicator_id) REFERENCES indicators(id),
            FOREIGN KEY (department_id) REFERENCES departments(id),
            UNIQUE(indicator_id, department_id)
        )
    """)

    # 评分历史表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS score_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            record_id INTEGER NOT NULL,
            score REAL NOT NULL,
            changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (record_id) REFERENCES assessment_records(id)
        )
    """)

    # 自评周期表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS assessment_cycles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            department_id INTEGER NOT NULL UNIQUE,
            cycle_months INTEGER DEFAULT 6,
            last_assessment_date TIMESTAMP,
            next_due_date TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (department_id) REFERENCES departments(id)
        )
    """)

    conn.commit()
    conn.close()

    # 自动创建默认科室列表（仅当科室表为空时）
    _init_default_departments(db_path)


def _init_default_departments(db_path: Optional[str] = None) -> None:
    """初始化默认科室列表（如果科室表为空）"""
    default_departments = [
        "内科", "外科", "妇产科", "儿科", "手术室", "ICU",
        "急诊科", "门诊部", "药剂科", "检验科", "放射科",
        "超声科", "心电图科", "麻醉科", "康复科",
        "医务科", "护理部", "院感科", "病案室", "信息科"
    ]

    conn = get_connection(db_path)
    cursor = conn.cursor()

    # 检查是否已有科室
    cursor.execute("SELECT COUNT(*) FROM departments")
    count = cursor.fetchone()[0]

    if count == 0:
        for dept_name in default_departments:
            try:
                cursor.execute("INSERT INTO departments (name) VALUES (?)", (dept_name,))
            except sqlite3.IntegrityError:
                # 忽略重复插入
                pass
        conn.commit()
        print(f"✓ 已初始化 {len(default_departments)} 个默认科室")

    conn.close()


def list_departments() -> list:
    """列出所有科室，返回 [(id, name, created_at), ...]"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT id, name, created_at FROM departments ORDER BY name")
    rows = cursor.fetchall()
    conn.close()

    return [(row[0], row[1], row[2]) for row in rows]


def add_department(name: str) -> int:
    """新增科室，返回科室ID"""
    conn = get_connection()
    cursor = conn.cursor()

    # 检查是否已存在
    cursor.execute("SELECT id FROM departments WHERE name = ?", (name,))
    existing = cursor.fetchone()
    if existing:
        conn.close()
        return existing[0]

    cursor.execute("INSERT INTO departments (name) VALUES (?)", (name,))
    dept_id = cursor.lastrowid
    conn.commit()
    conn.close()

    return dept_id


def delete_department(id: int, confirm: bool = True) -> bool:
    """删除科室（含确认提示），返回是否成功"""
    if not confirm:
        return False

    conn = get_connection()
    cursor = conn.cursor()

    # 检查是否存在
    cursor.execute("SELECT name FROM departments WHERE id = ?", (id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return False

    dept_name = row[0]

    # 删除关联的自评记录
    cursor.execute("DELETE FROM assessment_records WHERE department_id = ?", (id,))
    # 删除关联的评分历史
    cursor.execute("""
        DELETE FROM score_history WHERE record_id IN (
            SELECT id FROM assessment_records WHERE department_id = ?
        )
    """, (id,))
    # 删除关联的评估周期
    cursor.execute("DELETE FROM assessment_cycles WHERE department_id = ?", (id,))
    # 删除科室
    cursor.execute("DELETE FROM departments WHERE id = ?", (id,))

    conn.commit()
    conn.close()

    return True


if __name__ == "__main__":
    # 初始化数据库
    init_db()
    print(f"数据库初始化完成: {get_db_path()}")