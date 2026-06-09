"""配置管理模块

管理数据库路径、数据目录等全局配置
"""
import os
from pathlib import Path

# 项目根目录
PROJECT_ROOT = Path(__file__).parent.resolve()

# 数据目录
DATA_DIR = PROJECT_ROOT / "data"

# 数据库路径
DB_NAME = "review.db"

def get_db_path() -> Path:
    """获取数据库文件路径

    Returns:
        Path: 数据库完整路径
    """
    return DATA_DIR / DB_NAME

# 指标库路径
INDICATORS_JSON = DATA_DIR / "indicators.json"

# 配置文件路径
CONFIG_YML = DATA_DIR / "config.yml"

# 默认科室列表
DEFAULT_DEPARTMENTS = [
    "内科",
    "外科",
    "妇产科",
    "儿科",
    "手术室",
    "ICU",
    "急诊科",
    "门诊",
    "检验科",
    "放射科",
    "药剂科",
    "病案室",
    "医务科",
    "护理部",
    "院感科",
    "后勤科",
]

# 评审维度定义
DIMENSIONS = [
    ("D1", "资质管理", 0.10),
    ("D2", "医疗质量", 0.25),
    ("D3", "患者安全", 0.20),
    ("D4", "护理管理", 0.15),
    ("D5", "院感控制", 0.15),
    ("D6", "后勤管理", 0.15),
]