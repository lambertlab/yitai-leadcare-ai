"""统一执行可重复的数据库初始化。"""

from app.db.init_analytics_security import init_analytics_security
from app.db.seed_analytics import seed_analytics_data


def bootstrap_database() -> dict[str, object]:
    """依次初始化固定分析数据和数据库安全边界。"""
    analytics_data_summary = seed_analytics_data()
    analytics_security_summary = init_analytics_security()

    return {
        "analytics_data": analytics_data_summary,
        "analytics_security": analytics_security_summary,
    }


if __name__ == "__main__":
    summary = bootstrap_database()
    print(f"database bootstrap completed: {summary}")
