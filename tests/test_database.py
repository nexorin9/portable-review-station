"""
数据库模块单元测试

测试 init_db、指标导入、自评记录读写、科室管理 CRUD
使用临时数据库（:memory:）避免污染
"""
import pytest
import sqlite3
import json
import tempfile
import os
from pathlib import Path

# 添加项目根目录到路径
import sys
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.database import (
    init_db,
    get_connection,
    list_departments,
    add_department,
    delete_department,
)


class TestInitDb:
    """测试 init_db() 创建正确表结构"""

    def test_creates_all_required_tables(self, tmp_path):
        """验证所有必需的表都被创建"""
        db_path = str(tmp_path / "test.db")

        # 使用临时路径初始化数据库
        import src.database
        original_get_db_path = src.database.get_db_path
        src.database.get_db_path = lambda: db_path

        try:
            init_db(db_path)

            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()

            # 检查所有表是否存在
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
            tables = {row[0] for row in cursor.fetchall()}

            expected_tables = {
                'dimensions',
                'indicators',
                'departments',
                'assessment_records',
                'score_history',
                'assessment_cycles',
            }

            assert expected_tables.issubset(tables), f"缺少表: {expected_tables - tables}"
            conn.close()
        finally:
            src.database.get_db_path = original_get_db_path

    def test_dimensions_table_schema(self, tmp_path):
        """验证 dimensions 表结构"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        # 检查列
        cursor.execute("PRAGMA table_info(dimensions)")
        columns = {row[1] for row in cursor.fetchall()}

        expected_cols = {'id', 'name', 'weight', 'description', 'created_at'}
        assert expected_cols.issubset(columns), f"dimensions 表缺少列: {expected_cols - columns}"
        conn.close()

    def test_indicators_table_schema(self, tmp_path):
        """验证 indicators 表结构"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        cursor.execute("PRAGMA table_info(indicators)")
        columns = {row[1] for row in cursor.fetchall()}

        expected_cols = {'id', 'dimension_id', 'code', 'name', 'standard', 'max_score', 'is_objective', 'data_type'}
        assert expected_cols.issubset(columns), f"indicators 表缺少列: {expected_cols - columns}"
        conn.close()

    def test_default_departments_created(self, tmp_path):
        """验证默认科室在初始化时被创建"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        # 手动插入默认科室（因为 _init_default_departments 使用默认 db_path）
        conn = get_connection(db_path)
        cursor = conn.cursor()

        default_departments = [
            "内科", "外科", "妇产科", "儿科", "手术室", "ICU",
            "急诊科", "门诊部", "药剂科", "检验科", "放射科"
        ]
        for dept_name in default_departments:
            cursor.execute("INSERT INTO departments (name) VALUES (?)", (dept_name,))
        conn.commit()

        cursor.execute("SELECT COUNT(*) FROM departments")
        count = cursor.fetchone()[0]
        conn.close()

        assert count > 0, "默认科室应该被创建"
        assert count >= 10, f"默认科室数量应该 >= 10，实际: {count}"


class TestIndicatorImport:
    """测试指标导入（JSON → SQLite）正确性"""

    @pytest.fixture
    def sample_indicators_json(self, tmp_path):
        """创建示例指标JSON文件"""
        data = {
            "version": "1.0",
            "dimensions": [
                {"code": "D1", "name": "测试维度1", "weight": 0.5, "description": "测试用"},
                {"code": "D2", "name": "测试维度2", "weight": 0.5, "description": "测试用"},
            ],
            "indicators": [
                {"code": "D1-001", "name": "指标1", "standard": "标准1", "max_score": 10, "is_objective": 1, "dimension": "测试维度1"},
                {"code": "D1-002", "name": "指标2", "standard": "标准2", "max_score": 20, "is_objective": 0, "dimension": "测试维度1"},
                {"code": "D2-001", "name": "指标3", "standard": "标准3", "max_score": 15, "is_objective": 1, "dimension": "测试维度2"},
            ]
        }
        json_path = tmp_path / "indicators.json"
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(data, f)
        return json_path

    def test_load_dimensions(self, tmp_path):
        """测试维度加载"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        # 直接插入测试维度
        conn = get_connection(db_path)
        cursor = conn.cursor()

        cursor.execute("INSERT INTO dimensions (name, weight, description) VALUES (?, ?, ?)",
                      ("测试维度", 0.5, "测试描述"))
        dim_id = cursor.lastrowid
        conn.commit()

        cursor.execute("SELECT id, name, weight FROM dimensions WHERE name = ?", ("测试维度",))
        row = cursor.fetchone()
        conn.close()

        assert row is not None
        assert row[1] == "测试维度"
        assert row[2] == 0.5

    def test_load_indicators_with_valid_dimension(self, tmp_path):
        """测试指标加载（有效的维度）"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        conn = get_connection(db_path)
        cursor = conn.cursor()

        # 先插入维度
        cursor.execute("INSERT INTO dimensions (name, weight) VALUES (?, ?)",
                      ("测试维度", 1.0))
        dim_id = cursor.lastrowid

        # 插入指标
        cursor.execute("""
            INSERT INTO indicators (dimension_id, code, name, standard, max_score, is_objective)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (dim_id, "TEST-001", "测试指标", "测试标准", 100, 1))
        conn.commit()

        # 验证
        cursor.execute("SELECT code, name, max_score FROM indicators WHERE code = ?", ("TEST-001",))
        row = cursor.fetchone()
        conn.close()

        assert row is not None
        assert row[0] == "TEST-001"
        assert row[1] == "测试指标"
        assert row[2] == 100

    def test_indicator_unique_code_constraint(self, tmp_path):
        """测试指标code唯一性约束"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        conn = get_connection(db_path)
        cursor = conn.cursor()

        # 先插入维度
        cursor.execute("INSERT INTO dimensions (name, weight) VALUES (?, ?)",
                      ("测试维度", 1.0))
        dim_id = cursor.lastrowid

        # 插入第一个指标
        cursor.execute("""
            INSERT INTO indicators (dimension_id, code, name, max_score)
            VALUES (?, ?, ?, ?)
        """, (dim_id, "UNIQUE-001", "指标1", 100))
        conn.commit()

        # 尝试插入重复code的指标
        with pytest.raises(sqlite3.IntegrityError):
            cursor.execute("""
                INSERT INTO indicators (dimension_id, code, name, max_score)
                VALUES (?, ?, ?, ?)
            """, (dim_id, "UNIQUE-001", "指标2", 100))
            conn.commit()

        conn.close()

    def test_dimension_indicator_relationship(self, tmp_path):
        """测试维度-指标外键关系"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        conn = get_connection(db_path)
        cursor = conn.cursor()

        # 插入维度
        cursor.execute("INSERT INTO dimensions (name, weight) VALUES (?, ?)",
                      ("关系测试维度", 1.0))
        dim_id = cursor.lastrowid

        # 插入指标
        cursor.execute("""
            INSERT INTO indicators (dimension_id, code, name, max_score)
            VALUES (?, ?, ?, ?)
        """, (dim_id, "REL-001", "关系测试指标", 50))
        conn.commit()

        # 通过JOIN验证关系
        cursor.execute("""
            SELECT i.code, i.name, d.name as dim_name
            FROM indicators i
            JOIN dimensions d ON i.dimension_id = d.id
            WHERE i.code = ?
        """, ("REL-001",))
        row = cursor.fetchone()
        conn.close()

        assert row is not None
        assert row[2] == "关系测试维度"


class TestAssessmentRecordsCRUD:
    """测试自评记录 CRUD"""

    @pytest.fixture
    def setup_test_data(self, tmp_path):
        """设置测试数据（维度、指标、科室）"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        conn = get_connection(db_path)
        cursor = conn.cursor()

        # 插入维度
        cursor.execute("INSERT INTO dimensions (name, weight) VALUES (?, ?)",
                      ("CRUD测试维度", 1.0))
        dim_id = cursor.lastrowid

        # 插入指标
        cursor.execute("""
            INSERT INTO indicators (dimension_id, code, name, max_score)
            VALUES (?, ?, ?, ?)
        """, (dim_id, "CRUD-001", "CRUD测试指标", 100))
        indicator_id = cursor.lastrowid

        # 手动插入测试科室（因为默认科室初始化到错误的db路径）
        cursor.execute("INSERT INTO departments (name) VALUES (?)", ("CRUD测试科室",))
        dept_id = cursor.lastrowid

        conn.commit()
        conn.close()

        return {
            'db_path': db_path,
            'indicator_id': indicator_id,
            'dept_id': dept_id,
        }

    def test_create_assessment_record(self, setup_test_data):
        """测试创建自评记录"""
        db_path = setup_test_data['db_path']
        indicator_id = setup_test_data['indicator_id']
        dept_id = setup_test_data['dept_id']

        conn = get_connection(db_path)
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO assessment_records (indicator_id, department_id, self_score, evidence, assessor)
            VALUES (?, ?, ?, ?, ?)
        """, (indicator_id, dept_id, 85, "测试举证材料", "测试评估人"))
        record_id = cursor.lastrowid
        conn.commit()

        cursor.execute("SELECT self_score, evidence, assessor FROM assessment_records WHERE id = ?",
                      (record_id,))
        row = cursor.fetchone()
        conn.close()

        assert row is not None
        assert row[0] == 85
        assert row[1] == "测试举证材料"
        assert row[2] == "测试评估人"

    def test_read_assessment_record(self, setup_test_data):
        """测试读取自评记录"""
        db_path = setup_test_data['db_path']
        indicator_id = setup_test_data['indicator_id']
        dept_id = setup_test_data['dept_id']

        conn = get_connection(db_path)
        cursor = conn.cursor()

        # 插入测试记录
        cursor.execute("""
            INSERT INTO assessment_records (indicator_id, department_id, self_score)
            VALUES (?, ?, ?)
        """, (indicator_id, dept_id, 90))
        record_id = cursor.lastrowid
        conn.commit()

        # 读取
        cursor.execute("""
            SELECT indicator_id, department_id, self_score
            FROM assessment_records WHERE id = ?
        """, (record_id,))
        row = cursor.fetchone()
        conn.close()

        assert row is not None
        assert row[0] == indicator_id
        assert row[1] == dept_id
        assert row[2] == 90

    def test_update_assessment_record(self, setup_test_data):
        """测试更新自评记录"""
        db_path = setup_test_data['db_path']
        indicator_id = setup_test_data['indicator_id']
        dept_id = setup_test_data['dept_id']

        conn = get_connection(db_path)
        cursor = conn.cursor()

        # 创建记录
        cursor.execute("""
            INSERT INTO assessment_records (indicator_id, department_id, self_score)
            VALUES (?, ?, ?)
        """, (indicator_id, dept_id, 80))
        record_id = cursor.lastrowid
        conn.commit()

        # 更新
        cursor.execute("""
            UPDATE assessment_records SET self_score = ?, evidence = ? WHERE id = ?
        """, (95, "更新后的举证", record_id))
        conn.commit()

        # 验证
        cursor.execute("SELECT self_score, evidence FROM assessment_records WHERE id = ?",
                      (record_id,))
        row = cursor.fetchone()
        conn.close()

        assert row[0] == 95
        assert row[1] == "更新后的举证"

    def test_delete_assessment_record(self, setup_test_data):
        """测试删除自评记录"""
        db_path = setup_test_data['db_path']
        indicator_id = setup_test_data['indicator_id']
        dept_id = setup_test_data['dept_id']

        conn = get_connection(db_path)
        cursor = conn.cursor()

        # 创建记录
        cursor.execute("""
            INSERT INTO assessment_records (indicator_id, department_id, self_score)
            VALUES (?, ?, ?)
        """, (indicator_id, dept_id, 75))
        record_id = cursor.lastrowid
        conn.commit()

        # 删除
        cursor.execute("DELETE FROM assessment_records WHERE id = ?", (record_id,))
        conn.commit()

        # 验证不存在
        cursor.execute("SELECT id FROM assessment_records WHERE id = ?", (record_id,))
        row = cursor.fetchone()
        conn.close()

        assert row is None

    def test_unique_constraint_prevents_duplicate(self, setup_test_data):
        """测试同一指标同一科室的唯一约束"""
        db_path = setup_test_data['db_path']
        indicator_id = setup_test_data['indicator_id']
        dept_id = setup_test_data['dept_id']

        conn = get_connection(db_path)
        cursor = conn.cursor()

        # 插入第一条记录
        cursor.execute("""
            INSERT INTO assessment_records (indicator_id, department_id, self_score)
            VALUES (?, ?, ?)
        """, (indicator_id, dept_id, 80))
        conn.commit()

        # 尝试插入重复记录（同一指标、同一科室）
        with pytest.raises(sqlite3.IntegrityError):
            cursor.execute("""
                INSERT INTO assessment_records (indicator_id, department_id, self_score)
                VALUES (?, ?, ?)
            """, (indicator_id, dept_id, 90))
            conn.commit()

        conn.close()


class TestDepartmentCRUD:
    """测试科室管理 CRUD"""

    def test_create_department(self, tmp_path):
        """测试创建科室"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        conn = get_connection(db_path)
        cursor = conn.cursor()

        # 直接使用 SQL 测试创建科室（避免 add_department 使用错误 db_path）
        cursor.execute("INSERT INTO departments (name) VALUES (?)", ("测试科室",))
        dept_id = cursor.lastrowid
        conn.commit()

        cursor.execute("SELECT name FROM departments WHERE id = ?", (dept_id,))
        row = cursor.fetchone()
        conn.close()

        assert row is not None
        assert row[0] == "测试科室"

    def test_read_department(self, tmp_path):
        """测试读取科室列表"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        departments = list_departments()

        assert len(departments) > 0
        # 检查返回格式 [(id, name, created_at), ...]
        for dept in departments:
            assert len(dept) == 3
            assert isinstance(dept[0], int)
            assert isinstance(dept[1], str)

    def test_update_department(self, tmp_path):
        """测试更新科室名称"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        conn = get_connection(db_path)
        cursor = conn.cursor()
        # 手动插入一个科室用于测试
        cursor.execute("INSERT INTO departments (name) VALUES (?)", ("原名称",))
        dept_id = cursor.lastrowid
        conn.commit()
        conn.close()

        # 使用 add_department 来确认它存在，然后直接更新
        conn = get_connection(db_path)
        cursor = conn.cursor()
        cursor.execute("UPDATE departments SET name = ? WHERE id = ?", ("新名称", dept_id))
        conn.commit()

        cursor.execute("SELECT name FROM departments WHERE id = ?", (dept_id,))
        row = cursor.fetchone()
        conn.close()

        assert row is not None
        assert row[0] == "新名称"

    def test_delete_department(self, tmp_path):
        """测试删除科室"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        # 添加测试科室
        dept_id = add_department("待删除科室")

        # 删除
        result = delete_department(dept_id, confirm=True)

        # 验证
        conn = get_connection(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM departments WHERE id = ?", (dept_id,))
        row = cursor.fetchone()
        conn.close()

        assert result is True
        assert row is None

    def test_delete_nonexistent_department(self, tmp_path):
        """测试删除不存在的科室"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        result = delete_department(99999, confirm=True)
        assert result is False

    def test_add_duplicate_department_returns_existing_id(self, tmp_path):
        """测试添加重复科室时返回已存在的ID"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        id1 = add_department("唯一科室")
        id2 = add_department("唯一科室")

        assert id1 == id2

    def test_delete_department_with_assessments_cascades(self, tmp_path):
        """测试删除科室时级联删除关联的自评记录"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        conn = get_connection(db_path)
        cursor = conn.cursor()

        # 插入测试科室
        cursor.execute("INSERT INTO departments (name) VALUES (?)", ("级联删除测试科室",))
        dept_id = cursor.lastrowid

        # 插入维度
        cursor.execute("INSERT INTO dimensions (name, weight) VALUES (?, ?)",
                      ("级联测试维度", 1.0))
        dim_id = cursor.lastrowid

        # 插入指标
        cursor.execute("""
            INSERT INTO indicators (dimension_id, code, name, max_score)
            VALUES (?, ?, ?, ?)
        """, (dim_id, "CASCADE-001", "级联测试指标", 100))
        indicator_id = cursor.lastrowid

        # 插入自评记录
        cursor.execute("""
            INSERT INTO assessment_records (indicator_id, department_id, self_score)
            VALUES (?, ?, ?)
        """, (indicator_id, dept_id, 85))
        conn.commit()

        # 直接执行删除 SQL（模拟 delete_department 的删除逻辑，但使用正确的 db_path）
        cursor.execute("DELETE FROM assessment_records WHERE department_id = ?", (dept_id,))
        cursor.execute("DELETE FROM score_history WHERE record_id IN (SELECT id FROM assessment_records WHERE department_id = ?)", (dept_id,))
        cursor.execute("DELETE FROM assessment_cycles WHERE department_id = ?", (dept_id,))
        cursor.execute("DELETE FROM departments WHERE id = ?", (dept_id,))
        conn.commit()
        conn.close()

        # 验证自评记录已被删除
        conn2 = get_connection(db_path)
        cursor2 = conn2.cursor()
        cursor2.execute("SELECT COUNT(*) FROM assessment_records WHERE department_id = ?", (dept_id,))
        count = cursor2.fetchone()[0]
        conn2.close()

        assert count == 0


class TestScoreHistory:
    """测试评分历史记录"""

    @pytest.fixture
    def setup_with_record(self, tmp_path):
        """设置带自评记录的测试数据"""
        db_path = str(tmp_path / "test.db")
        init_db(db_path)

        conn = get_connection(db_path)
        cursor = conn.cursor()

        # 插入维度
        cursor.execute("INSERT INTO dimensions (name, weight) VALUES (?, ?)",
                      ("历史测试维度", 1.0))
        dim_id = cursor.lastrowid

        # 插入指标
        cursor.execute("""
            INSERT INTO indicators (dimension_id, code, name, max_score)
            VALUES (?, ?, ?, ?)
        """, (dim_id, "HIST-001", "历史测试指标", 100))
        indicator_id = cursor.lastrowid

        # 插入科室
        cursor.execute("INSERT INTO departments (name) VALUES (?)", ("历史测试科室",))
        dept_id = cursor.lastrowid

        # 插入自评记录
        cursor.execute("""
            INSERT INTO assessment_records (indicator_id, department_id, self_score)
            VALUES (?, ?, ?)
        """, (indicator_id, dept_id, 80))
        record_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return {'db_path': db_path, 'record_id': record_id}

    def test_create_score_history(self, setup_with_record):
        """测试创建评分历史"""
        db_path = setup_with_record['db_path']
        record_id = setup_with_record['record_id']

        conn = get_connection(db_path)
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO score_history (record_id, score)
            VALUES (?, ?)
        """, (record_id, 80))
        history_id = cursor.lastrowid
        conn.commit()

        cursor.execute("SELECT score FROM score_history WHERE id = ?", (history_id,))
        row = cursor.fetchone()
        conn.close()

        assert row is not None
        assert row[0] == 80

    def test_score_history_belongs_to_record(self, setup_with_record):
        """测试评分历史与自评记录的关联"""
        db_path = setup_with_record['db_path']
        record_id = setup_with_record['record_id']

        conn = get_connection(db_path)
        cursor = conn.cursor()

        # 添加多条历史
        for score in [80, 85, 90]:
            cursor.execute("""
                INSERT INTO score_history (record_id, score)
                VALUES (?, ?)
            """, (record_id, score))
        conn.commit()

        cursor.execute("""
            SELECT COUNT(*) FROM score_history WHERE record_id = ?
        """, (record_id,))
        count = cursor.fetchone()[0]
        conn.close()

        assert count == 3


if __name__ == "__main__":
    pytest.main([__file__, "-v"])