#!/usr/bin/env python3
"""提示词文件检查：只用 Python 标准库，不联网，不改文件。

检查的是格式和几类容易出事的写法，查不了画面好不好看。

文件格式（见 docs/03-审核关.md）：
    ### 镜号（秒数，模型）
    ```text
    粘进生成平台的原文
    ```
    参考图：……

用法：
    python tools/prompt_lint.py 提示词文件.md
    python tools/prompt_lint.py 提示词文件.md --limit 1200 --allow 放行词.txt --ban 禁用词.txt
"""
import argparse
import re
import sys
from pathlib import Path

# 否定写法：写了“不要 X”，模型反而容易把 X 画出来。
NEGATIONS = ['不要', '不能', '不许', '不得', '不可', '禁止', '避免', '没有', '去掉', '去除', '不出现', '不带', '无需']
HEADING = re.compile(r'^###\s+(.+?)\s*$')
FENCE_OPEN = re.compile(r'^```text\s*$')
FENCE_CLOSE = re.compile(r'^```\s*$')
REFERENCE_NOTE = re.compile(r'参考图|首帧|第一帧|无参考')


def read_words(path):
    """一行一个词；空行和 # 开头的行忽略。"""
    if not path:
        return []
    lines = Path(path).read_text(encoding='utf-8-sig').splitlines()
    return [line.strip() for line in lines if line.strip() and not line.lstrip().startswith('#')]


def parse(text):
    """拆成段：[{name, line, blocks:[(起始行号, [行…])], notes:[行…]}]"""
    segments, current, block = [], None, None
    for number, line in enumerate(text.splitlines(), 1):
        if block is not None:
            if FENCE_CLOSE.match(line):
                current['blocks'].append(block)
                block = None
            else:
                block[1].append(line)
            continue
        heading = HEADING.match(line)
        if heading:
            current = {'name': heading.group(1), 'line': number, 'blocks': [], 'notes': []}
            segments.append(current)
        elif current is not None and FENCE_OPEN.match(line):
            block = (number + 1, [])
        elif current is not None:
            current['notes'].append(line)
    if block is not None:
        raise ValueError(f'第 {block[0] - 1} 行的 ```text 代码块没有结束')
    return segments


def count_chars(lines):
    """实际字数：标点也算，空白不算。"""
    return sum(len(re.sub(r'\s', '', line)) for line in lines)


def find_words(lines, first_line, words, allowed, show):
    hits = []
    for offset, line in enumerate(lines):
        masked = line
        for word in allowed:  # 放行词整体挖掉，里面的否定词不再报
            masked = masked.replace(word, '\0' * len(word))
        for word in words:
            start = masked.find(word)
            while start != -1:
                left = max(0, start - show // 2)
                hits.append((first_line + offset, word, line[left:left + show].strip()))
                start = masked.find(word, start + len(word))
    return hits


def check(text, limit, allowed, banned, show):
    problems = []
    segments = parse(text)
    if not segments:
        problems.append((1, '格式', '没有找到以 “### 镜号（秒数，模型）” 开头的段'))
    for segment in segments:
        where = segment['name']
        if not segment['blocks']:
            problems.append((segment['line'], '格式', f'{where}：没有 ```text 代码块'))
        if len(segment['blocks']) > 1:
            problems.append((segment['line'], '格式', f'{where}：有 {len(segment["blocks"])} 个代码块，一段只放一份原文'))
        if segment['blocks'] and not any(REFERENCE_NOTE.search(note) for note in segment['notes']):
            problems.append((segment['line'], '格式', f'{where}：代码块下面没有写挂了哪些参考图（没有就写“无参考”）'))
        for first_line, lines in segment['blocks']:
            total = count_chars(lines)
            if total == 0:
                problems.append((first_line, '格式', f'{where}：代码块是空的'))
            if total > limit:
                problems.append((first_line, '字数', f'{where}：实际 {total} 字，超过 {limit}'))
            for line, word, context in find_words(lines, first_line, NEGATIONS, allowed, show):
                problems.append((line, '否定写法', f'{where}：“{word}” …{context}…'))
            for line, word, context in find_words(lines, first_line, banned, allowed, show):
                problems.append((line, '禁用词', f'{where}：“{word}” …{context}…'))
    return segments, sorted(problems)


def main(argv=None):
    parser = argparse.ArgumentParser(description='检查视频提示词文件的格式和高风险写法')
    parser.add_argument('file', help='提示词文件（Markdown）')
    parser.add_argument('--limit', type=int, default=1500, help='每个代码块的字数提醒线，默认 1500')
    parser.add_argument('--allow', help='放行词文件：一行一个，命中时不报')
    parser.add_argument('--ban', help='禁用词文件：一行一个，比如品牌名、真实软件名')
    parser.add_argument('--show', type=int, default=40, help='每条问题显示多少字的上下文，默认 40')
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):  # Windows 终端默认编码打不出部分中文
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    try:
        text = Path(args.file).read_text(encoding='utf-8-sig')
        segments, problems = check(text, args.limit, read_words(args.allow), read_words(args.ban), args.show)
    except (OSError, ValueError) as error:
        print(f'无法检查：{error}', file=sys.stderr)
        return 2

    for segment in segments:
        size = sum(count_chars(lines) for _, lines in segment['blocks'])
        print(f'{segment["name"]}：{size} 字')
    for line, kind, message in problems:
        print(f'第 {line} 行 [{kind}] {message}')
    print(f'共 {len(segments)} 段，{len(problems)} 处要看。' + ('' if problems else '没有发现问题。'))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
