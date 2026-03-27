#!/usr/bin/env python3
"""
环境配置设置
请在使用前设置你的 OpenAI API Key
"""

### 需要增加这两行代码，系统会自动从env中读取API-key,否则要自己手动设置
import os
from dotenv import load_dotenv

load_dotenv(override=True)


def setup_environment():
    """设置环境变量"""
    
    # OpenAI 配置
    if not os.getenv("OPENAI_API_KEY"):
        print("⚠️  请设置你的 OPENAI_API_KEY")
        print("💡 在 .env 文件中设置: OPENAI_API_KEY=your_actual_api_key")
        print("💡 或在系统环境变量中设置")
        # 不要硬编码设置无效的API key
        os.environ["OPENAI_API_KEY"] = "your_openai_api_key_here"
    
    os.environ["OPENAI_BASE_URL"] = "https://sg.uiuiapi.com/v1"
    ### 官网：https://api.openai.com/v1 替换为 https://sg.uiuiapi.com/v1 --》适用于gpt
    ### 新增：替换为阿里url  https://dashscope.aliyuncs.com/compatible-mode/v1
    
    # 服务器配置
    os.environ["HOST"] = "localhost"
    os.environ["PORT"] = "8030"
    os.environ["DEBUG"] = "True"
    
    # 日志配置
    os.environ["LOG_LEVEL"] = "INFO"
    
    # 模型配置
    os.environ["DEFAULT_MODEL"] = "qwen3-vl-plus"
    os.environ["MAX_TOKENS"] = "2048"
    os.environ["TEMPERATURE"] = "0.7"
    
    # OCR配置 - Tesseract  这个也需要安装
    tessdata_path = "/usr/share/tesseract-ocr/4.00/tessdata" ### 修改为linux路径
    os.environ["TESSDATA_PREFIX"] = tessdata_path
    print(f"✅ TESSDATA_PREFIX 已设置: {tessdata_path}")

    # Hugging Face 镜像配置（用于访问国内镜像下载模型），因为起初unstrutedpdf需要下载resnet18，yolox_onnx等模型
    if not os.getenv("HF_ENDPOINT"):
        os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
        print(f"✅ HF_ENDPOINT 已设置为国内镜像: https://hf-mirror.com")  ###11
    else:
        print(f"✅ HF_ENDPOINT 已配置: {os.getenv('HF_ENDPOINT')}")

if __name__ == "__main__":

    print("✅ 环境变量设置完成")
    print("💡 请修改 env_config.py 中的 OPENAI_API_KEY") 