"""
示例数据生成脚本 - 生成模拟科室自评数据

用于快速生成测试数据，方便用户在没有真实数据时试用系统。
"""
import json
import random
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Any

# 模拟科室列表（从数据库默认科室中选取）
SAMPLE_DEPARTMENTS = [
    "内科", "外科", "妇产科", "儿科", "手术室", "ICU", "急诊科", "门诊部"
]

# 模拟评估人
ASSESSORS = ["张三", "李四", "王五", "赵六", "周七", "刘八", "陈九", "吴十"]

# 模拟举证材料模板
EVIDENCE_TEMPLATES = [
    "已完善相关制度文件，存档于医务科",
    "季度检查记录完整，符合规范要求",
    "已完成自查整改，形成报告存档",
    "组织专项培训，有培训记录和签到表",
    "纳入日常质控，有持续改进措施",
    "配置符合标准要求，有相关资质证明",
    "定期维护保养，有设备维保记录",
    "执行率达标，有数据统计和分析报告",
    "符合相关规定要求",
    "有完整的管理台账和记录",
]


def generate_random_score(max_score: float, bias_toward_high: bool = True) -> float:
    """
    生成随机分数

    Args:
        max_score: 最高分
        bias_toward_high: 是否偏向高分（模拟真实场景中科室通常自评较高）

    Returns:
        随机分数
    """
    if bias_toward_high:
        # 使用Beta分布模拟真实场景：大多数科室得分较高，少部分较低
        # Beta(2, 1.5) 偏向高分
        raw_score = random.betavariate(2, 1.5)
        score = raw_score * max_score
    else:
        score = random.uniform(0, max_score)

    # 保留一位小数
    return round(score, 1)


def generate_evidence(max_score: float, self_score: float) -> str:
    """
    根据得分生成模拟举证材料

    Args:
        max_score: 最高分
        self_score: 自评分

    Returns:
        举证材料文本
    """
    if self_score >= max_score * 0.9:
        # 高分：完整举证
        return random.choice(EVIDENCE_TEMPLATES[:5])
    elif self_score >= max_score * 0.6:
        # 中等分数：部分举证
        return random.choice(EVIDENCE_TEMPLATES[3:8])
    else:
        # 低分：简单说明
        return random.choice(EVIDENCE_TEMPLATES[7:])


def generate_sample_assessments(n_departments: int = 5) -> Dict[str, Any]:
    """
    生成模拟科室自评数据

    Args:
        n_departments: 生成科室数量（1-8）

    Returns:
        包含科室自评数据的字典
    """
    n_departments = max(1, min(8, n_departments))
    selected_departments = random.sample(SAMPLE_DEPARTMENTS, n_departments)

    # 选择评估时间（最近30天内）
    base_date = datetime.now() - timedelta(days=random.randint(1, 30))

    sample_data = {
        "version": "1.0",
        "description": "模拟科室自评数据",
        "generated_at": datetime.now().isoformat(),
        "departments": []
    }

    for dept_idx, dept_name in enumerate(selected_departments):
        # 每个科室评估时间略有不同
        assess_date = base_date - timedelta(days=dept_idx * 2)

        dept_data = {
            "department": dept_name,
            "assessor": random.choice(ASSESSORS),
            "assessed_at": assess_date.isoformat(),
            "indicators": []
        }

        # 生成所有指标的评估数据（57个指标）
        # 注：实际生成时需要结合indicators.json的指标列表
        # 这里只生成结构，实际数据在导出时填充

        sample_data["departments"].append(dept_data)

    return sample_data


def generate_full_sample_data(n_departments: int = 5, indicators_data: Dict = None) -> Dict[str, Any]:
    """
    生成完整的示例数据（包含所有指标的自评）

    Args:
        n_departments: 科室数量
        indicators_data: 指标数据（从indicators.json加载）

    Returns:
        完整的示例数据字典（符合 hospital_export 格式）
    """
    n_departments = max(1, min(8, n_departments))

    if indicators_data is None:
        # 尝试加载默认的indicators.json
        indicators_path = Path(__file__).parent / "indicators.json"
        if indicators_path.exists():
            with open(indicators_path, "r", encoding="utf-8") as f:
                indicators_data = json.load(f)
        else:
            indicators_data = {"indicators": []}

    selected_departments = random.sample(SAMPLE_DEPARTMENTS, n_departments)

    # 选择评估时间（最近30天内）
    base_date = datetime.now() - timedelta(days=random.randint(1, 30))

    sample_data = {
        "hospital_export": {
            "exported_at": datetime.now().isoformat(),
            "departments": []
        }
    }

    for dept_idx, dept_name in enumerate(selected_departments):
        # 每个科室评估时间略有不同
        assess_date = base_date - timedelta(days=dept_idx * 2)
        assess_date_str = assess_date.strftime("%Y-%m-%d %H:%M:%S")

        dept_data = {
            "department": {
                "name": dept_name
            },
            "records": []
        }

        # 为每个指标生成评估数据
        for indicator in indicators_data.get("indicators", []):
            max_score = indicator.get("max_score", 100)
            self_score = generate_random_score(max_score)
            evidence = generate_evidence(max_score, self_score)

            record = {
                "indicator_code": indicator.get("code"),
                "self_score": self_score,
                "evidence": evidence,
                "assessor": random.choice(ASSESSORS),
                "assessed_at": assess_date_str
            }

            dept_data["records"].append(record)

        sample_data["hospital_export"]["departments"].append(dept_data)

    return sample_data


def save_sample_data(sample_data: Dict, output_path: Path = None) -> str:
    """
    保存示例数据到JSON文件

    Args:
        sample_data: 示例数据字典
        output_path: 输出路径（默认 data/sample_assessments.json）

    Returns:
        保存的文件路径
    """
    if output_path is None:
        output_path = Path(__file__).parent / "sample_assessments.json"

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(sample_data, f, ensure_ascii=False, indent=2)

    return str(output_path)


def main():
    """命令行入口"""
    import argparse

    parser = argparse.ArgumentParser(description="生成模拟科室自评数据")
    parser.add_argument(
        "-n", "--departments",
        type=int,
        default=5,
        help="生成科室数量（1-8，默认5）"
    )
    parser.add_argument(
        "-o", "--output",
        default=None,
        help="输出文件路径（默认 data/sample_assessments.json）"
    )
    parser.add_argument(
        "--indicators",
        default=None,
        help="指标JSON文件路径（默认使用 data/indicators.json）"
    )

    args = parser.parse_args()

    # 加载指标数据
    indicators_data = None
    if args.indicators:
        indicators_path = Path(args.indicators)
    else:
        indicators_path = Path(__file__).parent / "indicators.json"

    if indicators_path.exists():
        with open(indicators_path, "r", encoding="utf-8") as f:
            indicators_data = json.load(f)
        print(f"✓ 已加载 {len(indicators_data.get('indicators', []))} 条指标")
    else:
        print("⚠ 警告: 未找到 indicators.json，将生成基础结构数据")

    # 生成数据
    print(f"正在生成 {args.departments} 个科室的模拟数据...")
    sample_data = generate_full_sample_data(args.departments, indicators_data)

    # 保存
    output_path = Path(args.output) if args.output else None
    saved_path = save_sample_data(sample_data, output_path)

    print(f"✓ 示例数据已生成: {saved_path}")
    print(f"  - 科室数: {len(sample_data['hospital_export']['departments'])}")
    total_indicators = sum(len(d["records"]) for d in sample_data["hospital_export"]["departments"])
    print(f"  - 评估记录: {total_indicators}")


if __name__ == "__main__":
    main()