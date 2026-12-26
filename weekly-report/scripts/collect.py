#!/usr/bin/env python3
"""
Weekly Report Data Collection Script
收集周报素材：git提交、图片OCR、文档提取、周期计算

Usage:
    python3 collect.py --name "王乾宇" --date "2026-04-15" \
        --repo /path/to/project --branch main --since "2026-04-09" \
        --images "/path/to/img1.png,/path/to/img2.jpg" \
        --docs "/path/to/doc1.docx,/path/to/doc2.txt" \
        --notes "额外备注" \
        --output /tmp/weekly_materials.md
"""

import argparse
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from typing import List, Optional, Tuple


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="收集周报素材")
    parser.add_argument("--name", "-n", required=True, help="姓名")
    parser.add_argument(
        "--date", "-d",
        default=None,
        help="周报日期（YYYY-MM-DD格式，默认当天）"
    )
    parser.add_argument("--repo", "-r", default=None, help="Git仓库路径")
    parser.add_argument("--branch", "-b", default="main", help="Git分支名（默认main）")
    parser.add_argument("--since", default=None, help="git log起始日期（YYYY-MM-DD）")
    parser.add_argument("--images", default=None, help="图片路径，逗号分隔")
    parser.add_argument("--docs", default=None, help="文档路径，逗号分隔")
    parser.add_argument("--notes", default=None, help="额外文本备注")
    parser.add_argument("--output", "-o", default=None, help="输出文件路径（默认stdout）")
    return parser.parse_args()


def get_week_range(date_str: Optional[str] = None) -> Tuple[str, str, str]:
    """
    根据日期计算本周的周期范围（周一到周日）
    
    Returns:
        (周报日期字符串, 周期起始日期, 周期结束日期)
        格式：("2026.4.15", "2026.4.9", "2026.4.15")
    """
    if date_str:
        try:
            date = datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            try:
                date = datetime.strptime(date_str, "%Y/%m/%d")
            except ValueError:
                date = datetime.now()
    else:
        date = datetime.now()
    
    # 计算本周一（weekday(): 周一=0, 周日=6）
    monday = date - timedelta(days=date.weekday())
    sunday = monday + timedelta(days=6)
    
    report_date = f"{date.year}.{date.month}.{date.day}"
    start_date = f"{monday.year}.{monday.month}.{monday.day}"
    end_date = f"{sunday.year}.{sunday.month}.{sunday.day}"
    
    return report_date, start_date, end_date


def collect_git_commits(
    repo_path: str,
    branch: str = "main",
    since: Optional[str] = None
) -> List[dict]:
    """
    收集git提交记录
    
    Returns:
        提交记录列表，每项包含：hash, author, date, message, files
    """
    if not os.path.isdir(os.path.join(repo_path, ".git")):
        # 尝试检查是否为git仓库
        try:
            result = subprocess.run(
                ["git", "-C", repo_path, "rev-parse", "--git-dir"],
                capture_output=True, text=True, encoding="utf-8"
            )
            if result.returncode != 0:
                print(f"[警告] {repo_path} 不是有效的Git仓库", file=sys.stderr)
                return []
        except Exception as e:
            print(f"[警告] 无法访问Git仓库: {e}", file=sys.stderr)
            return []
    
    # 构建git log命令
    # 使用 --pretty=format 加明确分隔符，避免解析歧义
    cmd = [
        "git", "-C", repo_path,
        "log", branch,
        "--pretty=format:COMMIT:%H|%an|%ad|%s",
        "--date=short",
        "--name-only"
    ]
    
    if since:
        cmd.extend(["--since", since])
    
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace"
        )
        if result.returncode != 0:
            print(f"[警告] git log失败: {result.stderr}", file=sys.stderr)
            return []
    except Exception as e:
        print(f"[警告] 执行git命令失败: {e}", file=sys.stderr)
        return []
    
    commits = []
    current_commit = None
    collecting_files = False
    
    for line in result.stdout.split("\n"):
        line = line.strip()
        if not line:
            if current_commit and collecting_files:
                commits.append(current_commit)
                current_commit = None
                collecting_files = False
            continue
        
        if line.startswith("COMMIT:"):
            # 保存前一个commit
            if current_commit and collecting_files:
                commits.append(current_commit)
            # 开始新commit
            commit_line = line[7:]  # 去掉 "COMMIT:" 前缀
            parts = commit_line.split("|", 3)
            if len(parts) >= 4:
                current_commit = {
                    "hash": parts[0][:8],
                    "author": parts[1],
                    "date": parts[2],
                    "message": parts[3],
                    "files": []
                }
                collecting_files = True
        elif current_commit and collecting_files:
            current_commit["files"].append(line)
    
    if current_commit:
        commits.append(current_commit)
    
    return commits


def ocr_image(image_path: str) -> str:
    """
    使用pytesseract对图片进行OCR识别
    
    Returns:
        识别出的文字
    """
    try:
        from PIL import Image
        import pytesseract
    except ImportError:
        return "[错误] 缺少OCR依赖，请运行: pip install pytesseract Pillow]"
    
    if not os.path.exists(image_path):
        return f"[错误] 图片不存在: {image_path}]"
    
    try:
        image = Image.open(image_path)
        # 使用中文+英文识别
        text = pytesseract.image_to_string(image, lang="chi_sim+eng")
        return text.strip()
    except Exception as e:
        return f"[错误] OCR识别失败 ({image_path}): {e}]"


def extract_docx(path: str) -> str:
    """提取docx文件文本（包含表格内容）"""
    try:
        from docx import Document
    except ImportError:
        return "[错误] 缺少python-docx依赖]"
    
    try:
        doc = Document(path)
        texts = []
        
        # 提取普通段落
        for p in doc.paragraphs:
            if p.text.strip():
                texts.append(p.text)
        
        # 提取表格内容
        for table in doc.tables:
            for row in table.rows:
                row_texts = []
                for cell in row.cells:
                    cell_text = cell.text.strip()
                    if cell_text:
                        row_texts.append(cell_text)
                if row_texts:
                    texts.append(" | ".join(row_texts))
        
        return "\n".join(texts)
    except Exception as e:
        return f"[错误] 读取docx失败: {e}]"


def extract_pdf(path: str) -> str:
    """提取pdf文件文本"""
    try:
        import pdfplumber
    except ImportError:
        return "[错误] 缺少pdfplumber依赖]"
    
    try:
        texts = []
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    texts.append(text)
        return "\n\n".join(texts)
    except Exception as e:
        return f"[错误] 读取pdf失败: {e}]"


def extract_txt(path: str) -> str:
    """提取txt文件文本"""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception as e:
        return f"[错误] 读取txt失败: {e}]"


def extract_document(doc_path: str) -> str:
    """
    根据文件扩展名选择对应的提取方法
    
    Returns:
        提取出的文本内容
    """
    if not os.path.exists(doc_path):
        return f"[错误] 文件不存在: {doc_path}]"
    
    ext = os.path.splitext(doc_path)[1].lower()
    
    if ext == ".docx":
        return extract_docx(doc_path)
    elif ext == ".pdf":
        return extract_pdf(doc_path)
    elif ext in [".txt", ".md", ".rst"]:
        return extract_txt(doc_path)
    else:
        # 尝试作为文本读取
        try:
            return extract_txt(doc_path)
        except Exception:
            return f"[警告] 不支持的文件格式: {ext}]"


SCAN_EXCLUDE_DIRS = {
    '.git', 'node_modules', 'build', '.gradle', '.idea',
    '.trae', '.vscode', 'target', 'out', 'dist',
    'android-exoplayer', 'app/build', 'react-native-guesture-handler',
}


def scan_project_docs(repo_path: str, max_files: int = 8) -> List[str]:
    """
    扫描项目目录中的文档文件，排除构建产物目录

    Returns:
        文档文件路径列表（最多返回 max_files 个）
    """
    if not repo_path or not os.path.isdir(repo_path):
        return []

    result = []
    scanned_dirs = set()

    # 优先扫描的文档目录模式
    doc_dir_patterns = [
        'ai', 'docs', 'doc', 'documents', 'document',
        'newAI', 'newAI2', 'newAi', 'design', 'spec',
        'requirement', 'requirements',
        '技术文档', '需求文档', '设计文档',
    ]

    for root, dirs, files in os.walk(repo_path, topdown=True):
        # 排除不需要扫描的目录
        rel_root = os.path.relpath(root, repo_path)
        top_dir = rel_root.split(os.sep)[0] if rel_root != '.' else ''

        # 跳过排除目录
        if top_dir in SCAN_EXCLUDE_DIRS:
            dirs[:] = []
            continue
        # 跳过隐藏目录（但不跳过根目录）
        if rel_root != '.' and rel_root.split(os.sep)[0].startswith('.'):
            dirs[:] = []
            continue

        # 只在项目根目录和文档目录中查找 .md / .docx / .txt 文件
        is_doc_dir = (
            rel_root == '.'
            or any(p in rel_root for p in doc_dir_patterns)
        )
        if not is_doc_dir:
            continue

        # 筛选文档文件
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            if ext in ('.md', '.docx', '.txt'):
                # 排除构建产物
                fpath = os.path.join(root, f)
                rel_path = os.path.relpath(fpath, repo_path)
                # 排除明显是代码或构建产物的 .txt
                if ext == '.txt' and 'intermediates' in rel_path:
                    continue
                result.append(fpath)

        # 根目录下深度限制为2层
        if rel_root == '.':
            dirs[:] = [d for d in dirs if d not in SCAN_EXCLUDE_DIRS
                       and not d.startswith('.')]

    # 按文件大小排序（优先大文件，通常内容更丰富）
    result.sort(key=lambda p: os.path.getsize(p), reverse=True)
    return result[:max_files]


def extract_doc_summary(file_path: str, max_chars: int = 800) -> str:
    """
    从文档文件中提取关键信息摘要

    提取规则：
    1. 读取文件前 max_chars 个字符
    2. 提取标题（# 或 ## 行）
    3. 提取 FD-xxxxx 任务编号
    4. 提取"目的"、"背景"、"目标"等关键词后的内容

    Returns:
        文档摘要文本
    """
    ext = os.path.splitext(file_path)[1].lower()
    content = ""

    if ext == '.md':
        try:
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
        except Exception:
            return ""
    elif ext == '.docx':
        content = extract_docx(file_path)
    elif ext == '.txt':
        content = extract_txt(file_path)
    else:
        return ""

    if not content.strip():
        return ""

    # 提取标题行
    title_lines = []
    purpose_lines = []
    for line in content.split('\n'):
        line = line.strip()
        # 提取 markdown 标题
        if re.match(r'^#{1,4}\s', line):
            title_lines.append(line.lstrip('#').strip())
        # 提取包含目的/背景/目标的行
        if any(kw in line for kw in ['目的', '背景', '目标', '背景与目的', '项目背景']):
            purpose_lines.append(line)

    # 提取任务编号
    task_ids = re.findall(r'FD-\d{3,}', content)

    summary_parts = []
    if title_lines:
        summary_parts.append("标题: " + " | ".join(title_lines[:3]))
    if task_ids:
        summary_parts.append("任务: " + ", ".join(task_ids[:5]))
    if purpose_lines:
        summary_parts.append("背景/目的: " + " | ".join(purpose_lines[:3]))

    # 截取正文前 max_chars 字符作为补充
    body_start = content[:max_chars].strip()
    summary_parts.append("--- 正文节选 ---")
    summary_parts.append(body_start[:max_chars])

    return "\n".join(summary_parts)


def format_project_docs(doc_files: List[str]) -> str:
    """格式化项目文档信息为markdown"""
    if not doc_files:
        return "*未扫描到项目文档*"

    lines = []
    for fpath in doc_files:
        basename = os.path.basename(fpath)
        lines.append(f"### {basename}")
        lines.append(f"路径: {fpath}")
        lines.append("")
        summary = extract_doc_summary(fpath)
        if summary:
            lines.append(summary)
        else:
            lines.append("*无法提取内容*")
        lines.append("")
    return "\n".join(lines)


def format_git_commits(commits: List[dict]) -> str:
    """格式化git提交记录为markdown"""
    if not commits:
        return "*未采集到git提交记录*"
    
    lines = [f"共 {len(commits)} 条提交记录：", ""]
    for c in commits:
        lines.append(f"- **{c['hash']}** ({c['date']}) {c['message']}")
        if c["files"]:
            files_str = ", ".join(c["files"][:5])
            if len(c["files"]) > 5:
                files_str += f" 等{len(c['files'])}个文件"
            lines.append(f"  - 文件: {files_str}")
    return "\n".join(lines)


def generate_materials(args: argparse.Namespace) -> str:
    """
    生成素材摘要markdown
    
    Returns:
        结构化的素材摘要markdown文本
    """
    # 计算周期
    report_date, start_date, end_date = get_week_range(args.date)
    period = f"{start_date}-{end_date}"
    
    lines = [
        "# 周报素材摘要",
        "",
        f"**姓名**: {args.name}",
        f"**日期**: {report_date}",
        f"**周期**: {period}",
        "",
        "---",
        "",
    ]
    
    # 1. Git提交记录
    lines.extend([
        "## Git提交记录",
        "",
    ])
    if args.repo:
        since = args.since or start_date.replace(".", "-")
        # 转换周期格式为git日期格式（2026.4.9 -> 2026-04-09）
        try:
            since_dt = datetime.strptime(since, "%Y.%m.%d")
            since_git = since_dt.strftime("%Y-%m-%d")
        except ValueError:
            try:
                since_dt = datetime.strptime(since, "%Y-%m-%d")
                since_git = since_dt.strftime("%Y-%m-%d")
            except ValueError:
                since_git = since
        
        commits = collect_git_commits(args.repo, args.branch, since_git)
        lines.append(format_git_commits(commits))
        lines.append("")
    else:
        lines.append("*未提供Git仓库路径*")
        lines.append("")

    # 1.5 项目文档扫描（自动从项目目录中读取 .md / .docx / .txt）
    lines.extend([
        "## 项目文档",
        "",
    ])
    if args.repo:
        doc_files = scan_project_docs(args.repo)
        lines.append(format_project_docs(doc_files))
        lines.append("")
    else:
        lines.append("*未提供Git仓库路径，跳过文档扫描*")
        lines.append("")
    
    # 2. 图片OCR内容
    lines.extend([
        "## 图片OCR内容",
        "",
    ])
    if args.images:
        image_paths = [p.strip() for p in args.images.split(",") if p.strip()]
        for img_path in image_paths:
            lines.append(f"### {os.path.basename(img_path)}")
            lines.append("")
            ocr_text = ocr_image(img_path)
            lines.append(ocr_text if ocr_text else "*未识别到文字*")
            lines.append("")
    else:
        lines.append("*未提供图片*")
        lines.append("")
    
    # 3. 文档内容
    lines.extend([
        "## 文档内容",
        "",
    ])
    if args.docs:
        doc_paths = [p.strip() for p in args.docs.split(",") if p.strip()]
        for doc_path in doc_paths:
            lines.append(f"### {os.path.basename(doc_path)}")
            lines.append("")
            doc_text = extract_document(doc_path)
            lines.append(doc_text if doc_text else "*未提取到内容*")
            lines.append("")
    else:
        lines.append("*未提供文档*")
        lines.append("")
    
    # 4. 额外备注
    lines.extend([
        "## 额外备注",
        "",
    ])
    if args.notes:
        lines.append(args.notes)
    else:
        lines.append("*无额外备注*")
    lines.append("")
    
    # 5. 模板提示（表格格式）
    lines.extend([
        "---",
        "",
        "## 生成周报提示",
        "",
        "请根据以上素材，按照以下**表格模板结构**生成周报草稿（保留Markdown表格样式）：",
        "",
        "```",
        f"{report_date}",
        "",
        "| 姓名 | " + args.name + " | 周期 | " + period + " |",
        "| --- | --- | --- | --- |",
        "| 本周工作 | 业务需求：...<br>技术需求：... |  |  |",
        "| 问题与思考 | ... |  |  |",
        "| 下周计划 | ... |  |  |",
        "```",
        "",
        "**格式要求：**",
        "1. 使用 Markdown 表格格式（4列），与最终docx模板结构一致",
        "2. 将工作内容分类到'业务需求'和'技术需求'（单元格内可用<br>换行）",
        "3. 每个需求包含：编号+名称、背景、目的、进度（**不列提交次数**）",
        "4. 进度用列表形式（- 或数字编号），标注完成状态",
        "5. **项目文档节选提供了需求背景和目的信息**，可从中提取目的和背景",
        "6. 问题与思考从工作经验和遇到的困难中提炼，**特别是 fix/refactor 提交中的技术难点**",
        "7. 下周计划根据未完成的工作和新的安排编写",
    ])
    
    return "\n".join(lines)


def main():
    args = parse_args()
    materials = generate_materials(args)
    
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(materials)
        print(f"素材摘要已保存至: {args.output}")
    else:
        print(materials)


if __name__ == "__main__":
    main()
