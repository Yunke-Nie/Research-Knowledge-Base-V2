# main.py 详细解读

> FastAPI 多模态 RAG 工作台后端 - 完整代码分析

---

## 📑 目录

- [导入依赖部分](#-导入依赖部分-第1-28行)
- [应用初始化](#-应用初始化-第30-49行)
- [数据模型定义](#-数据模型定义-第51-72行)
- [流式回调处理器](#-流式回调处理器-第74-82行)
- [处理器初始化](#-处理器初始化-第84-94行)
- [引用提取函数](#-引用提取函数-第97-127行)
- [模型初始化函数](#-模型初始化函数-第130-148行)
- [消息转换函数](#-消息转换函数-第150-231行)
- [创建多模态消息](#-创建多模态消息函数-第233-300行)
- [流式响应生成器](#-流式响应生成器-第302-406行)
- [API端点](#-api端点)
- [应用启动](#-应用启动-第672-679行)
- [核心特性总结](#-核心特性总结)

---

## 📦 导入依赖部分 (第1-28行)

### 标准库导入
```python
import os, json, asyncio, tempfile, re
from typing import List, Dict, Any, AsyncGenerator
from datetime import datetime
from pathlib import Path
```

**功能说明**:
- `os` - 文件系统操作
- `json` - JSON数据处理
- `asyncio` - 异步编程支持
- `tempfile` - 临时文件管理（音频处理）
- `re` - 正则表达式（引用提取）
- `typing` - 类型注解
- `datetime` - 时间戳生成
- `pathlib` - 路径操作

### FastAPI框架
```python
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
```

**核心组件**:
- `FastAPI` - Web框架核心类
- `HTTPException` - HTTP异常处理
- `UploadFile`, `File` - 文件上传处理
- `CORSMiddleware` - 跨域资源共享中间件
- `StreamingResponse` - 流式响应（用于SSE）

### Pydantic与环境变量
```python
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from loguru import logger
```

**工具说明**:
- `pydantic` - 数据验证和设置管理
- `dotenv` - 环境变量加载（.env文件）
- `loguru` - 高级日志记录库

### LangChain 1.0 核心组件
```python
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, BaseMessage
from langchain_core.callbacks import AsyncCallbackHandler
```

**LangChain组件**:
- `ChatOpenAI` - OpenAI聊天模型封装
- `HumanMessage` - 用户消息（支持多模态content）
- `AIMessage` - AI助手消息
- `SystemMessage` - 系统提示词消息
- `BaseMessage` - 消息基类
- `AsyncCallbackHandler` - 异步回调处理器

### 本地模块
```python
from env_config import setup_environment
from config import settings
from pdf_processor import PDFProcessor
```

**本地依赖**:
- `env_config.setup_environment()` - 设置环境变量（TESSDATA_PREFIX等）
- `config.settings` - 应用配置对象
- `PDFProcessor` - PDF文档处理器

---

## 🔧 应用初始化 (第30-49行)

### 环境设置
```python
setup_environment()  # 必须在应用启动前设置环境变量（TESSDATA_PREFIX等）
load_dotenv(override=True)  # 加载.env文件，override=True确保覆盖现有环境变量
```

**重要顺序**:

1. `setup_environment()` - 设置系统环境变量
2. `load_dotenv(override=True)` - 加载API密钥等配置

### 日志配置
```python
logger.add(settings.log_file, rotation="500 MB", level=settings.log_level)
```

**配置说明**:
- `rotation="500 MB"` - 日志文件自动轮转，达到500MB时创建新文件
- `level=settings.log_level` - 从配置读取日志级别（INFO/DEBUG/WARNING等）

### FastAPI应用实例
```python
app = FastAPI(
    title="多模态 RAG 工作台 API",
    description="基于 LangChain 1.0 的智能对话 API",
    version="1.0.0"
)
```

**效果**: 自动生成OpenAPI文档（访问 `/docs`）

### CORS配置
```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,  # 允许的前端来源（如 http://localhost:5173）
    allow_credentials=True,                   # 允许携带凭证（cookies）
    allow_methods=["*"],                      # 允许所有HTTP方法（GET/POST/PUT/DELETE等）
    allow_headers=["*"],                      # 允许所有请求头
)
```

**安全提示**: 生产环境应明确指定 `allow_origins`，避免使用 `["*"]`

---

## 📋 数据模型定义 (第51-72行)

### ContentBlock - 多模态内容块
```python
class ContentBlock(BaseModel):
    type: str = Field(..., description="内容类型: text, image, audio")
    content: str = Field(..., description="内容数据")
    thumbnail: str = Field(default="", description="缩略图（可选）")
    transcription: str = Field(default="", description="音频转写文本（音频类型专用）")
```

**支持的类型**:
- `text` - 纯文本内容
- `image` - 图片（Base64编码，格式：`data:image/png;base64,...`）
- `audio` - 音频（需要提供 `transcription` 字段）
- `pdf` - PDF文档标识

### MessageRequest - 聊天请求模型
```python
class MessageRequest(BaseModel):
    content: str = Field(default="", description="纯文本内容（兼容旧版）")
    content_blocks: List[ContentBlock] = Field(default=[], description="多模态内容块")
    pdf_chunks: List[Dict[str, Any]] = Field(default=[], description="PDF文档块信息，用于引用溯源")
    history: List[Dict[str, Any]] = Field(default=[], description="对话历史")
    model: str = Field(default="gpt-4o", description="使用的模型")
    knowledge_base: str = Field(default="default", description="知识库名称")
```

**字段说明**:
- `content` - 兼容旧版纯文本接口
- `content_blocks` - 新版多模态内容（文本+图片+音频混合）
- `pdf_chunks` - PDF检索结果，用于生成引用
- `history` - 完整对话历史（包含多模态消息）
- `model` - 模型选择（gpt-4o/gpt-4o-mini等）
- `knowledge_base` - 知识库标识（当前未使用）

### MessageResponse - 聊天响应模型
```python
class MessageResponse(BaseModel):
    content: str                          # AI回复内容
    role: str                             # 角色（固定为 "assistant"）
    timestamp: str                        # ISO格式时间戳
    references: List[Dict[str, Any]]      # 引用来源列表
```

**使用场景**: 同步聊天接口 `/api/chat` 的响应格式

---

## 🔄 流式回调处理器 (第74-82行)

```python
class StreamingCallbackHandler(AsyncCallbackHandler):
    def __init__(self):
        self.tokens = []
        self.current_chunk = ""

    async def on_llm_new_token(self, token: str, **kwargs: Any) -> None:
        """处理新的 token"""
        self.tokens.append(token)
        self.current_chunk += token
```

**说明**:

- 用于实时收集流式生成的token
- **当前未使用**，因为代码直接使用 `model.astream()` 进行流式输出
- 保留此类是为了未来扩展（如自定义token处理逻辑）

---

## 🛠️ 处理器初始化 (第84-94行)

### PDF处理器（必需）
```python
pdf_processor = PDFProcessor()
```

**功能**: 处理PDF文档的提取、分块、OCR等

### 音频处理器（可选）
```python
try:
    from audio_processor import AudioProcessor
    audio_processor = AudioProcessor()
    logger.info("✅ 音频处理器初始化成功")
except ImportError as e:
    logger.warning(f"⚠️ 音频处理器导入失败: {e}")
    audio_processor = None
```

**设计思路**:
- 使用try-except确保音频功能缺失不影响主功能
- 在 `/api/audio/process` 端点中检查 `audio_processor` 是否为None
- 优雅降级：即使音频功能不可用，其他功能仍可正常工作

---

## 📑 引用提取函数 (第97-127行)

```python
def extract_references_from_content(content: str, pdf_chunks: list = None) -> list:
    """
    从AI回答内容中提取引用信息（包含图片）

    示例: "这是重要信息[1]，另一个观点[2]"
    提取: [1], [2]
    """
    references = []

    # 1. 正则匹配引用标记 [1], [2], [3], ...
    reference_pattern = r'\[(\d+)\]'
    matches = re.findall(reference_pattern, content)

    if matches and pdf_chunks:
        for match in matches:
            ref_num = int(match)
            if ref_num <= len(pdf_chunks):
                chunk = pdf_chunks[ref_num - 1]  # 索引从0开始

                # 2. 提取图片信息（来自PDF块的metadata）
                images = chunk.get("metadata", {}).get("images", [])

                # 3. 构建引用对象
                reference = {
                    "id": ref_num,
                    "text": chunk.get("content", "")[:200] + "..." if len(chunk.get("content", "")) > 200 else chunk.get("content", ""),
                    "source": chunk.get("metadata", {}).get("source", "未知来源"),
                    "page": chunk.get("metadata", {}).get("page_number", 1),
                    "chunk_id": chunk.get("metadata", {}).get("chunk_id", 0),
                    "source_info": chunk.get("metadata", {}).get("source_info", "未知来源"),
                    "images": images  # 图片列表（Base64数据）
                }
                references.append(reference)

    return references
```

**关键特性**:
1. **引用匹配** - 从AI回复中提取 `[1]`, `[2]` 等引用标记
2. **内容截取** - 引用文本限制200字符（避免过长）
3. **图片支持** - 提取PDF块中的图片信息（重要特性！）
4. **完整元数据** - 包含来源、页码、块ID等

**引用格式示例**:
```json
{
  "id": 1,
  "text": "第一章介绍了深度学习的基本概念...",
  "source": "深度学习入门.pdf",
  "page": 3,
  "chunk_id": 5,
  "source_info": "深度学习入门.pdf - 第3页",
  "images": [
    {
      "base64_data": "iVBORw0KGgoAAAANSUhEUgAA...",
      "page_number": 3,
      "image_index": 0,
      "width": 800,
      "height": 600
    }
  ]
}
```

---

## 🤖 模型初始化函数 (第130-148行)

```python
def get_chat_model(model_name: str = None):
    """初始化聊天模型"""
    if model_name is None:
        model_name = settings.default_model

    try:
        # 使用最新版本的 ChatOpenAI
        model = ChatOpenAI(
            model=model_name,                    # 模型名称（gpt-4o/gpt-4o-mini等）
            api_key=settings.openai_api_key,     # API密钥
            base_url=settings.openai_base_url,   # API基础URL（支持代理）
            temperature=settings.temperature,    # 温度参数（0-2）
            max_tokens=settings.max_tokens,      # 最大token数
            streaming=True                        # 强制启用流式输出
        )
        return model
    except Exception as e:
        logger.error(f"初始化模型失败: {e}")
        raise HTTPException(status_code=500, detail=f"模型初始化失败: {str(e)}")
```

**关键配置**:
- `streaming=True` - 必须启用，支持流式响应
- `base_url` - 支持自定义API端点（如使用API代理）
- 从settings读取配置 - 统一配置管理

**典型配置值**:
```python
# config.py
default_model = "gpt-4o"
temperature = 0.7
max_tokens = 4096
openai_base_url = "https://api.openai.com/v1"
```

---

## 💬 消息转换函数 (第150-231行)

### 功能概述
将前端发送的对话历史转换为 LangChain 1.0 标准消息格式，支持多模态内容。

### 核心代码
```python
def convert_history_to_messages(history: List[Dict[str, Any]]) -> List[BaseMessage]:
    """将历史记录转换为 LangChain 消息格式，支持多模态内容"""
    messages = []

    # ============================================
    # 第一步：添加系统消息（System Prompt）
    # ============================================
    system_prompt = """你是一个专业的多模态 RAG 助手，具备以下能力：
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

请以专业、准确、友好的方式回答，并严格遵循引用格式。当有参考文档时，优先使用文档内容回答。"""

    messages.append(SystemMessage(content=system_prompt))

    # ============================================
    # 第二步：转换历史消息
    # ============================================
    logger.info(f"处理历史消息: {len(history)} 条")
    for i, msg in enumerate(history):
        content = msg.get("content", "")
        content_blocks = msg.get("content_blocks", [])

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
                        # 图片内容块 - 使用LangChain的image_url格式
                        image_data = block.get("content", "")
                        if image_data.startswith("data:image"):
                            message_content.append({
                                "type": "image_url",
                                "image_url": {
                                    "url": image_data  # Base64 data URL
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
```

### LangChain 1.0 多模态消息格式

**纯文本消息**:
```python
HumanMessage(content="你好，请介绍一下深度学习")
```

**多模态消息**:
```python
HumanMessage(content=[
    {"type": "text", "text": "这张图片里有什么？"},
    {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo..."}},
    {"type": "text", "text": "[音频转写] 请分析这个图表的趋势"}
])
```

### 关键设计点

1. **System Prompt** - 定义助手的能力和行为规范
2. **引用规则** - 明确告诉AI如何使用引用标记 `[1]`, `[2]`
3. **多模态支持** - 文本、图片、音频混合
4. **音频处理** - 将音频转为文本，标记为 `[音频转写]`
5. **格式兼容** - 同时支持纯文本和多模态消息

---

## 🎨 创建多模态消息函数 (第233-300行)

### 功能
将当前用户输入（包含多模态内容）转换为 `HumanMessage` 对象。

### 核心代码
```python
def create_multimodal_message(request: MessageRequest) -> HumanMessage:
    """创建多模态消息"""
    logger.info(f"开始构建多模态消息...")
    logger.info(f"文本内容: {request.content[:100]}..." if request.content else "📝 无文本内容")
    logger.info(f"内容块数量: {len(request.content_blocks)}")

    message_content = []

    # ============================================
    # 第一步：添加文本内容
    # ============================================
    if request.content.strip():
        logger.info(f"添加文本内容")
        message_content.append({
            "type": "text",
            "text": request.content
        })

    # ============================================
    # 第二步：处理内容块
    # ============================================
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

    # ============================================
    # 第三步：返回消息
    # ============================================
    # 如果只有纯文本，直接返回字符串
    if len(message_content) == 1 and message_content[0]["type"] == "text":
        logger.info(f"返回纯文本消息")
        return HumanMessage(content=message_content[0]["text"])

    # 多模态消息，返回list格式
    logger.info(f"返回多模态消息")
    return HumanMessage(content=message_content)
```

### 优化设计

1. **详细日志** - 每个步骤都有日志记录，便于调试
2. **格式验证** - 检查图片数据是否以 `data:image` 开头
3. **智能返回** - 纯文本用字符串，多模态用列表
4. **错误提示** - 对不正确的数据格式发出警告

### 示例

**输入请求**:
```json
{
  "content": "这张图片显示了什么？",
  "content_blocks": [
    {
      "type": "image",
      "content": "data:image/png;base64,iVBORw0KGgo..."
    },
    {
      "type": "audio",
      "transcription": "请分析图表中的趋势"
    }
  ]
}
```

**输出消息**:
```python
HumanMessage(content=[
    {"type": "text", "text": "这张图片显示了什么？"},
    {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo..."}},
    {"type": "text", "text": "[音频转写] 请分析图表中的趋势"}
])
```

---

## 🌊 流式响应生成器 (第302-406行)

### 功能概述
这是整个后端的核心函数，负责生成Server-Sent Events (SSE) 格式的流式响应。

### 完整代码与注释
```python
async def generate_streaming_response(
    messages: List[BaseMessage],
    model_name: str,
    pdf_chunks: List[Dict[str, Any]] = None
) -> AsyncGenerator[str, None]:
    """生成流式响应"""
    try:
        logger.info(f"开始生成流式响应，模型: {model_name}")
        logger.info(f"消息数量: {len(messages)}")

        # ============================================
        # 第一步：如果有PDF内容，将其添加到用户消息中
        # ============================================
        if pdf_chunks and len(pdf_chunks) > 0:
            logger.info(f"检测到 {len(pdf_chunks)} 个PDF块，添加到上下文中")
            pdf_content = "\n\n=== 参考文档内容 ===\n"

            # 构建PDF引用内容
            for i, chunk in enumerate(pdf_chunks, 1):
                content = chunk.get("content", "")[:500]  # 限制每个chunk长度
                source_info = chunk.get("metadata", {}).get("source_info", f"文档块 {i}")
                pdf_content += f"\n[{i}] {content}\n来源: {source_info}\n"

            pdf_content += "\n请在回答时引用相关内容，使用格式如 [1]、[2] 等。\n"

            # 将PDF内容添加到最后一条用户消息中
            if messages and isinstance(messages[-1], HumanMessage):
                if isinstance(messages[-1].content, str):
                    # 纯文本消息 - 直接追加
                    messages[-1].content = messages[-1].content + pdf_content
                    logger.info(f"已将PDF内容添加到用户消息中，总长度: {len(messages[-1].content)}")
                elif isinstance(messages[-1].content, list):
                    # 多模态消息 - 作为新块添加
                    messages[-1].content.append({"type": "text", "text": pdf_content})
                    logger.info(f"已将PDF内容作为新块添加到用户消息中")

        # 记录每条消息的类型（调试用）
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

        chunk_count = 0
        async for chunk in model.astream(messages):
            chunk_count += 1
            logger.debug(f"收到第 {chunk_count} 个chunk")
            if hasattr(chunk, 'content') and chunk.content:
                content = chunk.content
                full_response += content

                # 发送增量内容（SSE格式）
                data = {
                    "type": "content_delta",
                    "content": content,
                    "timestamp": datetime.now().isoformat()
                }
                yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"

        # ============================================
        # 第四步：提取引用信息
        # ============================================
        references = extract_references_from_content(full_response, pdf_chunks) if pdf_chunks else []
        logger.info(f"提取到 {len(references)} 个引用")

        # ============================================
        # 第五步：发送图片引用（如果有）
        # ============================================
        for ref in references:
            if ref.get("images") and len(ref["images"]) > 0:
                for img in ref["images"]:
                    image_ref_data = {
                        "type": "image_reference",
                        "reference_id": ref["id"],
                        "page_number": img.get("page_number"),
                        "image_index": img.get("image_index"),
                        "base64_data": img.get("base64_data"),
                        "width": img.get("width"),
                        "height": img.get("height"),
                        "image_type": img.get("image_type"),
                        "source_info": ref.get("source_info"),
                        "timestamp": datetime.now().isoformat()
                    }
                    yield f"data: {json.dumps(image_ref_data, ensure_ascii=False)}\n\n"
                    logger.info(f"发送图片引用: 引用{ref['id']}, 第{img.get('page_number')}页")

        # ============================================
        # 第六步：发送完成信号
        # ============================================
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
```

### SSE响应格式

#### 1. content_delta - 增量内容
```json
{
  "type": "content_delta",
  "content": "这是",
  "timestamp": "2025-01-15T10:30:45.123456"
}
```

#### 2. image_reference - 图片引用
```json
{
  "type": "image_reference",
  "reference_id": 1,
  "page_number": 3,
  "image_index": 0,
  "base64_data": "iVBORw0KGgoAAAANSUhEUgAA...",
  "width": 800,
  "height": 600,
  "image_type": "png",
  "source_info": "深度学习入门.pdf - 第3页",
  "timestamp": "2025-01-15T10:30:48.456789"
}
```

#### 3. message_complete - 完成信号
```json
{
  "type": "message_complete",
  "full_content": "这是完整的AI回复内容[1]...",
  "timestamp": "2025-01-15T10:30:50.789012",
  "references": [
    {
      "id": 1,
      "text": "参考文档的部分内容...",
      "source": "深度学习入门.pdf",
      "page": 3,
      "chunk_id": 5,
      "source_info": "深度学习入门.pdf - 第3页",
      "images": [...]
    }
  ]
}
```

#### 4. error - 错误信息
```json
{
  "type": "error",
  "error": "模型调用失败: 连接超时",
  "timestamp": "2025-01-15T10:30:52.123456"
}
```

### 关键设计点

1. **PDF动态注入** - 将PDF chunks添加到用户消息的末尾
2. **格式兼容** - 支持字符串和列表两种content格式
3. **图片引用** - 从PDF中提取的图片通过独立事件发送
4. **完整错误处理** - 异常时发送error事件
5. **详细日志** - 每个步骤都有日志记录

---

## 🌐 API端点

### 1. 健康检查 (第408-416行)

```python
@app.get("/")
async def root():
    """健康检查接口"""
    return {
        "message": "多模态 RAG 工作台 API",
        "version": "1.0.0",
        "status": "running",
        "langchain_version": "1.0.0"
    }
```

**用途**:
- 检查服务是否运行
- 获取API版本信息

**示例请求**:
```bash
curl http://localhost:8000/
```

---

### 2. 流式聊天接口 (第418-454行)

```python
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

        # 转换消息历史
        messages = convert_history_to_messages(request.history)

        # 添加当前用户消息（支持多模态）
        current_message = create_multimodal_message(request)
        messages.append(current_message)

        # 返回流式响应
        return StreamingResponse(
            generate_streaming_response(messages, request.model, request.pdf_chunks),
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
```

**请求示例**:
```json
{
  "content": "这张图片里有什么？",
  "content_blocks": [
    {
      "type": "image",
      "content": "data:image/png;base64,iVBORw0KGgo..."
    }
  ],
  "pdf_chunks": [],
  "history": [
    {
      "role": "user",
      "content": "你好"
    },
    {
      "role": "assistant",
      "content": "你好！我是多模态RAG助手。"
    }
  ],
  "model": "gpt-4o"
}
```

**响应格式**: Server-Sent Events (SSE)

---

### 3. 同步聊天接口 (第456-485行)

```python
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

        # 获取模型响应（非流式）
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
```

**区别**:
- 使用 `model.ainvoke()` 而非 `model.astream()`
- 返回完整响应而非流式输出
- 适用于简单对话场景

---

### 4. 模型列表 (第487-508行)

```python
@app.get("/api/models")
async def get_models():
    """获取可用模型列表"""
    return {
        "models": [
            {
                "id": "gpt-4o",
                "name": "GPT-4O",
                "description": "最新的 GPT-4 优化版本"
            },
            {
                "id": "gpt-4o-mini",
                "name": "GPT-4O Mini",
                "description": "轻量级 GPT-4 版本"
            },
            {
                "id": "gpt-5",
                "name": "GPT-5",
                "description": "下一代 GPT 模型（如果可用）"
            }
        ]
    }
```

**用途**: 前端模型选择器

---

### 5. 知识库列表 (第510-526行)

```python
@app.get("/api/knowledge-bases")
async def get_knowledge_bases():
    """获取知识库列表"""
    return {
        "knowledge_bases": [
            {
                "id": "default",
                "name": "默认知识库",
                "description": "通用知识库"
            },
            {
                "id": "technical",
                "name": "技术文档",
                "description": "技术相关文档库"
            }
        ]
    }
```

**注意**: 当前是硬编码，实际未实现知识库功能

---

### 6. PDF流式处理 (第528-585行)

```python
@app.post("/api/pdf/process")
async def process_pdf_stream(file_data: Dict[str, Any]):
    """
    流式处理PDF文档

    功能：
    1. 接收Base64编码的PDF内容
    2. 流式提取文本、图片、表格等
    3. 实时返回处理进度
    """
    try:
        # 1. 提取请求数据
        content = file_data.get("content", "")  # base64编码的PDF内容
        filename = file_data.get("filename", "document.pdf")

        if not content:
            raise HTTPException(status_code=400, detail="缺少PDF内容")

        # 2. 解码base64数据
        import base64
        try:
            # 去除 data:application/pdf;base64, 前缀
            pdf_bytes = base64.b64decode(content.split(',')[-1])
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"PDF数据解码失败: {str(e)}")

        logger.info(f"开始处理PDF: {filename}, 大小: {len(pdf_bytes)} bytes")

        # 3. 定义流式响应生成器
        async def generate_pdf_stream():
            try:
                async for chunk in pdf_processor.process_pdf_stream(pdf_bytes, filename):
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

        # 4. 返回流式响应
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
```

**请求示例**:
```json
{
  "content": "data:application/pdf;base64,JVBERi0xLjQKJ...",
  "filename": "深度学习入门.pdf"
}
```

**响应事件类型**:
- `progress` - 处理进度
- `chunk` - 提取的文档块
- `image` - 提取的图片
- `complete` - 处理完成
- `error` - 错误信息

---

### 7. PDF页面提取 (第587-619行)

```python
@app.post("/api/pdf/pages")
async def extract_pdf_pages(file_data: Dict[str, Any]):
    """
    提取PDF页面为图像（用于多模态处理）

    功能：
    1. 将PDF页面渲染为图像
    2. 返回Base64编码的图像数据
    3. 支持限制提取页数
    """
    try:
        content = file_data.get("content", "")
        max_pages = file_data.get("max_pages", 3)  # 默认提取前3页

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
            "images": page_images  # Base64图像列表
        }

    except Exception as e:
        logger.error(f"PDF页面提取失败: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
```

**用途**: 将PDF转换为图片，用于多模态AI分析

---

### 8. 音频处理 (第625-670行)

```python
@app.post("/api/audio/process")
async def process_audio(file: UploadFile = File(...)):
    """处理音频文件，进行语音转文字"""

    # 1. 检查音频处理器
    if not audio_processor:
        raise HTTPException(status_code=500, detail="音频处理器未初始化，请检查依赖")

    try:
        logger.info(f"🎙️ 开始处理音频: {file.filename}")

        # 2. 检查文件类型
        allowed_types = {
            'audio/mpeg', 'audio/mp3', 'audio/wav', 'audio/flac', 'audio/m4a', 'audio/ogg',
            'video/mp4', 'video/avi', 'video/mov', 'video/mkv', 'video/webm'
        }

        if file.content_type not in allowed_types:
            raise HTTPException(status_code=400, detail=f"不支持的文件类型: {file.content_type}")

        # 3. 创建临时文件
        with tempfile.NamedTemporaryFile(delete=False, suffix=Path(file.filename).suffix) as temp_file:
            content = await file.read()
            temp_file.write(content)
            temp_file_path = temp_file.name

        try:
            # 4. 处理音频
            result = audio_processor.process_audio_file(temp_file_path, file.filename)

            logger.info(f"✅ 音频处理成功: {file.filename}")
            return {
                "success": True,
                "filename": result["filename"],
                "transcription": result["transcription"],  # 转写文本
                "duration": result["duration"],            # 音频时长
                "format": result["format"]                 # 音频格式
            }

        finally:
            # 5. 清理临时文件
            if os.path.exists(temp_file_path):
                os.unlink(temp_file_path)

    except Exception as e:
        logger.error(f"❌ 音频处理失败: {e}")
        raise HTTPException(status_code=500, detail=f"音频处理失败: {str(e)}")
```

**支持格式**:
- 音频: MP3, WAV, FLAC, M4A, OGG
- 视频: MP4, AVI, MOV, MKV, WebM（提取音轨）

**请求方式**: `multipart/form-data`

**响应示例**:
```json
{
  "success": true,
  "filename": "recording.mp3",
  "transcription": "这是一段语音转写的文本内容",
  "duration": 45.6,
  "format": "mp3"
}
```

---

## 🚀 应用启动 (第672-679行)

```python
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        app,
        host=settings.host,                    # 默认 "0.0.0.0"（监听所有网卡）
        port=settings.port,                    # 默认 8000
        log_level=settings.log_level.lower()   # 日志级别（info/debug/warning）
    )
```

**启动方式**:
```bash
# 方式1：直接运行
python backend/main.py

# 方式2：使用uvicorn命令
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload

# 方式3：使用start.py（推荐）
python start.py
```

**配置项** (config.py):
```python
host: str = "0.0.0.0"        # 监听地址
port: int = 8000             # 端口号
log_level: str = "INFO"      # 日志级别
```

---

## 🎯 核心特性总结

### 1. 多模态支持
- ✅ 文本消息
- ✅ 图片上传（Base64）
- ✅ 音频转写
- ✅ PDF文档分析

### 2. 流式响应
- ✅ Server-Sent Events (SSE)
- ✅ 实时token输出
- ✅ 增量内容传输
- ✅ 进度通知

### 3. 引用溯源
- ✅ PDF块引用 `[1]`, `[2]`
- ✅ 图片引用（Base64）
- ✅ 来源信息（文件名+页码）
- ✅ 完整元数据

### 4. LangChain 1.0
- ✅ 使用最新API
- ✅ 多模态消息格式
- ✅ 异步流式输出
- ✅ 标准消息类型

### 5. 异步处理
- ✅ FastAPI异步端点
- ✅ `async/await` 语法
- ✅ 异步生成器
- ✅ 非阻塞I/O

### 6. 详细日志
- ✅ Loguru日志库
- ✅ 自动日志轮转
- ✅ 多级别日志
- ✅ 调试友好

### 7. 错误处理
- ✅ 完善的异常捕获
- ✅ 优雅降级（音频可选）
- ✅ 错误消息SSE
- ✅ HTTP异常处理

### 8. CORS支持
- ✅ 前后端分离
- ✅ 可配置源
- ✅ 凭证支持
- ✅ 预检请求

---

## 🔄 数据流程图

### 聊天请求流程

```
用户输入（文本+图片+音频）
    ↓
MessageRequest（Pydantic验证）
    ↓
convert_history_to_messages()
    ├─ SystemMessage（系统提示词）
    ├─ 历史消息（HumanMessage/AIMessage）
    └─ 当前消息（create_multimodal_message）
    ↓
generate_streaming_response()
    ├─ 注入PDF chunks
    ├─ 调用 model.astream()
    ├─ 发送 content_delta
    ├─ 提取引用
    ├─ 发送 image_reference
    └─ 发送 message_complete
    ↓
StreamingResponse（SSE格式）
    ↓
前端接收（EventSource）
```

### PDF处理流程

```
PDF文件（Base64）
    ↓
base64.b64decode()
    ↓
pdf_processor.process_pdf_stream()
    ├─ PyMuPDF提取
    ├─ OCR识别
    ├─ 图片提取
    └─ 文本分块
    ↓
流式事件（progress/chunk/image/complete）
    ↓
前端实时显示
```

---

## 📊 架构亮点

### 1. 模块化设计
- 处理器独立（pdf_processor, audio_processor）
- 配置集中管理（config.py, env_config.py）
- 清晰的函数职责划分

### 2. 可扩展性
- 支持新增内容类型
- 模型可配置切换
- 知识库接口预留

### 3. 性能优化
- 异步处理
- 流式输出（减少等待时间）
- PDF内容长度限制（避免超token）

### 4. 用户体验
- 实时反馈（流式响应）
- 详细错误提示
- 完整的引用溯源

### 5. 开发友好
- 详细日志
- 清晰的代码注释
- 标准的RESTful API

---

## 🛡️ 安全建议

### 1. API密钥管理
```python
# ❌ 不要硬编码API密钥
api_key = "sk-..."

# ✅ 使用环境变量
from config import settings
api_key = settings.openai_api_key
```

### 2. CORS配置
```python
# ❌ 生产环境避免
allow_origins=["*"]

# ✅ 明确指定源
allow_origins=["https://yourdomain.com"]
```

### 3. 文件上传限制
```python
# 添加文件大小限制
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB

if len(pdf_bytes) > MAX_FILE_SIZE:
    raise HTTPException(status_code=413, detail="文件过大")
```

### 4. 输入验证
```python
# Pydantic自动验证
class MessageRequest(BaseModel):
    content: str = Field(max_length=10000)  # 限制长度
    model: str = Field(pattern="^gpt-")     # 限制格式
```

---

## 📚 相关文档

- [FastAPI官方文档](https://fastapi.tiangolo.com/)
- [LangChain 1.0文档](https://python.langchain.com/)
- [Pydantic文档](https://docs.pydantic.dev/)
- [Server-Sent Events规范](https://html.spec.whatwg.org/multipage/server-sent-events.html)

---

**文档创建时间**: 2025-01-15
**LangChain版本**: 1.0.0
**FastAPI版本**: 0.104.1
