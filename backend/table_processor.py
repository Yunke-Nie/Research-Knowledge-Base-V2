"""
表格处理器
功能：从UnstructuredLoader输出中提取表格并转换为Markdown格式
"""

from typing import List, Dict
from langchain_core.documents import Document
from loguru import logger
import html2text
from bs4 import BeautifulSoup
import re


class TableProcessor:
    """表格处理器：提取表格并转换为Markdown格式"""

    def __init__(self):
        """初始化表格处理器"""
        self.html_converter = html2text.HTML2Text()
        self.html_converter.body_width = 0  # 不自动换行
        self.html_converter.ignore_links = True
        self.html_converter.ignore_images = True

    def extract_tables_from_documents(
        self,
        documents: List[Document],
        source: str = ""
    ) -> List[Dict]:
        """
        从UnstructuredLoader的输出中提取表格

        Args:
            documents: UnstructuredLoader加载的文档列表
            source: 来源文件名

        Returns:
            表格数据列表，每个元素包含：
            {
                "page_number": 页码,
                "markdown": "Markdown格式的表格",
                "html": "原始HTML",
                "row_count": 行数,
                "col_count": 列数,
                "searchable_text": "可搜索文本",
                "source": "来源文件"
            }
        """
        tables = []

        for doc in documents:
            # 检查是否是表格元素
            if doc.metadata.get("category") == "Table":
                try:
                    table_data = self._process_table_element(doc, source)
                    if table_data:
                        tables.append(table_data)
                        logger.debug(f"提取表格成功：{table_data['row_count']}行 x {table_data['col_count']}列")
                except Exception as e:
                    logger.error(f"处理表格失败: {e}")

        logger.info(f"共提取 {len(tables)} 个表格")
        return tables

    def _process_table_element(self, doc: Document, source: str) -> Dict:
        """
        处理单个表格元素

        Args:
            doc: 表格文档对象
            source: 来源文件名

        Returns:
            表格数据字典
        """
        # 获取HTML表格
        html_table = doc.metadata.get("text_as_html", "")
        if not html_table:
            # 如果没有HTML，尝试从page_content获取
            html_table = doc.page_content

        # 获取页码
        page_number = doc.metadata.get("page_number", 1)

        # 转换为Markdown
        markdown = self.html_to_markdown(html_table)

        # 提取表格结构信息
        row_count, col_count = self._get_table_dimensions(html_table)

        # 生成可搜索文本
        searchable_text = self._generate_searchable_text(
            page_number=page_number,
            markdown=markdown,
            row_count=row_count,
            col_count=col_count
        )

        return {
            "page_number": page_number,
            "markdown": markdown,
            "html": html_table,
            "row_count": row_count,
            "col_count": col_count,
            "searchable_text": searchable_text,
            "source": source
        }

    def html_to_markdown(self, html: str) -> str:
        """
        将HTML表格转换为Markdown格式

        Args:
            html: HTML格式的表格

        Returns:
            Markdown格式的表格
        """
        try:
            # 使用html2text转换
            markdown = self.html_converter.handle(html)

            # 清理多余的空行
            markdown = re.sub(r'\n{3,}', '\n\n', markdown)
            markdown = markdown.strip()

            return markdown
        except Exception as e:
            logger.error(f"HTML转Markdown失败: {e}")
            # 降级：返回纯文本
            return self._html_to_text(html)

    def _html_to_text(self, html: str) -> str:
        """
        从HTML中提取纯文本（降级方案）

        Args:
            html: HTML内容

        Returns:
            纯文本
        """
        try:
            soup = BeautifulSoup(html, 'html.parser')
            return soup.get_text(separator=' ', strip=True)
        except Exception as e:
            logger.error(f"HTML解析失败: {e}")
            return html

    def _get_table_dimensions(self, html: str) -> tuple:
        """
        获取表格的行数和列数

        Args:
            html: HTML格式的表格

        Returns:
            (行数, 列数)
        """
        try:
            soup = BeautifulSoup(html, 'html.parser')
            table = soup.find('table')

            if not table:
                return (0, 0)

            # 统计行数
            rows = table.find_all('tr')
            row_count = len(rows)

            # 统计列数（取第一行的列数）
            col_count = 0
            if rows:
                first_row = rows[0]
                cols = first_row.find_all(['th', 'td'])
                col_count = len(cols)

            return (row_count, col_count)
        except Exception as e:
            logger.error(f"获取表格维度失败: {e}")
            return (0, 0)

    def _generate_searchable_text(
        self,
        page_number: int,
        markdown: str,
        row_count: int,
        col_count: int
    ) -> str:
        """
        生成用于向量化的可搜索文本

        Args:
            page_number: 页码
            markdown: Markdown格式的表格
            row_count: 行数
            col_count: 列数

        Returns:
            可搜索文本
        """
        # 提取表头（第一行）
        headers = []
        lines = markdown.split('\n')
        if lines:
            # 第一行通常是表头
            header_line = lines[0].strip()
            headers = [h.strip() for h in header_line.split('|') if h.strip()]

        # 构建可搜索文本
        parts = [f"[表格数据-第{page_number}页]"]

        if headers:
            parts.append(f"\n表头: {', '.join(headers)}")

        parts.append(f"\n表格规模: {row_count}行 x {col_count}列")

        # 添加表格内容（去除Markdown格式符号，方便搜索）
        table_text = markdown.replace('|', ' ').replace('-', ' ')
        table_text = re.sub(r'\s+', ' ', table_text).strip()
        parts.append(f"\n表格内容: {table_text[:500]}")  # 限制长度避免token过多

        return "".join(parts)
