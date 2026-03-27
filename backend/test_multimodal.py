"""
多模态RAG功能测试脚本

测试内容：
1. 上传包含图片的PDF，验证图片OCR识别
2. 上传包含表格的PDF，验证表格提取和Markdown转换
3. 执行查询，验证多模态资产的检索和展示

使用方法：
    python test_multimodal.py --pdf-with-images <图片PDF路径> --pdf-with-tables <表格PDF路径>

    或使用默认测试文件：
    python test_multimodal.py
"""

import os
import sys
import time
import json
import base64
import argparse
from pathlib import Path
from typing import Dict, Any, List
import requests

# 配置
API_BASE_URL = "http://localhost:8030"
TEST_KB_ID = "test_multimodal"
CONNECT_TIMEOUT = 30  # 连接超时：30秒
READ_TIMEOUT = 600    # 读取超时：10分钟（配合心跳机制）


class MultimodalTester:
    """多模态功能测试器"""

    def __init__(self, base_url: str = API_BASE_URL):
        self.base_url = base_url
        self.session = requests.Session()

    def print_section(self, title: str):
        """打印测试章节标题"""
        print("\n" + "=" * 60)
        print(f"  {title}")
        print("=" * 60)

    def print_success(self, message: str):
        """打印成功信息"""
        print(f"✅ {message}")

    def print_error(self, message: str):
        """打印错误信息"""
        print(f"❌ {message}")

    def print_info(self, message: str):
        """打印信息"""
        print(f"ℹ️  {message}")

    def check_backend_health(self) -> bool:
        """检查后端服务是否运行"""
        try:
            response = self.session.get(f"{self.base_url}/", timeout=5)
            if response.status_code == 200:
                self.print_success("后端服务运行正常")
                return True
            else:
                self.print_error(f"后端服务异常：状态码 {response.status_code}")
                return False
        except requests.exceptions.ConnectionError:
            self.print_error(f"无法连接到后端服务：{self.base_url}")
            self.print_info("请先启动后端服务：python start.py")
            return False
        except Exception as e:
            self.print_error(f"健康检查失败：{e}")
            return False

    def create_test_knowledge_base(self) -> bool:
        """创建测试知识库"""
        self.print_info(f"创建测试知识库：{TEST_KB_ID}")

        try:
            # 先尝试删除旧的测试知识库
            delete_url = f"{self.base_url}/api/knowledge-base/{TEST_KB_ID}"
            self.session.delete(delete_url, timeout=10)

            # 创建新的知识库
            create_url = f"{self.base_url}/api/knowledge-base/create"
            payload = {
                "kb_id": TEST_KB_ID,
                "kb_name": "多模态测试知识库",
                "description": "用于测试图片OCR和表格提取功能"
            }

            response = self.session.post(create_url, json=payload, timeout=10)

            if response.status_code == 200:
                self.print_success(f"知识库创建成功：{TEST_KB_ID}")
                return True
            else:
                self.print_error(f"知识库创建失败：{response.text}")
                return False

        except Exception as e:
            self.print_error(f"创建知识库异常：{e}")
            return False

    def upload_pdf_and_get_chunks(self, pdf_path: str) -> Dict[str, Any]:
        """
        上传PDF并获取处理结果

        返回：
        {
            "success": bool,
            "doc_id": str,
            "text_chunks": int,
            "image_chunks": int,
            "table_chunks": int,
            "images": List[Dict],
            "tables": List[Dict]
        }
        """
        if not os.path.exists(pdf_path):
            self.print_error(f"PDF文件不存在：{pdf_path}")
            return {"success": False}

        self.print_info(f"上传PDF：{os.path.basename(pdf_path)}")

        try:
            # 读取PDF文件
            with open(pdf_path, 'rb') as f:
                pdf_bytes = f.read()

            # Base64编码
            pdf_base64 = base64.b64encode(pdf_bytes).decode('utf-8')
            pdf_data_uri = f"data:application/pdf;base64,{pdf_base64}"

            file_size_mb = len(pdf_bytes) / (1024 * 1024)
            self.print_info(f"文件大小：{file_size_mb:.2f} MB")

            # 选择同步或异步上传
            if file_size_mb < 1.0:
                return self._upload_sync(pdf_data_uri, os.path.basename(pdf_path))
            else:
                return self._upload_async(pdf_data_uri, os.path.basename(pdf_path))

        except Exception as e:
            self.print_error(f"上传PDF失败：{e}")
            return {"success": False}

    def _upload_sync(self, pdf_data_uri: str, filename: str) -> Dict[str, Any]:
        """同步上传（<1MB）"""
        self.print_info("使用同步上传...")

        upload_url = f"{self.base_url}/api/knowledge-base/{TEST_KB_ID}/upload"
        payload = {
            "content": pdf_data_uri,
            "filename": filename
        }

        response = self.session.post(upload_url, json=payload, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT))

        if response.status_code == 200:
            result = response.json()
            self.print_success(f"同步上传成功：{result.get('doc_id')}")
            self.print_info(f"文档块数量：{result.get('chunk_count', 0)}")

            # 检查向量存储以获取详细信息
            return self._get_document_details(result.get('doc_id'))
        else:
            self.print_error(f"同步上传失败：{response.text}")
            return {"success": False}

    def _upload_async(self, pdf_data_uri: str, filename: str) -> Dict[str, Any]:
        """异步上传（>1MB）"""
        self.print_info("使用异步上传...")

        # 提交异步任务
        upload_url = f"{self.base_url}/api/knowledge-base/{TEST_KB_ID}/upload/async"
        payload = {
            "content": pdf_data_uri,
            "filename": filename
        }

        response = self.session.post(upload_url, json=payload, timeout=30)

        if response.status_code != 200:
            self.print_error(f"提交异步任务失败：{response.text}")
            return {"success": False}

        task_info = response.json()
        task_id = task_info.get("task_id")
        self.print_info(f"任务已创建：{task_id}")

        # 监听SSE流获取进度
        stream_url = f"{self.base_url}/api/tasks/{task_id}/stream"

        try:
            with self.session.get(stream_url, stream=True, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT)) as stream_response:
                for line in stream_response.iter_lines():
                    if not line:
                        continue

                    line_str = line.decode('utf-8')
                    if line_str.startswith('data: '):
                        data = json.loads(line_str[6:])

                        if data.get("type") == "progress":
                            progress = data.get("progress", 0)
                            step = data.get("step", "")
                            print(f"\r  ⏳ [{progress}%] {step}", end='', flush=True)

                        elif data.get("type") == "completed":
                            print()  # 换行
                            result = data.get("result", {})
                            doc_id = result.get("doc_id")
                            self.print_success(f"异步上传成功：{doc_id}")
                            self.print_info(f"文档块数量：{result.get('chunk_count', 0)}")

                            return self._get_document_details(doc_id)

                        elif data.get("type") == "error":
                            print()  # 换行
                            self.print_error(f"处理失败：{data.get('error')}")
                            return {"success": False}

        except Exception as e:
            self.print_error(f"监听任务进度失败：{e}")
            return {"success": False}

    def _get_document_details(self, doc_id: str) -> Dict[str, Any]:
        """获取文档详细信息"""
        try:
            # 获取向量预览
            preview_url = f"{self.base_url}/api/knowledge-base/{TEST_KB_ID}/vectors/preview?limit=50"
            response = self.session.get(preview_url, timeout=30)

            if response.status_code != 200:
                self.print_error(f"获取向量预览失败：{response.text}")
                return {"success": False}

            preview_data = response.json()
            chunks = preview_data.get("preview_chunks", [])

            # 统计不同类型的块
            text_chunks = []
            image_chunks = []
            table_chunks = []

            for chunk in chunks:
                metadata = chunk.get("metadata", {})
                chunk_type = metadata.get("type", "text")

                if chunk_type == "text":
                    text_chunks.append(chunk)
                elif chunk_type == "image":
                    image_chunks.append(chunk)
                elif chunk_type == "table":
                    table_chunks.append(chunk)

            self.print_info(f"文本块：{len(text_chunks)} 个")
            self.print_info(f"图片块：{len(image_chunks)} 个")
            self.print_info(f"表格块：{len(table_chunks)} 个")

            # 加载完整的图片和表格资产
            images = self._load_image_assets(image_chunks)
            tables = self._load_table_assets(table_chunks)

            return {
                "success": True,
                "doc_id": doc_id,
                "text_chunks": len(text_chunks),
                "image_chunks": len(image_chunks),
                "table_chunks": len(table_chunks),
                "images": images,
                "tables": tables
            }

        except Exception as e:
            self.print_error(f"获取文档详情失败：{e}")
            return {"success": False}

    def _load_image_assets(self, image_chunks: List[Dict]) -> List[Dict]:
        """加载图片资产"""
        images = []

        for chunk in image_chunks:
            metadata = chunk.get("metadata", {})
            image_ref = metadata.get("image_ref")

            if not image_ref:
                continue

            # 尝试从文件系统加载
            asset_path = Path(f"backend/vector_stores/{TEST_KB_ID}/assets/images/{image_ref}.json")

            if asset_path.exists():
                try:
                    with open(asset_path, 'r', encoding='utf-8') as f:
                        image_data = json.load(f)
                        images.append(image_data)
                except Exception as e:
                    self.print_error(f"加载图片资产失败 {image_ref}: {e}")

        return images

    def _load_table_assets(self, table_chunks: List[Dict]) -> List[Dict]:
        """加载表格资产"""
        tables = []

        for chunk in table_chunks:
            metadata = chunk.get("metadata", {})
            table_ref = metadata.get("table_ref")

            if not table_ref:
                continue

            # 尝试从文件系统加载
            asset_path = Path(f"backend/vector_stores/{TEST_KB_ID}/assets/tables/{table_ref}.json")

            if asset_path.exists():
                try:
                    with open(asset_path, 'r', encoding='utf-8') as f:
                        table_data = json.load(f)
                        tables.append(table_data)
                except Exception as e:
                    self.print_error(f"加载表格资产失败 {table_ref}: {e}")

        return tables

    def test_image_ocr(self, images: List[Dict]):
        """测试图片OCR识别效果"""
        self.print_section("测试 1: 图片OCR识别")

        if not images:
            self.print_error("没有找到图片")
            return

        self.print_info(f"检测到 {len(images)} 张图片")

        for i, img in enumerate(images, 1):
            print(f"\n--- 图片 {i} ---")
            print(f"  位置：第 {img.get('page_number')} 页")
            print(f"  尺寸：{img.get('width')} x {img.get('height')}")

            ocr_text = img.get("ocr_text", "")
            if ocr_text:
                self.print_success(f"OCR识别成功")
                print(f"  识别文字（前100字）：{ocr_text[:100]}...")
            else:
                self.print_error("OCR未识别到文字")

            description = img.get("description", "")
            if description:
                self.print_info(f"GPT-4V描述：{description[:100]}...")

            searchable_text = img.get("searchable_text", "")
            if searchable_text:
                print(f"  可搜索文本长度：{len(searchable_text)} 字符")

    def test_table_extraction(self, tables: List[Dict]):
        """测试表格提取和Markdown转换"""
        self.print_section("测试 2: 表格提取和Markdown转换")

        if not tables:
            self.print_error("没有找到表格")
            return

        self.print_info(f"检测到 {len(tables)} 个表格")

        for i, table in enumerate(tables, 1):
            print(f"\n--- 表格 {i} ---")
            print(f"  位置：第 {table.get('page_number')} 页")
            print(f"  尺寸：{table.get('row_count')} 行 x {table.get('col_count')} 列")

            markdown = table.get("markdown", "")
            if markdown:
                self.print_success("Markdown转换成功")
                # 显示前5行
                lines = markdown.split('\n')[:5]
                print("  Markdown预览：")
                for line in lines:
                    print(f"    {line}")
                if len(markdown.split('\n')) > 5:
                    print("    ...")
            else:
                self.print_error("Markdown转换失败")

            searchable_text = table.get("searchable_text", "")
            if searchable_text:
                print(f"  可搜索文本长度：{len(searchable_text)} 字符")

    def test_multimodal_query(self, query: str):
        """测试多模态查询和检索"""
        self.print_section(f"测试 3: 多模态查询 - \"{query}\"")

        try:
            # 发起流式聊天请求
            chat_url = f"{self.base_url}/api/chat/stream"
            payload = {
                "content": query,
                "content_blocks": [],
                "pdf_chunks": [],
                "history": [],
                "model": "gpt-4o",
                "knowledge_base": TEST_KB_ID
            }

            self.print_info("发送查询请求...")

            response = self.session.post(chat_url, json=payload, stream=True, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT))

            if response.status_code != 200:
                self.print_error(f"查询请求失败：{response.text}")
                return

            # 解析SSE流
            full_response = ""
            image_references = []
            table_references = []

            for line in response.iter_lines():
                if not line:
                    continue

                line_str = line.decode('utf-8')
                if line_str.startswith('data: '):
                    data = json.loads(line_str[6:])

                    if data.get("type") == "content_delta":
                        content = data.get("content", "")
                        full_response += content
                        print(content, end='', flush=True)

                    elif data.get("type") == "image_reference":
                        image_references.append(data)

                    elif data.get("type") == "table_reference":
                        table_references.append(data)

                    elif data.get("type") == "message_complete":
                        print()  # 换行
                        break

            # 验证结果
            print("\n")
            self.print_success(f"AI回答生成完成（{len(full_response)} 字符）")

            if image_references:
                self.print_success(f"检索到 {len(image_references)} 张相关图片")
                for img_ref in image_references:
                    print(f"  - 第 {img_ref.get('page_number')} 页图片")
                    if img_ref.get('ocr_text'):
                        print(f"    OCR: {img_ref.get('ocr_text')[:50]}...")
            else:
                self.print_info("未检索到图片引用")

            if table_references:
                self.print_success(f"检索到 {len(table_references)} 个相关表格")
                for table_ref in table_references:
                    print(f"  - 第 {table_ref.get('page_number')} 页表格 ({table_ref.get('row_count')}行 x {table_ref.get('col_count')}列)")
            else:
                self.print_info("未检索到表格引用")

        except Exception as e:
            self.print_error(f"查询测试失败：{e}")

    def cleanup(self):
        """清理测试数据"""
        self.print_section("清理测试数据")

        try:
            delete_url = f"{self.base_url}/api/knowledge-base/{TEST_KB_ID}"
            response = self.session.delete(delete_url, timeout=10)

            if response.status_code == 200:
                self.print_success("测试知识库已删除")
            else:
                self.print_info("知识库删除跳过（可能已不存在）")
        except Exception as e:
            self.print_error(f"清理失败：{e}")
def main():
    parser = argparse.ArgumentParser(description="多模态RAG功能测试")
    parser.add_argument("--pdf-with-images", help="包含图片的PDF文件路径")
    parser.add_argument("--pdf-with-tables", help="包含表格的PDF文件路径")
    parser.add_argument("--skip-cleanup", action="store_true", help="跳过清理步骤（保留测试知识库）")

    args = parser.parse_args()

    # 初始化测试器
    tester = MultimodalTester()

    # 检查后端服务
    tester.print_section("步骤 0: 检查后端服务")
    if not tester.check_backend_health():
        sys.exit(1)

    # 创建测试知识库
    tester.print_section("步骤 1: 创建测试知识库")
    if not tester.create_test_knowledge_base():
        sys.exit(1)

    # 测试1：上传包含图片的PDF
    if args.pdf_with_images:
        tester.print_section("步骤 2: 上传包含图片的PDF")
        result = tester.upload_pdf_and_get_chunks(args.pdf_with_images)

        if result.get("success"):
            tester.test_image_ocr(result.get("images", []))
        else:
            tester.print_error("图片PDF上传失败，跳过OCR测试")
    else:
        tester.print_info("未指定包含图片的PDF，跳过测试")

    # 测试2：上传包含表格的PDF
    if args.pdf_with_tables:
        tester.print_section("步骤 3: 上传包含表格的PDF")
        result = tester.upload_pdf_and_get_chunks(args.pdf_with_tables)

        if result.get("success"):
            tester.test_table_extraction(result.get("tables", []))
        else:
            tester.print_error("表格PDF上传失败，跳过表格测试")
    else:
        tester.print_info("未指定包含表格的PDF，跳过测试")

    # 测试3：多模态查询
    if args.pdf_with_images or args.pdf_with_tables:
        time.sleep(2)  # 等待向量化完成

        if args.pdf_with_images:
            tester.test_multimodal_query("这个文档中的图片显示了什么内容？")

        if args.pdf_with_tables:
            tester.test_multimodal_query("这个文档中的表格数据是什么？")

    # 清理
    if not args.skip_cleanup:
        tester.cleanup()
    else:
        tester.print_info("跳过清理，测试知识库保留")

    tester.print_section("测试完成")


if __name__ == "__main__":
    main()
