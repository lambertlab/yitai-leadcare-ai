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

"""
读取文件
"""
def read_text(file_path):
    with open(file_path, 'r', encoding='utf-8') as msgFile:
        return msgFile.read()

"""
获取文件字符数和行数统计
"""
def get_text_stats(text):
    # 获取字符数
    char_count = len(text)
    # 获取行数
    line_count = len(text.splitlines())
    return char_count, line_count

"""
获取匹配到的关键词
"""
def find_keywords(text, keywords):
    # 定义一个匹配关键词列表
    matched_keywords = []
    # 匹配关键词
    for keyword in keywords:
        if keyword in text:
            matched_keywords.append(keyword)
    return matched_keywords

"""
统计样例数量
"""
def get_case_stats(text):
    return text.count('【样例')

"""
判断是否建议转专业人员
"""
def need_professional_follow_up(text, professional_keywords):
    for keyword in professional_keywords:
        if keyword in text:
            return True
    return False

if __name__ == '__main__':
    # 待读取的文件
    msg_file_name = 'data/samples/sample-lead-message.txt'
    # 定义一个关键词列表
    keywords = ['手麻', '头晕', '报告', '久坐', '脖子酸', '枕头', '颈椎', '失眠']
    # 专业人员关注关键词列表
    professional_keywords = ['手麻', '头晕', '报告', '拍过片']

    msg = read_text(msg_file_name)
    char_count, line_count = get_text_stats(msg)
    case_count = get_case_stats(msg)
    matched_keywords = find_keywords(msg, keywords)
    need_follow_up = need_professional_follow_up(msg, professional_keywords)

    print('总字符数:', char_count)
    print('总行数:', line_count)
    print('总样例数:', case_count)
    print('命中关键词:', matched_keywords)
    print('是否建议转专业人员:', need_follow_up)