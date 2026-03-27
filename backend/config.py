import os
from typing import List
from pydantic_settings import BaseSettings
from pathlib import Path  # ✅ 用于路径处理


class Settings(BaseSettings):
    """应用配置"""

    # OpenAI 配置
    openai_api_key: str = ""
    openai_base_url: str = "https://sg.uiuiapi.com/v1"  ### 官网：https://api.openai.com/v1 替换为 https://sg.uiuiapi.com/v1

    # 可选的其他模型 API 配置
    deepseek_api_key: str = ""
    dashscope_api_key: str = ""
    dashscope_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"

    # Hugging Face 镜像配置1
    hf_endpoint: str = "https://hf-mirror.com"

    # 服务器配置
    host: str = "localhost"
    port: int = 8030
    debug: bool = True

    # CORS 配置
    allowed_origins: List[str] = ["http://localhost:5173", "http://localhost:3000"]

    # 日志配置
    log_level: str = "DEBUG"
    log_file: str = "logs/app.log"

    # 模型配置
    default_model: str = "qwen3-vl-plus"
    max_tokens: int = 2048
    temperature: float = 0.7

    # 向量数据库配置
    vector_store_dir: str = str(Path(__file__).resolve().parent / "vector_stores")  # ✅ 使用绝对路径（添加resolve()确保完全解析）
    embedding_model: str = "text-embedding-3-small"

    # 检索配置
    retrieval_top_k: int = 5  # 返回 Top-K 文档
    similarity_threshold: float = 0.0  # 相似度阈值（0-1）

    # ========== 多模态处理配置 ==========

    # 图片处理
    enable_image_ocr: bool = True  # 启用图片OCR（用于识别表格/公式标题）
    enable_image_description: bool = True  # 启用GPT-4V图片描述（默认关闭）
    image_description_model: str = "qwen3-vl-plus"  # 多模态视觉模型

    # 表格处理
    enable_table_extraction: bool = True  # 启用表格提取

    # OCR引擎配置
    ocr_engine: str = "paddleocr"  # OCR引擎：paddleocr | tesseract
    ocr_languages: List[str] = ["ch", "en"]  # OCR语言

    # 公式OCR引擎配置
    formula_ocr_engine: str = "pix2tex"  # 公式OCR引擎：paddleocr | pix2tex
    # pix2tex_model_path: str = "/root/why/langchain/OCR_RAG/pix2tex_weights"  # pix2tex 模型权重路径

    # ========== ML公式检测配置 ========== 存在一定的bug，暂时不启用
    enable_ml_formula_detection: bool = False  # 启用ML公式检测
    use_gpu_for_formula: bool = True  # 使用GPU加速
    ml_confidence_threshold: float = 0.3  # ML检测置信度阈值（降低以提高检出率）
    formula_merge_iou_threshold: float = 0.5  # 公式合并IoU阈值

    # ========== 公式过滤配置 ==========
    enable_formula_filter: bool = True  # 启用公式过滤器（过滤单符号物理量）
    formula_filter_min_length: int = 5  # LaTeX最小长度阈值
    formula_filter_strict_mode: bool = False  # 严格模式（必须含运算符）

    # 检索优化
    max_images_in_context: int = 3  # 在上下文中最多包含的图片数量

    # ========== 表格和公式检测配置 ==========
    enable_table_detection: bool = True  # 启用表格检测
    enable_formula_detection: bool = True  # 启用公式检测

    # 匹配策略
    table_formula_match_threshold: float = 0.7  # 匹配阈值（0-1）- 基于编号精确匹配策略，提高阈值确保准确性
    table_formula_max_matches: int = 3  # 每个文本块最多关联的表格/公式数量

    # 公式检测方法选择
    formula_detection_method: str = "enhanced"  # "legacy" | "enhanced"
    # legacy: 基于编号匹配（原有逻辑，向后兼容）
    # enhanced: 基于布局分析 + 编号匹配（改进版，更准确）

    # ========== 跨文件检索配置 ==========
    enable_cross_file_retrieval: bool = True  # 启用跨文件检索
    cross_file_max_depth: int = 1  # 最大递归深度（防止无限循环）
    cross_file_max_refs: int = 3  # 单次最多处理的跨文件引用数
    cross_file_top_k: int = 2  # 每个跨文件引用返回的文档块数

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

# 创建全局配置实例
settings = Settings() 