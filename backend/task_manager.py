"""
异步任务管理器
用于处理PDF文档上传、解析、向量化的后台任务队列
"""

from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Optional, Any, List
import asyncio
import hashlib
from loguru import logger


class TaskStatus(Enum):
    """任务状态枚举"""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class Task:
    """任务数据模型"""
    task_id: str
    kb_id: str
    filename: str
    pdf_bytes: bytes
    status: TaskStatus
    progress: int = 0  # 0-100
    current_step: str = "等待处理"
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    retry_count: int = 0


class TaskManager:
    """
    异步任务管理器

    功能：
    - 管理PDF处理任务队列
    - Worker池后台处理
    - 实时进度追踪
    - 失败重试机制
    """

    def __init__(
        self,
        max_workers: int = 3,
        max_queue_size: int = 100,
        max_embedding_concurrent: int = 2
    ):
        """
        初始化任务管理器

        参数:
            max_workers: Worker线程数（推荐3-4）
            max_queue_size: 队列最大任务数
            max_embedding_concurrent: 并发Embeddings API调用数
        """
        self.queue = asyncio.Queue(maxsize=max_queue_size)
        self.tasks: Dict[str, Task] = {}
        self.max_workers = max_workers
        self.workers: List[asyncio.Task] = []
        self.embedding_semaphore = asyncio.Semaphore(max_embedding_concurrent)

        # 依赖注入（在start时设置）
        self.pdf_processor = None
        self.vector_store_manager = None

        logger.info(f"📦 TaskManager 初始化: workers={max_workers}, queue_size={max_queue_size}")

    async def start(self, pdf_processor, vector_store_manager):
        """
        启动worker池

        参数:
            pdf_processor: PDF处理器实例
            vector_store_manager: 向量存储管理器实例
        """
        self.pdf_processor = pdf_processor
        self.vector_store_manager = vector_store_manager

        # 启动worker
        for i in range(self.max_workers):
            worker = asyncio.create_task(self.worker(i))
            self.workers.append(worker)

        logger.info(f"✅ TaskManager 已启动 {self.max_workers} 个worker")

    async def stop(self):
        """停止worker池"""
        logger.info("🛑 正在停止 TaskManager...")

        # 等待队列完成
        await self.queue.join()

        # 取消所有worker
        for worker in self.workers:
            worker.cancel()

        # 等待取消完成
        await asyncio.gather(*self.workers, return_exceptions=True)

        logger.info("✅ TaskManager 已停止")

    async def create_task(
        self,
        kb_id: str,
        filename: str,
        pdf_bytes: bytes
    ) -> str:
        """
        创建并入队任务

        参数:
            kb_id: 知识库ID
            filename: 文件名
            pdf_bytes: PDF二进制数据

        返回:
            task_id: 任务唯一ID
        """
        # 生成唯一任务ID
        task_id = f"task_{int(datetime.now().timestamp() * 1000)}"

        # 创建任务对象
        task = Task(
            task_id=task_id,
            kb_id=kb_id,
            filename=filename,
            pdf_bytes=pdf_bytes,
            status=TaskStatus.PENDING,
            progress=0,
            current_step="等待处理"
        )

        # 存储任务
        self.tasks[task_id] = task

        # 入队
        await self.queue.put(task_id)

        logger.info(f"📥 任务已创建: {task_id}, 文件: {filename}, 队列位置: {self.queue.qsize()}")

        return task_id

    async def worker(self, worker_id: int):
        """
        Worker主循环

        参数:
            worker_id: Worker编号
        """
        logger.info(f"🚀 Worker-{worker_id} 已启动")

        while True:
            try:
                # 从队列获取任务
                task_id = await self.queue.get()
                task = self.tasks.get(task_id)

                if not task:
                    logger.error(f"❌ Worker-{worker_id}: 任务 {task_id} 不存在")
                    self.queue.task_done()
                    continue

                logger.info(f"⚙️  Worker-{worker_id} 开始处理: {task_id} ({task.filename})")

                try:
                    # 更新状态为处理中
                    task.status = TaskStatus.PROCESSING
                    task.updated_at = datetime.now()

                    # 执行任务处理
                    await self._process_task(task, worker_id)

                    # 标记完成
                    task.status = TaskStatus.COMPLETED
                    task.progress = 100
                    task.current_step = "完成"
                    task.updated_at = datetime.now()

                    logger.info(f"✅ Worker-{worker_id} 完成: {task_id}")

                except Exception as e:
                    logger.error(f"❌ Worker-{worker_id} 处理失败: {task_id}, 错误: {str(e)}")

                    # 重试机制
                    if task.retry_count < 3:
                        task.retry_count += 1
                        task.status = TaskStatus.PENDING
                        task.updated_at = datetime.now()

                        logger.warning(f"🔄 重试 {task.retry_count}/3: {task_id}")

                        # 重新入队
                        await self.queue.put(task_id)
                    else:
                        # 标记失败
                        task.status = TaskStatus.FAILED
                        task.error = str(e)
                        task.updated_at = datetime.now()

                        logger.error(f"💀 任务最终失败: {task_id}, 已重试3次")

                finally:
                    # 标记队列任务完成
                    self.queue.task_done()

            except asyncio.CancelledError:
                logger.info(f"🛑 Worker-{worker_id} 已取消")
                break
            except Exception as e:
                logger.error(f"💥 Worker-{worker_id} 异常: {str(e)}")

    async def _process_task(self, task: Task, worker_id: int):
        """
        核心任务处理逻辑

        参数:
            task: 任务对象
            worker_id: Worker编号
        """
        # ============================================
        # 阶段1：PDF处理（0-70%）
        # ============================================
        logger.info(f"📄 Worker-{worker_id}: PDF处理开始 - {task.filename}")

        # 提前生成 doc_id（在 PDF 处理之前，确保 caption_matcher 使用正确的 id_prefix）
        doc_id = f"doc_{int(datetime.now().timestamp() * 1000)}"
        file_hash = hashlib.md5(task.pdf_bytes).hexdigest()

        chunks = []
        chunk_to_images = {}  # ✅ 文本块与图片的关联关系
        chunk_to_tables = {}  # ✅ 文本块与表格的关联关系
        chunk_to_formulas = {}  # ✅ 文本块与公式的关联关系
        async for chunk in self.pdf_processor.process_pdf_stream(
            task.pdf_bytes,
            task.filename,
            kb_id=task.kb_id,
            doc_id=doc_id  # ✅ 传递 doc_id，确保使用统一的 ID 前缀
        ):
            chunk_type = chunk.get("type")

            if chunk_type == "progress":
                # 更新进度（PDF处理占70%）
                task.progress = int(chunk.get("progress", 0) * 0.7)
                task.current_step = chunk.get("message", "处理中")
                task.updated_at = datetime.now()

                logger.debug(f"Worker-{worker_id}: {task.task_id} 进度 {task.progress}% - {task.current_step}")

            elif chunk_type == "result":
                # 获取处理结果
                chunks = chunk.get("chunks", [])
                chunk_to_images = chunk.get("chunk_to_images", {})  # ✅ 提取图片关联
                chunk_to_tables = chunk.get("chunk_to_tables", {})  # ✅ 提取表格关联
                chunk_to_formulas = chunk.get("chunk_to_formulas", {})  # ✅ 提取公式关联
                logger.info(
                    f"✅ Worker-{worker_id}: PDF处理完成 - {len(chunks)} 个文本块，"
                    f"{len(chunk_to_images)} 个图片关联，"
                    f"{len(chunk_to_tables)} 个表格关联，"
                    f"{len(chunk_to_formulas)} 个公式关联"
                )
                break

            elif chunk_type == "error":
                # 处理错误
                error_msg = chunk.get("error", "Unknown error")
                logger.error(f"❌ Worker-{worker_id}: PDF处理失败 - {error_msg}")
                raise Exception(f"PDF处理失败: {error_msg}")

        if not chunks:
            raise Exception("PDF处理未生成任何文档块")

        # ============================================
        # 阶段2：向量化（70-95%）
        # ============================================
        logger.info(f"🔢 Worker-{worker_id}: 向量化开始 - {len(chunks)} 个块")

        task.progress = 70
        task.current_step = "向量化处理中"
        task.updated_at = datetime.now()

        # 异步向量化（带进度更新）
        async with self.embedding_semaphore:
            doc_ids = await self._add_documents_async(
                task.kb_id,
                chunks,
                doc_id,
                file_hash,
                task.filename,
                task
            )

        logger.info(f"✅ Worker-{worker_id}: 向量化完成 - {len(doc_ids)} 个向量")

        # ✅ 保存文档块与图片的关联关系
        if chunk_to_images:
            self.vector_store_manager.save_chunk_relations(
                kb_id=task.kb_id,
                chunk_to_images=chunk_to_images,
                doc_id=doc_id
            )
            logger.info(f"💾 Worker-{worker_id}: 已保存 {len(chunk_to_images)} 个文本块的图片关联")

        # ✅ 保存文档块与表格/公式的关联关系
        if chunk_to_tables or chunk_to_formulas:
            self.vector_store_manager.save_table_formula_relations(
                kb_id=task.kb_id,
                chunk_to_tables=chunk_to_tables,
                chunk_to_formulas=chunk_to_formulas,
                doc_id=doc_id
            )
            logger.info(
                f"💾 Worker-{worker_id}: 已保存表格/公式关联 - "
                f"{len(chunk_to_tables)} 个表格，{len(chunk_to_formulas)} 个公式"
            )

        # ============================================
        # 阶段3：完成（95-100%）
        # ============================================
        task.progress = 100
        task.current_step = "完成"
        task.updated_at = datetime.now()

        # 设置结果
        task.result = {
            "success": True,
            "doc_id": doc_id,
            "filename": task.filename,
            "chunk_count": len(chunks),
            "kb_id": task.kb_id,
            "file_hash": file_hash,
            "chunk_relations_count": len(chunk_to_images)  # ✅ 新增：返回关联数量
        }

    async def _add_documents_async(
        self,
        kb_id: str,
        chunks: List[Dict[str, Any]],
        doc_id: str,
        file_hash: str,
        filename: str,
        task: Task
    ) -> List[str]:
        """
        异步向量化（带进度更新）

        参数:
            kb_id: 知识库ID
            chunks: 文档块列表
            doc_id: 文档ID
            file_hash: 文件哈希
            filename: 文件名
            task: 任务对象（用于更新进度）

        返回:
            doc_ids: 向量ID列表
        """
        batch_size = 50  # 每批处理50个块
        all_doc_ids = []

        total_chunks = len(chunks)

        for i in range(0, total_chunks, batch_size):
            batch = chunks[i:i+batch_size]

            # 更新进度（70% → 95%）
            progress = 70 + int((i / total_chunks) * 25)
            task.progress = progress
            task.current_step = f"向量化 {i}/{total_chunks}"
            task.updated_at = datetime.now()

            logger.debug(f"向量化批次: {i}-{i+len(batch)}/{total_chunks}")

            # 在线程池中运行同步方法，避免阻塞事件循环
            # 使用 asyncio.to_thread() 确保不阻塞FastAPI的事件循环
            doc_ids = await asyncio.to_thread(
                self.vector_store_manager.add_documents,
                kb_id=kb_id,
                chunks=batch,
                metadata_override={
                    "doc_id": doc_id,
                    "filename": filename,
                    "file_hash": file_hash
                }
            )

            all_doc_ids.extend(doc_ids)

        return all_doc_ids

    def get_task(self, task_id: str) -> Optional[Task]:
        """
        获取任务状态

        参数:
            task_id: 任务ID

        返回:
            task: 任务对象，如不存在返回None
        """
        return self.tasks.get(task_id)

    def get_queue_size(self) -> int:
        """获取当前队列大小"""
        return self.queue.qsize()

    def get_stats(self) -> Dict[str, Any]:
        """
        获取统计信息

        返回:
            stats: 统计数据字典
        """
        total = len(self.tasks)
        pending = sum(1 for t in self.tasks.values() if t.status == TaskStatus.PENDING)
        processing = sum(1 for t in self.tasks.values() if t.status == TaskStatus.PROCESSING)
        completed = sum(1 for t in self.tasks.values() if t.status == TaskStatus.COMPLETED)
        failed = sum(1 for t in self.tasks.values() if t.status == TaskStatus.FAILED)

        return {
            "total_tasks": total,
            "pending": pending,
            "processing": processing,
            "completed": completed,
            "failed": failed,
            "queue_size": self.queue.qsize(),
            "success_rate": completed / total if total > 0 else 0.0
        }
