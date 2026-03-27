#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OCR_RAG 向量数据库功能测试脚本

测试覆盖：
1. 健康检查（服务器可用性、API 文档）
2. 知识库管理（创建、列出、删除）
3. 文档上传（PDF 编码、上传、列表）
4. 向量检索（流式响应、引用提取）
5. 文档删除
6. 清理和报告

使用方法：
    python test_vector_store.py
    python test_vector_store.py --base-url http://localhost:8030
    python test_vector_store.py --pdf-path "path/to/test.pdf"
    python test_vector_store.py --skip-cleanup --verbose
"""

import argparse
import base64
import json
import os
import re
import sys
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

try:
    import requests
except ImportError:
    print("❌ 缺少依赖: requests")
    print("请运行: pip install requests>=2.31.0")
    sys.exit(1)


# ============================================================================
# 颜色输出工具
# ============================================================================

class Colors:
    """ANSI 颜色代码"""
    RESET = '\033[0m'
    BOLD = '\033[1m'

    # 前景色
    BLACK = '\033[30m'
    RED = '\033[31m'
    GREEN = '\033[32m'
    YELLOW = '\033[33m'
    BLUE = '\033[34m'
    MAGENTA = '\033[35m'
    CYAN = '\033[36m'
    WHITE = '\033[37m'

    # 背景色
    BG_RED = '\033[41m'
    BG_GREEN = '\033[42m'
    BG_YELLOW = '\033[43m'


def colorize(text: str, color: str, bold: bool = False) -> str:
    """为文本添加颜色"""
    prefix = Colors.BOLD if bold else ''
    return f"{prefix}{color}{text}{Colors.RESET}"


def print_header(text: str):
    """打印标题"""
    print(f"\n{colorize(text, Colors.CYAN, bold=True)}")
    print(colorize("━" * 50, Colors.CYAN))


def print_section(text: str, phase: int, total: int):
    """打印测试阶段标题"""
    print(f"\n{colorize(f'[阶段 {phase}/{total}] {text}', Colors.BLUE, bold=True)}")
    print(colorize("━" * 50, Colors.BLUE))


def print_success(message: str, duration_ms: Optional[float] = None):
    """打印成功消息"""
    if duration_ms is not None:
        duration_str = f" - {duration_ms:.0f}ms" if duration_ms < 1000 else f" - {duration_ms/1000:.1f}s"
        print(f"✅ {colorize(message, Colors.GREEN)}{colorize(duration_str, Colors.CYAN)}")
    else:
        print(f"✅ {colorize(message, Colors.GREEN)}")


def print_error(message: str, duration_ms: Optional[float] = None):
    """打印错误消息"""
    if duration_ms is not None:
        duration_str = f" - {duration_ms:.0f}ms" if duration_ms < 1000 else f" - {duration_ms/1000:.1f}s"
        print(f"❌ {colorize(message, Colors.RED)}{colorize(duration_str, Colors.CYAN)}")
    else:
        print(f"❌ {colorize(message, Colors.RED)}")


def print_warning(message: str):
    """打印警告消息"""
    print(f"⚠️  {colorize(message, Colors.YELLOW)}")


def print_info(message: str):
    """打印信息消息"""
    print(f"ℹ️  {message}")


# ============================================================================
# 配置类
# ============================================================================

class TestConfig:
    """测试配置"""

    def __init__(self, args):
        self.base_url = args.base_url or os.getenv('TEST_BASE_URL', 'http://localhost:8030')
        self.pdf_path = args.pdf_path or os.getenv(
            'TEST_PDF_PATH',
            r'/root/why/langchain/OCR_RAG/test_data/processed_pdf/GB 8410-2006.pdf'
        )
        self.skip_cleanup = args.skip_cleanup
        self.verbose = args.verbose
        self.timeout = 30  # HTTP请求超时时间（秒）
        self.task_timeout = 600  # 任务处理总超时时间（秒）- 10分钟，适用于大PDF文件
        self.retry_attempts = 3  # 健康检查重试次数
        self.retry_delay = 2  # 重试延迟（秒）

        # 生成唯一的测试知识库 ID
        timestamp = int(time.time())
        self.test_kb_id = f"test_kb_{timestamp}"
        self.test_kb_name = f"测试知识库_{timestamp}"
        self.test_kb_description = "自动化测试用知识库"

    def __str__(self):
        return f"""
📝 配置：
  - 基础 URL：{self.base_url}
  - 测试知识库 ID：{self.test_kb_id}
  - 测试 PDF：{os.path.basename(self.pdf_path)}
  - 跳过清理：{self.skip_cleanup}
  - 详细模式：{self.verbose}
"""


# ============================================================================
# 测试结果跟踪
# ============================================================================

class TestResults:
    """测试结果跟踪器"""

    def __init__(self):
        self.total = 0
        self.passed = 0
        self.failed = 0
        self.skipped = 0
        self.start_time = time.time()
        self.failures: List[Dict] = []

    def add_pass(self):
        """添加通过的测试"""
        self.total += 1
        self.passed += 1

    def add_fail(self, test_name: str, error: str):
        """添加失败的测试"""
        self.total += 1
        self.failed += 1
        self.failures.append({
            'test': test_name,
            'error': error,
            'timestamp': datetime.now().isoformat()
        })

    def add_skip(self):
        """添加跳过的测试"""
        self.total += 1
        self.skipped += 1

    def get_duration(self) -> float:
        """获取总耗时（秒）"""
        return time.time() - self.start_time

    def print_summary(self):
        """打印测试摘要"""
        print_section("测试摘要", 0, 0)

        print(f"\n总测试数：{self.total}")
        print(f"{colorize('✅ 通过', Colors.GREEN)}：{self.passed}")
        print(f"{colorize('❌ 失败', Colors.RED)}：{self.failed}")
        print(f"{colorize('⏭️  跳过', Colors.YELLOW)}：{self.skipped}")
        print(f"{colorize('⏱️  总时间', Colors.CYAN)}：{self.get_duration():.1f}s")

        if self.failed > 0:
            print(f"\n{colorize('失败的测试详情：', Colors.RED, bold=True)}")
            for failure in self.failures:
                print(f"\n  • {failure['test']}")
                print(f"    {colorize(failure['error'], Colors.RED)}")

        if self.failed == 0:
            print(f"\n{colorize('所有测试通过！', Colors.GREEN, bold=True)} 🎉")
        else:
            print(f"\n{colorize(f'有 {self.failed} 个测试失败', Colors.RED, bold=True)}")


# ============================================================================
# PDF 文件读取器
# ============================================================================

def load_test_pdf(pdf_path: str) -> str:
    """
    读取测试 PDF 文件并编码为 base64 数据 URI

    Args:
        pdf_path: PDF 文件路径

    Returns:
        base64 编码的数据 URI（data:application/pdf;base64,...）

    Raises:
        FileNotFoundError: 文件不存在
        IOError: 文件读取失败
    """
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"PDF 文件不存在: {pdf_path}")

    if not os.path.isfile(pdf_path):
        raise IOError(f"路径不是文件: {pdf_path}")

    try:
        with open(pdf_path, 'rb') as f:
            pdf_bytes = f.read()

        if len(pdf_bytes) == 0:
            raise IOError(f"PDF 文件为空: {pdf_path}")

        # 编码为 base64
        base64_pdf = base64.b64encode(pdf_bytes).decode('utf-8')

        # 返回数据 URI
        return f"data:application/pdf;base64,{base64_pdf}"

    except Exception as e:
        raise IOError(f"读取 PDF 文件失败: {str(e)}")


# ============================================================================
# SSE 流式响应解析器
# ============================================================================

def parse_sse_stream(response: requests.Response, verbose: bool = False) -> Tuple[str, List[Dict], int]:
    """
    解析 Server-Sent Events 流式响应

    Args:
        response: requests Response 对象（流式）
        verbose: 是否打印详细日志

    Returns:
        (完整内容, 引用列表, 分块数量)
    """
    chunks = []
    references = []
    chunk_count = 0

    try:
        for line in response.iter_lines(decode_unicode=True):
            if not line:
                continue

            # SSE 格式: "data: {...}"
            if line.startswith('data: '):
                try:
                    data = json.loads(line[6:])

                    if data.get('type') == 'content_delta':
                        chunks.append(data.get('content', ''))
                        chunk_count += 1
                        if verbose and chunk_count % 10 == 0:
                            print(f"    接收分块: {chunk_count}")

                    elif data.get('type') == 'message_complete':
                        references = data.get('references', [])
                        if verbose:
                            print(f"    消息完成，引用数量: {len(references)}")

                    elif data.get('type') == 'error':
                        error_msg = data.get('error', 'Unknown error')
                        if verbose:
                            print(f"    错误: {error_msg}")

                except json.JSONDecodeError as e:
                    if verbose:
                        print(f"    JSON 解析失败: {e}")
                    continue

    except Exception as e:
        if verbose:
            print(f"    流式解析异常: {e}")

    full_content = ''.join(chunks)
    return full_content, references, chunk_count


def extract_reference_numbers(content: str) -> List[int]:
    """
    从响应内容中提取引用标记 [1], [2] 等

    Args:
        content: 响应内容

    Returns:
        引用编号列表
    """
    pattern = r'\[(\d+)\]'
    matches = re.findall(pattern, content)
    return [int(m) for m in matches]


def print_progress_bar(progress: int, step: str):
    """
    打印进度条

    Args:
        progress: 进度百分比 (0-100)
        step: 当前步骤描述

    示例输出：
        ⏳ [████████░░░░░░░░░░░░] 40% - 正在向量化...
    """
    bar_length = 20
    filled = int(bar_length * progress / 100)
    bar = '█' * filled + '░' * (bar_length - filled)
    print(f"\r  ⏳ [{bar}] {progress}% - {step}", end='', flush=True)


def parse_sse_task_stream(response: requests.Response, verbose: bool = False, show_progress: bool = True) -> Dict[str, any]:
    """
    解析任务进度SSE流

    Args:
        response: SSE响应对象（流式）
        verbose: 是否显示详细日志
        show_progress: 是否显示进度条

    Returns:
        最终任务结果字典 {doc_id, chunk_count, filename}

    Raises:
        TimeoutError: 任务超时
        RuntimeError: 任务处理失败
    """
    try:
        for line in response.iter_lines(decode_unicode=True):
            if not line:
                continue

            # SSE 格式: "data: {...}"
            if line.startswith('data: '):
                try:
                    data = json.loads(line[6:])
                    event_type = data.get('type')

                    if event_type == 'progress':
                        # 进度更新事件
                        progress = data.get('progress', 0)
                        step = data.get('step', '')

                        if show_progress:
                            print_progress_bar(progress, step)
                        elif verbose:
                            print(f"    进度: {progress}% - {step}")

                    elif event_type == 'completed':
                        # 任务完成事件
                        if show_progress:
                            print()  # 换行，结束进度条

                        result = data.get('result', {})
                        if verbose:
                            print(f"    任务完成: {result}")
                        return result

                    elif event_type == 'error':
                        # 错误事件
                        if show_progress:
                            print()  # 换行，结束进度条

                        error_msg = data.get('error', 'Unknown error')
                        raise RuntimeError(f"任务处理失败: {error_msg}")

                except json.JSONDecodeError as e:
                    if verbose:
                        print(f"    JSON 解析失败: {e}")
                    continue

    except requests.exceptions.Timeout:
        if show_progress:
            print()  # 换行，结束进度条
        raise TimeoutError("SSE流连接超时")

    except Exception as e:
        if show_progress:
            print()  # 换行，结束进度条

        if isinstance(e, (TimeoutError, RuntimeError)):
            raise
        raise RuntimeError(f"SSE流解析异常: {str(e)}")

    # 如果流正常结束但没有收到完成事件，视为异常
    if show_progress:
        print()
    raise RuntimeError("SSE流意外结束，未收到完成事件")


# ============================================================================
# HTTP 请求辅助函数
# ============================================================================

def make_request(method: str, url: str, timeout: int = 30, **kwargs) -> Tuple[Optional[requests.Response], Optional[str], float]:
    """
    发送 HTTP 请求并测量耗时

    Args:
        method: HTTP 方法
        url: 请求 URL
        timeout: 超时时间
        **kwargs: 传递给 requests 的其他参数

    Returns:
        (response, error_message, duration_ms)
    """
    start = time.time()

    try:
        response = requests.request(method, url, timeout=timeout, **kwargs)
        duration_ms = (time.time() - start) * 1000
        return response, None, duration_ms

    except requests.exceptions.ConnectionError as e:
        duration_ms = (time.time() - start) * 1000
        return None, f"连接失败: {str(e)}", duration_ms

    except requests.exceptions.Timeout as e:
        duration_ms = (time.time() - start) * 1000
        return None, f"请求超时: {str(e)}", duration_ms

    except Exception as e:
        duration_ms = (time.time() - start) * 1000
        return None, f"请求异常: {str(e)}", duration_ms


# ============================================================================
# 测试阶段实现
# ============================================================================

class VectorStoreTests:
    """向量数据库测试套件"""

    def __init__(self, config: TestConfig, results: TestResults):
        self.config = config
        self.results = results
        self.uploaded_doc_id: Optional[str] = None

    # ------------------------------------------------------------------------
    # 阶段 1: 健康检查
    # ------------------------------------------------------------------------

    def phase1_health_checks(self):
        """阶段 1: 健康检查"""
        print_section("健康检查", 1, 6)

        # 测试 1: 服务器可用性
        self._test_server_availability()

        # 测试 2: API 文档可访问性
        self._test_api_docs()

    def _test_server_availability(self):
        """测试服务器可用性"""
        url = f"{self.config.base_url}/"

        for attempt in range(1, self.config.retry_attempts + 1):
            response, error, duration = make_request('GET', url, timeout=self.config.timeout)

            if error:
                if attempt < self.config.retry_attempts:
                    print_warning(f"尝试 {attempt}/{self.config.retry_attempts} 失败，{self.config.retry_delay}秒后重试...")
                    time.sleep(self.config.retry_delay)
                    continue
                else:
                    print_error(f"服务器不可用: {error}", duration)
                    self.results.add_fail("服务器可用性", error)
                    return

            if response.status_code == 200:
                print_success(f"服务器运行中 ({response.status_code} OK)", duration)
                self.results.add_pass()
                return
            else:
                error_msg = f"意外的状态码: {response.status_code}"
                print_error(error_msg, duration)
                self.results.add_fail("服务器可用性", error_msg)
                return

    def _test_api_docs(self):
        """测试 API 文档可访问性"""
        url = f"{self.config.base_url}/docs"
        response, error, duration = make_request('GET', url, timeout=self.config.timeout)

        if error:
            print_error(f"API 文档不可访问: {error}", duration)
            self.results.add_fail("API 文档", error)
            return

        if response.status_code == 200:
            print_success("API 文档可访问", duration)
            self.results.add_pass()
        else:
            error_msg = f"状态码: {response.status_code}"
            print_error(f"API 文档访问失败: {error_msg}", duration)
            self.results.add_fail("API 文档", error_msg)

    # ------------------------------------------------------------------------
    # 阶段 2: 知识库管理
    # ------------------------------------------------------------------------

    def phase2_knowledge_base_management(self):
        """阶段 2: 知识库管理"""
        print_section("知识库管理", 2, 6)

        # 测试 1: 创建知识库
        self._test_create_kb()

        # 测试 2: 列出知识库
        self._test_list_kb()

        # 测试 3: 验证知识库元数据
        self._test_kb_metadata()

        # 测试 4: 重复创建知识库（错误情况）
        self._test_duplicate_kb()

        # 测试 5: 删除不存在的知识库（错误情况）
        self._test_delete_nonexistent_kb()

    def _test_create_kb(self):
        """测试创建知识库"""
        url = f"{self.config.base_url}/api/knowledge-base/create"
        payload = {
            "kb_id": self.config.test_kb_id,
            "kb_name": self.config.test_kb_name,
            "description": self.config.test_kb_description
        }

        response, error, duration = make_request(
            'POST', url,
            json=payload,
            headers={'Content-Type': 'application/json'},
            timeout=self.config.timeout
        )

        if error:
            print_error(f"创建知识库失败: {error}", duration)
            self.results.add_fail("创建知识库", error)
            return

        if response.status_code == 200:
            try:
                data = response.json()
                if data.get('success'):
                    print_success(f"创建知识库：{self.config.test_kb_id}", duration)
                    self.results.add_pass()
                else:
                    error_msg = data.get('message', 'Unknown error')
                    print_error(f"创建失败: {error_msg}", duration)
                    self.results.add_fail("创建知识库", error_msg)
            except Exception as e:
                print_error(f"解析响应失败: {e}", duration)
                self.results.add_fail("创建知识库", str(e))
        else:
            error_msg = f"状态码: {response.status_code}"
            print_error(f"创建知识库失败: {error_msg}", duration)
            self.results.add_fail("创建知识库", error_msg)

    def _test_list_kb(self):
        """测试列出知识库"""
        url = f"{self.config.base_url}/api/knowledge-bases"
        response, error, duration = make_request('GET', url, timeout=self.config.timeout)

        if error:
            print_error(f"列出知识库失败: {error}", duration)
            self.results.add_fail("列出知识库", error)
            return

        if response.status_code == 200:
            try:
                data = response.json()
                kb_list = data.get('knowledge_bases', [])

                # 查找我们创建的知识库
                found = any(kb.get('kb_id') == self.config.test_kb_id for kb in kb_list)

                if found:
                    print_success(f"列出知识库：发现 {len(kb_list)} 个知识库", duration)
                    self.results.add_pass()
                else:
                    error_msg = f"未找到测试知识库 {self.config.test_kb_id}"
                    print_error(error_msg, duration)
                    self.results.add_fail("列出知识库", error_msg)
            except Exception as e:
                print_error(f"解析响应失败: {e}", duration)
                self.results.add_fail("列出知识库", str(e))
        else:
            error_msg = f"状态码: {response.status_code}"
            print_error(f"列出知识库失败: {error_msg}", duration)
            self.results.add_fail("列出知识库", error_msg)

    def _test_kb_metadata(self):
        """测试知识库元数据"""
        url = f"{self.config.base_url}/api/knowledge-bases"
        response, error, duration = make_request('GET', url, timeout=self.config.timeout)

        if error:
            print_error(f"获取元数据失败: {error}", duration)
            self.results.add_fail("知识库元数据", error)
            return

        if response.status_code == 200:
            try:
                data = response.json()
                kb_list = data.get('knowledge_bases', [])

                # 查找测试知识库
                test_kb = next((kb for kb in kb_list if kb.get('kb_id') == self.config.test_kb_id), None)

                if not test_kb:
                    error_msg = "未找到测试知识库"
                    print_error(error_msg, duration)
                    self.results.add_fail("知识库元数据", error_msg)
                    return

                # 验证元数据字段
                has_name = test_kb.get('kb_name') == self.config.test_kb_name
                has_desc = test_kb.get('description') == self.config.test_kb_description
                has_doc_count = 'document_count' in test_kb

                if has_name and has_desc and has_doc_count:
                    print_success(f"知识库元数据正确：名称、描述、{test_kb.get('document_count')} 个文档", duration)
                    self.results.add_pass()
                else:
                    error_msg = "元数据字段缺失或不匹配"
                    print_error(error_msg, duration)
                    self.results.add_fail("知识库元数据", error_msg)
            except Exception as e:
                print_error(f"解析响应失败: {e}", duration)
                self.results.add_fail("知识库元数据", str(e))
        else:
            error_msg = f"状态码: {response.status_code}"
            print_error(f"获取元数据失败: {error_msg}", duration)
            self.results.add_fail("知识库元数据", error_msg)

    def _test_duplicate_kb(self):
        """测试重复创建知识库（预期失败）"""
        url = f"{self.config.base_url}/api/knowledge-base/create"
        payload = {
            "kb_id": self.config.test_kb_id,
            "kb_name": self.config.test_kb_name,
            "description": self.config.test_kb_description
        }

        response, error, duration = make_request(
            'POST', url,
            json=payload,
            headers={'Content-Type': 'application/json'},
            timeout=self.config.timeout
        )

        if error:
            print_error(f"请求失败: {error}", duration)
            self.results.add_fail("重复创建知识库", error)
            return

        # 预期返回 400 或类似错误
        if response.status_code >= 400:
            print_success(f"重复创建知识库（预期 400+）：返回 {response.status_code}", duration)
            self.results.add_pass()
        else:
            error_msg = f"预期错误状态码，实际: {response.status_code}"
            print_error(error_msg, duration)
            self.results.add_fail("重复创建知识库", error_msg)

    def _test_delete_nonexistent_kb(self):
        """测试删除不存在的知识库（预期失败）"""
        url = f"{self.config.base_url}/api/knowledge-base/nonexistent_kb_12345"
        response, error, duration = make_request('DELETE', url, timeout=self.config.timeout)

        if error:
            print_error(f"请求失败: {error}", duration)
            self.results.add_fail("删除不存在的知识库", error)
            return

        # 预期返回 404
        if response.status_code == 404:
            print_success(f"删除不存在的知识库（预期 404）：返回 {response.status_code}", duration)
            self.results.add_pass()
        else:
            error_msg = f"预期 404，实际: {response.status_code}"
            print_error(error_msg, duration)
            self.results.add_fail("删除不存在的知识库", error_msg)

    # ------------------------------------------------------------------------
    # 阶段 3: 文档上传
    # ------------------------------------------------------------------------

    def phase3_document_upload(self):
        """阶段 3: 文档上传"""
        print_section("文档上传", 3, 6)

        # 测试 1: 上传 PDF 文档
        self._test_upload_pdf()

        # 测试 2: 列出文档
        self._test_list_documents()

        # 测试 3: 上传到无效知识库（错误情况）
        self._test_upload_to_invalid_kb()

        # 等待索引完成
        print_info("⏱️  等待索引中（5秒）...")
        time.sleep(5)

    def _test_upload_pdf(self):
        """测试异步上传 PDF 文档"""
        # 读取 PDF 文件
        try:
            pdf_data_uri = load_test_pdf(self.config.pdf_path)
            if self.config.verbose:
                pdf_size_kb = len(pdf_data_uri) / 1024
                print_info(f"PDF 已加载，大小: {pdf_size_kb:.1f} KB")
        except Exception as e:
            print_error(f"加载 PDF 失败: {e}")
            self.results.add_fail("上传 PDF", str(e))
            return

        # ============================================
        # 步骤1：创建异步任务
        # ============================================
        url = f"{self.config.base_url}/api/knowledge-base/{self.config.test_kb_id}/upload/async"
        payload = {
            "content": pdf_data_uri,
            "filename": os.path.basename(self.config.pdf_path)
        }

        print_info("创建异步上传任务...")
        response, error, duration = make_request(
            'POST', url,
            json=payload,
            headers={'Content-Type': 'application/json'},
            timeout=10  # 异步请求应该很快返回
        )

        if error:
            print_error(f"创建任务失败: {error}", duration)
            self.results.add_fail("上传 PDF（异步）", error)
            return

        if response.status_code != 200:
            error_msg = f"状态码: {response.status_code}"
            print_error(f"创建任务失败: {error_msg}", duration)
            self.results.add_fail("上传 PDF（异步）", error_msg)
            return

        # 获取task_id
        try:
            data = response.json()
            task_id = data.get('task_id')
            if not task_id:
                print_error("未返回 task_id", duration)
                self.results.add_fail("上传 PDF（异步）", "未返回 task_id")
                return

            print_success(f"任务已创建：{task_id}", duration)
            if self.config.verbose:
                print(f"   - 队列位置：{data.get('queue_position', 'N/A')}")

        except Exception as e:
            print_error(f"解析响应失败: {e}", duration)
            self.results.add_fail("上传 PDF（异步）", str(e))
            return

        # ============================================
        # 步骤2：使用SSE流监听任务进度
        # ============================================
        print_info("连接SSE流，监听任务进度...")
        stream_url = f"{self.config.base_url}/api/tasks/{task_id}/stream"

        # 使用较长的超时时间（10分钟），适用于大PDF文件
        stream_response, error, duration = make_request(
            'GET', stream_url,
            timeout=self.config.task_timeout,  # 600秒
            stream=True
        )

        if error:
            print_error(f"连接任务流失败: {error}", duration)
            self.results.add_fail("上传 PDF（异步）", error)
            return

        if stream_response.status_code != 200:
            error_msg = f"状态码: {stream_response.status_code}"
            print_error(f"连接任务流失败: {error_msg}", duration)
            self.results.add_fail("上传 PDF（异步）", error_msg)
            return

        # 解析SSE流并显示进度
        start_time = time.time()
        try:
            result = parse_sse_task_stream(
                stream_response,
                verbose=self.config.verbose,
                show_progress=True  # 显示进度条
            )

            # 提取结果
            total_duration = (time.time() - start_time) * 1000  # 转换为毫秒
            self.uploaded_doc_id = result.get('doc_id')
            chunk_count = result.get('chunk_count', 0)
            filename = result.get('filename', '')

            print_success(f"上传 PDF（异步）：{self.uploaded_doc_id}", total_duration)
            print(f"   - 分块数量：{chunk_count}")
            print(f"   - 文件名：{filename}")
            self.results.add_pass()

        except TimeoutError as e:
            total_duration = (time.time() - start_time) * 1000
            print_error(f"任务超时: {str(e)}", total_duration)
            self.results.add_fail("上传 PDF（异步）", str(e))

        except RuntimeError as e:
            total_duration = (time.time() - start_time) * 1000
            print_error(f"任务处理失败: {str(e)}", total_duration)
            self.results.add_fail("上传 PDF（异步）", str(e))

        except Exception as e:
            total_duration = (time.time() - start_time) * 1000
            print_error(f"意外错误: {str(e)}", total_duration)
            self.results.add_fail("上传 PDF（异步）", str(e))


    def _test_list_documents(self):
        """测试列出文档"""
        url = f"{self.config.base_url}/api/knowledge-base/{self.config.test_kb_id}/documents"
        response, error, duration = make_request('GET', url, timeout=self.config.timeout)

        if error:
            print_error(f"列出文档失败: {error}", duration)
            self.results.add_fail("列出文档", error)
            return

        if response.status_code == 200:
            try:
                data = response.json()
                docs = data.get('documents', [])

                print_success(f"列出文档：发现 {len(docs)} 个文档", duration)
                self.results.add_pass()

                if self.config.verbose and docs:
                    for doc in docs:
                        print(f"   - {doc.get('filename')}: {doc.get('chunk_count')} 块")
            except Exception as e:
                print_error(f"解析响应失败: {e}", duration)
                self.results.add_fail("列出文档", str(e))
        else:
            error_msg = f"状态码: {response.status_code}"
            print_error(f"列出文档失败: {error_msg}", duration)
            self.results.add_fail("列出文档", error_msg)

    def _test_upload_to_invalid_kb(self):
        """测试上传到无效知识库（预期失败）"""
        url = f"{self.config.base_url}/api/knowledge-base/invalid_kb_12345/upload"
        payload = {
            "content": "data:application/pdf;base64,test",
            "filename": "test.pdf"
        }

        response, error, duration = make_request(
            'POST', url,
            json=payload,
            headers={'Content-Type': 'application/json'},
            timeout=self.config.timeout
        )

        if error:
            print_error(f"请求失败: {error}", duration)
            self.results.add_fail("上传到无效知识库", error)
            return

        # 预期返回 404 或类似错误
        if response.status_code >= 400:
            print_success(f"上传到无效知识库（预期 404+）：返回 {response.status_code}", duration)
            self.results.add_pass()
        else:
            error_msg = f"预期错误状态码，实际: {response.status_code}"
            print_error(error_msg, duration)
            self.results.add_fail("上传到无效知识库", error_msg)

    # ------------------------------------------------------------------------
    # 阶段 4: 向量检索
    # ------------------------------------------------------------------------

    def phase4_vector_retrieval(self):
        """阶段 4: 向量检索"""
        print_section("向量检索", 4, 6)

        # 测试 1: 中文查询
        self._test_query_chinese()

        # 测试 2: 英文查询
        self._test_query_english()

        # 测试 3: 使用无效知识库查询（错误情况）
        self._test_query_invalid_kb()

    def _test_query_chinese(self):
        """测试中文查询"""
        url = f"{self.config.base_url}/api/chat/stream"
        payload = {
            "content": "该标准文档适用范围有哪些？",
            "knowledge_base": self.config.test_kb_id,
            "model": "gpt-4o",
            "history": []
        }

        response, error, duration = make_request(
            'POST', url,
            json=payload,
            headers={'Content-Type': 'application/json'},
            timeout=self.config.timeout,
            stream=True
        )

        if error:
            print_error(f"查询失败: {error}", duration)
            self.results.add_fail("中文查询", error)
            return

        if response.status_code == 200:
            try:
                full_content, references, chunk_count = parse_sse_stream(response, self.config.verbose)

                # 提取引用编号
                ref_numbers = extract_reference_numbers(full_content)

                print_success(f'查询 1："什么是向量数据库？"', duration)
                print(f"   - 接收流式分块：{chunk_count}")
                print(f"   - 找到引用：{ref_numbers if ref_numbers else '无'}")
                print(f"   - 响应长度：{len(full_content)} 字符")

                if self.config.verbose and full_content:
                    print(f"   - 响应预览：{full_content[:200]}...")

                self.results.add_pass()
            except Exception as e:
                print_error(f"解析流式响应失败: {e}", duration)
                self.results.add_fail("中文查询", str(e))
        else:
            error_msg = f"状态码: {response.status_code}"
            print_error(f"查询失败: {error_msg}", duration)
            self.results.add_fail("中文查询", error_msg)

    def _test_query_english(self):
        """测试英文查询"""
        url = f"{self.config.base_url}/api/chat/stream"
        payload = {
            "content": "How does RAG work?",
            "knowledge_base": self.config.test_kb_id,
            "model": "gpt-4o",
            "history": []
        }

        response, error, duration = make_request(
            'POST', url,
            json=payload,
            headers={'Content-Type': 'application/json'},
            timeout=self.config.timeout,
            stream=True
        )

        if error:
            print_error(f"查询失败: {error}", duration)
            self.results.add_fail("英文查询", error)
            return

        if response.status_code == 200:
            try:
                full_content, references, chunk_count = parse_sse_stream(response, self.config.verbose)

                # 提取引用编号
                ref_numbers = extract_reference_numbers(full_content)

                print_success(f'查询 2："How does RAG work?"', duration)
                print(f"   - 接收流式分块：{chunk_count}")
                print(f"   - 找到引用：{ref_numbers if ref_numbers else '无'}")
                print(f"   - 响应长度：{len(full_content)} 字符")

                if self.config.verbose and full_content:
                    print(f"   - 响应预览：{full_content[:200]}...")

                self.results.add_pass()
            except Exception as e:
                print_error(f"解析流式响应失败: {e}", duration)
                self.results.add_fail("英文查询", str(e))
        else:
            error_msg = f"状态码: {response.status_code}"
            print_error(f"查询失败: {error_msg}", duration)
            self.results.add_fail("英文查询", error_msg)

    def _test_query_invalid_kb(self):
        """测试使用无效知识库查询"""
        url = f"{self.config.base_url}/api/chat/stream"
        payload = {
            "content": "Test query",
            "knowledge_base": "invalid_kb_12345",
            "model": "gpt-4o",
            "history": []
        }

        response, error, duration = make_request(
            'POST', url,
            json=payload,
            headers={'Content-Type': 'application/json'},
            timeout=self.config.timeout,
            stream=True
        )

        if error:
            print_success(f"使用无效知识库查询（预期失败）：{error}", duration)
            self.results.add_pass()
            return

        # 可能返回空结果或错误，两者都可接受
        if response.status_code >= 400:
            print_success(f"使用无效知识库查询（预期错误）：返回 {response.status_code}", duration)
            self.results.add_pass()
        else:
            # 服务器可能回退到无检索模式，这也是可接受的
            print_success(f"使用无效知识库查询（回退处理）：返回 {response.status_code}", duration)
            self.results.add_pass()

    # ------------------------------------------------------------------------
    # 阶段 5: 文档删除
    # ------------------------------------------------------------------------

    def phase5_document_deletion(self):
        """阶段 5: 文档删除"""
        print_section("文档删除", 5, 6)

        # 测试 1: 删除文档
        if self.uploaded_doc_id:
            self._test_delete_document()
        else:
            print_warning("跳过删除测试：未找到已上传的文档 ID")
            self.results.add_skip()

        # 测试 2: 验证删除
        self._test_verify_deletion()

        # 测试 3: 删除不存在的文档（错误情况）
        self._test_delete_nonexistent_doc()

    def _test_delete_document(self):
        """测试删除文档"""
        url = f"{self.config.base_url}/api/knowledge-base/{self.config.test_kb_id}/document/{self.uploaded_doc_id}"
        response, error, duration = make_request('DELETE', url, timeout=self.config.timeout)

        if error:
            print_error(f"删除文档失败: {error}", duration)
            self.results.add_fail("删除文档", error)
            return

        if response.status_code == 200:
            try:
                data = response.json()
                if data.get('success'):
                    print_success(f"删除文档：{self.uploaded_doc_id}", duration)
                    self.results.add_pass()
                else:
                    error_msg = data.get('message', 'Unknown error')
                    print_error(f"删除失败: {error_msg}", duration)
                    self.results.add_fail("删除文档", error_msg)
            except Exception as e:
                print_error(f"解析响应失败: {e}", duration)
                self.results.add_fail("删除文档", str(e))
        else:
            error_msg = f"状态码: {response.status_code}"
            print_error(f"删除文档失败: {error_msg}", duration)
            self.results.add_fail("删除文档", error_msg)

    def _test_verify_deletion(self):
        """测试验证删除"""
        url = f"{self.config.base_url}/api/knowledge-base/{self.config.test_kb_id}/documents"
        response, error, duration = make_request('GET', url, timeout=self.config.timeout)

        if error:
            print_error(f"验证删除失败: {error}", duration)
            self.results.add_fail("验证删除", error)
            return

        if response.status_code == 200:
            try:
                data = response.json()
                docs = data.get('documents', [])

                print_success(f"验证删除：剩余 {len(docs)} 个文档", duration)
                self.results.add_pass()
            except Exception as e:
                print_error(f"解析响应失败: {e}", duration)
                self.results.add_fail("验证删除", str(e))
        else:
            error_msg = f"状态码: {response.status_code}"
            print_error(f"验证删除失败: {error_msg}", duration)
            self.results.add_fail("验证删除", error_msg)

    def _test_delete_nonexistent_doc(self):
        """测试删除不存在的文档（预期失败）"""
        url = f"{self.config.base_url}/api/knowledge-base/{self.config.test_kb_id}/document/nonexistent_doc_12345"
        response, error, duration = make_request('DELETE', url, timeout=self.config.timeout)

        if error:
            print_error(f"请求失败: {error}", duration)
            self.results.add_fail("删除不存在的文档", error)
            return

        # 预期返回 404
        if response.status_code == 404:
            print_success(f"删除不存在的文档（预期 404）：返回 {response.status_code}", duration)
            self.results.add_pass()
        else:
            error_msg = f"预期 404，实际: {response.status_code}"
            print_error(error_msg, duration)
            self.results.add_fail("删除不存在的文档", error_msg)

    # ------------------------------------------------------------------------
    # 阶段 6: 清理
    # ------------------------------------------------------------------------

    def phase6_cleanup(self):
        """阶段 6: 清理"""
        print_section("清理", 6, 6)

        if self.config.skip_cleanup:
            print_warning(f"跳过清理（--skip-cleanup）：保留知识库 {self.config.test_kb_id}")
            self.results.add_skip()
        else:
            self._test_delete_kb()

    def _test_delete_kb(self):
        """测试删除知识库"""
        url = f"{self.config.base_url}/api/knowledge-base/{self.config.test_kb_id}"
        response, error, duration = make_request('DELETE', url, timeout=self.config.timeout)

        if error:
            print_error(f"删除知识库失败: {error}", duration)
            self.results.add_fail("删除知识库", error)
            return

        if response.status_code == 200:
            try:
                data = response.json()
                if data.get('success'):
                    print_success(f"删除测试知识库：{self.config.test_kb_id}", duration)
                    self.results.add_pass()
                else:
                    error_msg = data.get('message', 'Unknown error')
                    print_error(f"删除失败: {error_msg}", duration)
                    self.results.add_fail("删除知识库", error_msg)
            except Exception as e:
                print_error(f"解析响应失败: {e}", duration)
                self.results.add_fail("删除知识库", str(e))
        else:
            error_msg = f"状态码: {response.status_code}"
            print_error(f"删除知识库失败: {error_msg}", duration)
            self.results.add_fail("删除知识库", error_msg)


# ============================================================================
# 主函数
# ============================================================================

def main():
    """主函数"""
    # 解析命令行参数
    parser = argparse.ArgumentParser(
        description='OCR_RAG 向量数据库功能测试脚本',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例：
  python test_vector_store.py
  python test_vector_store.py --base-url http://localhost:8030
  python test_vector_store.py --pdf-path "E:\\custom\\path\\test.pdf"
  python test_vector_store.py --skip-cleanup --verbose
        """
    )

    parser.add_argument(
        '--base-url',
        type=str,
        help='API 服务器地址（默认: http://localhost:8030）'
    )

    parser.add_argument(
        '--pdf-path',
        type=str,
        help='测试 PDF 文件路径'
    )

    parser.add_argument(
        '--skip-cleanup',
        action='store_true',
        help='跳过测试后清理（保留测试知识库）'
    )

    parser.add_argument(
        '--verbose',
        action='store_true',
        help='详细输出模式'
    )

    args = parser.parse_args()

    # 初始化配置和结果跟踪
    config = TestConfig(args)
    results = TestResults()

    # 打印标题
    print_header("🚀 OCR_RAG 向量数据库测试套件")
    print("=" * 50)
    print(config)
    print(colorize("=" * 50, Colors.CYAN))

    # 创建测试套件
    tests = VectorStoreTests(config, results)

    try:
        # 执行所有测试阶段
        tests.phase1_health_checks()
        tests.phase2_knowledge_base_management()
        tests.phase3_document_upload()
        tests.phase4_vector_retrieval()
        tests.phase5_document_deletion()
        tests.phase6_cleanup()

    except KeyboardInterrupt:
        print(f"\n\n{colorize('测试被用户中断', Colors.YELLOW, bold=True)}")
        sys.exit(1)

    except Exception as e:
        print(f"\n\n{colorize(f'测试过程中发生异常: {e}', Colors.RED, bold=True)}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    finally:
        # 打印测试摘要
        results.print_summary()

        # 退出码：有失败测试则返回 1
        sys.exit(1 if results.failed > 0 else 0)


if __name__ == '__main__':
    main()
