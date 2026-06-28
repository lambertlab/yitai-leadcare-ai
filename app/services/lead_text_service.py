# 读取文件
def read_text(file_path):
    with open(file_path, 'r', encoding='utf-8') as msgFile:
        return msgFile.read()

# 获取文件字符数和行数统计
def get_text_stats(text):
    # 获取字符数
    char_count = len(text)
    # 获取行数
    line_count = len(text.splitlines())
    return char_count, line_count

# 获取匹配到的关键词
def find_keywords(text, keywords):
    # 定义一个匹配关键词列表
    matched_keywords = []
    # 匹配关键词
    for keyword in keywords:
        if keyword in text:
            matched_keywords.append(keyword)
    return matched_keywords

# 统计样例数量
def get_case_stats(text):
    return text.count('【样例')

# 判断是否建议转专业人员
def need_professional_follow_up(text, professional_keywords):
    for keyword in professional_keywords:
        if keyword in text:
            return True
    return False

# 统计非空行数
def get_non_empty_line_count(text):
    # 按行切分
    lines = text.splitlines()
    non_empty_lines = []
    # 如果当前行去掉头尾空格还有内容就是非空
    for line in lines:
        if line.strip():
            non_empty_lines.append(line)
    return len(non_empty_lines)
