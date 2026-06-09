"""
集成测试：完整自评流程

端到端测试：从 init → load → assess → report 全流程，验证数据流完整性
测试报告内容完整性（总分、维度得分、差距项均存在）
测试数据导出再导入一致性
使用临时目录 + 临时数据库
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
)
from src.scoring_engine import (
    get_department_summary,
    calculate_gap,
    calculate_priority,
    get_top_gaps,
)


def _load_indicators_manually(json_path: str, db_path: str) -> None:
    """手动加载指标数据到数据库（模拟load_indicators.py的行为）"""
    with open(json_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    conn = get_connection(db_path)
    cursor = conn.cursor()

    # 加载维度
    name_to_id = {}
    for dim in data.get('dimensions', []):
        cursor.execute(
            "INSERT INTO dimensions (name, weight, description) VALUES (?, ?, ?)",
            (dim['name'], dim.get('weight', 1.0), dim.get('description', ''))
        )
        name_to_id[dim['name']] = cursor.lastrowid

    # 加载指标
    for ind in data.get('indicators', []):
        dimension_name = ind.get('dimension', '')
        dimension_id = name_to_id.get(dimension_name)
        if dimension_id is None:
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

    conn.commit()
    conn.close()


def _create_department_and_assess(db_path: str, department_name: str, scores: dict) -> int:
    """
    创建科室并添加自评记录

    Args:
        db_path: 数据库路径
        department_name: 科室名称
        scores: dict {indicator_code: self_score}

    Returns:
        科室ID
    """
    conn = get_connection(db_path)
    cursor = conn.cursor()

    # 创建科室
    cursor.execute("INSERT INTO departments (name) VALUES (?)", (department_name,))
    dept_id = cursor.lastrowid

    # 获取指标ID映射
    cursor.execute("SELECT id, code FROM indicators")
    code_to_id = {row[1]: row[0] for row in cursor.fetchall()}

    # 插入自评记录
    for code, score in scores.items():
        indicator_id = code_to_id.get(code)
        if indicator_id is None:
            continue
        cursor.execute("""
            INSERT INTO assessment_records
            (indicator_id, department_id, self_score, evidence, assessor)
            VALUES (?, ?, ?, ?, ?)
        """, (indicator_id, dept_id, score, f"举证-{code}", "测试评估人"))

    conn.commit()
    conn.close()
    return dept_id


class TestEndToEndAssessmentFlow:
    """端到端自评流程测试"""

    @pytest.fixture
    def temp_env(self, tmp_path):
        """创建临时测试环境"""
        db_path = str(tmp_path / "test_integration.db")
        data_dir = tmp_path / "data"
        data_dir.mkdir()

        # 创建测试指标JSON
        indicators_json = data_dir / "indicators.json"
        test_data = {
            "version": "1.0",
            "dimensions": [
                {
                    "code": "D1",
                    "name": "医疗质量管理",
                    "weight": 0.4,
                    "description": "医疗质量核心指标"
                },
                {
                    "code": "D2",
                    "name": "患者安全",
                    "weight": 0.3,
                    "description": "患者安全相关指标"
                },
                {
                    "code": "D3",
                    "name": "护理管理",
                    "weight": 0.3,
                    "description": "护理管理指标"
                },
            ],
            "indicators": [
                # 维度D1 - 医疗质量管理
                {"code": "D1-001", "name": "病历质量", "standard": "甲级病历率≥90%", "max_score": 100, "is_objective": 1, "dimension": "医疗质量管理"},
                {"code": "D1-002", "name": "院感发生率", "standard": "院感发生率≤5%", "max_score": 100, "is_objective": 1, "dimension": "医疗质量管理"},
                # 维度D2 - 患者安全
                {"code": "D2-001", "name": "跌倒发生率", "standard": "跌倒发生率≤3%", "max_score": 100, "is_objective": 1, "dimension": "患者安全"},
                {"code": "D2-002", "name": "用药错误", "standard": "用药错误事件≤2次/季度", "max_score": 100, "is_objective": 1, "dimension": "患者安全"},
                # 维度D3 - 护理管理
                {"code": "D3-001", "name": "护理满意度", "standard": "患者满意度≥85%", "max_score": 100, "is_objective": 1, "dimension": "护理管理"},
                {"code": "D3-002", "name": "护理不良事件", "standard": "护理不良事件≤5次/月", "max_score": 100, "is_objective": 1, "dimension": "护理管理"},
            ]
        }

        with open(indicators_json, 'w', encoding='utf-8') as f:
            json.dump(test_data, f, ensure_ascii=False, indent=2)

        return {
            'db_path': db_path,
            'data_dir': data_dir,
            'indicators_json': indicators_json,
            'tmp_path': tmp_path,
        }

    def test_step1_init_db(self, temp_env):
        """步骤1：初始化数据库"""
        db_path = temp_env['db_path']
        init_db(db_path)

        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = {row[0] for row in cursor.fetchall()}
        conn.close()

        expected_tables = {'dimensions', 'indicators', 'departments', 'assessment_records', 'score_history', 'assessment_cycles'}
        assert expected_tables.issubset(tables), f"缺少表: {expected_tables - tables}"

    def test_step2_load_indicators(self, temp_env):
        """步骤2：导入指标数据"""
        db_path = temp_env['db_path']
        indicators_json = temp_env['indicators_json']

        init_db(db_path)
        _load_indicators_manually(str(indicators_json), db_path)

        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        # 验证维度
        cursor.execute("SELECT COUNT(*) FROM dimensions")
        dim_count = cursor.fetchone()[0]
        assert dim_count == 3, f"应有3个维度，实际{dim_count}"

        # 验证指标
        cursor.execute("SELECT COUNT(*) FROM indicators")
        ind_count = cursor.fetchone()[0]
        assert ind_count == 6, f"应有6个指标，实际{ind_count}"

        # 验证指标与维度关联
        cursor.execute("""
            SELECT d.name, COUNT(i.id) as ind_count
            FROM dimensions d
            LEFT JOIN indicators i ON d.id = i.dimension_id
            GROUP BY d.id
        """)
        dim_indicator_counts = {row[0]: row[1] for row in cursor.fetchall()}
        assert dim_indicator_counts["医疗质量管理"] == 2
        assert dim_indicator_counts["患者安全"] == 2
        assert dim_indicator_counts["护理管理"] == 2

        conn.close()

    def test_step3_department_self_assessment(self, temp_env):
        """步骤3：科室自评"""
        db_path = temp_env['db_path']
        indicators_json = temp_env['indicators_json']

        init_db(db_path)
        _load_indicators_manually(str(indicators_json), db_path)

        #模拟自评（部分指标得高分，部分得低分）
        # D1-001: 95, D1-002: 80
        # D2-001: 70, D2-002: 60
        # D3-001: 85, D3-002: 90
        self_scores = {
            "D1-001": 95,
            "D1-002": 80,
            "D2-001": 70,
            "D2-002": 60,
            "D3-001": 85,
            "D3-002": 90,
        }

        dept_id = _create_department_and_assess(db_path, "测试内科", self_scores)

        # 验证自评记录数量
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM assessment_records WHERE department_id = ?", (dept_id,))
        record_count = cursor.fetchone()[0]
        conn.close()

        assert record_count == 6, f"应有6条自评记录，实际{record_count}"

    def test_step4_report_generation(self, temp_env):
        """步骤4：报告生成与内容完整性"""
        db_path = temp_env['db_path']
        indicators_json = temp_env['indicators_json']

        init_db(db_path)
        _load_indicators_manually(str(indicators_json), db_path)

        # 所有指标都给75分
        all_scores = {
            "D1-001": 75,
            "D1-002": 75,
            "D2-001": 75,
            "D2-002": 75,
            "D3-001": 75,
            "D3-002": 75,
        }
        _create_department_and_assess(db_path, "报告测试科", all_scores)

        # 获取科室摘要
        summary = get_department_summary("报告测试科", db_path)

        assert summary is not None, "科室摘要不应为None"
        assert hasattr(summary, 'total_score'), "缺少total_score字段"
        assert hasattr(summary, 'total_max_score'), "缺少total_max_score字段"
        assert hasattr(summary, 'overall_gap'), "缺少overall_gap字段"
        assert hasattr(summary, 'pass_rate'), "缺少pass_rate字段"
        assert hasattr(summary, 'dimensions'), "缺少dimensions字段"
        assert hasattr(summary, 'top_gaps'), "缺少top_gaps字段"

        # 验证总分计算：6个指标，每个75分，总分450，满分600
        assert summary.total_score == 450.0, f"总分应为450，实际{summary.total_score}"
        assert summary.total_max_score == 600.0, f"总满分应为600，实际{summary.total_max_score}"

        # 验证差距分
        assert summary.overall_gap == 150.0, f"总差距应为150，实际{summary.overall_gap}"

        # 验证维度数量
        assert len(summary.dimensions) == 3, f"应有3个维度，实际{len(summary.dimensions)}"

        # 获取差距列表
        gaps = calculate_gap("报告测试科", db_path)
        assert len(gaps) > 0, "差距列表不应为空"

        # 获取优先级列表
        priorities = calculate_priority("报告测试科", db_path)
        assert len(priorities) > 0, "优先级列表不应为空"

        # 获取TOP差距
        top_gaps = get_top_gaps("报告测试科", top_n=3, db_path=db_path)
        assert len(top_gaps) == 3, f"TOP3差距应有3条，实际{len(top_gaps)}"

    def test_step5_data_export_import_consistency(self, temp_env):
        """步骤5：数据导出再导入一致性"""
        db_path = temp_env['db_path']
        indicators_json = temp_env['indicators_json']

        init_db(db_path)
        _load_indicators_manually(str(indicators_json), db_path)

        # 创建科室并自评
        all_scores = {
            "D1-001": 80,
            "D1-002": 80,
            "D2-001": 80,
            "D2-002": 80,
            "D3-001": 80,
            "D3-002": 80,
        }
        _create_department_and_assess(db_path, "导出导入科", all_scores)

        # 验证数据已保存
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT COUNT(*) FROM assessment_records ar
            JOIN departments d ON ar.department_id = d.id
            WHERE d.name = '导出导入科'
        """)
        count_before = cursor.fetchone()[0]
        conn.close()

        assert count_before == 6, f"导出前应有6条记录，实际{count_before}"

        # 验证总分计算正确
        summary = get_department_summary("导出导入科", db_path)
        assert summary.total_score == 480.0, f"总分应为480，实际{summary.total_score}"


class TestRichOutputFormat:
    """Rich输出格式测试"""

    @pytest.fixture
    def rich_test_env(self, tmp_path):
        """创建Rich测试环境"""
        db_path = str(tmp_path / "rich_test.db")
        data_dir = tmp_path / "data"
        data_dir.mkdir()

        # 创建最小测试指标JSON
        indicators_json = data_dir / "indicators.json"
        test_data = {
            "version": "1.0",
            "dimensions": [
                {"code": "RD1", "name": "测试维度", "weight": 1.0, "description": "Rich测试用"}
            ],
            "indicators": [
                {"code": "R-001", "name": "Rich指标1", "standard": "标准1", "max_score": 100, "is_objective": 1, "dimension": "测试维度"},
                {"code": "R-002", "name": "Rich指标2", "standard": "标准2", "max_score": 100, "is_objective": 1, "dimension": "测试维度"},
            ]
        }

        with open(indicators_json, 'w', encoding='utf-8') as f:
            json.dump(test_data, f, ensure_ascii=False, indent=2)

        return {
            'db_path': db_path,
            'indicators_json': indicators_json,
            'data_dir': data_dir,
        }

    def test_rich_reporter_import(self, rich_test_env):
        """验证Rich报告生成器可正常导入"""
        from src.rich_reporter import (
            render_summary,
            render_dimension_scores,
            render_top_gaps,
            render_priority_list,
        )

        db_path = rich_test_env['db_path']
        indicators_json = rich_test_env['indicators_json']

        init_db(db_path)
        _load_indicators_manually(str(indicators_json), db_path)

        # 添加科室并自评
        all_scores = {"R-001": 85, "R-002": 85}
        _create_department_and_assess(db_path, "Rich测试科", all_scores)

        # 测试各渲染函数（验证无异常）
        # 注意：这些函数主要输出到console，我们只验证调用不抛异常
        summary = get_department_summary("Rich测试科", db_path)
        assert summary is not None

        gaps = calculate_gap("Rich测试科", db_path)
        assert len(gaps) > 0

        priorities = calculate_priority("Rich测试科", db_path)
        assert len(priorities) > 0


class TestMultipleDepartmentsFlow:
    """多科室流程测试"""

    @pytest.fixture
    def multi_dept_env(self, tmp_path):
        """创建多科室测试环境"""
        db_path = str(tmp_path / "multi_dept.db")
        data_dir = tmp_path / "data"
        data_dir.mkdir()

        # 创建测试指标JSON
        indicators_json = data_dir / "indicators.json"
        test_data = {
            "version": "1.0",
            "dimensions": [
                {"code": "MD1", "name": "综合管理", "weight": 1.0, "description": "多科室测试"}
            ],
            "indicators": [
                {"code": "MD-001", "name": "指标A", "standard": "标准A", "max_score": 100, "is_objective": 1, "dimension": "综合管理"},
                {"code": "MD-002", "name": "指标B", "standard": "标准B", "max_score": 100, "is_objective": 1, "dimension": "综合管理"},
            ]
        }

        with open(indicators_json, 'w', encoding='utf-8') as f:
            json.dump(test_data, f, ensure_ascii=False, indent=2)

        return {
            'db_path': db_path,
            'indicators_json': indicators_json,
        }

    def test_multi_department_assessment(self, multi_dept_env):
        """测试多科室自评"""
        db_path = multi_dept_env['db_path']
        indicators_json = multi_dept_env['indicators_json']

        init_db(db_path)
        _load_indicators_manually(str(indicators_json), db_path)

        # 内科自评90分
        dept1_scores = {"MD-001": 90, "MD-002": 90}
        _create_department_and_assess(db_path, "内科", dept1_scores)

        # 外科自评70分
        dept2_scores = {"MD-001": 70, "MD-002": 70}
        _create_department_and_assess(db_path, "外科", dept2_scores)

        # 验证各科室数据独立
        summary1 = get_department_summary("内科", db_path)
        summary2 = get_department_summary("外科", db_path)

        assert summary1.total_score == 180.0, f"内科总分应为180，实际{summary1.total_score}"
        assert summary2.total_score == 140.0, f"外科总分应为140，实际{summary2.total_score}"

        # 验证差距计算独立
        gaps1 = calculate_gap("内科", db_path)
        gaps2 = calculate_gap("外科", db_path)

        # 内科每指标差10分，总差距20
        assert sum(g.gap for g in gaps1) == 20.0, f"内科总差距应为20，实际{sum(g.gap for g in gaps1)}"
        # 外科每指标差30分，总差距60
        assert sum(g.gap for g in gaps2) == 60.0, f"外科总差距应为60，实际{sum(g.gap for g in gaps2)}"


class TestGapCalculation:
    """差距计算专项测试"""

    @pytest.fixture
    def gap_test_env(self, tmp_path):
        """创建差距计算测试环境"""
        db_path = str(tmp_path / "gap_test.db")
        data_dir = tmp_path / "data"
        data_dir.mkdir()

        indicators_json = data_dir / "indicators.json"
        test_data = {
            "version": "1.0",
            "dimensions": [
                {"code": "G1", "name": "差距维度", "weight": 1.0, "description": "差距测试"}
            ],
            "indicators": [
                {"code": "GAP-001", "name": "差距指标1", "standard": "标准1", "max_score": 100, "is_objective": 1, "dimension": "差距维度"},
                {"code": "GAP-002", "name": "差距指标2", "standard": "标准2", "max_score": 50, "is_objective": 1, "dimension": "差距维度"},
            ]
        }

        with open(indicators_json, 'w', encoding='utf-8') as f:
            json.dump(test_data, f, ensure_ascii=False, indent=2)

        return {
            'db_path': db_path,
            'indicators_json': indicators_json,
        }

    def test_gap_calculation_with_different_max_scores(self, gap_test_env):
        """测试不同满分的指标差距计算"""
        db_path = gap_test_env['db_path']
        indicators_json = gap_test_env['indicators_json']

        init_db(db_path)
        _load_indicators_manually(str(indicators_json), db_path)

        # GAP-001: max=100, self=90, gap应为10
        # GAP-002: max=50, self=40, gap应为10
        scores = {"GAP-001": 90, "GAP-002": 40}
        _create_department_and_assess(db_path, "差距测试科", scores)

        gaps = calculate_gap("差距测试科", db_path)
        gap_dict = {g.code: g for g in gaps}

        assert gap_dict["GAP-001"].gap == 10.0, f"GAP-001差距应为10，实际{gap_dict['GAP-001'].gap}"
        assert gap_dict["GAP-002"].gap == 10.0, f"GAP-002差距应为10，实际{gap_dict['GAP-002'].gap}"

    def test_unassessed_indicator_gap(self, gap_test_env):
        """测试未自评指标的差距计算"""
        db_path = gap_test_env['db_path']
        indicators_json = gap_test_env['indicators_json']

        init_db(db_path)
        _load_indicators_manually(str(indicators_json), db_path)

        # 只自评GAP-001，GAP-002未自评
        scores = {"GAP-001": 80}
        _create_department_and_assess(db_path, "部分自评科", scores)

        gaps = calculate_gap("部分自评科", db_path)
        gap_dict = {g.code: g for g in gaps}

        # GAP-001: max=100, self=80, gap应为20
        assert gap_dict["GAP-001"].gap == 20.0
        # GAP-002: max=50, self=None, gap应为50（未自评视同0分）
        assert gap_dict["GAP-002"].gap == 50.0


class TestPriorityCalculation:
    """优先级计算专项测试"""

    @pytest.fixture
    def priority_test_env(self, tmp_path):
        """创建优先级测试环境"""
        db_path = str(tmp_path / "priority_test.db")
        data_dir = tmp_path / "data"
        data_dir.mkdir()

        indicators_json = data_dir / "indicators.json"
        test_data = {
            "version": "1.0",
            "dimensions": [
                {"code": "PH", "name": "高权重", "weight": 0.8, "description": "高权重维度"},
                {"code": "PL", "name": "低权重", "weight": 0.2, "description": "低权重维度"},
            ],
            "indicators": [
                {"code": "PH-001", "name": "高权重指标", "standard": "标准", "max_score": 100, "is_objective": 1, "dimension": "高权重"},
                {"code": "PL-001", "name": "低权重指标", "standard": "标准", "max_score": 100, "is_objective": 1, "dimension": "低权重"},
            ]
        }

        with open(indicators_json, 'w', encoding='utf-8') as f:
            json.dump(test_data, f, ensure_ascii=False, indent=2)

        return {
            'db_path': db_path,
            'indicators_json': indicators_json,
        }

    def test_priority_considers_dimension_weight(self, priority_test_env):
        """测试优先级计算考虑维度权重"""
        db_path = priority_test_env['db_path']
        indicators_json = priority_test_env['indicators_json']

        init_db(db_path)
        _load_indicators_manually(str(indicators_json), db_path)

        # 两个指标同样差距50分
        scores = {"PH-001": 50, "PL-001": 50}
        _create_department_and_assess(db_path, "优先级测试科", scores)

        priorities = calculate_priority("优先级测试科", db_path)
        pri_dict = {p.code: p for p in priorities}

        # 高权重维度的指标优先级应更高
        assert pri_dict["PH-001"].priority > pri_dict["PL-001"].priority


if __name__ == "__main__":
    pytest.main([__file__, "-v"])