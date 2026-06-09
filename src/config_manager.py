"""
配置管理模块 - 便携式等级评审自查站

支持 YAML 配置文件，包含：
- 评审标准版本
- 科室列表
- 自评周期提醒
- 数据库路径
"""
import yaml
import os
from pathlib import Path
from typing import Any, Optional, Dict


# 全局配置缓存
_config_cache: Optional[Dict[str, Any]] = None
_config_path_cache: Optional[str] = None


def get_default_config_path() -> str:
    """获取默认配置文件路径"""
    project_root = Path(__file__).parent.parent
    return str(project_root / "data" / "config.yml")


def get_default_db_path() -> str:
    """获取默认数据库路径"""
    project_root = Path(__file__).parent.parent
    return str(project_root / "data" / "review.db")


def create_default_config() -> Dict[str, Any]:
    """创建默认配置字典"""
    return {
        "version": "1.0.0",
        "review_standard": {
            "name": "医院等级评审标准",
            "version": "2020版",
            "description": "综合医院评审标准（二级/三级）"
        },
        "database": {
            "path": "data/review.db",
            "backup_enabled": True,
            "backup_dir": "data/backups"
        },
        "departments": {
            "default_cycle_months": 6,
            "reminder_days_before": 14,
            "auto_create_default": True
        },
        "assessment": {
            "pass_threshold": 90.0,
            "weight_method": "weighted_average",
            "allow_partial_assessment": True
        },
        "report": {
            "default_format": "cli",
            "html_template": "templates/report_template.html",
            "export_formats": ["cli", "html", "text", "csv"]
        },
        "logging": {
            "enabled": False,
            "level": "INFO",
            "file": "logs/review_station.log"
        }
    }


def load_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    """
    读取YAML配置文件

    Args:
        config_path: 配置文件路径，默认使用 data/config.yml

    Returns:
        配置字典
    """
    global _config_cache, _config_path_cache

    if config_path is None:
        config_path = get_default_config_path()

    # 如果已经加载过同一文件，直接返回缓存
    if _config_cache is not None and _config_path_cache == config_path:
        return _config_cache

    config_file = Path(config_path)

    if not config_file.exists():
        # 返回默认配置
        default_cfg = create_default_config()
        _config_cache = default_cfg
        _config_path_cache = config_path
        return default_cfg

    try:
        with open(config_file, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)

        if config is None:
            config = create_default_config()

        _config_cache = config
        _config_path_cache = config_path
        return config

    except yaml.YAMLError as e:
        raise ValueError(f"配置文件格式错误: {e}")
    except IOError as e:
        raise IOError(f"无法读取配置文件: {e}")


def save_config(config_path: Optional[str] = None, config: Optional[Dict[str, Any]] = None) -> None:
    """
    保存配置到YAML文件

    Args:
        config_path: 配置文件路径，默认使用 data/config.yml
        config: 配置字典，默认保存当前缓存的配置
    """
    if config_path is None:
        config_path = get_default_config_path()

    if config is None:
        global _config_cache
        config = _config_cache or create_default_config()

    config_file = Path(config_path)
    config_file.parent.mkdir(parents=True, exist_ok=True)

    try:
        with open(config_file, 'w', encoding='utf-8') as f:
            yaml.dump(config, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
    except IOError as e:
        raise IOError(f"无法写入配置文件: {e}")


def get_config_value(key: str, default: Any = None, config: Optional[Dict[str, Any]] = None) -> Any:
    """
    获取配置值，支持嵌套key（如 "database.path"）

    Args:
        key: 配置键，支持点号分隔的嵌套键，如 "database.path"
        default: 默认值，当键不存在时返回
        config: 配置字典，默认使用已加载的配置

    Returns:
        配置值，默认值当键不存在时
    """
    if config is None:
        config = load_config()

    # 支持点号分隔的嵌套键
    keys = key.split('.')
    value = config

    for k in keys:
        if isinstance(value, dict) and k in value:
            value = value[k]
        else:
            return default

    return value


def set_config_value(key: str, value: Any, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    设置配置值，支持嵌套key（如 "database.path"）

    Args:
        key: 配置键，支持点号分隔的嵌套键
        value: 要设置的值
        config: 配置字典，默认使用已加载的配置

    Returns:
        更新后的配置字典
    """
    if config is None:
        config = load_config()

    keys = key.split('.')
    current = config

    # 遍历到倒数第二层
    for k in keys[:-1]:
        if k not in current:
            current[k] = {}
        current = current[k]

    # 设置最后一层的值
    current[keys[-1]] = value

    return config


def init_config(interactive: bool = False) -> Dict[str, Any]:
    """
    初始化配置

    Args:
        interactive: 是否以交互方式询问用户

    Returns:
        配置字典
    """
    config_path = get_default_config_path()
    config_file = Path(config_path)

    if config_file.exists():
        # 配置文件已存在，直接加载
        return load_config(config_path)

    # 创建默认配置
    config = create_default_config()

    if interactive:
        return config
    else:
        # 非交互模式，保存默认配置
        save_config(config_path, config)
        return config


def reset_config() -> Dict[str, Any]:
    """重置配置为默认配置"""
    global _config_cache, _config_path_cache
    _config_cache = None
    _config_path_cache = None

    config = create_default_config()
    save_config(get_default_config_path(), config)
    return config


if __name__ == "__main__":
    # 测试配置模块
    print("测试配置管理模块...")
    config = init_config()
    print(f"配置加载成功: {config.get('version')}")

    # 测试获取嵌套值
    db_path = get_config_value("database.path")
    print(f"数据库路径: {db_path}")

    # 测试设置值
    config = set_config_value("database.path", "data/test.db")
    print(f"设置后数据库路径: {get_config_value('database.path')}")

    # 重置为默认
    reset_config()
    print(f"重置后数据库路径: {get_config_value('database.path')}")