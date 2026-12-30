#!/usr/bin/env python3
"""
Git AI Statistics Tool
统计指定目录、分支、时间范围内，指定提交用户的 commit 中包含 AI 关键词的代码行数统计

Usage:
    python git_ai_stats.py --repo /path/to/repo --branch main --author "John Doe" --since "2024-01-01" --until "2024-12-31"
"""

import subprocess
import argparse
import re
from datetime import datetime
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass
import sys

# AI 相关关键词列表（不区分大小写）
DEFAULT_AI_KEYWORDS = [
    'AI', 'ai', 'copilot', 'Copilot', 'chatgpt', 'ChatGPT', 'GPT',
    'claude', 'Claude', 'cursor', 'Cursor', 'assistant',
    'AI-assisted', 'AI generated', 'auto-generated', 'AI辅助'
]


@dataclass
class CommitStats:
    """单个 commit 的统计信息"""
    commit_hash: str
    author: str
    date: str
    message: str
    insertions: int
    deletions: int
    net_lines: int
    has_ai_keyword: bool
    matched_keywords: List[str]


def run_git_command(repo_path: str, args: List[str]) -> Tuple[int, str, str]:
    """
    执行 git 命令并返回结果
    
    Args:
        repo_path: Git 仓库路径
        args: git 命令参数列表
        
    Returns:
        (return_code, stdout, stderr)
    """
    cmd = ['git', '-C', repo_path] + args
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace'
        )
        return result.returncode, result.stdout, result.stderr
    except Exception as e:
        return 1, '', str(e)


def get_commits(
    repo_path: str,
    branch: str,
    author: Optional[str],
    since: Optional[str],
    until: Optional[str]
) -> List[Dict]:
    """
    获取符合条件的 commit 列表
    
    Args:
        repo_path: Git 仓库路径
        branch: 分支名
        author: 作者名（可选）
        since: 起始时间（可选）
        until: 结束时间（可选）
        
    Returns:
        commit 信息字典列表
    """
    # 构建 git log 命令参数
    log_args = [
        'log',
        branch,
        '--format=%H|%an|%ad|%s',
        '--date=iso'
    ]
    
    if author:
        log_args.extend(['--author', author])
    
    if since:
        log_args.extend(['--since', since])
    
    if until:
        log_args.extend(['--until', until])
    
    returncode, stdout, stderr = run_git_command(repo_path, log_args)
    
    if returncode != 0:
        print(f"❌ 获取 commit 列表失败: {stderr}", file=sys.stderr)
        return []
    
    commits = []
    for line in stdout.strip().split('\n'):
        if not line or '|' not in line:
            continue
        
        parts = line.split('|', 3)
        if len(parts) >= 4:
            commits.append({
                'hash': parts[0],
                'author': parts[1],
                'date': parts[2],
                'message': parts[3]
            })
    
    return commits


def get_commit_stats(repo_path: str, commit_hash: str) -> Tuple[int, int]:
    """
    获取单个 commit 的代码行数统计
    
    Args:
        repo_path: Git 仓库路径
        commit_hash: commit hash
        
    Returns:
        (insertions, deletions)
    """
    # 使用 git show --stat 获取行数统计
    returncode, stdout, stderr = run_git_command(
        repo_path,
        ['show', commit_hash, '--shortstat', '--oneline']
    )
    
    if returncode != 0:
        return 0, 0
    
    # 解析输出，格式如：1 file changed, 10 insertions(+), 5 deletions(-)
    insertions = 0
    deletions = 0
    
    # 使用正则匹配
    ins_match = re.search(r'(\d+) insertion', stdout)
    del_match = re.search(r'(\d+) deletion', stdout)
    
    if ins_match:
        insertions = int(ins_match.group(1))
    if del_match:
        deletions = int(del_match.group(1))
    
    return insertions, deletions


def check_ai_keywords(message: str, keywords: List[str]) -> Tuple[bool, List[str]]:
    """
    检查 commit 消息是否包含 AI 关键词
    
    Args:
        message: commit 消息
        keywords: 关键词列表
        
    Returns:
        (是否包含关键词, 匹配的关键词列表)
    """
    matched = []
    for keyword in keywords:
        # 使用单词边界匹配，避免部分匹配（如 "gain" 匹配 "ai"）
        pattern = r'\b' + re.escape(keyword) + r'\b'
        if re.search(pattern, message, re.IGNORECASE):
            matched.append(keyword)
    
    return len(matched) > 0, matched


def analyze_commits(
    repo_path: str,
    branch: str,
    author: Optional[str],
    since: Optional[str],
    until: Optional[str],
    keywords: List[str]
) -> List[CommitStats]:
    """
    分析所有 commit 并返回统计结果
    
    Args:
        repo_path: Git 仓库路径
        branch: 分支名
        author: 作者名（可选）
        since: 起始时间（可选）
        until: 结束时间（可选）
        keywords: AI 关键词列表
        
    Returns:
        CommitStats 列表
    """
    commits = get_commits(repo_path, branch, author, since, until)
    
    if not commits:
        print("⚠️  未找到符合条件的 commit", file=sys.stderr)
        return []
    
    print(f"📊 找到 {len(commits)} 个 commit，正在分析...", file=sys.stderr)
    
    results = []
    for i, commit in enumerate(commits, 1):
        # 获取代码行数统计
        insertions, deletions = get_commit_stats(repo_path, commit['hash'])
        
        # 检查 AI 关键词
        has_ai, matched_keywords = check_ai_keywords(commit['message'], keywords)
        
        stats = CommitStats(
            commit_hash=commit['hash'][:8],  # 使用短 hash
            author=commit['author'],
            date=commit['date'],
            message=commit['message'][:50] + '...' if len(commit['message']) > 50 else commit['message'],
            insertions=insertions,
            deletions=deletions,
            net_lines=insertions - deletions,
            has_ai_keyword=has_ai,
            matched_keywords=matched_keywords
        )
        
        results.append(stats)
        
        # 进度提示
        if i % 50 == 0:
            print(f"   已处理 {i}/{len(commits)} 个 commit...", file=sys.stderr)
    
    return results


def generate_report(stats: List[CommitStats], verbose: bool = False) -> str:
    """
    生成统计报告
    
    Args:
        stats: CommitStats 列表
        verbose: 是否显示详细信息
        
    Returns:
        报告字符串
    """
    # 总体统计
    total_commits = len(stats)
    total_insertions = sum(s.insertions for s in stats)
    total_deletions = sum(s.deletions for s in stats)
    total_net_lines = sum(s.net_lines for s in stats)
    
    # AI 相关统计
    ai_commits = [s for s in stats if s.has_ai_keyword]
    ai_commits_count = len(ai_commits)
    ai_insertions = sum(s.insertions for s in ai_commits)
    ai_deletions = sum(s.deletions for s in ai_commits)
    ai_net_lines = sum(s.net_lines for s in ai_commits)
    
    # 计算百分比
    commit_percentage = (ai_commits_count / total_commits * 100) if total_commits > 0 else 0
    insertions_percentage = (ai_insertions / total_insertions * 100) if total_insertions > 0 else 0
    deletions_percentage = (ai_deletions / total_deletions * 100) if total_deletions > 0 else 0
    net_lines_percentage = (ai_net_lines / total_net_lines * 100) if total_net_lines != 0 else 0
    
    # 构建报告
    report_lines = []
    report_lines.append("=" * 60)
    report_lines.append("Git AI 代码统计报告")
    report_lines.append("=" * 60)
    report_lines.append("")
    
    report_lines.append("📊 总体统计")
    report_lines.append("-" * 60)
    report_lines.append(f"总 commit 数:        {total_commits}")
    report_lines.append(f"总新增行数:          {total_insertions:,}")
    report_lines.append(f"总删除行数:          {total_deletions:,}")
    report_lines.append(f"净增行数:            {total_net_lines:+,}")
    report_lines.append("")
    
    report_lines.append("🤖 AI 相关统计")
    report_lines.append("-" * 60)
    report_lines.append(f"AI 相关 commit 数:   {ai_commits_count} ({commit_percentage:.2f}%)")
    report_lines.append(f"AI 相关新增行数:     {ai_insertions:,} ({insertions_percentage:.2f}%)")
    report_lines.append(f"AI 相关删除行数:     {ai_deletions:,} ({deletions_percentage:.2f}%)")
    report_lines.append(f"AI 相关净增行数:     {ai_net_lines:+,} ({net_lines_percentage:.2f}%)")
    report_lines.append("")
    
    # 显示 AI 关键词匹配统计
    if ai_commits:
        keyword_count = {}
        for s in ai_commits:
            for kw in s.matched_keywords:
                keyword_count[kw] = keyword_count.get(kw, 0) + 1
        
        report_lines.append("📝 关键词匹配统计")
        report_lines.append("-" * 60)
        for kw, count in sorted(keyword_count.items(), key=lambda x: x[1], reverse=True):
            report_lines.append(f"  {kw}: {count} 次")
        report_lines.append("")
    
    # 详细信息
    if verbose and ai_commits:
        report_lines.append("📋 AI 相关 Commit 详情")
        report_lines.append("-" * 60)
        for s in ai_commits[:20]:  # 最多显示 20 条
            report_lines.append(f"  [{s.commit_hash}] {s.date[:10]}")
            report_lines.append(f"  作者: {s.author}")
            report_lines.append(f"  消息: {s.message}")
            report_lines.append(f"  匹配关键词: {', '.join(s.matched_keywords)}")
            report_lines.append(f"  行数: +{s.insertions}/-{s.deletions} (净增: {s.net_lines:+})")
            report_lines.append("")
        
        if len(ai_commits) > 20:
            report_lines.append(f"  ... 还有 {len(ai_commits) - 20} 个 commit")
            report_lines.append("")
    
    report_lines.append("=" * 60)
    
    return '\n'.join(report_lines)


def main():
    parser = argparse.ArgumentParser(
        description='Git AI 代码统计工具 - 统计 commit 中包含 AI 关键词的代码行数'
    )
    
    parser.add_argument(
        '--repo', '-r',
        required=True,
        help='Git 仓库路径'
    )
    
    parser.add_argument(
        '--branch', '-b',
        default='main',
        help='分支名（默认: main）'
    )
    
    parser.add_argument(
        '--author', '-a',
        help='提交作者（可选，支持部分匹配）'
    )
    
    parser.add_argument(
        '--since',
        help='起始时间（格式: YYYY-MM-DD 或其他 git 支持的格式）'
    )
    
    parser.add_argument(
        '--until',
        help='结束时间（格式: YYYY-MM-DD 或其他 git 支持的格式）'
    )
    
    parser.add_argument(
        '--keywords', '-k',
        help='自定义 AI 关键词（逗号分隔，默认使用内置关键词列表）'
    )
    
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='显示详细信息'
    )
    
    args = parser.parse_args()
    
    # 确定关键词列表
    if args.keywords:
        keywords = [k.strip() for k in args.keywords.split(',')]
    else:
        keywords = DEFAULT_AI_KEYWORDS
    
    print(f"🔍 分析仓库: {args.repo}", file=sys.stderr)
    print(f"🌿 分支: {args.branch}", file=sys.stderr)
    if args.author:
        print(f"👤 作者: {args.author}", file=sys.stderr)
    if args.since:
        print(f"📅 起始时间: {args.since}", file=sys.stderr)
    if args.until:
        print(f"📅 结束时间: {args.until}", file=sys.stderr)
    print(f"🔑 AI 关键词: {', '.join(keywords[:5])}{'...' if len(keywords) > 5 else ''}", file=sys.stderr)
    print(file=sys.stderr)
    
    # 分析 commit
    stats = analyze_commits(
        args.repo,
        args.branch,
        args.author,
        args.since,
        args.until,
        keywords
    )
    
    if not stats:
        print("❌ 未找到任何 commit 数据", file=sys.stderr)
        sys.exit(1)
    
    # 生成报告
    report = generate_report(stats, args.verbose)
    print(report)


if __name__ == "__main__":
    main()
