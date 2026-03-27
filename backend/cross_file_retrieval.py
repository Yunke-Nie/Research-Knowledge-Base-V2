"""
跨文件检索模块

功能：当文档块中引用其他标准/文档时（如"符合GB4706.1—2005中第11章"），
自动在同一知识库中查找被引用的文档并检索相关章节内容。
"""

import re
import json
from pathlib import Path
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Set, Tuple
from difflib import SequenceMatcher
from loguru import logger


@dataclass
class CrossFileReference:
    """跨文件引用信息"""
    standard_id: str  # 标准编号，如 "GB4706.1-2005"
    chapter: Optional[str] = None  # 章节，如 "第11章"
    section: Optional[str] = None  # 条款，如 "5.2.3"
    context: str = ""  # 上下文关键词
    original_text: str = ""  # 原始引用文本


@dataclass
class DocumentInfo:
    """文档信息"""
    doc_id: str
    filename: str
    chunk_count: int = 0
    file_hash: str = ""


@dataclass
class ResolvedReference:
    """已解析的引用"""
    original_ref: CrossFileReference
    target_doc: DocumentInfo
    retrieved_chunks: List[Dict] = field(default_factory=list)
    match_score: float = 0.0


@dataclass
class CrossFileRetrievalResult:
    """跨文件检索结果"""
    primary_docs: List  # 初次检索结果
    cross_file_docs: List  # 跨文件检索补充内容
    resolved_refs: List[ResolvedReference] = field(default_factory=list)


class CrossFileReferenceExtractor:
    """跨文件引用提取器"""

    # GB国标引用模式
    STANDARD_PATTERNS = [
        # GB/T 12345-2020 或 GB 12345—2020 格式
        (r'(?:符合|按照|参照|依据|见|按|根据|遵照|满足)?\s*(GB[/T]*\s*[\d.]+(?:[—\-]\d{4})?)', 'standard'),
        # 独立的GB标准编号
        (r'\b(GB[/T]*\s*[\d.]+(?:[—\-]\d{4})?)\b', 'standard'),
    ]

    # 章节引用模式
    CHAPTER_PATTERNS = [
        # 第X章、第X节
        r'第\s*([\d一二三四五六七八九十百]+)\s*[章]',
        r'第\s*([\d一二三四五六七八九十百]+)\s*[节]',
        # X.X.X 条款格式（必须后跟"条"、"款"、"节"）
        r'(\d+(?:\.\d+)+)\s*[条款节]',
    ]

    def __init__(self):
        self._compiled_standard = [(re.compile(p, re.IGNORECASE), t) for p, t in self.STANDARD_PATTERNS]
        self._compiled_chapter = [re.compile(p) for p in self.CHAPTER_PATTERNS]

    def extract_references(self, text: str) -> List[CrossFileReference]:
        """从文本中提取跨文件引用"""
        references = []
        seen_standards = set()

        for pattern, pattern_type in self._compiled_standard:
            for match in pattern.finditer(text):
                raw_id = match.group(1)
                normalized_id = self._normalize_standard_id(raw_id)

                if normalized_id in seen_standards:
                    continue
                seen_standards.add(normalized_id)

                # 提取章节信息（在标准编号附近搜索）
                context_start = max(0, match.start() - 20)
                context_end = min(len(text), match.end() + 100)
                context = text[context_start:context_end]

                chapter = self._extract_chapter(context)
                section = self._extract_section(context)

                # 提取上下文关键词（用于辅助检索）
                keywords = self._extract_keywords(context)

                ref = CrossFileReference(
                    standard_id=normalized_id,
                    chapter=chapter,
                    section=section,
                    context=keywords,
                    original_text=match.group(0)
                )
                references.append(ref)

        return references

    def _normalize_standard_id(self, raw_id: str) -> str:
        """标准化标准编号"""
        # 移除空格
        normalized = re.sub(r'\s+', '', raw_id)
        # 统一破折号格式
        normalized = normalized.replace('—', '-')
        # 统一大写
        normalized = normalized.upper()
        return normalized

    def _extract_chapter(self, context: str) -> Optional[str]:
        """提取章节号"""
        for pattern in self._compiled_chapter[:2]:  # 只用章/节模式
            match = pattern.search(context)
            if match:
                chapter_num = match.group(1)
                # 将中文数字转换为阿拉伯数字
                chapter_num = self._chinese_to_arabic(chapter_num)
                return f"第{chapter_num}章"
        return None

    def _extract_section(self, context: str) -> Optional[str]:
        """提取条款号"""
        pattern = self._compiled_chapter[2]  # 条款模式
        match = pattern.search(context)
        if match:
            return match.group(1)
        return None

    def _extract_keywords(self, context: str) -> str:
        """提取上下文关键词"""
        # 移除标准编号和常见词
        cleaned = re.sub(r'GB[/T]*\s*[\d.\-—]+', '', context)
        cleaned = re.sub(r'第\s*[\d一二三四五六七八九十]+\s*[章节条款]', '', cleaned)
        cleaned = re.sub(r'[的地得和与及或者等]', ' ', cleaned)
        # 取前30个字符作为关键词
        return cleaned.strip()[:30]

    def _chinese_to_arabic(self, text: str) -> str:
        """将中文数字转换为阿拉伯数字"""
        chinese_nums = {
            '一': '1', '二': '2', '三': '3', '四': '4', '五': '5',
            '六': '6', '七': '7', '八': '8', '九': '9', '十': '10',
            '十一': '11', '十二': '12', '十三': '13', '十四': '14', '十五': '15',
            '十六': '16', '十七': '17', '十八': '18', '十九': '19', '二十': '20',
        }
        # 先尝试完整匹配
        if text in chinese_nums:
            return chinese_nums[text]
        # 如果是纯数字，直接返回
        if text.isdigit():
            return text
        return text


class DocumentMatcher:
    """文档匹配器"""

    def __init__(self, vector_store_manager):
        self.vsm = vector_store_manager

    def find_matching_document(
        self,
        kb_id: str,
        standard_id: str,
        exclude_doc_ids: Set[str] = None
    ) -> Optional[DocumentInfo]:
        """查找匹配的文档"""
        exclude_doc_ids = exclude_doc_ids or set()

        # 调试日志：显示查找参数
        logger.debug(f"[跨文件匹配] 开始查找: kb_id={kb_id}, standard_id={standard_id}")
        logger.debug(f"[跨文件匹配] 排除的doc_ids: {exclude_doc_ids}")

        # 策略1: 精确匹配文件名
        doc = self._exact_match(kb_id, standard_id, exclude_doc_ids)
        if doc:
            logger.debug(f"精确匹配找到文档: {doc.filename}")
            return doc

        # 策略2: 模糊匹配文件名
        doc = self._fuzzy_match(kb_id, standard_id, exclude_doc_ids, threshold=0.6)
        if doc:
            logger.debug(f"模糊匹配找到文档: {doc.filename}")
            return doc

        # 策略3: 如果上面都失败，尝试不使用排除列表
        # 这有助于诊断问题是否由排除列表导致
        if exclude_doc_ids:
            logger.debug(f"[跨文件匹配] 尝试不使用排除列表...")
            doc = self._exact_match(kb_id, standard_id, set())
            if doc:
                logger.warning(
                    f"[跨文件匹配] 找到文档但被排除: {doc.filename} (doc_id: {doc.doc_id}). "
                    f"排除列表: {exclude_doc_ids}"
                )
                # 如果被排除的文档与目标匹配，说明该文档已在初始检索结果中
                # 这种情况下返回 None 是正确的（避免重复）
                return None

        logger.debug(f"[跨文件匹配] 未找到匹配文档: {standard_id}")
        return None

    def _load_kb_metadata(self, kb_id: str) -> Dict:
        """加载知识库元数据"""
        # 确保 base_dir 是绝对路径
        base_dir = Path(self.vsm.base_dir)
        if not base_dir.is_absolute():
            base_dir = base_dir.resolve()

        kb_dir = base_dir / kb_id
        metadata_file = kb_dir / "metadata.json"

        logger.debug(f"[跨文件匹配] 加载元数据: {metadata_file}")
        logger.debug(f"[跨文件匹配] base_dir: {base_dir}, 是否绝对路径: {base_dir.is_absolute()}")

        if not metadata_file.exists():
            logger.warning(f"[跨文件匹配] 元数据文件不存在: {metadata_file}")
            # 尝试列出目录内容进行诊断
            if kb_dir.exists():
                logger.warning(f"[跨文件匹配] kb_dir存在，内容: {list(kb_dir.iterdir())}")
            else:
                logger.warning(f"[跨文件匹配] kb_dir不存在: {kb_dir}")
                if base_dir.exists():
                    logger.warning(f"[跨文件匹配] base_dir存在，子目录: {list(base_dir.iterdir())}")
            return {"documents": []}

        try:
            with open(metadata_file, 'r', encoding='utf-8') as f:
                metadata = json.load(f)
            doc_count = len(metadata.get("documents", []))
            logger.debug(f"[跨文件匹配] 加载成功，文档数量: {doc_count}")
            # 显示每个文档的 doc_id 和 filename
            for doc in metadata.get("documents", []):
                logger.debug(f"[跨文件匹配]   - {doc.get('doc_id')}: {doc.get('filename')}")
            return metadata
        except Exception as e:
            logger.warning(f"加载知识库元数据失败: {e}")
            return {"documents": []}

    def _normalize_for_compare(self, text: str) -> str:
        """标准化文本用于比较"""
        # 移除空格、破折号统一
        normalized = re.sub(r'\s+', '', text)
        normalized = normalized.replace('—', '-').replace('–', '-')
        normalized = normalized.upper()
        # 移除常见后缀
        normalized = re.sub(r'\.PDF$', '', normalized, flags=re.IGNORECASE)
        return normalized

    def _extract_base_standard_id(self, standard_id: str) -> str:
        """
        提取标准编号的基础部分（去除年份）

        示例：
            GB42295-2022 → GB42295
            GB/T2423.3-2006 → GB/T2423.3
        """
        # 去除年份部分（-XXXX 或 —XXXX）
        return re.sub(r'[-—]\d{4}$', '', standard_id)

    def _extract_standard_id_from_filename(self, filename: str) -> Optional[str]:
        """从文件名中提取标准编号"""
        # 匹配 GB/T 12345-2020 格式
        pattern = r'(GB[/T]*\s*[\d.]+(?:[—\-]\d{4})?)'
        match = re.search(pattern, filename, re.IGNORECASE)
        if match:
            return self._normalize_for_compare(match.group(1))
        return None

    def _exact_match(
        self,
        kb_id: str,
        standard_id: str,
        exclude_doc_ids: Set[str]
    ) -> Optional[DocumentInfo]:
        """
        精确匹配（增强版）

        匹配策略优先级：
        1. 子字符串匹配（原有）
        2. 基础编号精确匹配（新增）
        3. 前缀匹配（新增）
        """
        metadata = self._load_kb_metadata(kb_id)
        normalized_target = self._normalize_for_compare(standard_id)
        base_target = self._extract_base_standard_id(normalized_target)

        logger.debug(f"[跨文件匹配] 精确匹配开始: target={normalized_target}, base={base_target}")

        doc_list = metadata.get("documents", [])
        if not doc_list:
            logger.warning(f"[跨文件匹配] 文档列表为空！")
            return None

        for doc in doc_list:
            doc_id = doc.get("doc_id", "")
            filename = doc.get("filename", "")

            if doc_id in exclude_doc_ids:
                logger.debug(f"[跨文件匹配] 跳过已排除文档: {filename} (doc_id: {doc_id})")
                continue

            normalized_filename = self._normalize_for_compare(filename)
            logger.debug(f"[跨文件匹配] 检查文档: {filename} -> {normalized_filename}")

            # 策略1: 子字符串匹配（原有逻辑）
            if normalized_target in normalized_filename:
                logger.debug(f"子字符串匹配成功: {normalized_target} in {normalized_filename}")
                return DocumentInfo(
                    doc_id=doc_id,
                    filename=filename,
                    chunk_count=doc.get("chunk_count", 0),
                    file_hash=doc.get("file_hash", "")
                )

            # 策略2 & 3: 基于提取的标准编号匹配
            extracted_id = self._extract_standard_id_from_filename(filename)
            if extracted_id:
                base_extracted = self._extract_base_standard_id(extracted_id)

                # 策略2: 基础编号精确匹配（去除年份后比较）
                if base_target == base_extracted:
                    logger.debug(f"基础编号匹配成功: {base_target} == {base_extracted} (文件: {filename})")
                    return DocumentInfo(
                        doc_id=doc_id,
                        filename=filename,
                        chunk_count=doc.get("chunk_count", 0),
                        file_hash=doc.get("file_hash", "")
                    )

                # 策略3: 前缀匹配（搜索编号是文件编号的前缀）
                if extracted_id.startswith(base_target):
                    logger.debug(f"前缀匹配成功: {extracted_id} starts with {base_target} (文件: {filename})")
                    return DocumentInfo(
                        doc_id=doc_id,
                        filename=filename,
                        chunk_count=doc.get("chunk_count", 0),
                        file_hash=doc.get("file_hash", "")
                    )

        logger.debug(f"[跨文件匹配] 精确匹配未找到结果")
        return None

    def _fuzzy_match(
        self,
        kb_id: str,
        standard_id: str,
        exclude_doc_ids: Set[str],
        threshold: float
    ) -> Optional[DocumentInfo]:
        """模糊匹配"""
        metadata = self._load_kb_metadata(kb_id)
        normalized_target = self._normalize_for_compare(standard_id)

        best_match = None
        best_score = 0

        for doc in metadata.get("documents", []):
            if doc.get("doc_id") in exclude_doc_ids:
                continue

            filename = doc.get("filename", "")
            extracted_id = self._extract_standard_id_from_filename(filename)

            if extracted_id:
                score = SequenceMatcher(
                    None,
                    normalized_target,
                    extracted_id
                ).ratio()

                if score > threshold and score > best_score:
                    best_score = score
                    best_match = DocumentInfo(
                        doc_id=doc.get("doc_id", ""),
                        filename=filename,
                        chunk_count=doc.get("chunk_count", 0),
                        file_hash=doc.get("file_hash", "")
                    )

        return best_match


class ChapterLocator:
    """章节定位器"""

    def __init__(self, vector_store_manager):
        self.vsm = vector_store_manager

    def locate_chapter(
        self,
        kb_id: str,
        doc_id: str,
        chapter_info: Optional[str],
        keyword: str = "",
        top_k: int = 2
    ) -> List[Dict]:
        """定位章节内容"""
        # 构建检索查询
        query_parts = []
        if chapter_info:
            query_parts.append(chapter_info)
        if keyword:
            query_parts.append(keyword)

        query = " ".join(query_parts) if query_parts else "规定 要求"

        # 使用按doc_id过滤的检索
        try:
            docs = self.vsm.retrieve_by_doc_id(
                kb_id=kb_id,
                doc_id=doc_id,
                query=query,
                top_k=top_k
            )

            # 转换为字典格式
            result = []
            for doc in docs:
                chunk_data = {
                    "content": doc.page_content,
                    "metadata": doc.metadata
                }
                # 标记为跨文件引用
                chunk_data["metadata"]["is_cross_file_ref"] = True

                # 重建 chunk_id 用于关联查找（与主流程保持一致）
                metadata = doc.metadata
                chunk_doc_id = metadata.get("doc_id")
                chunk_id = metadata.get("chunk_id")
                if chunk_doc_id is not None and chunk_id is not None:
                    chunk_data["id"] = f"{chunk_doc_id}_text_{chunk_id}"

                result.append(chunk_data)

            return result
        except Exception as e:
            logger.error(f"章节定位失败: {e}")
            return []


class CrossFileRetrievalManager:
    """跨文件检索管理器"""

    def __init__(
        self,
        vector_store_manager,
        max_depth: int = 1,
        max_refs: int = 3,
        top_k_per_ref: int = 2
    ):
        self.vsm = vector_store_manager
        self.max_depth = max_depth
        self.max_refs = max_refs
        self.top_k_per_ref = top_k_per_ref

        self.reference_extractor = CrossFileReferenceExtractor()
        self.document_matcher = DocumentMatcher(vector_store_manager)
        self.chapter_locator = ChapterLocator(vector_store_manager)

        # 记录已处理的引用，避免重复
        self._processed_refs: Set[str] = set()

    def retrieve_cross_file(
        self,
        kb_id: str,
        initial_docs: List,
        current_depth: int = 0
    ) -> CrossFileRetrievalResult:
        """执行跨文件检索"""
        if current_depth >= self.max_depth:
            return CrossFileRetrievalResult(
                primary_docs=initial_docs,
                cross_file_docs=[],
                resolved_refs=[]
            )

        # 收集初始文档的doc_id，用于排除自引用
        initial_doc_ids = set()
        initial_sources = set()  # 收集来源文件名用于调试
        for doc in initial_docs:
            if hasattr(doc, 'metadata'):
                doc_id = doc.metadata.get("doc_id")
                source = doc.metadata.get("source", "")
            elif isinstance(doc, dict):
                doc_id = doc.get("metadata", {}).get("doc_id")
                source = doc.get("metadata", {}).get("source", "")
            else:
                doc_id = None
                source = ""
            if doc_id:
                initial_doc_ids.add(doc_id)
            if source:
                initial_sources.add(source)

        # 调试日志：显示收集到的初始文档ID和来源
        logger.debug(f"[跨文件检索] kb_id={kb_id}, initial_docs数量={len(initial_docs)}")
        logger.debug(f"[跨文件检索] 排除的doc_ids（来自初始检索）: {initial_doc_ids}")
        logger.debug(f"[跨文件检索] 初始检索来源文件: {initial_sources}")

        # 合并所有文档内容用于引用提取
        all_text = self._extract_text_from_docs(initial_docs)

        # 提取跨文件引用
        references = self.reference_extractor.extract_references(all_text)
        logger.info(f"从检索结果中提取到 {len(references)} 个跨文件引用")

        # 过滤已处理的引用，限制数量
        new_refs = []
        for ref in references:
            ref_key = self._get_ref_key(ref)
            if ref_key not in self._processed_refs:
                new_refs.append(ref)
                self._processed_refs.add(ref_key)

        new_refs = new_refs[:self.max_refs]

        if not new_refs:
            return CrossFileRetrievalResult(
                primary_docs=initial_docs,
                cross_file_docs=[],
                resolved_refs=[]
            )

        # 检索跨文件内容
        cross_file_docs = []
        resolved_refs = []

        for ref in new_refs:
            logger.info(f"处理跨文件引用: {ref.standard_id} {ref.chapter or ''}")

            # 查找目标文档
            # 注意：不再排除初始检索的文档，因为跨文件检索的目的是获取特定章节内容，
            # 即使该文档已在初始检索结果中，其特定章节内容仍然是有价值的补充
            target_doc = self.document_matcher.find_matching_document(
                kb_id=kb_id,
                standard_id=ref.standard_id,
                exclude_doc_ids=set()  # 不排除任何文档
            )

            if not target_doc:
                logger.debug(f"未找到匹配文档: {ref.standard_id}")
                continue

            logger.info(f"找到匹配文档: {target_doc.filename}")

            # 定位章节内容
            chapter_docs = self.chapter_locator.locate_chapter(
                kb_id=kb_id,
                doc_id=target_doc.doc_id,
                chapter_info=ref.chapter or ref.section,
                keyword=ref.context,
                top_k=self.top_k_per_ref
            )

            if chapter_docs:
                # 添加引用来源信息
                for doc in chapter_docs:
                    doc["metadata"]["cross_file_source"] = {
                        "referenced_from": ref.original_text,
                        "target_standard": ref.standard_id,
                        "target_chapter": ref.chapter or ref.section,
                        "target_filename": target_doc.filename
                    }
                cross_file_docs.extend(chapter_docs)

                resolved_refs.append(ResolvedReference(
                    original_ref=ref,
                    target_doc=target_doc,
                    retrieved_chunks=chapter_docs
                ))

                logger.info(
                    f"跨文件检索成功: {ref.standard_id} -> {target_doc.filename}, "
                    f"获取 {len(chapter_docs)} 个文档块"
                )

        return CrossFileRetrievalResult(
            primary_docs=initial_docs,
            cross_file_docs=cross_file_docs,
            resolved_refs=resolved_refs
        )

    def _extract_text_from_docs(self, docs: List) -> str:
        """从文档列表中提取文本"""
        texts = []
        for doc in docs:
            if hasattr(doc, 'page_content'):
                texts.append(doc.page_content)
            elif isinstance(doc, dict):
                texts.append(doc.get("content", ""))
        return "\n".join(texts)

    def _get_ref_key(self, ref: CrossFileReference) -> str:
        """生成引用的唯一键"""
        return f"{ref.standard_id}:{ref.chapter or ''}:{ref.section or ''}"

    def reset(self):
        """重置已处理的引用记录"""
        self._processed_refs.clear()
