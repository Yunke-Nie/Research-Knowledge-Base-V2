"""
向量存储管理器 - 负责 Chroma 初始化、文档增删、持久化
"""
from typing import List, Dict, Any, Optional
from langchain_community.vectorstores import Chroma
from langchain_openai import OpenAIEmbeddings
from langchain_core.documents import Document
from pathlib import Path
import json
import os  # ✅ 添加os导入用于权限检查
from datetime import datetime
from loguru import logger
import threading  # ✅ 用于并发控制


class VectorStoreManager:
    """向量存储管理器 - 负责 Chroma 初始化、文档增删、持久化"""

    def __init__(
        self,
        base_dir: str = "backend/vector_stores",
        embedding_model: str = "text-embedding-3-small",
        openai_api_key: str = None,
        openai_base_url: str = None
    ):
        """
        初始化向量存储管理器

        参数：
            base_dir: 向量存储根目录
            embedding_model: OpenAI Embedding 模型名称
            openai_api_key: OpenAI API Key
            openai_base_url: OpenAI Base URL
        """
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

        # 初始化 Embedding 模型
        self.embeddings = OpenAIEmbeddings(
            model=embedding_model,
            api_key=openai_api_key,
            base_url=openai_base_url
        )

        # 知识库缓存 {kb_id: Chroma}
        self._vector_stores: Dict[str, Chroma] = {}
        self._lock = threading.Lock()  # ✅ 防止并发初始化冲突

        logger.info(f"✅ 向量存储管理器初始化完成: base_dir={base_dir}, model={embedding_model}")

    def get_vector_store(self, kb_id: str) -> Chroma:
        """获取或创建知识库的向量存储（线程安全）"""
        # 快速路径：已存在直接返回（无需加锁）
        if kb_id in self._vector_stores:
            return self._vector_stores[kb_id]

        # ✅ 加锁防止并发初始化冲突
        with self._lock:
            # 双重检查：可能在等待锁期间其他线程已创建
            if kb_id in self._vector_stores:
                return self._vector_stores[kb_id]

            kb_dir = self.base_dir / kb_id / "chroma_db"
            kb_dir.mkdir(parents=True, exist_ok=True)

            logger.info(f"🔧 初始化 Chroma 向量存储: {kb_id}")
            logger.info(f"   数据库目录: {kb_dir}")

            try:
                # ✅ 添加Chroma客户端设置，确保匿名模式（防止持久化冲突）
                import chromadb
                from chromadb.config import Settings as ChromaSettings

                # 创建Chroma客户端（持久化模式）
                chroma_client = chromadb.PersistentClient(
                    path=str(kb_dir),
                    settings=ChromaSettings(
                        anonymized_telemetry=False,
                        allow_reset=True  # 允许重置（用于调试）
                    )
                )

                # 加载或创建 Chroma 实例
                vector_store = Chroma(
                    client=chroma_client,
                    collection_name=f"{kb_id}_collection",
                    embedding_function=self.embeddings
                )

                self._vector_stores[kb_id] = vector_store
                logger.info(f"✅ 向量存储已加载: {kb_id}")
                return vector_store

            except Exception as e:
                logger.error(f"❌ Chroma初始化失败: {type(e).__name__}: {e}")
                logger.error(f"   知识库ID: {kb_id}")
                logger.error(f"   数据库目录: {kb_dir}")
                logger.error(f"   目录是否存在: {kb_dir.exists()}")
                logger.error(f"   目录是否可写: {os.access(kb_dir, os.W_OK)}")
                raise

    def _filter_metadata_for_chroma(self, metadata: Dict[str, Any]) -> Dict[str, Any]:
        """
        过滤元数据，只保留 Chroma 支持的类型（str, int, float, bool）

        参数：
            metadata: 原始元数据

        返回：
            filtered_metadata: 过滤后的元数据（仅包含基础类型）
        """
        filtered = {}
        removed_keys = []

        for key, value in metadata.items():
            # Chroma 只支持基础类型
            if isinstance(value, (str, int, float, bool)):
                filtered[key] = value
            else:
                removed_keys.append(key)

        if removed_keys:
            logger.debug(f"已过滤复杂元数据字段: {removed_keys}")

        return filtered

    def add_documents(
        self,
        kb_id: str,
        chunks: List[Dict[str, Any]],
        metadata_override: Optional[Dict] = None
    ) -> List[str]:
        """
        添加文档块到知识库

        参数：
            kb_id: 知识库 ID
            chunks: PDF 处理器返回的文档块列表
            metadata_override: 覆盖元数据（可选）

        返回：
            文档 ID 列表
        """
        vector_store = self.get_vector_store(kb_id)

        # 转换为 LangChain Document 格式
        documents = []
        for chunk in chunks:
            metadata = chunk.get("metadata", {}).copy()

            # 覆盖元数据（如添加 doc_id）
            if metadata_override:
                metadata.update(metadata_override)

            # ✅ 过滤复杂元数据（Chroma只支持基础类型：str, int, float, bool）
            # 注意：images 等复杂字段会被移除，但仍保留在 metadata.json 文件中用于检索
            metadata = self._filter_metadata_for_chroma(metadata)

            doc = Document(
                page_content=chunk["content"],
                metadata=metadata
            )
            documents.append(doc)

        # 批量添加到向量存储
        doc_ids = vector_store.add_documents(documents)
        logger.info(f"✅ 已添加 {len(doc_ids)} 个文档块到知识库 {kb_id}")

        # 更新元数据文件
        self._update_kb_metadata(kb_id, chunks, metadata_override)

        return doc_ids

    def retrieve(
        self,
        kb_id: str,
        query: str,
        top_k: int = 5,
        score_threshold: float = 0.0
    ) -> List[Document]:
        """
        向量相似度检索

        参数：
            kb_id: 知识库 ID
            query: 用户问题
            top_k: 返回 Top-K 结果
            score_threshold: 相似度阈值（0-1）

        返回：
            相关文档列表（按相似度排序）
        """
        vector_store = self.get_vector_store(kb_id)

        # 使用相似度检索（带分数）
        docs_with_scores = vector_store.similarity_search_with_score(
            query,
            k=top_k
        )

        # 过滤低分文档
        filtered_docs = [
            doc for doc, score in docs_with_scores
            if score >= score_threshold
        ]

        logger.info(f"🔍 向量检索: {kb_id}, 问题='{query[:50]}...', Top-{top_k}, 返回={len(filtered_docs)}")
        return filtered_docs

    def retrieve_by_doc_id(
        self,
        kb_id: str,
        doc_id: str,
        query: str,
        top_k: int = 3
    ) -> List[Document]:
        """
        在指定文档内进行向量检索（用于跨文件检索）

        参数：
            kb_id: 知识库 ID
            doc_id: 目标文档 ID
            query: 检索查询
            top_k: 返回 Top-K 结果

        返回：
            相关文档列表（按相似度排序）
        """
        vector_store = self.get_vector_store(kb_id)

        try:
            # 使用 Chroma 的 where 过滤器按 doc_id 筛选
            docs_with_scores = vector_store.similarity_search_with_score(
                query,
                k=top_k,
                filter={"doc_id": doc_id}
            )

            # 提取文档（不过滤分数，因为已经是目标文档内的检索）
            filtered_docs = [doc for doc, score in docs_with_scores]

            logger.info(
                f"🔍 跨文件检索: {kb_id}/{doc_id}, "
                f"问题='{query[:30]}...', Top-{top_k}, 返回={len(filtered_docs)}"
            )
            return filtered_docs

        except Exception as e:
            logger.error(f"跨文件检索失败: {e}")
            return []

    def save_chunk_relations(
        self,
        kb_id: str,
        chunk_to_images: Dict[int, List[str]],
        doc_id: str
    ) -> None:
        """
        保存文档块与图片的关联关系

        参数：
            kb_id: 知识库ID
            chunk_to_images: {chunk_id: [image_ids]} 映射
            doc_id: 文档ID
        """
        kb_dir = self.base_dir / kb_id
        relations_file = kb_dir / "chunk_relations.json"

        # 加载现有关联关系
        if relations_file.exists():
            with open(relations_file, 'r', encoding='utf-8') as f:
                relations = json.load(f)
        else:
            relations = {}

        # 存储格式：{doc_id: {chunk_id: [image_ids]}}
        # 使用doc_id作为命名空间，避免不同文档的chunk_id冲突
        if doc_id not in relations:
            relations[doc_id] = {}

        # 将chunk_id转换为字符串（JSON key必须是字符串）
        relations[doc_id] = {str(k): v for k, v in chunk_to_images.items()}

        # 保存
        with open(relations_file, 'w', encoding='utf-8') as f:
            json.dump(relations, f, ensure_ascii=False, indent=2)

        logger.info(f"✅ 已保存文档 {doc_id} 的关联关系：{len(chunk_to_images)} 个文本块")

    def load_chunk_relations(
        self,
        kb_id: str,
        doc_id: str = None
    ) -> Dict[str, List[str]]:
        """
        加载文档块与图片的关联关系

        参数：
            kb_id: 知识库ID
            doc_id: 文档ID（可选，如果不指定则返回所有关联）

        返回：
            Dict[str, List[str]]: {chunk_full_id: [image_ids]}
            chunk_full_id格式："{doc_id}_text_{chunk_id}"
        """
        kb_dir = self.base_dir / kb_id
        relations_file = kb_dir / "chunk_relations.json"

        if not relations_file.exists():
            return {}

        with open(relations_file, 'r', encoding='utf-8') as f:
            relations = json.load(f)

        # 如果指定了doc_id，只返回该文档的关联
        if doc_id and doc_id in relations:
            # 转换为完整的chunk_id格式
            return {
                f"{doc_id}_text_{chunk_id}": image_ids
                for chunk_id, image_ids in relations[doc_id].items()
            }

        # 返回所有关联（展平）
        result = {}
        for doc_id, doc_relations in relations.items():
            for chunk_id, image_ids in doc_relations.items():
                full_chunk_id = f"{doc_id}_text_{chunk_id}"
                result[full_chunk_id] = image_ids

        return result

    def delete_document(self, kb_id: str, doc_id: str) -> bool:
        """删除文档（所有相关块）"""
        try:
            vector_store = self.get_vector_store(kb_id)

            # 先检查文档是否存在
            result = vector_store._collection.get(
                where={"doc_id": doc_id}
            )

            if not result or not result.get('ids'):
                logger.warning(f"文档不存在: {kb_id}/{doc_id}")
                return False

            # 使用 where 过滤器删除
            vector_store._collection.delete(
                where={"doc_id": doc_id}
            )

            logger.info(f"🗑️ 已删除文档: {kb_id}/{doc_id}")
            return True
        except Exception as e:
            logger.error(f"删除文档失败: {e}")
            return False

    def delete_knowledge_base(self, kb_id: str) -> bool:
        """删除整个知识库"""
        # ✅ 先从缓存中移除并关闭连接
        with self._lock:
            if kb_id in self._vector_stores:
                try:
                    # 尝试关闭向量存储（如果有close方法）
                    vector_store = self._vector_stores[kb_id]
                    if hasattr(vector_store, '_client') and hasattr(vector_store._client, 'clear_system_cache'):
                        try:
                            vector_store._client.clear_system_cache()
                        except:
                            pass
                except Exception as e:
                    logger.warning(f"清理向量存储缓存时出错: {e}")

                # 从缓存中移除
                del self._vector_stores[kb_id]
                logger.info(f"已从缓存中移除知识库: {kb_id}")

        # 删除持久化目录
        kb_dir = self.base_dir / kb_id

        if kb_dir.exists():
            import shutil
            import time

            # ✅ 添加重试逻辑，防止文件被占用
            max_retries = 3
            for attempt in range(max_retries):
                try:
                    shutil.rmtree(kb_dir)
                    logger.info(f"🗑️ 已删除知识库: {kb_id}")
                    return True
                except PermissionError as e:
                    if attempt < max_retries - 1:
                        logger.warning(f"删除知识库失败（尝试 {attempt + 1}/{max_retries}），等待重试: {e}")
                        time.sleep(0.5)  # 等待0.5秒后重试
                    else:
                        logger.error(f"删除知识库失败（已重试{max_retries}次）: {e}")
                        raise
                except Exception as e:
                    logger.error(f"删除知识库失败: {e}")
                    raise

        return False

    def list_knowledge_bases(self) -> List[Dict[str, Any]]:
        """列出所有知识库"""
        kb_list = []

        for kb_dir in self.base_dir.iterdir():
            if kb_dir.is_dir():
                metadata_file = kb_dir / "metadata.json"
                if metadata_file.exists():
                    with open(metadata_file, 'r', encoding='utf-8') as f:
                        kb_list.append(json.load(f))
                else:
                    # 如果没有元数据文件，返回基本信息
                    kb_list.append({
                        "kb_id": kb_dir.name,
                        "kb_name": kb_dir.name,
                        "description": "",
                        "created_at": "",
                        "updated_at": "",
                        "document_count": 0,
                        "total_chunks": 0,
                        "documents": []
                    })

        return kb_list

    def save_table_formula_relations(
        self,
        kb_id: str,
        chunk_to_tables: Dict[str, List[str]],
        chunk_to_formulas: Dict[str, List[str]],
        doc_id: str = None
    ) -> None:
        """
        保存文档块与表格/公式的关联关系

        参数：
            kb_id: 知识库ID
            chunk_to_tables: {chunk_id: [table_ids]} 映射
            chunk_to_formulas: {chunk_id: [formula_ids]} 映射
            doc_id: 文档ID（用于按文档分组存储，与图片关联格式保持一致）
        """
        kb_dir = self.base_dir / kb_id
        relations_file = kb_dir / "table_formula_relations.json"

        # 加载现有关联关系
        if relations_file.exists():
            with open(relations_file, 'r', encoding='utf-8') as f:
                relations = json.load(f)
        else:
            relations = {"tables": {}, "formulas": {}}

        # 按 doc_id 分组存储（与图片关联格式保持一致）
        if doc_id:
            if doc_id not in relations["tables"]:
                relations["tables"][doc_id] = {}
            if doc_id not in relations["formulas"]:
                relations["formulas"][doc_id] = {}

            # 转换表格关联：从 "xxx_text_0" 中提取索引部分
            for chunk_id, table_ids in chunk_to_tables.items():
                if "_text_" in chunk_id:
                    idx = chunk_id.split("_text_")[-1]
                    relations["tables"][doc_id][str(idx)] = table_ids
                else:
                    relations["tables"][doc_id][str(chunk_id)] = table_ids

            # 转换公式关联
            for chunk_id, formula_ids in chunk_to_formulas.items():
                if "_text_" in chunk_id:
                    idx = chunk_id.split("_text_")[-1]
                    relations["formulas"][doc_id][str(idx)] = formula_ids
                else:
                    relations["formulas"][doc_id][str(chunk_id)] = formula_ids
        else:
            # 兼容旧格式（直接保存）
            relations["tables"].update(chunk_to_tables)
            relations["formulas"].update(chunk_to_formulas)

        # 保存
        with open(relations_file, 'w', encoding='utf-8') as f:
            json.dump(relations, f, ensure_ascii=False, indent=2)

        logger.info(f"✅ 已保存表格/公式关联关系：{len(chunk_to_tables)} 个表格关联，{len(chunk_to_formulas)} 个公式关联")

    def load_table_formula_relations(self, kb_id: str) -> Dict[str, Dict[str, List[str]]]:
        """
        加载文档块与表格/公式的关联关系

        参数：
            kb_id: 知识库ID

        返回：
            {
                "tables": {"{doc_id}_text_{chunk_id}": [table_ids]},
                "formulas": {"{doc_id}_text_{chunk_id}": [formula_ids]}
            }
        """
        kb_dir = self.base_dir / kb_id
        relations_file = kb_dir / "table_formula_relations.json"

        if not relations_file.exists():
            return {"tables": {}, "formulas": {}}

        try:
            with open(relations_file, 'r', encoding='utf-8') as f:
                relations = json.load(f)

            result = {"tables": {}, "formulas": {}}

            # 展平表格关联（与 load_chunk_relations 格式保持一致）
            tables_data = relations.get("tables", {})
            for doc_id_or_chunk, value in tables_data.items():
                if isinstance(value, dict):
                    # 新格式：{doc_id: {chunk_idx: [table_ids]}}
                    for chunk_idx, table_ids in value.items():
                        full_chunk_id = f"{doc_id_or_chunk}_text_{chunk_idx}"
                        result["tables"][full_chunk_id] = table_ids
                elif isinstance(value, list):
                    # 旧格式：{chunk_id: [table_ids]}
                    result["tables"][doc_id_or_chunk] = value

            # 展平公式关联
            formulas_data = relations.get("formulas", {})
            for doc_id_or_chunk, value in formulas_data.items():
                if isinstance(value, dict):
                    # 新格式：{doc_id: {chunk_idx: [formula_ids]}}
                    for chunk_idx, formula_ids in value.items():
                        full_chunk_id = f"{doc_id_or_chunk}_text_{chunk_idx}"
                        result["formulas"][full_chunk_id] = formula_ids
                elif isinstance(value, list):
                    # 旧格式：{chunk_id: [formula_ids]}
                    result["formulas"][doc_id_or_chunk] = value

            return result

        except Exception as e:
            logger.error(f"加载表格/公式关联关系失败: {e}")
            return {"tables": {}, "formulas": {}}

    def _update_kb_metadata(
        self,
        kb_id: str,
        chunks: List[Dict],
        metadata_override: Optional[Dict]
    ):
        """更新知识库元数据文件"""
        metadata_file = self.base_dir / kb_id / "metadata.json"

        # 加载现有元数据
        if metadata_file.exists():
            with open(metadata_file, 'r', encoding='utf-8') as f:
                metadata = json.load(f)
        else:
            metadata = {
                "kb_id": kb_id,
                "kb_name": kb_id,
                "description": "",
                "created_at": datetime.now().isoformat(),
                "document_count": 0,
                "total_chunks": 0,
                "documents": []
            }

        # 更新统计信息
        metadata["updated_at"] = datetime.now().isoformat()
        metadata["total_chunks"] += len(chunks)

        # 添加文档记录
        if metadata_override and "filename" in metadata_override:
            doc_info = {
                "doc_id": metadata_override.get("doc_id", f"doc_{int(datetime.now().timestamp())}"),
                "filename": metadata_override["filename"],
                "upload_time": datetime.now().isoformat(),
                "chunk_count": len(chunks),
                "file_hash": metadata_override.get("file_hash", "")
            }
            metadata["documents"].append(doc_info)
            metadata["document_count"] = len(metadata["documents"])

        # 保存元数据
        metadata_file.parent.mkdir(parents=True, exist_ok=True)
        with open(metadata_file, 'w', encoding='utf-8') as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)
