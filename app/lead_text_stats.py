from app.services.lead_text_service import (
    read_text,
    get_text_stats,
    find_keywords,
    get_case_stats,
    need_professional_follow_up
)
from app.core.config import MESSAGE_FILE_PATH, KEYWORDS, PROFESSIONAL_KEYWORDS
import logging
from app.core.logging_config import setup_logging

"""
读取 data/samples/sample-lead-message.txt
输出：
- 总字符数
- 总行数
- 样例数量
- 是否命中关键词：手麻、头晕、报告、久坐、脖子酸、枕头

运行方式
cd /Users/lambertlab/Documents/Projects/YiTaiMedic/yitai-leadcare-ai
source .venv/bin/activate
python -m app.lead_text_stats
"""
if __name__ == '__main__':
    setup_logging()

    logging.info('开始读取线索样例文本')

    msg = read_text(MESSAGE_FILE_PATH)
    char_count, line_count = get_text_stats(msg)
    case_count = get_case_stats(msg)
    matched_keywords = find_keywords(msg, KEYWORDS)
    need_follow_up = need_professional_follow_up(msg, PROFESSIONAL_KEYWORDS)

    print('总字符数:', char_count)
    print('总行数:', line_count)
    print('总样例数:', case_count)
    print('命中关键词:', matched_keywords)
    print('是否建议转专业人员:', need_follow_up)
