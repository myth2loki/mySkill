#!/usr/bin/env python3
"""仓库定位:在本地 git 仓库中找上一个 r-tag,计算两 tag 间 diff 与区间最早 commit 时间。

r-tag 格式:
  - r-NNN 或 r-NNN.NNN... (序号)
  - r-YYMMDD-HHMMSS-user (时间戳)

设计决策(已确认):
  - tag 定位用 r-tag 规范
  - 「tag 首次 commit 时间」= 两 tag 区间内最早 commit 的时间(git log --reverse 第一条)
"""
from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass


RTAG_PATTERN = re.compile(r"^r-\d+(\.\d+)*$")
RTAG_DATETIME_PATTERN = re.compile(r"^r-\d{6}-\d{6}-[a-zA-Z0-9._-]+$")


def _git(cmd: list[str], repo_dir: str) -> str:
    """运行 git 命令,UTF-8 解码,失败抛异常。"""
    result = subprocess.run(
        cmd, cwd=repo_dir, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        raise RuntimeError(f"git 命令失败: {' '.join(cmd)}\n{result.stderr.strip()}")
    return result.stdout


def is_git_repo(repo_dir: str) -> bool:
    return Path(repo_dir, ".git").exists()


def get_all_tags(repo_dir: str) -> list[str]:
    out = _git(["git", "tag", "-l"], repo_dir)
    return [t.strip() for t in out.splitlines() if t.strip()]


def get_rtags(repo_dir: str) -> list[str]:
    """所有 r-tag(序号 + 时间戳两种格式)。"""
    return [t for t in get_all_tags(repo_dir) if RTAG_PATTERN.match(t) or RTAG_DATETIME_PATTERN.match(t)]


def parse_rtag(tag: str) -> tuple:
    """r-tag 解析为可比较元组。"""
    if RTAG_DATETIME_PATTERN.match(tag):
        parts = tag[2:].split("-")
        return (int(parts[0]), int(parts[1]))
    return tuple(int(p) for p in tag[2:].split("."))


def tags_sorted_by_time(repo_dir: str, limit: Optional[int] = None) -> list[tuple[str, str]]:
    """按创建时间倒序返回 [(tag, created_date)],用于取「最新 tag」。"""
    out = _git(["git", "tag", "--sort=-creatordate"], repo_dir)
    tags = [t.strip() for t in out.splitlines() if t.strip()]
    if limit:
        tags = tags[:limit]
    result = []
    for tag in tags:
        date = _git(
            ["git", "log", "-1", "--format=%ci", "--date=format:%Y-%m-%d %H:%M:%S", tag],
            repo_dir,
        ).strip()
        result.append((tag, date or "unknown"))
    return result


def find_previous_rtag(repo_dir: str, current_tag: str) -> Optional[str]:
    """找 current_tag 之前最近的一个 r-tag。"""
    rtags = get_rtags(repo_dir)
    if not rtags or current_tag not in rtags:
        # current_tag 可能不是 r-tag,降级按时间找上一个 r-tag
        return _find_prev_rtag_by_ancestry(repo_dir, current_tag)

    current = parse_rtag(current_tag)
    previous = None
    for tag in rtags:
        if tag == current_tag:
            continue
        try:
            t = parse_rtag(tag)
        except (ValueError, IndexError):
            continue
        if t < current:
            if previous is None or t > parse_rtag(previous):
                previous = tag
    return previous


def _find_prev_rtag_by_ancestry(repo_dir: str, current_tag: str) -> Optional[str]:
    """current_tag 不是 r-tag 时,按祖先关系找最近的 r-tag。"""
    try:
        cur_sha = _git(["git", "rev-parse", current_tag], repo_dir).strip()
    except RuntimeError:
        return None
    rtags = get_rtags(repo_dir)
    # 按时间倒序,取第一个是 current_tag 祖先的 r-tag
    for tag, _ in tags_sorted_by_time(repo_dir):
        if tag not in rtags:
            continue
        try:
            r_sha = _git(["git", "rev-parse", tag], repo_dir).strip()
        except RuntimeError:
            continue
        if r_sha == cur_sha:
            continue
        check = subprocess.run(
            ["git", "merge-base", "--is-ancestor", r_sha, cur_sha],
            cwd=repo_dir, capture_output=True, text=True, encoding="utf-8",
        )
        if check.returncode == 0:
            return tag
    return None


@dataclass
class TagRange:
    """两 tag 区间分析结果。"""
    current_tag: str
    prev_tag: Optional[str]
    current_tag_date: str
    commits: list[dict] = field(default_factory=list)        # 区间内 commit,按时间正序
    diff_files: list[dict] = field(default_factory=list)     # [{status, path}]
    earliest_commit_time: Optional[str] = None               # 区间最早 commit 时间 (ISO)
    latest_commit_time: Optional[str] = None


def _commit_time(repo_dir: str, sha: str) -> str:
    """取 commit 的 ISO 时间(带时区)。"""
    return _git(
        ["git", "log", "-1", "--format=%cI", sha], repo_dir,
    ).strip()


def analyze_tag_range(repo_dir: str, current_tag: Optional[str] = None) -> TagRange:
    """分析 current_tag 与上一个 r-tag 之间的差异。

    current_tag 为空时,默认取最新的 r-tag;若无 r-tag 则取最新 tag。
    """
    if current_tag is None:
        rtags = get_rtags(repo_dir)
        if rtags:
            # 取最新的 r-tag(按时间)
            for tag, _ in tags_sorted_by_time(repo_dir):
                if tag in rtags:
                    current_tag = tag
                    break
        if current_tag is None:
            latest = tags_sorted_by_time(repo_dir, 1)
            current_tag = latest[0][0] if latest else None
        if current_tag is None:
            raise RuntimeError("仓库没有任何 tag")

    prev_tag = find_previous_rtag(repo_dir, current_tag)
    current_tag_date = _git(
        ["git", "log", "-1", "--format=%ci", "--date=format:%Y-%m-%d %H:%M:%S", current_tag],
        repo_dir,
    ).strip()

    range_obj = TagRange(
        current_tag=current_tag,
        prev_tag=prev_tag,
        current_tag_date=current_tag_date,
    )

    if prev_tag is None:
        # 没有上一个 tag,无法算区间
        return range_obj

    # 区间内 commit 列表(正序:最早在前)
    out = _git(
        ["git", "log", f"{prev_tag}..{current_tag}", "--format=%H|%s|%an|%ad", "--date=iso", "--reverse"],
        repo_dir,
    )
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("|", 3)
        if len(parts) >= 4:
            range_obj.commits.append({
                "sha": parts[0], "message": parts[1], "author": parts[2], "date": parts[3],
            })

    # 变更文件列表
    out = _git(["git", "diff", "--name-status", f"{prev_tag}..{current_tag}"], repo_dir)
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) >= 2:
            # status 可能是 R100 / C 这种带分数的形式,取首字母
            status = parts[0]
            # 重命名:R100 old new → 取后两个
            if status.startswith("R") and len(parts) >= 3:
                range_obj.diff_files.append({"status": "R", "path": parts[2], "old_path": parts[1]})
            elif status.startswith("C") and len(parts) >= 3:
                range_obj.diff_files.append({"status": "C", "path": parts[2], "old_path": parts[1]})
            else:
                range_obj.diff_files.append({"status": status[0], "path": parts[1]})

    # 区间最早 / 最晚 commit 时间
    if range_obj.commits:
        first_sha = range_obj.commits[0]["sha"]
        last_sha = range_obj.commits[-1]["sha"]
        range_obj.earliest_commit_time = _commit_time(repo_dir, first_sha)
        range_obj.latest_commit_time = _commit_time(repo_dir, last_sha)

    return range_obj
