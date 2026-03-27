# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 修改代码风格

1. 代码风格简洁
2. 保证修改后不影响原来其他功能
4. 在回复的时候必须使用中文回复
5. 权限设置：claude --dangerously-skip-permissions


## 需要注意的点：

1. 该项目运行于远程服务器，在进行调试的时候无法直接验证。因此需要验证的环节交给用户执行，你只需要编写代码和告诉我具体步骤


## 项目概述

这是一个 LangChain 学习仓库，包含聊天机器人示例和一个多模态 RAG（检索增强生成）工作台应用。

### 仓库结构

- **根目录**: 简单的 LangChain 聊天机器人示例，使用 DeepSeek 和 Qwen 模型
- **OCR_RAG/**: 全栈多模态 RAG 应用，包含 FastAPI 后端和 React 前端

## 开发命令

### OCR_RAG 应用

OCR_RAG 项目是一个多模态 RAG 工作台，包含后端和前端两个部分。

#### 后端（FastAPI + LangChain 1.0）

**目录**: `OCR_RAG/` 或 `OCR_RAG/backend/`

**安装依赖**:
```bash
cd OCR_RAG
pip install -r requirements.txt
```

**配置 API 密钥**:
- 在 `.env` 文件或 `backend/env_config.py` 中设置环境变量
- 必需: `OPENAI_API_KEY`
- 可选: `OPENAI_BASE_URL`, `DASHSCOPE_API_KEY`, `DEEPSEEK_API_KEY`

**启动后端服务**:
```bash
cd OCR_RAG
python start.py
# 或
python backend/start.py
```
服务运行在 `http://localhost:8030`

**API 文档**: `http://localhost:8030/docs`

**测试后端**:
```bash
cd OCR_RAG/backend
python test_client.py
```

#### 前端（React + TypeScript + Vite）

**目录**: `OCR_RAG/`

**安装依赖**:
```bash
cd OCR_RAG
npm install
```

**开发服务器**:
```bash
npm run dev
```
运行在 `http://localhost:5173`

**生产构建**:
```bash
npm run build
```

**代码检查**:
```bash
npm run lint
```

**预览生产版本**:
```bash
npm run preview
```

### 简单聊天机器人示例

**运行模型嵌入示例**:
```bash
python model_embedding.py
```

**运行命令行聊天机器人**:
```bash
python multiiter-chatbot.py
```

**运行 Gradio UI 聊天机器人**:
```bash
python multiiter-chatbot-fontend-url.py
```
访问地址 `http://127.0.0.1:7860`

注意：如果部署在远程服务器，需要使用 SSH 隧道:
```bash
ssh -L 7860:localhost:7860 -p <端口> <用户>@<主机>
```

## 架构概览

### OCR_RAG 后端架构

**框架**: FastAPI with LangChain 1.0

**核心组件**:

1. **聊天 API** (`backend/main.py`):
   - 流式聊天端点: `POST /api/chat/stream` (Server-Sent Events)
   - 同步聊天端点: `POST /api/chat`
   - 模型管理: `GET /api/models`
   - 知识库管理: `GET /api/knowledge-bases`

2. **文档处理**:
   - PDF 处理器 (`backend/pdf_processor.py`): 使用 PyMuPDF 和 UnstructuredLoader 进行 PDF 提取
   - 音频处理器 (`backend/audio_processor.py`): 音频转写和分析
   - 文本分割器: RecursiveCharacterTextSplitter (chunk_size=1000, overlap=200)

3. **向量存储** (`backend/vector_store_manager.py`):
   - 使用 Chroma 向量数据库
   - 支持多知识库管理
   - 文档检索和相似度搜索

4. **任务管理** (`backend/task_manager.py`):
   - 异步文档处理队列
   - 支持大文件（>1MB）后台处理
   - SSE 实时进度推送

5. **配置管理** (`backend/config.py`):
   - 使用 pydantic-settings 进行配置管理
   - 从 `.env` 文件加载配置
   - 默认模型: `gpt-4o`
   - 默认端口: `8030`
   - 为前端来源启用 CORS

6. **消息格式**:
   - 使用 LangChain 1.0 消息类型: `HumanMessage`, `AIMessage`, `SystemMessage`
   - 系统提示词定义了多模态 RAG 助手的能力
   - 历史记录跟踪限制为 50 条消息

### OCR_RAG 前端架构

**框架**: React 18 + TypeScript + Vite

**核心技术**:
- UI 组件: Radix UI 原语
- 样式: TailwindCSS
- Markdown: react-markdown 配合语法高亮 (rehype-highlight)
- 动画: Framer Motion

**组件结构** (`src/components/`):
- 使用中文命名的 UI 组件（侧边栏、导航栏、输入栏、消息气泡等）
- 主题提供器支持暗色/亮色模式
- 粒子背景特效
- 引用抽屉用于显示 RAG 引用

**API 集成** (`src/api/chat.ts`):
- 使用 SSE 实现流式聊天
- 历史记录管理
- 模型选择
- 默认连接到 `http://localhost:8030`

### 简单聊天机器人架构

**多轮对话模式**:
1. 使用 LangChain 提供的模型类初始化模型（`ChatDeepSeek`, `ChatTongyi`）
2. 使用消息列表管理对话（System → Human → AI 序列）
3. 使用 `model.stream(messages)` 进行流式响应
4. 维护滚动消息历史（保留最近 50 轮）

**环境配置**:
- 使用 `python-dotenv` 从 `.env` 文件加载 API 密钥
- 设置 `load_dotenv(override=True)` 确保环境变量被正确加载

## LangChain 1.0 使用模式

本代码库使用 LangChain 1.0 API 模式:

**模型初始化**:
```python
# 使用提供商特定的类
from langchain_deepseek import ChatDeepSeek
model = ChatDeepSeek(model="deepseek-chat")

# 使用 ChatOpenAI（OCR_RAG）
from langchain_openai import ChatOpenAI
model = ChatOpenAI(
    model="gpt-4o",
    api_key=settings.openai_api_key,
    base_url=settings.openai_base_url,
    streaming=True
)
```

**消息类型**:
```python
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
```

**流式输出**:
```python
for chunk in model.stream(messages):
    if chunk.content:
        print(chunk.content, end="", flush=True)
```

**异步流式输出**:
```python
async for chunk in model.astream(messages):
    if hasattr(chunk, 'content') and chunk.content:
        yield chunk.content
```

## 依赖项

### Python 依赖（后端）

`OCR_RAG/requirements.txt` 中指定的核心包:
- `langchain>=1.0.0a1` - LangChain 1.0 框架
- `langchain-core>=1.0.0a1` - LangChain 核心
- `langchain-openai>=1.0.0a1` - OpenAI 集成
- `fastapi==0.104.1` - Web 框架
- `uvicorn[standard]==0.24.0` - ASGI 服务器
- `pydantic==2.5.0` - 数据验证
- `pydantic-settings==2.1.0` - 配置管理
- `python-dotenv==1.0.0` - 环境管理
- `loguru==0.7.2` - 日志记录
- 提供商特定: `langchain-deepseek`, `dashscope` (Qwen/Tongyi)

### NPM 依赖（前端）

`OCR_RAG/package.json` 中定义:
- React 18.2.0
- TypeScript 5.2.2
- Vite 4.5.0
- Radix UI 组件
- TailwindCSS 3.3.5
- react-markdown 配合 rehype-highlight

## API 密钥配置

在根目录或 `OCR_RAG/` 目录创建 `.env` 文件:

```bash
# OpenAI (用于 OCR_RAG 后端)
OPENAI_API_KEY=your_key_here
OPENAI_BASE_URL=https://api.openai.com/v1

# DeepSeek (用于简单聊天机器人示例)
DEEPSEEK_API_KEY=your_key_here

# Qwen/Tongyi (用于简单聊天机器人示例)
DASHSCOPE_API_KEY=your_key_here
```

## 核心功能实现

### 多模态消息处理

后端支持多种内容类型:
- 文本消息
- 图片（base64 编码）
- 音频（自动转写）
- PDF 文档（流式处理）

关键函数:
- `convert_history_to_messages()`: 转换历史消息为 LangChain 格式
- `create_multimodal_message()`: 构建多模态用户消息
- `generate_streaming_response()`: 生成流式响应并提取引用

### RAG 引用溯源

系统自动提取 AI 回复中的引用标记（如 [1], [2]）并关联到源文档:
- `extract_references_from_content()`: 从回复中提取引用
- 支持文本和图片引用
- 智能去重图片（基于内容哈希）

### 知识库管理

支持多知识库架构:
- 创建/删除知识库: `POST /api/knowledge-base/create`, `DELETE /api/knowledge-base/{kb_id}`
- 上传文档: `POST /api/knowledge-base/{kb_id}/upload` (同步，<1MB)
- 异步上传: `POST /api/knowledge-base/{kb_id}/upload/async` (推荐用于大文件)
- 任务进度: `GET /api/tasks/{task_id}/stream` (SSE)

## 远程部署说明

对于部署在远程服务器的 Gradio 应用，使用 SSH 端口转发在本地访问 Web 界面:

```bash
ssh -L 7860:localhost:7860 -p <ssh端口> <用户>@<服务器IP>
```

然后在浏览器访问 `http://localhost:7860`。