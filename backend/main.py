import os
import json
import asyncio
import tempfile
import re
import hashlib
from typing import List, Dict, Any, AsyncGenerator
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from loguru import logger

# LangChain imports (使用最新版本的标准方式)
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, BaseMessage
from langchain_core.callbacks import AsyncCallbackHandler

'''一、应用初始化'''
# 本地配置
from env_config import setup_environment
setup_environment()  # 必须在应用启动前设置环境变量（TESSDATA_PREFIX等）

from config import settings
from pdf_processor import PDFProcessor
from multimodal_asset_manager import MultimodalAssetManager
from cross_file_retrieval import CrossFileRetrievalManager
import re

# 加载API 密钥
load_dotenv(override=True)   # 加载.env文件，override=True确

# 配置日志
logger.add(settings.log_file, rotation="500 MB", level=settings.log_level)
### 日志文件自动轮转，达到500MB时创建新文件

app = FastAPI(
    title="多模态 RAG 工作台 API",
    description="基于 LangChain 1.0 的智能对话 API",
    version="1.0.0",
    swagger_js_url="https://unpkg.com/swagger-ui-dist@5.9.0/swagger-ui-bundle.js",
    swagger_css_url="https://unpkg.com/swagger-ui-dist@5.9.0/swagger-ui.css"
)
# **效果**: 自动生成OpenAPI风格的文档（访问 `/docs`）

# CORS 配置
'''CORS详细解释：
 CORS (Cross-Origin Resource Sharing，跨域资源共享) 是一种浏览器安全机制，用于控制不同域名之间的 HTTP 请求。

  为什么需要 CORS？
  - 前端运行在 http://localhost:5173 (React 开发服务器)
  - 后端运行在 http://localhost:8000 (FastAPI 服务器)
  - 由于端口不同，浏览器会认为这是跨域请求，默认会阻止

  如果不设置会怎样？答案：没有这个配置，前后端分离的应用将无法正常工作
  ❌ 前端请求被阻止
  🔴 浏览器控制台错误：
     Access to fetch at 'http://localhost:8000/api/chat'
     from origin 'http://localhost:5173' has been blocked by CORS policy
'''

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,  ## 允许的前端来源，该部分是在config.py文件中进行定义（如 http://localhost:5173）
    allow_credentials=True,  ### 允许前端请求携带凭证
    allow_methods=["*"],  ###  允许所有HTTP方法（GET/POST/PUT/DELETE等）
    allow_headers=["*"],  ###  允许所有请求头
)


'''二、数据模型定义 '''
# 内容块模型（支持多模态）
class ContentBlock(BaseModel):
    type: str = Field(..., description="内容类型: text, image, audio")
    content: str = Field(..., description="内容数据")
    thumbnail: str = Field(default="", description="缩略图（可选）")
    transcription: str = Field(default="", description="音频转写文本（音频类型专用）")

# 聊天请求模型（支持多模态）
class MessageRequest(BaseModel):
    content: str = Field(default="", description="纯文本内容（兼容旧版）")
    content_blocks: List[ContentBlock] = Field(default=[], description="多模态内容块")  ### 新版多模态内容（文本+图片+音频混合）
    pdf_chunks: List[Dict[str, Any]] = Field(default=[], description="PDF文档块信息，用于引用溯源")  ## `pdf_chunks` - PDF检索结果，用于生成引用
    history: List[Dict[str, Any]] = Field(default=[], description="对话历史")
    model: str = Field(default="gpt-4o", description="使用的模型")
    knowledge_base: str = Field(default="default", description="知识库名称")  ##  - 知识库标识（当前未使用）
### 聊天响应模型--》 **使用场景**: 同步聊天接口 `/api/chat` 的响应格式
class MessageResponse(BaseModel):
    content: str   ##  # AI回复内容
    role: str    ###  # 角色（固定为 "assistant"）
    timestamp: str
    references: List[Dict[str, Any]] = Field(default=[])    # 引用来源列表

# 知识库管理模型
class KnowledgeBaseCreate(BaseModel):
    """创建知识库请求"""
    kb_id: str = Field(..., description="知识库 ID（唯一）")
    kb_name: str = Field(..., description="知识库名称")
    description: str = Field(default="", description="描述")

class KnowledgeBaseInfo(BaseModel):
    """知识库信息"""
    kb_id: str
    kb_name: str
    description: str
    created_at: str = ""
    updated_at: str = ""
    document_count: int = 0
    total_chunks: int = 0

class DocumentInfo(BaseModel):
    """文档信息"""
    doc_id: str
    filename: str
    upload_time: str
    chunk_count: int


'''
三、流式回调处理器 
**说明**:

- 用于实时收集流式生成的token
- **当前未使用**，因为代码直接使用 `model.astream()` 进行流式输出
- 保留此类是为了未来扩展（如自定义token处理逻辑）

---

## 
'''
# 流式回调处理器
class StreamingCallbackHandler(AsyncCallbackHandler):
    def __init__(self):
        self.tokens = []
        self.current_chunk = ""
        
    async def on_llm_new_token(self, token: str, **kwargs: Any) -> None:
        """处理新的 token"""
        self.tokens.append(token)
        self.current_chunk += token

'''四、初始化处理器'''
pdf_processor = PDFProcessor()

# 导入音频处理器
try:
    from audio_processor import AudioProcessor
    audio_processor = AudioProcessor()
    logger.info("✅ 音频处理器初始化成功")
except ImportError as e:
    logger.warning(f"⚠️ 音频处理器导入失败: {e}")
    audio_processor = None

# 初始化向量存储管理器
try:
    from vector_store_manager import VectorStoreManager
    logger.info(f"[初始化] 向量存储配置: base_dir={settings.vector_store_dir}, model={settings.embedding_model}")
    logger.info(f"[初始化] OpenAI API Key存在: {bool(settings.openai_api_key)}")
    logger.info(f"[初始化] OpenAI Base URL: {settings.openai_base_url}")

    vector_store_manager = VectorStoreManager(
        base_dir=settings.vector_store_dir,
        embedding_model=settings.embedding_model,
        openai_api_key=settings.openai_api_key,
        openai_base_url=settings.openai_base_url
    )
    logger.info("✅ 向量存储管理器初始化成功")
except Exception as e:
    logger.error(f"❌ 向量存储管理器初始化失败: {type(e).__name__}: {e}", exc_info=True)
    logger.error(f"[诊断] 请检查: 1) OpenAI API Key是否正确 2) vector_stores目录权限 3) 网络连接")
    vector_store_manager = None

# 初始化任务管理器
try:
    from task_manager import TaskManager
    task_manager = TaskManager(
        max_workers=3,  # 3个worker并发处理
        max_queue_size=100,  # 最多100个任务排队
        max_embedding_concurrent=2  # 并发Embeddings API调用限制
    )
    logger.info("📦 任务管理器已创建")
except Exception as e:
    logger.error(f"❌ 任务管理器初始化失败: {e}")
    task_manager = None

# FastAPI 应用启动事件
@app.on_event("startup")
async def startup_event():
    """应用启动时初始化任务管理器"""
    if task_manager and pdf_processor and vector_store_manager:
        await task_manager.start(pdf_processor, vector_store_manager)
        logger.info("✅ 任务管理器已启动，worker数：3")
    else:
        logger.warning("⚠️ 任务管理器启动失败：缺少必要依赖")

# FastAPI 应用关闭事件
@app.on_event("shutdown")
async def shutdown_event():
    """应用关闭时停止任务管理器"""
    if task_manager:
        await task_manager.stop()
        logger.info("✅ 任务管理器已停止")

'''五、 引用提取函数 ❤，实现AI引用溯源 ''' # Helper函数：计算语义相似度和空间距离
def calculate_semantic_similarity(text1: str, text2: str) -> float:
    """
    计算两段文本的语义相似度

    返回：0.0-1.0之间的相似度分数
    """
    try:
        # 使用embedding模型计算向量
        from langchain_openai import OpenAIEmbeddings
        import numpy as np

        embeddings = OpenAIEmbeddings(
            model="text-embedding-3-small",
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url
        )

        # 计算embedding向量
        vec1 = embeddings.embed_query(text1)
        vec2 = embeddings.embed_query(text2)

        # 计算余弦相似度
        dot_product = np.dot(vec1, vec2)
        norm1 = np.linalg.norm(vec1)
        norm2 = np.linalg.norm(vec2)
        similarity = dot_product / (norm1 * norm2)

        return float(similarity)

    except Exception as e:
        logger.warning(f"Embedding相似度计算失败，降级到文本匹配: {e}")
        # 降级到简单文本匹配
        return calculate_text_overlap(text1, text2)

def calculate_text_overlap(text1: str, text2: str) -> float:
    """
    简单文本匹配（备用方案）
    使用Jaccard相似度
    """
    # 分词
    words1 = set(text1.lower().split())
    words2 = set(text2.lower().split())

    if not words1 or not words2:
        return 0.0

    # Jaccard相似度
    intersection = len(words1 & words2)
    union = len(words1 | words2)

    return intersection / union if union > 0 else 0.0

def calculate_spatial_distance(text_bbox: dict, image_bbox: dict) -> float:
    """
    计算空间距离（归一化）

    返回：0.0-1.0之间，0表示最近，1表示最远
    """
    if not text_bbox or not image_bbox:
        return 0.5  # 无法计算时返回中间值

    # 计算中心点
    text_center_x = (text_bbox["x0"] + text_bbox["x1"]) / 2
    text_center_y = (text_bbox["y0"] + text_bbox["y1"]) / 2
    image_center_x = (image_bbox["x0"] + image_bbox["x1"]) / 2
    image_center_y = (image_bbox["y0"] + image_bbox["y1"]) / 2

    # 欧氏距离
    distance = ((text_center_x - image_center_x)**2 +
                (text_center_y - image_center_y)**2)**0.5

    # 归一化（假设页面最大对角线距离为1000）
    max_distance = 1000
    normalized_distance = min(distance / max_distance, 1.0)

    return normalized_distance

def extract_references_from_content(
    content: str,
    pdf_chunks: list = None,
    kb_id: str = "default",
    asset_manager: MultimodalAssetManager = None,
    vector_store_manager = None  # ✅ 新增：用于加载关联关系
) -> list:
    """
    从AI回答内容中提取引用信息（包含图片）

    参数：
        content: AI回复的文本内容（字符串类型）
        pdf_chunks: PDF文档块列表（可选，默认None）
        kb_id: 知识库ID（可选，默认"default"）
        asset_manager: 资产管理器实例（可选，用于加载图片数据）
        vector_store_manager: 向量存储管理器（可选，用于加载关联关系）

    返回值：
        list: 包含引用信息的字典列表
    """
    references = []

    # 查找所有的引用标记 [1], [2], etc.
    '''
    定义正则表达式模板
    | 符号     | 含义             | 示例         |
    |--------|----------------|------------|
    | \[     | 匹配左方括号 [（需要转义） | [          |
    | (\d+)  | 捕获组：匹配一个或多个数字  | 1, 23, 456 |
    | \]     | 匹配右方括号 ]（需要转义） | ]          |
    | r'...' | 原始字符串（避免转义冲突）  | -          |

    匹配示例：
    文本: "这是重要信息[1]，另一个观点[2]，更多内容[10]"
    匹配到: [1], [2], [10]
    捕获的数字: "1", "2", "10"
    '''
    reference_pattern = r'\[(\d+)\]'
    matches = re.findall(reference_pattern, content)  # 返回字符串列表 matches = ['1', '2', '3']
    logger.debug(f"[调试] 提取到的引用标记（去重前）: {matches}")

    # ✅ 去重，保持顺序（使用 dict.fromkeys）
    matches = list(dict.fromkeys(matches))  # 去重后: ['1', '2', '3']
    logger.debug(f"[调试] 提取到的引用标记（去重后）: {matches}")

    if matches and pdf_chunks:
        # ✅ 加载关联关系映射
        chunk_relations = {}
        table_formula_relations = {"tables": {}, "formulas": {}}  # ✅ 新增：表格和公式关联关系
        if vector_store_manager:
            try:
                chunk_relations = vector_store_manager.load_chunk_relations(kb_id)
                if chunk_relations:
                    logger.info(f"📚 加载关联关系：{len(chunk_relations)} 个文档块")
                    # 调试日志：显示关联关系的示例 key
                    sample_keys = list(chunk_relations.keys())[:3]
                    logger.debug(f"[调试] chunk_relations 示例 key: {sample_keys}")

                # ✅ 新增：加载表格和公式关联关系
                table_formula_relations = vector_store_manager.load_table_formula_relations(kb_id)
                if table_formula_relations:
                    table_count = len(table_formula_relations.get("tables", {}))
                    formula_count = len(table_formula_relations.get("formulas", {}))
                    logger.info(
                        f"📊 加载表格/公式关联关系：{table_count} 个表格关联，{formula_count} 个公式关联"
                    )
            except Exception as e:
                logger.warning(f"加载关联关系失败: {e}")

        # 调试日志：显示 pdf_chunks 中的第一个块的 id
        if pdf_chunks:
            first_chunk_id = pdf_chunks[0].get("id", "未设置")
            logger.debug(f"[调试] pdf_chunks 第一个块的 ID: {first_chunk_id}")

        # 收集需要加载的图片引用
        image_refs_to_load = []  # [(ref_num, asset_type, asset_id), ...]

        for match in matches:
            ref_num = int(match)
            if ref_num <= len(pdf_chunks):  # 防止索引越界，AI可能编造引用编号
                chunk = pdf_chunks[ref_num - 1]  # 索引从0开始
                metadata = chunk.get("metadata", {})

                # 构建基础引用对象
                reference = {
                    "id": ref_num,
                    "text": chunk.get("content", "")[:200] + "..." if len(chunk.get("content", "")) > 200 else chunk.get("content", ""),
                    "source": metadata.get("source", "未知来源"),
                    "page": metadata.get("page_number", 1),
                    "chunk_id": metadata.get("chunk_id", 0),
                    "source_info": metadata.get("source_info", "未知来源"),
                    "images": []  # 先初始化为空列表
                }

                # === 核心修复：检查并收集 image_ref ===
                chunk_type = metadata.get("type", "text")

                # 情况1: 图片块自身 (type="image")
                if chunk_type == "image":
                    image_ref = metadata.get("image_ref")
                    if image_ref:
                        image_refs_to_load.append((ref_num, "image", image_ref))
                        logger.info(f"检测到图片块引用 [{ref_num}]，image_ref={image_ref}")

                # 情况2: 文本块中的嵌入图片（向后兼容）
                elif chunk_type == "text":
                    embedded_images = metadata.get("images", [])
                    if embedded_images:
                        for img in embedded_images:
                            if "image_id" in img:
                                image_refs_to_load.append((ref_num, "image", img["image_id"]))
                        logger.debug(f"文本块 [{ref_num}] 使用嵌入图片字段（向后兼容）")

                    # ✅ 情况3: 文本块 - 使用关联映射（优先）
                    else:
                        chunk_id_str = chunk.get("id")  # 格式："{doc_id}_text_{chunk_id}"
                        logger.debug(f"[调试] 文本块 [{ref_num}] 的 chunk_id: {chunk_id_str}")

                        if chunk_id_str and chunk_id_str in chunk_relations:
                            image_ids = chunk_relations[chunk_id_str]
                            for img_id in image_ids:
                                image_refs_to_load.append((ref_num, "image", img_id))
                            logger.info(f"✅ 文本块 [{ref_num}] 关联了 {len(image_ids)} 张图片（来源：关系映射）")

                        # ✅ 新增：检查表格关联
                        if chunk_id_str and chunk_id_str in table_formula_relations.get("tables", {}):
                            table_ids = table_formula_relations["tables"][chunk_id_str]
                            for table_id in table_ids:
                                image_refs_to_load.append((ref_num, "table", table_id))
                            logger.info(f"📊 文本块 [{ref_num}] 关联了 {len(table_ids)} 个表格")

                        # ✅ 新增：检查公式关联
                        if chunk_id_str and chunk_id_str in table_formula_relations.get("formulas", {}):
                            formula_ids = table_formula_relations["formulas"][chunk_id_str]
                            for formula_id in formula_ids:
                                image_refs_to_load.append((ref_num, "formula", formula_id))
                            logger.info(f"🧮 文本块 [{ref_num}] 关联了 {len(formula_ids)} 个公式")

                        # ✅ 情况4: 降级 - 智能匹配（仅当关联映射不存在时）
                        else:
                            logger.debug(f"[调试] 文本块 [{ref_num}] chunk_id '{chunk_id_str}' 不在 chunk_relations 中")
                            page_num = metadata.get("page_number")
                            chunk_text = chunk.get("content", "")

                            if page_num and pdf_chunks and chunk_text:
                                logger.debug(f"文本块 [{ref_num}] 未找到关联关系，尝试智能匹配...")
                                # 找到同一页或相邻页的所有图片块
                                candidate_images = []
                                for other_chunk in pdf_chunks:
                                    other_metadata = other_chunk.get("metadata", {})
                                    other_type = other_metadata.get("type", "text")
                                    other_page = other_metadata.get("page_number")

                                    # 筛选：必须是图片块，且在同一页或相邻页
                                    if other_type == "image" and abs(other_page - page_num) <= 1:
                                        other_image_ref = other_metadata.get("image_ref")
                                        other_ocr_text = other_metadata.get("ocr_text", "")

                                        if other_image_ref:
                                            # 重建bbox字典
                                            other_bbox = {
                                                "x0": other_metadata.get("bbox_x0"),
                                                "y0": other_metadata.get("bbox_y0"),
                                                "x1": other_metadata.get("bbox_x1"),
                                                "y1": other_metadata.get("bbox_y1")
                                            } if other_metadata.get("bbox_x0") is not None else None

                                            candidate_images.append({
                                                "image_ref": other_image_ref,
                                                "ocr_text": other_ocr_text,
                                                "page": other_page,
                                                "bbox": other_bbox
                                            })

                                if candidate_images:
                                    logger.info(f"文本块 [{ref_num}] (第{page_num}页) 找到 {len(candidate_images)} 个候选图片")

                                    # 计算每个候选图片的匹配分数
                                    scored_images = []
                                    for candidate in candidate_images:
                                        ocr_text = candidate["ocr_text"] or ""
                                        has_meaningful_text = len(ocr_text.strip()) >= 10  # 至少10个字符

                                        # 动态权重策略
                                        if has_meaningful_text:
                                            # 策略1：有文字，语义优先
                                            semantic_score = calculate_semantic_similarity(chunk_text, ocr_text)
                                            weights = (0.7, 0.2, 0.1)
                                        else:
                                            # 策略2：无文字，位置优先
                                            semantic_score = 0.0
                                            weights = (0.0, 0.7, 0.3)

                                        # 空间距离分数
                                        text_bbox = {
                                            "x0": metadata.get("bbox_x0"),
                                            "y0": metadata.get("bbox_y0"),
                                            "x1": metadata.get("bbox_x1"),
                                            "y1": metadata.get("bbox_y1")
                                        } if metadata.get("bbox_x0") is not None else None

                                        spatial_score = 1.0 - calculate_spatial_distance(text_bbox, candidate["bbox"])

                                        # 页码匹配分数
                                        page_score = 1.0 if candidate["page"] == page_num else 0.5

                                        # 综合评分
                                        total_score = (
                                            semantic_score * weights[0] +
                                            spatial_score * weights[1] +
                                            page_score * weights[2]
                                        )

                                        scored_images.append({
                                            "image_ref": candidate["image_ref"],
                                            "score": total_score,
                                            "semantic_score": semantic_score,
                                            "spatial_score": spatial_score,
                                            "has_text": has_meaningful_text
                                        })

                                    # 按分数排序，选择Top-2
                                    scored_images.sort(key=lambda x: x["score"], reverse=True)
                                    top_images = scored_images[:2]  # 最多关联2张图片

                                    # 过滤低分图片（阈值0.3）
                                    relevant_images = [img for img in top_images if img["score"] >= 0.3]

                                    if relevant_images:
                                        for img in relevant_images:
                                            image_refs_to_load.append((ref_num, "image", img["image_ref"]))
                                            logger.info(
                                                f"文本块 [{ref_num}] 智能匹配图片 {img['image_ref']}, "
                                                f"总分: {img['score']:.2f} "
                                                f"(语义: {img['semantic_score']:.2f}, "
                                                f"空间: {img['spatial_score']:.2f}, "
                                                f"策略: {'有文字-语义优先' if img['has_text'] else '无文字-位置优先'})"
                                            )

                references.append(reference)

        # === 批量加载图片、表格、公式数据 ===
        if image_refs_to_load and asset_manager:
            logger.info(f"需要加载 {len(image_refs_to_load)} 个资产引用（图片/表格/公式）")
            ref_to_images = {}  # {ref_num: [image_data, ...]}

            for ref_num, asset_type, asset_id in image_refs_to_load:
                if asset_type == "image":
                    try:
                        image_data = asset_manager.load_image(kb_id, asset_id)

                        if image_data:
                            # 补充前端需要的字段
                            image_data["image_id"] = asset_id
                            image_data["referenced_by"] = [ref_num]
                            image_data["type"] = "image"  # ✅ 标记类型
                            if "source_info" not in image_data:
                                page_num = image_data.get("page_number", 1)
                                source = pdf_chunks[ref_num - 1].get("metadata", {}).get("source", "未知")
                                image_data["source_info"] = f"{source} - 第{page_num}页"

                            if ref_num not in ref_to_images:
                                ref_to_images[ref_num] = []
                            ref_to_images[ref_num].append(image_data)
                            logger.info(f"✅ 成功加载图片 {asset_id} 用于引用 [{ref_num}]")
                        else:
                            logger.warning(f"⚠️ 图片资产不存在: {asset_id}")

                    except Exception as e:
                        logger.error(f"❌ 加载图片 {asset_id} 失败: {e}")

                # ✅ 新增：加载表格
                elif asset_type == "table":
                    try:
                        table_data = asset_manager.load_table(kb_id, asset_id)

                        if table_data:
                            # 构建图片格式的数据（表格以图片形式展示）
                            table_image_data = {
                                "image_id": table_data["table_id"],
                                "base64_data": table_data["base64_image"],
                                "type": "table",  # ✅ 标记为表格类型
                                "caption": table_data.get("caption", ""),
                                "page_number": table_data["page_number"],
                                "referenced_by": [ref_num]
                            }

                            if ref_num not in ref_to_images:
                                ref_to_images[ref_num] = []
                            ref_to_images[ref_num].append(table_image_data)
                            logger.info(f"📊 成功加载表格 {asset_id} 用于引用 [{ref_num}]")
                        else:
                            logger.warning(f"⚠️ 表格资产不存在: {asset_id}")

                    except Exception as e:
                        logger.error(f"❌ 加载表格 {asset_id} 失败: {e}")

                # ✅ 新增：加载公式
                elif asset_type == "formula":
                    try:
                        formula_data = asset_manager.load_formula(kb_id, asset_id)

                        if formula_data:
                            # 构建图片格式的数据（公式以图片形式展示）
                            formula_image_data = {
                                "image_id": formula_data["formula_id"],
                                "base64_data": formula_data["base64_image"],
                                "type": "formula",  # ✅ 标记为公式类型
                                "number": formula_data.get("number", ""),
                                "latex_code": formula_data.get("latex_code", ""),  # ✅ 添加 LaTeX 代码
                                "page_number": formula_data["page_number"],
                                "referenced_by": [ref_num]
                            }

                            if ref_num not in ref_to_images:
                                ref_to_images[ref_num] = []
                            ref_to_images[ref_num].append(formula_image_data)
                            logger.info(f"🧮 成功加载公式 {asset_id} 用于引用 [{ref_num}]")
                        else:
                            logger.warning(f"⚠️ 公式资产不存在: {asset_id}")

                    except Exception as e:
                        logger.error(f"❌ 加载公式 {asset_id} 失败: {e}")

            # 填充到对应的引用
            for ref in references:
                if ref["id"] in ref_to_images:
                    ref["images"] = ref_to_images[ref["id"]]
                    logger.info(f"引用 [{ref['id']}] 关联了 {len(ref['images'])} 张图片")

    return references
'''
六、初始化聊天模型
'''
def get_chat_model(model_name: str = None):
    """初始化聊天模型（支持多提供商）"""
    if model_name is None:
        model_name = settings.default_model

    try:
        # 根据模型名称前缀选择提供商
        if model_name.startswith("qwen"):
            # Qwen 系列模型（通义千问）
            from langchain_community.chat_models.tongyi import ChatTongyi

            if not settings.dashscope_api_key:
                raise HTTPException(
                    status_code=500,
                    detail="Qwen 模型需要配置 DASHSCOPE_API_KEY，请在 .env 文件中添加该配置"
                )

            model = ChatTongyi(
                model=model_name,
                dashscope_api_key=settings.dashscope_api_key,
                temperature=settings.temperature,
                max_tokens=settings.max_tokens,
                streaming=True
            )
            logger.info(f"✅ 使用 Qwen 模型: {model_name}")

        else:
            # GPT 系列模型（默认，兼容所有非 qwen 开头的模型名）
            if not settings.openai_api_key:
                raise HTTPException(
                    status_code=500,
                    detail="GPT 模型需要配置 OPENAI_API_KEY，请在 .env 文件中添加该配置"
                )

            model = ChatOpenAI(
                model=model_name,
                api_key=settings.openai_api_key,
                base_url=settings.openai_base_url,
                temperature=settings.temperature,
                max_tokens=settings.max_tokens,
                streaming=True
            )
            logger.info(f"✅ 使用 OpenAI 模型: {model_name}")

        return model

    except HTTPException:
        # 重新抛出 HTTPException（保持原有错误信息）
        raise
    except Exception as e:
        logger.error(f"❌ 初始化模型失败: {e}")
        raise HTTPException(status_code=500, detail=f"模型初始化失败: {str(e)}")


'''
七、消息转换函数: 用于处理历史消息列表（将多条对话的完整历史进行返回），
例如：用户输入的消息可能是：
纯文本消息:
HumanMessage(content="你好，请介绍一下深度学习")
多模态消息:
HumanMessage(content=[
    {"type": "text", "text": "这张图片里有什么？"},
    {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo..."}},
    {"type": "text", "text": "[音频转写] 请分析这个图表的趋势"}
])
'''
def convert_history_to_messages(history: List[Dict[str, Any]]) -> List[BaseMessage]:
    """将前端传来的历史对话记录转换为 LangChain 消息格式"""
    messages = []
    
    # 添加系统消息 System Prompt
    system_prompt = r"""你是一个专业的多模态 RAG 助手，具备以下能力：
1. 文档理解与分析
2. 图像内容识别和分析（OCR、对象检测、场景理解）
3. 音频转写与分析
4. 知识检索与问答

重要指导原则：
- 当用户上传图片并提出问题时，请结合图片内容和用户的具体问题来回答
- 仔细分析图片中的文字、图表、对象、场景等所有可见信息
- 根据用户的问题重点，有针对性地分析图片相关部分
- 如果图片包含文字，请准确识别并在回答中引用
- 如果用户只上传图片没有问题，则提供图片的全面分析

引用格式要求（重要）：
- 当回答基于提供的参考文档内容时，必须在相关信息后添加引用标记，格式为[1]、[2]等
- 引用标记应紧跟在相关内容后面，如："这是重要信息[1]"
- 每个不同的文档块使用对应的引用编号
- 如果用户消息中包含"=== 参考文档内容 ==="部分，必须使用其中的内容来回答问题并添加引用
- 只需要在正文中使用角标引用，不需要在最后列出"参考来源"

数学公式格式要求（重要）：
- 行内公式使用单个美元符号包裹，例如：$E = mc^2$
- 独立行公式使用双美元符号包裹，例如：$$v = \frac{n \times \pi \times D}{60}$$
- 不要使用 \[ \] 或 \( \) 这样的 LaTeX 语法
- 公式中的特殊符号需要使用反斜杠转义，例如 \frac, \times, \pi, \sqrt 等
- 当引用包含公式的内容时，既要写出公式的 LaTeX 代码（用于渲染），也要说明公式来自哪个引用标记
- 示例："根据速度公式 $v = \frac{n \times \pi \times D}{60}$ [2]，我们可以计算..."

请以专业、准确、友好的方式回答，并严格遵循引用格式和公式格式。当有参考文档时，优先使用文档内容回答。"""
    
    messages.append(SystemMessage(content=system_prompt))
    
    # 转换历史消息
    logger.info(f"处理历史消息: {len(history)} 条")
    for i, msg in enumerate(history):
        content = msg.get("content", "")
        content_blocks = msg.get("content_blocks", [])
        logger.info(f"历史消息 {i+1}: {msg['role']}, 内容块数: {len(content_blocks)}, 音频转写: {any(b.get('transcription') for b in content_blocks)}")
        
        if msg["role"] == "user":
            # 如果有多模态内容块，构建复合消息
            if content_blocks:
                message_content = []
                
                # 添加文本内容（如果有）
                if content.strip():
                    message_content.append({
                        "type": "text",
                        "text": content
                    })
                
                # 处理内容块
                for block in content_blocks:
                    if block.get("type") == "text":
                        message_content.append({
                            "type": "text", 
                            "text": block.get("content", "")
                        })
                    elif block.get("type") == "image":
                        # 图片内容块
                        image_data = block.get("content", "")
                        if image_data.startswith("data:image"):
                            message_content.append({
                                "type": "image_url",
                                "image_url": {
                                    "url": image_data
                                }
                            })
                    elif block.get("type") == "audio":
                        # 音频内容块 - 使用转写文本
                        if block.get("transcription"):
                            message_content.append({
                                "type": "text",
                                "text": f"[音频转写] {block.get('transcription')}"
                            })
                
                messages.append(HumanMessage(content=message_content))
            else:
                # 纯文本消息
                messages.append(HumanMessage(content=content))
                
        elif msg["role"] == "assistant":
            messages.append(AIMessage(content=content))
    
    return messages

####---将当前用户输入（包含多模态内容）转换为 `HumanMessage` 对象  ####
''' convert_history_to_messages 和 create_multimodal_message 功能和使用上的区别
 | 维度    | convert_history_to_messages | create_multimodal_message |
  |-------|-----------------------------|---------------------------|
  | 处理对象  | 历史消息列表（多条对话）                | 当前用户输入（单条新消息）             |
  | 输入类型  | List[Dict[str, Any]]        | MessageRequest 对象         |
  | 返回类型  | List[BaseMessage]           | HumanMessage              |
  | 消息数量  | 多条（包含完整对话历史）                | 单条（仅当前输入）                 |
  | 消息角色  | System + User + Assistant   | 仅 User                    |
  | 系统提示词 | ✅ 自动添加 SystemMessage        | ❌ 不添加                     |

其中的调用过程：
 在聊天接口（/api/chat/stream 和 /api/chat）中的使用流程：

  # 步骤 1：转换历史消息（包含系统提示词）
  messages = convert_history_to_messages(request.history)
  # 返回: [SystemMessage, HumanMessage, AIMessage, ...]

  # 步骤 2：构建当前用户消息
  current_message = create_multimodal_message(request)
  # 返回: HumanMessage (支持多模态)

  # 步骤 3：组合完整上下文，在历史对话中添加新的用户消息
  messages.append(current_message)
  # 最终: [SystemMessage, 历史对话..., 当前新消息]

  # 步骤 4：传递给模型
  async for chunk in model.astream(messages):
      yield chunk.content

'''

def create_multimodal_message(request: MessageRequest) -> HumanMessage:
    """将当前用户的新输入（MessageRequest）转换为多模态 HumanMessage"""
    logger.info(f"开始构建多模态消息...")
    logger.info(f"文本内容: {request.content[:100]}..." if request.content else "📝 无文本内容")
    logger.info(f"内容块数量: {len(request.content_blocks)}")
    
    message_content = []
    
    # 添加文本内容（如果有），文本这里就是用户的请求
    if request.content.strip():
        logger.info(f"添加文本内容")
        message_content.append({
            "type": "text",
            "text": request.content
        })
    
    # 处理内容块，内容块可以理解为 附件
    for i, block in enumerate(request.content_blocks):
        logger.info(f"处理内容块 {i+1}/{len(request.content_blocks)}: {block.type}")
        
        if block.type == "text":
            logger.info(f"添加文本块: {block.content[:50]}...")
            message_content.append({
                "type": "text",
                "text": block.content
            })
        elif block.type == "image":
            # 图片内容块
            if block.content.startswith("data:image"):
                logger.info(f"添加图片块，数据长度: {len(block.content)}")
                message_content.append({
                    "type": "image_url", 
                    "image_url": {
                        "url": block.content
                    }
                })
            else:
                logger.warning(f"图片数据格式不正确: {block.content[:50]}...")
        elif block.type == "audio":
            # 音频内容块 - 直接使用转写文本
            if block.transcription:
                logger.info(f"添加音频转写文本: {block.transcription[:50]}...")
                message_content.append({
                    "type": "text",
                    "text": f"[音频转写] {block.transcription}"
                })
            else:
                logger.warning(f"音频块缺少转写文本")
        elif block.type == "pdf":
            # PDF内容块 - 使用文件名作为标识
            logger.info(f"添加PDF块: {block.filename}")
            message_content.append({
                "type": "text", 
                "text": f"[PDF文档] {block.filename} ({(block.filesize or 0) / 1024:.1f} KB)"
            })
        else:
            logger.warning(f"未知内容块类型: {block.type}")
    
    logger.info(f"消息构建完成，内容块数量: {len(message_content)}")
    
    # 如果只有纯文本，直接返回字符串
    if len(message_content) == 1 and message_content[0]["type"] == "text":
        logger.info(f"返回纯文本消息")
        return HumanMessage(content=message_content[0]["text"])
    
    # 多模态消息
    logger.info(f"返回多模态消息")
    return HumanMessage(content=message_content)

def build_cross_file_remark(
    cross_file_result,
    knowledge_base: str = None,
    vsm = None,
    exclude_image_ids: set = None
) -> dict:
    """
    构建跨文件引用备注内容

    参数:
        cross_file_result: 跨文件检索结果
        knowledge_base: 知识库ID（用于查询图片关联）
        vsm: vector_store_manager 实例
        exclude_image_ids: 需要排除的图片 ID 集合（来自引用溯源，避免重复展示）

    返回格式:
    {
        "type": "cross_file_remark",
        "remarks": [
            {
                "reference_text": "GB 4706.1-2005 第11章",
                "source_file": "xxx.pdf",
                "contents": [{"page": 15, "content": "..."}],
                "images": [{"id": "...", "base64_data": "...", "page_number": 1}]
            }
        ]
    }
    """
    remarks = []

    # 加载图片关联关系
    chunk_relations = {}
    if knowledge_base and vsm:
        try:
            chunk_relations = vsm.load_chunk_relations(knowledge_base)
            if chunk_relations:
                logger.debug(f"📚 跨文件备注：加载图片关联关系 {len(chunk_relations)} 个")
        except Exception as e:
            logger.warning(f"加载图片关联关系失败: {e}")

    # 创建资产管理器（用于加载图片）
    asset_manager = None
    if knowledge_base:
        try:
            asset_manager = MultimodalAssetManager(base_dir=settings.vector_store_dir)
        except Exception as e:
            logger.warning(f"创建资产管理器失败: {e}")

    for resolved_ref in cross_file_result.resolved_refs:
        ref = resolved_ref.original_ref
        target_doc = resolved_ref.target_doc
        chunks = resolved_ref.retrieved_chunks

        # 保留检索到的完整内容（按页面组织）
        contents = []
        # 收集关联的图片ID
        image_ids = []

        for chunk in chunks:
            # 获取 chunk_id，用于查询关联图片
            chunk_id_str = chunk.get("id")

            metadata = chunk.get("metadata", {})
            contents.append({
                "page": metadata.get("page_number", 1),
                "content": chunk.get("content", "")
            })

            # 查询该 chunk 关联的图片
            if chunk_id_str and chunk_id_str in chunk_relations:
                related_images = chunk_relations[chunk_id_str]
                for img_id in related_images:
                    # 检查是否已在引用溯源中展示
                    if exclude_image_ids and img_id in exclude_image_ids:
                        logger.debug(f"[跨文件备注] 跳过已在引用溯源中的图片: {img_id}")
                        continue
                    if img_id not in image_ids:  # 去重
                        image_ids.append(img_id)

        # 加载图片数据
        images = []
        if image_ids and asset_manager:
            try:
                # 构建资产引用列表
                asset_refs = [("image", img_id) for img_id in image_ids]
                assets = asset_manager.batch_load_assets(
                    kb_id=knowledge_base,
                    asset_refs=asset_refs
                )
                # 提取图片信息
                for img in assets.get("images", []):
                    images.append({
                        "id": img.get("id", ""),
                        "base64_data": img.get("base64_data", ""),
                        "page_number": img.get("page_number", 1),
                        "type": "image"
                    })
                if images:
                    logger.debug(f"📷 跨文件备注：加载了 {len(images)} 张关联图片")
            except Exception as e:
                logger.warning(f"加载跨文件引用图片失败: {e}")

        remarks.append({
            "reference_text": f"{ref.standard_id} {ref.chapter or ref.section or ''}".strip(),
            "source_file": target_doc.filename,
            "contents": contents,
            "images": images  # 新增：关联的图片
        })

    return {
        "type": "cross_file_remark",
        "remarks": remarks,
        "timestamp": datetime.now().isoformat()
    }

'''
八、核心函数，流式响应生成器 ❤
'''
async def generate_streaming_response(
    messages: List[BaseMessage],
    model_name: str,
    pdf_chunks: List[Dict[str, Any]] = None,  # 保留（向后兼容）
    knowledge_base: str = "default",  # 新增
    use_retrieval: bool = True  # 新增
) -> AsyncGenerator[str, None]:
    """生成流式响应"""
    try:
        logger.info(f"开始生成流式响应，模型: {model_name}, 知识库: {knowledge_base}, 启用检索: {use_retrieval}")
        logger.info(f"消息数量: {len(messages)}")

        # ============================================
        # 第一步：智能检索相关文档（替代直接拼接）
        # ============================================
        retrieved_chunks = []
        cross_file_result_for_remark = None  # 保存跨文件检索结果供备注使用

        if use_retrieval and knowledge_base and vector_store_manager:
            # 提取用户最后一条消息作为查询
            last_message = messages[-1] if messages else None
            if last_message and isinstance(last_message, HumanMessage):
                # 提取文本内容
                query_text = ""
                if isinstance(last_message.content, str):
                    query_text = last_message.content
                elif isinstance(last_message.content, list):
                    # 多模态消息，提取文本块
                    text_blocks = [
                        block.get("text", "")
                        for block in last_message.content
                        if isinstance(block, dict) and block.get("type") == "text"
                    ]
                    query_text = " ".join(text_blocks)

                # 执行向量检索
                if query_text.strip():
                    try:
                        retrieved_docs = vector_store_manager.retrieve(
                            kb_id=knowledge_base,
                            query=query_text,
                            top_k=settings.retrieval_top_k,
                            score_threshold=settings.similarity_threshold
                        )

                        # 转换为原有的 chunk 格式（保持兼容）
                        retrieved_chunks = []
                        for doc in retrieved_docs:
                            chunk_data = {
                                "content": doc.page_content,
                                "metadata": doc.metadata
                            }

                            # ✅ 重建 chunk.id 字段（用于关联查找）
                            metadata = doc.metadata
                            chunk_type = metadata.get("type", "text")

                            if chunk_type == "text":
                                # 从 metadata 中提取 doc_id 和 chunk_id
                                doc_id = metadata.get("doc_id")
                                chunk_id = metadata.get("chunk_id")

                                if doc_id is not None and chunk_id is not None:
                                    # 重建完整的 chunk_id 格式："{doc_id}_text_{chunk_id}"
                                    chunk_data["id"] = f"{doc_id}_text_{chunk_id}"

                            elif chunk_type == "image":
                                # 图片块保持原有逻辑
                                doc_id = metadata.get("doc_id")
                                image_ref = metadata.get("image_ref")
                                if doc_id and image_ref:
                                    chunk_data["id"] = f"{doc_id}_image_{image_ref}"

                            elif chunk_type == "table":
                                # 表格块保持原有逻辑
                                doc_id = metadata.get("doc_id")
                                table_ref = metadata.get("table_ref")
                                if doc_id and table_ref:
                                    chunk_data["id"] = f"{doc_id}_table_{table_ref}"

                            retrieved_chunks.append(chunk_data)

                        logger.info(f"🔍 检索到 {len(retrieved_chunks)} 个相关文档块")
                    except Exception as e:
                        logger.error(f"检索失败，回退到直接使用 PDF 块: {e}")
                        retrieved_chunks = pdf_chunks if pdf_chunks else []
        else:
            # 未启用检索，使用传入的 PDF 块（向后兼容）
            retrieved_chunks = pdf_chunks if pdf_chunks else []
            logger.info(f"未启用检索，使用传入的 {len(retrieved_chunks)} 个 PDF 块")

        # ============================================
        # 第1.5步：跨文件检索（自动识别引用并补充内容）
        # ============================================
        if settings.enable_cross_file_retrieval and retrieved_chunks and vector_store_manager and knowledge_base:
            try:
                cross_file_manager = CrossFileRetrievalManager(
                    vector_store_manager,
                    max_depth=settings.cross_file_max_depth,
                    max_refs=settings.cross_file_max_refs,
                    top_k_per_ref=settings.cross_file_top_k
                )

                # 执行跨文件检索
                cross_file_result = cross_file_manager.retrieve_cross_file(
                    kb_id=knowledge_base,
                    initial_docs=retrieved_chunks
                )

                # 合并跨文件检索结果
                if cross_file_result.cross_file_docs:
                    # 将跨文件内容添加到检索结果
                    for doc in cross_file_result.cross_file_docs:
                        # 重建 chunk.id 字段（用于后续关联查找）
                        metadata = doc.get("metadata", {})
                        doc_id = metadata.get("doc_id")
                        chunk_id = metadata.get("chunk_id")
                        if doc_id is not None and chunk_id is not None:
                            doc["id"] = f"{doc_id}_text_{chunk_id}"

                    retrieved_chunks.extend(cross_file_result.cross_file_docs)

                    # 保存跨文件检索结果供备注使用
                    cross_file_result_for_remark = cross_file_result

                    # 记录跨文件检索信息
                    ref_info = [
                        f"{ref.original_ref.standard_id}({ref.target_doc.filename})"
                        for ref in cross_file_result.resolved_refs
                    ]
                    logger.info(
                        f"🔗 跨文件检索完成：找到 {len(cross_file_result.resolved_refs)} 个引用，"
                        f"补充 {len(cross_file_result.cross_file_docs)} 个文档块"
                    )
                    logger.info(f"   引用来源: {', '.join(ref_info)}")

            except Exception as e:
                logger.warning(f"跨文件检索失败（不影响主流程）: {e}")

        # ============================================
        # 第二步：加载关联关系（参考 extract_references_from_content()）
        # ============================================
        chunk_relations = {}
        table_formula_relations = {"tables": {}, "formulas": {}}

        if vector_store_manager and knowledge_base:
            try:
                # 加载图片关联关系
                chunk_relations = vector_store_manager.load_chunk_relations(knowledge_base)
                if chunk_relations:
                    logger.info(f"📚 加载图片关联关系：{len(chunk_relations)} 个文档块")

                # 加载表格和公式关联关系
                table_formula_relations = vector_store_manager.load_table_formula_relations(knowledge_base)
                if table_formula_relations:
                    table_count = len(table_formula_relations.get("tables", {}))
                    formula_count = len(table_formula_relations.get("formulas", {}))
                    logger.info(
                        f"📊 加载表格/公式关联关系：{table_count} 个表格关联，{formula_count} 个公式关联"
                    )
            except Exception as e:
                logger.warning(f"加载关联关系失败: {e}")

        # ============================================
        # 第三步：分类检索结果并加载多模态资产
        # ============================================
        text_chunks = []
        image_refs = []
        table_refs = []

        # 分类检索结果
        for chunk in retrieved_chunks:
            chunk_type = chunk.get("metadata", {}).get("type", "text")

            if chunk_type == "text":
                text_chunks.append(chunk)

                # ✅ 新增：从关联映射中查询图片、表格和公式（参考 extract_references_from_content()）
                chunk_id_str = chunk.get("id")  # 格式："{doc_id}_text_{chunk_id}"

                if chunk_id_str:
                    # 查询关联的图片
                    if chunk_id_str in chunk_relations:
                        image_ids = chunk_relations[chunk_id_str]
                        for img_id in image_ids:
                            image_refs.append(("image", img_id))
                        logger.debug(f"📷 文本块 {chunk_id_str} 关联了 {len(image_ids)} 张图片")

                    # 查询关联的表格
                    if chunk_id_str in table_formula_relations.get("tables", {}):
                        table_ids = table_formula_relations["tables"][chunk_id_str]
                        for table_id in table_ids:
                            table_refs.append(("table", table_id))
                        logger.debug(f"📊 文本块 {chunk_id_str} 关联了 {len(table_ids)} 个表格")

                    # 查询关联的公式
                    if chunk_id_str in table_formula_relations.get("formulas", {}):
                        formula_ids = table_formula_relations["formulas"][chunk_id_str]
                        for formula_id in formula_ids:
                            # 公式也作为表格类型添加（MultimodalAssetManager支持formula类型）
                            table_refs.append(("formula", formula_id))
                        logger.debug(f"🧮 文本块 {chunk_id_str} 关联了 {len(formula_ids)} 个公式")
            elif chunk_type == "image":
                image_ref = chunk.get("metadata", {}).get("image_ref")
                if image_ref:
                    image_refs.append(("image", image_ref))
            elif chunk_type == "table":
                table_ref = chunk.get("metadata", {}).get("table_ref")
                if table_ref:
                    table_refs.append(("table", table_ref))

        # 加载多模态资产
        assets = {"images": [], "tables": [], "formulas": []}
        if image_refs or table_refs:
            try:
                asset_manager = MultimodalAssetManager(base_dir=settings.vector_store_dir)
                assets = asset_manager.batch_load_assets(
                    kb_id=knowledge_base,
                    asset_refs=image_refs + table_refs
                )
                logger.info(
                    f"📦 加载多模态资产：{len(assets['images'])} 张图片，"
                    f"{len(assets['tables'])} 个表格，{len(assets.get('formulas', []))} 个公式"
                )
            except Exception as e:
                logger.error(f"加载多模态资产失败: {e}")

        # ============================================
        # 第三步：构建增强型上下文
        # ============================================
        if text_chunks or assets["images"] or assets["tables"]:
            logger.info(f"构建上下文：{len(text_chunks)} 个文本块，{len(assets['images'])} 张图片，{len(assets['tables'])} 个表格")

            context_parts = []
            ref_id = 1

            # 3.1 文本内容
            for chunk in text_chunks:
                content = chunk.get("content", "")[:500]  # 限制长度
                source_info = chunk.get("metadata", {}).get("source_info", f"文档块 {ref_id}")
                context_parts.append(f"[{ref_id}] {content}\n来源: {source_info}")
                ref_id += 1

            # 3.2 表格内容
            for table in assets["tables"]:
                markdown = table.get("markdown", "")[:500]  # 限制长度
                source_info = f"{table.get('source', '')} - 第{table.get('page_number', 0)}页"
                context_parts.append(f"[{ref_id}] [表格数据]\n{markdown}\n来源: {source_info}")
                ref_id += 1

            # 3.3 公式内容
            if assets.get("formulas"):
                for formula in assets["formulas"]:
                    formula_parts = [f"[{ref_id}] [公式]"]
                    if formula.get("number"):
                        formula_parts.append(f"\n公式编号: {formula['number']}")
                    # ✅ 优先使用 LaTeX 代码，如果不存在则使用原始文本
                    if formula.get("latex_code"):
                        formula_parts.append(f"\nLaTeX 代码: {formula['latex_code']}")
                    elif formula.get("raw_text"):
                        formula_parts.append(f"\n原始文本: {formula['raw_text']}")
                    source_info = f"{formula.get('source', '')} - 第{formula.get('page_number', 0)}页"
                    formula_parts.append(f"\n来源: {source_info}")
                    formula_parts.append(f"\n提示: 引用此公式时请使用 LaTeX 语法（用 $ 或 $$ 包裹）重写公式内容")
                    context_parts.append("".join(formula_parts))
                    ref_id += 1

            # 3.4 图片内容（文本描述，不包含base64）
            for img in assets["images"]:
                img_desc_parts = [f"[{ref_id}] [图片内容]"]
                if img.get("ocr_text"):
                    img_desc_parts.append(f"\nOCR文字: {img['ocr_text'][:200]}")
                if img.get("description"):
                    img_desc_parts.append(f"\n描述: {img['description'][:200]}")
                source_info = f"{img.get('source', '')} - 第{img.get('page_number', 0)}页"
                img_desc_parts.append(f"\n来源: {source_info}")
                context_parts.append("".join(img_desc_parts))
                ref_id += 1

            # 构建完整上下文
            pdf_content = "\n\n=== 参考文档内容 ===\n" + "\n\n".join(context_parts)
            pdf_content += "\n\n请在回答时引用相关内容，使用格式如 [1]、[2] 等。\n"

            # 将内容添加到最后一条用户消息中（保持原有逻辑）
            if messages and isinstance(messages[-1], HumanMessage):
                if isinstance(messages[-1].content, str):
                    messages[-1].content = messages[-1].content + pdf_content
                    logger.info(f"已将检索内容添加到用户消息中，总长度: {len(messages[-1].content)}")
                elif isinstance(messages[-1].content, list):
                    messages[-1].content.append({"type": "text", "text": pdf_content})
                    logger.info(f"已将检索内容作为新块添加到用户消息中")
        
        # 记录每条消息的类型
        for i, msg in enumerate(messages):
            if hasattr(msg, 'content'):
                if isinstance(msg.content, str):
                    logger.info(f"消息{i+1}: {type(msg).__name__} - 纯文本，长度: {len(msg.content)}")
                elif isinstance(msg.content, list):
                    logger.info(f"消息{i+1}: {type(msg).__name__} - 多模态，块数: {len(msg.content)}")
                    for j, block in enumerate(msg.content):
                        if isinstance(block, dict):
                            logger.info(f"   块{j+1}: {block.get('type', '未知')}")

        # ============================================
        # 第二步：初始化模型
        # ============================================
        model = get_chat_model(model_name)
        logger.info(f"模型初始化完成")

        # ============================================
        # 第三步：流式生成AI响应
        # ============================================

        full_response = ""
        logger.info(f"开始流式生成...")

        # 发送跨文件检索提示（在 LLM 回复前）
        if cross_file_result_for_remark and cross_file_result_for_remark.resolved_refs:
            # 获取跨文件名称
            cross_file_names = [
                ref.target_doc.filename
                for ref in cross_file_result_for_remark.resolved_refs
            ]

            # 获取原始检索的文件名（从 primary_docs 的 metadata 中提取 source 字段）
            original_file_names = set()
            for doc in cross_file_result_for_remark.primary_docs:
                if hasattr(doc, 'metadata'):
                    source = doc.metadata.get("source")
                elif isinstance(doc, dict):
                    source = doc.get("metadata", {}).get("source")
                else:
                    source = None
                if source:
                    original_file_names.add(source)
            original_file_names = list(original_file_names)

            # 构建消息
            message = f"需要进行跨文件检索，跨文件为{', '.join(cross_file_names)}"
            if original_file_names:
                message += f"。\n当前知识库检索的文件为{original_file_names[0]}"

            hint_data = {
                "type": "cross_file_hint",
                "message": message,
                "files": cross_file_names,
                "original_files": original_file_names,
                "timestamp": datetime.now().isoformat()
            }
            yield f"data: {json.dumps(hint_data, ensure_ascii=False)}\n\n"
            logger.info(f"🔗 发送跨文件检索提示：跨文件={cross_file_names}, 原始文件={original_file_names}")

        chunk_count = 0
        async for chunk in model.astream(messages):
            chunk_count += 1
            logger.debug(f"收到第 {chunk_count} 个chunk")
            if hasattr(chunk, 'content') and chunk.content:
                content = chunk.content

                # ✅ 新增：处理多模态模型返回的列表格式（如Qwen）
                if isinstance(content, list):
                    # 从列表中提取所有文本部分
                    text_parts = []
                    for item in content:
                        if isinstance(item, dict):
                            # 优先提取 text 字段
                            if "text" in item:
                                text_parts.append(item["text"])
                            elif "content" in item:
                                text_parts.append(item["content"])
                        elif isinstance(item, str):
                            text_parts.append(item)
                    content = "".join(text_parts)
                    logger.debug(f"chunk.content 是列表，已转换为字符串，长度: {len(content)}")
                elif not isinstance(content, str):
                    # 防守性编程：转换其他类型为字符串
                    content = str(content)
                    logger.debug(f"chunk.content 类型为 {type(content)}，已转换为字符串")

                # ✅ 现在content一定是字符串
                full_response += content
                
                # 直接发送每个chunk的内容，避免重复
                ##  发送增量内容（SSE格式）
                data = {
                    "type": "content_delta",
                    "content": content,
                    "timestamp": datetime.now().isoformat()
                }
                yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"

        # ============================================
        # 第四步：提取引用信息
        # ============================================
        # 调试日志：记录数据源信息
        logger.info(f"准备提取引用 - use_retrieval: {use_retrieval}, retrieved_chunks数量: {len(retrieved_chunks)}, pdf_chunks数量: {len(pdf_chunks) if pdf_chunks else 0}")
        logger.debug(f"AI完整回复长度: {len(full_response)} 字符")

        # 使用 retrieved_chunks（检索到的文档块）而非 pdf_chunks（前端传来的旧参数）
        # model已经被提示要给出相关的参考文献，该函数是针对其寻找相关的引用来源
        references = extract_references_from_content(
            content=full_response,
            pdf_chunks=retrieved_chunks,
            kb_id=knowledge_base,
            asset_manager=MultimodalAssetManager(base_dir=settings.vector_store_dir),
            vector_store_manager=vector_store_manager  # ✅ 新增：传入向量存储管理器
        ) if retrieved_chunks else []
        logger.info(f"提取到 {len(references)} 个引用（来源：{'知识库检索' if use_retrieval else 'PDF块'}），其中包含图片的引用数: {sum(1 for r in references if r.get('images'))}")

        # 详细记录引用信息
        if not references:
            logger.warning("⚠️ 未提取到任何引用，可能原因：1) AI未生成引用标记 2) retrieved_chunks为空 3) 引用编号超出范围")

        # ============================================
        # 第五步：智能去重图片引用
        # ============================================
        # 收集所有图片及其关联的引用ID，使用双重去重策略
        unique_images = {}  # {image_key: image_data}
        image_to_references = {}  # {image_key: [ref_ids]}

        for ref in references:
            if ref.get("images") and len(ref["images"]) > 0:
                for img in ref["images"]:
                    # 第一层去重：按 (page_number, image_index) 组合
                    page_num = img.get("page_number")
                    img_idx = img.get("image_index", 0)
                    position_key = f"page_{page_num}_img_{img_idx}"

                    # 第二层去重：计算图片内容的哈希值（智能去重）
                    base64_data = img.get("base64_data", "")
                    content_hash = hashlib.md5(base64_data.encode()).hexdigest()[:12]

                    # 优先使用位置键，如果位置键已存在且内容不同，则使用内容哈希
                    if position_key in unique_images:
                        existing_hash = unique_images[position_key].get("content_hash")
                        if existing_hash != content_hash:
                            # 同一位置但内容不同，使用内容哈希作为备用键
                            image_key = f"hash_{content_hash}"
                        else:
                            # 同一位置且内容相同，跳过
                            image_key = position_key
                    else:
                        image_key = position_key

                    # 检查是否已存在（基于内容哈希的最终去重）
                    is_duplicate = False
                    if image_key not in unique_images:
                        # 检查是否有相同内容哈希的其他图片
                        for existing_key, existing_img in unique_images.items():
                            if existing_img.get("content_hash") == content_hash:
                                # 内容完全相同，使用已存在的键
                                image_key = existing_key
                                is_duplicate = True
                                break
                    else:
                        is_duplicate = True

                    # 首次遇到此图片，保存图片数据
                    if not is_duplicate:
                        unique_images[image_key] = {
                            "image_id": image_key,
                            "page_number": page_num,
                            "image_index": img_idx,
                            "base64_data": base64_data,
                            "width": img.get("width"),
                            "height": img.get("height"),
                            "image_type": img.get("image_type"),
                            "source_info": ref.get("source_info"),
                            "content_hash": content_hash
                        }
                        image_to_references[image_key] = []

                    # 记录此图片被哪个引用使用（避免重复记录）
                    if ref["id"] not in image_to_references.get(image_key, []):
                        if image_key not in image_to_references:
                            image_to_references[image_key] = []
                        image_to_references[image_key].append(ref["id"])

        # 发送去重后的图片引用
        logger.info(f"去重前图片总数: {sum(len(ref.get('images', [])) for ref in references)}, 去重后: {len(unique_images)}")

        for image_key, img_data in unique_images.items():
            ref_ids = image_to_references.get(image_key, [])
            image_ref_data = {
                "type": "image_reference",
                "image_id": img_data["image_id"],
                "referenced_by": ref_ids,  # 新增：此图片被哪些引用关联
                "page_number": img_data["page_number"],
                "image_index": img_data["image_index"],
                "base64_data": img_data["base64_data"],
                "width": img_data["width"],
                "height": img_data["height"],
                "image_type": img_data["image_type"],
                "source_info": img_data["source_info"],
                "timestamp": datetime.now().isoformat()
            }
            yield f"data: {json.dumps(image_ref_data, ensure_ascii=False)}\n\n"
            logger.info(f"发送去重图片: {image_key}, 关联引用: {ref_ids}, 第{img_data['page_number']}页")

        # ============================================
        # 收集已发送的图片 ID（用于跨文件备注去重）
        # ============================================
        sent_image_ids = set()
        # 从 unique_images 收集已去重发送的图片 ID
        for image_key, img_data in unique_images.items():
            img_id = img_data.get("image_id")
            if img_id:
                sent_image_ids.add(img_id)
        # 从 references 中收集所有图片 ID（包括未去重的）
        for ref in references:
            if ref.get("images"):
                for img in ref["images"]:
                    img_id = img.get("image_id") or img.get("id")
                    if img_id:
                        sent_image_ids.add(img_id)
        if sent_image_ids:
            logger.debug(f"[跨文件备注去重] 已发送的图片 ID 数量: {len(sent_image_ids)}")

        # 发送跨文件引用备注
        if cross_file_result_for_remark and cross_file_result_for_remark.resolved_refs:
            remark_data = build_cross_file_remark(
                cross_file_result_for_remark,
                knowledge_base=knowledge_base,
                vsm=vector_store_manager,
                exclude_image_ids=sent_image_ids  # 排除已在引用溯源中发送的图片
            )
            yield f"data: {json.dumps(remark_data, ensure_ascii=False)}\n\n"
            logger.info(f"📝 发送跨文件引用备注：{len(remark_data['remarks'])} 条")

        # 发送完成信号
        final_data = {
            "type": "message_complete",
            "full_content": full_response,
            "timestamp": datetime.now().isoformat(),
            "references": references
        }
        yield f"data: {json.dumps(final_data, ensure_ascii=False)}\n\n"
        
    except Exception as e:
        logger.error(f"流式响应生成失败: {e}")
        error_data = {
            "type": "error",
            "error": str(e),
            "timestamp": datetime.now().isoformat()
        }
        yield f"data: {json.dumps(error_data, ensure_ascii=False)}\n\n"

@app.get("/")
async def root():
    """健康检查接口"""
    return {
        "message": "多模态 RAG 工作台 API",
        "version": "1.0.0",
        "status": "running",
        "langchain_version": "1.0.0"
    }

@app.post("/api/chat/stream")
async def chat_stream(request: MessageRequest):
    """流式聊天接口（支持多模态）"""
    try:
        # 记录请求信息
        has_images = any(block.type == "image" for block in request.content_blocks)
        content_preview = request.content[:100] if request.content else "多模态消息"
        logger.info(f"收到聊天请求: {content_preview}... (包含图片: {has_images})")
        
        # PDF chunks接收情况
        logger.info(f"接收到的PDF chunks数量: {len(request.pdf_chunks) if request.pdf_chunks else 0}")
        if request.pdf_chunks:
            logger.info(f"PDF chunks预览: {str(request.pdf_chunks[:2])[:200]}...")
        else:
            logger.info(f"PDF chunks为空或None: {request.pdf_chunks}")
        
        # 转换消息历史
        messages = convert_history_to_messages(request.history)
        
        # 添加当前用户消息（支持多模态）
        current_message = create_multimodal_message(request)
        messages.append(current_message)

        # 记录将要使用的模型（便于调试）
        logger.info(f"📝 准备使用模型: {request.model}")

        # 返回流式响应
        return StreamingResponse(
            generate_streaming_response(
                messages,
                request.model,
                request.pdf_chunks,  # 保留（向后兼容）
                knowledge_base=request.knowledge_base,  # 新增
                use_retrieval=True  # 启用检索
            ),
            media_type="text/plain",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "Content-Type": "text/event-stream",
            }
        )
        
    except Exception as e:
        logger.error(f"聊天请求处理失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/chat")
async def chat_sync(request: MessageRequest):
    """同步聊天接口（支持多模态）"""
    try:
        # 记录请求信息
        has_images = any(block.type == "image" for block in request.content_blocks)
        content_preview = request.content[:100] if request.content else "多模态消息"
        logger.info(f"收到同步聊天请求: {content_preview}... (包含图片: {has_images})")
        
        # 转换消息历史
        messages = convert_history_to_messages(request.history)
        
        # 添加当前用户消息（支持多模态）
        current_message = create_multimodal_message(request)
        messages.append(current_message)
        
        # 获取模型响应
        model = get_chat_model(request.model)
        response = await model.ainvoke(messages)
        
        return MessageResponse(
            content=response.content,
            role="assistant",
            timestamp=datetime.now().isoformat(),
            references=[]
        )
        
    except Exception as e:
        logger.error(f"同步聊天请求处理失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/models")
async def get_models():
    """获取可用模型列表"""
    models = []

    # Qwen 系列模型（通义千问）
    if settings.dashscope_api_key:
        models.extend([
            {
                "id": "qwen3-vl-plus",
                "name": "Qwen3-VL-Plus",
                "description": "通义千问视觉增强模型（支持图片+文本）",
                "provider": "Qwen",
                "capabilities": ["text", "image"]
            },
            {
                "id": "qwen-plus",
                "name": "Qwen-Plus",
                "description": "通义千问增强版（纯文本）",
                "provider": "Qwen",
                "capabilities": ["text"]
            }
        ])

    # GPT 系列模型（OpenAI）
    if settings.openai_api_key:
        models.extend([
            {
                "id": "gpt-4o",
                "name": "GPT-4O",
                "description": "OpenAI 最新的 GPT-4 优化版本",
                "provider": "OpenAI",
                "capabilities": ["text", "image"]
            },
            {
                "id": "gpt-4o-mini",
                "name": "GPT-4O Mini",
                "description": "轻量级 GPT-4 版本",
                "provider": "OpenAI",
                "capabilities": ["text", "image"]
            }
        ])

    # 如果没有配置任何 API 密钥，返回提示信息
    if not models:
        return {
            "models": [],
            "message": "请在 .env 文件中配置 OPENAI_API_KEY 或 DASHSCOPE_API_KEY"
        }

    return {"models": models}

@app.get("/api/knowledge-bases")
async def get_knowledge_bases():
    """获取所有知识库列表"""
    try:
        if vector_store_manager:
            kb_list = vector_store_manager.list_knowledge_bases()
            return {"knowledge_bases": kb_list}
        else:
            # 降级到 mock 数据
            return {
                "knowledge_bases": [
                    {
                        "kb_id": "default",
                        "kb_name": "默认知识库",
                        "description": "通用知识库",
                        "document_count": 0
                    }
                ]
            }
    except Exception as e:
        logger.error(f"获取知识库列表失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/knowledge-base/create")
async def create_knowledge_base(request: KnowledgeBaseCreate):
    """创建新知识库"""
    try:
        if not vector_store_manager:
            raise HTTPException(status_code=500, detail="向量存储管理器未初始化")

        kb_dir = Path(settings.vector_store_dir) / request.kb_id

        # 检查是否已存在
        if kb_dir.exists():
            raise HTTPException(status_code=400, detail="知识库已存在")

        # 创建目录和元数据文件
        kb_dir.mkdir(parents=True, exist_ok=True)
        metadata = {
            "kb_id": request.kb_id,
            "kb_name": request.kb_name,
            "description": request.description,
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
            "document_count": 0,
            "total_chunks": 0,
            "documents": []
        }

        metadata_file = kb_dir / "metadata.json"
        with open(metadata_file, 'w', encoding='utf-8') as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)

        # ✅ 预初始化 Chroma 向量存储，避免首次上传时的并发冲突
        try:
            vector_store_manager.get_vector_store(request.kb_id)
            logger.info(f"✅ Chroma 向量存储已预初始化: {request.kb_id}")
        except Exception as e:
            logger.warning(f"⚠️  Chroma 预初始化失败（但不影响知识库创建）: {e}")

        logger.info(f"✅ 知识库已创建: {request.kb_id}")
        return {"success": True, "kb_id": request.kb_id, "message": "知识库创建成功"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"创建知识库失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/knowledge-base/{kb_id}")
async def delete_knowledge_base(kb_id: str):
    """删除知识库"""
    try:
        if not vector_store_manager:
            raise HTTPException(status_code=500, detail="向量存储管理器未初始化")

        success = vector_store_manager.delete_knowledge_base(kb_id)

        if success:
            return {"success": True, "message": f"知识库 {kb_id} 已删除"}
        else:
            raise HTTPException(status_code=404, detail="知识库不存在")

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"删除知识库失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/knowledge-base/{kb_id}/upload")
async def upload_document_to_kb(kb_id: str, file_data: Dict[str, Any]):
    """
    同步上传文档到知识库（仅推荐用于<1MB的小PDF）

    注意：大文件请使用异步上传接口 /api/knowledge-base/{kb_id}/upload/async

    流程：
    1. 接收 PDF 文件
    2. 调用 PDF 处理器解析
    3. 向量化并存储到 Chroma
    4. 更新知识库元数据
    """
    try:
        if not vector_store_manager:
            raise HTTPException(status_code=500, detail="向量存储管理器未初始化")

        content = file_data.get("content", "")
        filename = file_data.get("filename", "document.pdf")

        if not content:
            raise HTTPException(status_code=400, detail="缺少 PDF 内容")

        # 解码 PDF 数据
        import base64
        try:
            pdf_bytes = base64.b64decode(content.split(',')[-1])
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"PDF 数据解码失败: {str(e)}")

        # 大文件检测：引导使用异步API
        file_size_mb = len(pdf_bytes) / (1024 * 1024)
        if file_size_mb > 1.0:
            logger.warning(f"⚠️ 大文件上传警告: {filename} ({file_size_mb:.2f} MB) > 1MB，建议使用异步API")
            return {
                "success": False,
                "message": f"文件过大（{file_size_mb:.2f} MB > 1MB），请使用异步上传接口",
                "recommend_endpoint": f"/api/knowledge-base/{kb_id}/upload/async",
                "file_size_mb": round(file_size_mb, 2),
                "file_size_bytes": len(pdf_bytes)
            }

        logger.info(f"开始处理并索引 PDF 到知识库 {kb_id}: {filename} ({file_size_mb:.2f} MB)")

        # 步骤1：生成文档 ID 和文件哈希（提前生成，用于 chunk_id）
        doc_id = f"doc_{int(datetime.now().timestamp() * 1000)}"
        file_hash = hashlib.md5(pdf_bytes).hexdigest()
        logger.info(f"生成 doc_id: {doc_id}")

        # 步骤2：使用 PDF 处理器解析
        chunks = []
        chunk_to_images = {}  # ✅ 文本块与图片的关联关系
        chunk_to_tables = {}  # ✅ 新增：文本块与表格的关联关系
        chunk_to_formulas = {}  # ✅ 新增：文本块与公式的关联关系
        async for chunk in pdf_processor.process_pdf_stream(pdf_bytes, filename, kb_id, doc_id):
            if chunk.get("type") == "result":
                chunks = chunk.get("chunks", [])
                chunk_to_images = chunk.get("chunk_to_images", {})  # ✅ 提取关联关系
                chunk_to_tables = chunk.get("chunk_to_tables", {})  # ✅ 新增：提取表格关联关系
                chunk_to_formulas = chunk.get("chunk_to_formulas", {})  # ✅ 新增：提取公式关联关系
                break
            elif chunk.get("type") == "error":
                raise HTTPException(status_code=500, detail=chunk.get("error"))

        if not chunks:
            raise HTTPException(status_code=500, detail="PDF 处理失败，未生成文档块")

        logger.info(
            f"PDF 处理完成，共 {len(chunks)} 个文档块，"
            f"{len(chunk_to_images)} 个文本-图片关联，"
            f"{len(chunk_to_tables)} 个文本-表格关联，"
            f"{len(chunk_to_formulas)} 个文本-公式关联"
        )

        # 步骤3：向量化并存储
        doc_ids = vector_store_manager.add_documents(
            kb_id=kb_id,
            chunks=chunks,
            metadata_override={
                "doc_id": doc_id,
                "filename": filename,
                "file_hash": file_hash
            }
        )

        logger.info(f"✅ 文档已索引到知识库 {kb_id}: {doc_id}, 向量数={len(doc_ids)}")

        # ✅ 步骤4：保存文档块与图片的关联关系
        if chunk_to_images:
            vector_store_manager.save_chunk_relations(
                kb_id=kb_id,
                chunk_to_images=chunk_to_images,
                doc_id=doc_id
            )
            logger.info(f"💾 已保存 {len(chunk_to_images)} 个文本块的图片关联")

        # ✅ 步骤5：保存文档块与表格/公式的关联关系（新增）
        if chunk_to_tables or chunk_to_formulas:
            vector_store_manager.save_table_formula_relations(
                kb_id=kb_id,
                chunk_to_tables=chunk_to_tables,
                chunk_to_formulas=chunk_to_formulas,
                doc_id=doc_id
            )
            logger.info(
                f"💾 已保存表格和公式关联关系：{len(chunk_to_tables)} 个表格关联，"
                f"{len(chunk_to_formulas)} 个公式关联"
            )

        # ✅ 步骤6：导出文本块到txt文件（新增）
        try:
            # 筛选出文本类型的块
            text_chunks = [
                chunk for chunk in chunks
                if chunk.get("metadata", {}).get("type") == "text"
            ]
            if text_chunks:
                export_path = pdf_processor.export_text_chunks_to_file(
                    kb_id=kb_id,
                    text_chunks=text_chunks
                )
                logger.info(f"📝 文本块已导出到文件: {export_path}")
            else:
                logger.info("⚠️ 没有文本块需要导出")
        except Exception as e:
            logger.warning(f"⚠️ 导出文本块失败: {str(e)}")

        return {
            "success": True,
            "doc_id": doc_id,
            "filename": filename,
            "chunk_count": len(chunks),
            "kb_id": kb_id,
            "chunk_relations_count": len(chunk_to_images),  # 图片关联数量
            "table_relations_count": len(chunk_to_tables),  # ✅ 新增：表格关联数量
            "formula_relations_count": len(chunk_to_formulas)  # ✅ 新增：公式关联数量
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"文档上传失败: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/knowledge-base/{kb_id}/upload/async")
async def upload_document_async(kb_id: str, file_data: Dict[str, Any]):
    """
    异步上传文档（推荐用于>1MB的PDF）

    流程：
    1. 立即返回task_id
    2. 后台处理文档
    3. 前端通过SSE或轮询获取进度

    参数:
        kb_id: 知识库ID
        file_data: {content: base64编码的PDF, filename: 文件名}

    返回:
        {task_id, status, message, queue_position}
    """
    try:
        if not task_manager:
            raise HTTPException(status_code=500, detail="任务管理器未初始化")

        content = file_data.get("content", "")
        filename = file_data.get("filename", "document.pdf")

        if not content:
            raise HTTPException(status_code=400, detail="缺少PDF内容")

        # 解码PDF数据
        import base64
        try:
            pdf_bytes = base64.b64decode(content.split(',')[-1])
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"PDF数据解码失败: {str(e)}")

        # 创建任务并入队
        task_id = await task_manager.create_task(kb_id, filename, pdf_bytes)

        logger.info(f"📥 异步上传任务已创建: {task_id}, 文件: {filename}, 大小: {len(pdf_bytes)/1024:.1f} KB")

        return {
            "success": True,
            "task_id": task_id,
            "status": "pending",
            "message": "任务已创建，正在后台处理",
            "queue_position": task_manager.get_queue_size()
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"异步上传失败: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/tasks/{task_id}")
async def get_task_status(task_id: str):
    """
    查询任务状态（轮询方式）

    参数:
        task_id: 任务唯一ID

    返回:
        任务详细状态信息
    """
    if not task_manager:
        raise HTTPException(status_code=500, detail="任务管理器未初始化")

    task = task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    return {
        "task_id": task.task_id,
        "kb_id": task.kb_id,
        "filename": task.filename,
        "status": task.status.value,
        "progress": task.progress,
        "current_step": task.current_step,
        "result": task.result,
        "error": task.error,
        "created_at": task.created_at.isoformat(),
        "updated_at": task.updated_at.isoformat(),
        "retry_count": task.retry_count
    }

@app.get("/api/tasks/{task_id}/stream")
async def stream_task_progress(task_id: str):
    """
    Server-Sent Events 实时推送任务进度

    前端订阅后将持续接收更新，直到任务完成/失败

    参数:
        task_id: 任务唯一ID

    返回:
        SSE事件流
    """
    if not task_manager:
        raise HTTPException(status_code=500, detail="任务管理器未初始化")

    task = task_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    async def generate_events():
        """生成SSE事件（带心跳）"""
        from task_manager import TaskStatus

        last_progress = -1
        last_status = None
        heartbeat_counter = 0  # 心跳计数器

        while True:
            # 获取最新任务状态
            task = task_manager.get_task(task_id)

            if not task:
                # 任务被删除
                yield f"data: {json.dumps({'type': 'error', 'error': '任务已被删除'})}\n\n"
                break

            # 进度有更新时推送
            if task.progress != last_progress or task.status != last_status:
                event_data = {
                    "type": "progress",
                    "progress": task.progress,
                    "step": task.current_step,
                    "status": task.status.value
                }
                yield f"data: {json.dumps(event_data, ensure_ascii=False)}\n\n"

                last_progress = task.progress
                last_status = task.status
                heartbeat_counter = 0  # 重置心跳计数
            else:
                # 无进度更新时，每15秒发送一次心跳
                heartbeat_counter += 1
                if heartbeat_counter >= 15:  # 15秒 = 15次循环
                    # SSE注释格式（客户端会忽略，仅用于保持连接活跃）
                    yield ": heartbeat\n\n"
                    heartbeat_counter = 0

            # 任务完成
            if task.status == TaskStatus.COMPLETED:
                event_data = {
                    "type": "completed",
                    "result": task.result
                }
                yield f"data: {json.dumps(event_data, ensure_ascii=False)}\n\n"
                logger.info(f"✅ SSE流已完成: {task_id}")
                break

            # 任务失败
            if task.status == TaskStatus.FAILED:
                event_data = {
                    "type": "error",
                    "error": task.error or "处理失败"
                }
                yield f"data: {json.dumps(event_data, ensure_ascii=False)}\n\n"
                logger.error(f"❌ SSE流报告失败: {task_id}")
                break

            # 每秒检查一次
            await asyncio.sleep(1)

    return StreamingResponse(
        generate_events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )

@app.get("/api/knowledge-base/{kb_id}/documents")
async def list_documents(kb_id: str):
    """列出知识库中的所有文档"""
    try:
        kb_dir = Path(settings.vector_store_dir) / kb_id
        metadata_file = kb_dir / "metadata.json"

        if not metadata_file.exists():
            raise HTTPException(status_code=404, detail="知识库不存在")

        with open(metadata_file, 'r', encoding='utf-8') as f:
            metadata = json.load(f)

        return {"documents": metadata.get("documents", [])}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"获取文档列表失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/knowledge-base/{kb_id}/document/{doc_id}")
async def delete_document(kb_id: str, doc_id: str):
    """删除知识库中的文档"""
    try:
        if not vector_store_manager:
            raise HTTPException(status_code=500, detail="向量存储管理器未初始化")

        success = vector_store_manager.delete_document(kb_id, doc_id)

        if success:
            # 同时更新元数据文件
            kb_dir = Path(settings.vector_store_dir) / kb_id
            metadata_file = kb_dir / "metadata.json"

            if metadata_file.exists():
                with open(metadata_file, 'r', encoding='utf-8') as f:
                    metadata = json.load(f)

                # 移除文档记录
                metadata["documents"] = [
                    doc for doc in metadata.get("documents", [])
                    if doc.get("doc_id") != doc_id
                ]
                metadata["document_count"] = len(metadata["documents"])
                metadata["updated_at"] = datetime.now().isoformat()

                with open(metadata_file, 'w', encoding='utf-8') as f:
                    json.dump(metadata, f, ensure_ascii=False, indent=2)

            return {"success": True, "message": f"文档 {doc_id} 已删除"}
        else:
            raise HTTPException(status_code=404, detail="文档不存在")

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"删除文档失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/knowledge-base/{kb_id}/vectors/preview")
async def preview_kb_vectors(kb_id: str, limit: int = 10):
    """
    预览知识库中的向量化文档块（用于调试）

    参数:
        kb_id: 知识库ID
        limit: 返回数量（默认10，最大50）

    返回:
        {
            "kb_id": "知识库ID",
            "kb_name": "知识库名称",
            "total_chunks": 文档块总数,
            "preview_chunks": [...]
        }
    """
    try:
        # 新增：诊断日志
        logger.info(f"[向量预览] 收到请求: kb_id={kb_id}, limit={limit}")
        logger.info(f"[向量预览] vector_store_manager初始化状态: {vector_store_manager is not None}")

        if not vector_store_manager:
            logger.error("[向量预览] 向量存储管理器未初始化")
            raise HTTPException(status_code=500, detail="向量存储管理器未初始化")

        # 限制查询数量
        limit = min(limit, 50)

        # 新增：获取向量存储前的日志
        logger.info(f"[向量预览] 尝试获取向量存储: {kb_id}")
        try:
            vector_store = vector_store_manager.get_vector_store(kb_id)
            logger.info(f"[向量预览] 向量存储获取成功")
        except Exception as get_vs_error:
            logger.error(f"[向量预览] 获取向量存储失败: {get_vs_error}")
            raise HTTPException(status_code=500, detail=f"获取向量存储失败: {str(get_vs_error)}")

        # 获取知识库元数据
        kb_dir = Path(settings.vector_store_dir) / kb_id
        metadata_file = kb_dir / "metadata.json"

        kb_name = kb_id
        if metadata_file.exists():
            with open(metadata_file, 'r', encoding='utf-8') as f:
                kb_metadata = json.load(f)
                kb_name = kb_metadata.get("kb_name", kb_id)

        # 获取集合中的文档（Chroma API）
        collection = vector_store._collection
        result = collection.get(
            limit=limit,
            include=["documents", "metadatas", "embeddings"]
        )

        # 构建预览数据
        preview_chunks = []
        for i in range(len(result['ids'])):
            chunk_data = {
                "chunk_id": result['ids'][i],
                "content": result['documents'][i][:200] + "..." if len(result['documents'][i]) > 200 else result['documents'][i],
                "content_length": len(result['documents'][i]),
                "metadata": result['metadatas'][i] if result.get('metadatas') else {},
                "vector_preview": result['embeddings'][i][:5] if result.get('embeddings') else None,  # 前5维
                "vector_dimension": len(result['embeddings'][i]) if result.get('embeddings') else 0
            }
            preview_chunks.append(chunk_data)

        # 获取集合总数
        total_count = collection.count()

        return {
            "success": True,
            "kb_id": kb_id,
            "kb_name": kb_name,
            "total_chunks": total_count,
            "preview_count": len(preview_chunks),
            "embedding_model": settings.embedding_model,
            "preview_chunks": preview_chunks
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[向量预览] 获取向量预览失败 (详细): {type(e).__name__}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"获取向量预览失败: {str(e)}")

@app.post("/api/pdf/process")
async def process_pdf_stream(file_data: Dict[str, Any]):
    """
    流式处理PDF文档
    """
    try:
        # 提取请求数据
        content = file_data.get("content", "")  # base64编码的PDF内容
        filename = file_data.get("filename", "document.pdf")
        kb_id = file_data.get("kb_id", "temp")  # 新增：获取kb_id，用于临时存储资产
        
        if not content:
            raise HTTPException(status_code=400, detail="缺少PDF内容")
        
        # 解码base64数据
        import base64
        try:
            pdf_bytes = base64.b64decode(content.split(',')[-1])  # 去除data:application/pdf;base64,前缀
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"PDF数据解码失败: {str(e)}")
        
        logger.info(f"开始处理PDF: {filename}, 大小: {len(pdf_bytes)} bytes")

        # 生成 doc_id（用于 chunk_id 一致性）
        doc_id = f"doc_{int(datetime.now().timestamp() * 1000)}"
        logger.info(f"生成 doc_id: {doc_id}")

        # 定义流式响应生成器
        async def generate_pdf_stream():
            try:
                async for chunk in pdf_processor.process_pdf_stream(pdf_bytes, filename, kb_id, doc_id):
                    chunk_data = json.dumps(chunk, ensure_ascii=False)
                    yield f"data: {chunk_data}\n\n"
                    
                    # 如果是错误，立即结束
                    if chunk.get("type") == "error":
                        break
                        
            except Exception as e:
                logger.error(f"PDF流式处理失败: {str(e)}")
                error_chunk = json.dumps({
                    "type": "error",
                    "error": f"处理过程中出错: {str(e)}"
                }, ensure_ascii=False)
                yield f"data: {error_chunk}\n\n"
            
            yield "data: [DONE]\n\n"
        
        return StreamingResponse(
            generate_pdf_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "Access-Control-Allow-Origin": "*",
            }
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"PDF处理端点出错: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/pdf/pages")
async def extract_pdf_pages(file_data: Dict[str, Any]):
    """
    提取PDF页面为图像（用于多模态处理）
    """
    try:
        content = file_data.get("content", "")
        max_pages = file_data.get("max_pages", 3)
        
        if not content:
            raise HTTPException(status_code=400, detail="缺少PDF内容")
        
        # 解码PDF数据
        import base64
        try:
            pdf_bytes = base64.b64decode(content.split(',')[-1])
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"PDF数据解码失败: {str(e)}")
        
        logger.info(f"提取PDF页面图像，最多 {max_pages} 页")
        
        # 提取页面图像
        page_images = await pdf_processor.extract_pdf_pages_as_images(pdf_bytes, max_pages)
        
        return {
            "success": True,
            "total_pages": len(page_images),
            "images": page_images
        }
        
    except Exception as e:
        logger.error(f"PDF页面提取失败: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

# ================================
# 音频处理端点
# ================================

@app.post("/api/audio/process")
async def process_audio(file: UploadFile = File(...)):
    """处理音频文件，进行语音转文字"""
    
    if not audio_processor:
        raise HTTPException(status_code=500, detail="音频处理器未初始化，请检查依赖")
    
    try:
        logger.info(f"🎙️ 开始处理音频: {file.filename}")
        
        # 检查文件类型
        allowed_types = {
            'audio/mpeg', 'audio/mp3', 'audio/wav', 'audio/flac', 'audio/m4a', 'audio/ogg',
            'video/mp4', 'video/avi', 'video/mov', 'video/mkv', 'video/webm'
        }
        
        if file.content_type not in allowed_types:
            raise HTTPException(status_code=400, detail=f"不支持的文件类型: {file.content_type}")
        
        # 创建临时文件
        with tempfile.NamedTemporaryFile(delete=False, suffix=Path(file.filename).suffix) as temp_file:
            content = await file.read()
            temp_file.write(content)
            temp_file_path = temp_file.name
        
        try:
            # 处理音频
            result = audio_processor.process_audio_file(temp_file_path, file.filename)
            
            logger.info(f"音频处理成功: {file.filename}")
            return {
                "success": True,
                "filename": result["filename"],
                "transcription": result["transcription"],
                "duration": result["duration"],
                "format": result["format"]
            }
        
        finally:
            # 清理临时文件
            if os.path.exists(temp_file_path):
                os.unlink(temp_file_path)
        
    except Exception as e:
        logger.error(f"音频处理失败: {e}")
        raise HTTPException(status_code=500, detail=f"音频处理失败: {str(e)}")

if __name__ == "__main__":
    import uvicorn  ### 异步请求库
    uvicorn.run(
        app, 
        host=settings.host, 
        port=settings.port,
        log_level=settings.log_level.lower()
    ) 