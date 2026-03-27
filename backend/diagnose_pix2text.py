#!/usr/bin/env python3
"""
pix2text 环境诊断脚本
用于远程服务器诊断，输出详细日志而无需交互
"""
import sys
import os
from loguru import logger

# 配置日志输出到文件和控制台
logger.add("logs/pix2text_diagnosis.log", rotation="10 MB", encoding="utf-8")

def check_import():
    """检查pix2text导入"""
    logger.info("=" * 80)
    logger.info("步骤 1: 检查 pix2text 包导入")
    logger.info("=" * 80)

    try:
        import pix2text
        logger.info(f"✅ pix2text 已安装，版本: {pix2text.__version__}")
        return True
    except ImportError as e:
        logger.error(f"❌ pix2text 未安装: {e}")
        logger.error("→ 需要执行: pip install pix2text>=1.0.0")
        return False
    except Exception as e:
        logger.error(f"❌ pix2text 导入异常: {e}")
        return False

def check_dependencies():
    """检查依赖包"""
    logger.info("\n" + "=" * 80)
    logger.info("步骤 2: 检查依赖包")
    logger.info("=" * 80)

    deps = {
        'torch': 'PyTorch（深度学习框架）',
        'onnxruntime': 'ONNX Runtime（推理引擎）',
        'PIL': 'Pillow（图像处理）',
        'numpy': 'NumPy（数值计算）',
        'fitz': 'PyMuPDF（PDF处理）'
    }

    results = {}
    for package, description in deps.items():
        try:
            if package == 'fitz':
                import fitz
                version = fitz.version[0]
            else:
                mod = __import__(package)
                version = getattr(mod, '__version__', 'unknown')

            logger.info(f"  ✅ {package:15} {version:15} - {description}")
            results[package] = True
        except ImportError:
            logger.error(f"  ❌ {package:15} {'未安装':15} - {description}")
            results[package] = False

    return all(results.values())

def check_model_download():
    """检查模型文件下载"""
    logger.info("\n" + "=" * 80)
    logger.info("步骤 3: 检查模型下载配置")
    logger.info("=" * 80)

    # 检查HuggingFace镜像配置
    hf_endpoint = os.environ.get('HF_ENDPOINT', '')
    if hf_endpoint:
        logger.info(f"  ✅ HF_ENDPOINT 已设置: {hf_endpoint}")
    else:
        logger.warning("  ⚠️ HF_ENDPOINT 未设置，可能无法从国内下载模型")
        logger.info("  → 建议设置: export HF_ENDPOINT='https://hf-mirror.com'")

    # 检查模型缓存目录
    cache_dir = os.path.expanduser("~/.cnstd")
    if os.path.exists(cache_dir):
        logger.info(f"  ✅ 模型缓存目录存在: {cache_dir}")
        # 列出已下载模型
        try:
            models = os.listdir(cache_dir)
            if models:
                logger.info(f"  → 已下载模型数量: {len(models)}")
                for model in models[:5]:  # 只显示前5个
                    logger.info(f"     - {model}")
            else:
                logger.warning("  ⚠️ 缓存目录为空，首次初始化将下载模型")
        except Exception as e:
            logger.warning(f"  ⚠️ 无法读取缓存目录: {e}")
    else:
        logger.warning(f"  ⚠️ 模型缓存目录不存在: {cache_dir}")
        logger.info("  → 首次初始化时将自动创建并下载模型")

def test_initialization():
    """测试pix2text初始化"""
    logger.info("\n" + "=" * 80)
    logger.info("步骤 4: 测试 Pix2Text 初始化")
    logger.info("=" * 80)

    try:
        from pix2text import Pix2Text

        logger.info("  正在初始化 Pix2Text（可能需要下载模型，请耐心等待）...")
        logger.info("  如果卡住超过5分钟，请检查网络连接")

        # 设置镜像（如果未设置）
        if not os.environ.get('HF_ENDPOINT'):
            os.environ['HF_ENDPOINT'] = 'https://hf-mirror.com'
            logger.info(f"  → 临时设置 HF_ENDPOINT: {os.environ['HF_ENDPOINT']}")

        # 检查 CUDA 可用性
        try:
            import torch
            cuda_available = torch.cuda.is_available()
            logger.info(f"  → CUDA 可用: {cuda_available}")
            if cuda_available:
                logger.info(f"  → GPU 设备: {torch.cuda.get_device_name(0)}")
        except ImportError:
            logger.warning("  ⚠️ PyTorch 未安装，将使用 CPU")
            cuda_available = False

        # 选择 provider
        providers = ['CPUExecutionProvider']
        if cuda_available:
            providers = ['CUDAExecutionProvider', 'CPUExecutionProvider']

        logger.info(f"  → 使用 Providers: {providers}")

        p2t = Pix2Text.from_config(
            analyzer_config=dict(
                model_name='mfd',
                providers=providers
            ),
            formula_ocr_config=dict(
                model_name='mfr',
                model_backend='onnx',
                providers=providers
            )
        )

        logger.info("  ✅ Pix2Text 初始化成功！")
        logger.info(f"  → 检测器类型: {type(p2t)}")
        return True

    except Exception as e:
        logger.error(f"  ❌ Pix2Text 初始化失败: {e}")
        logger.error(f"  → 错误类型: {type(e).__name__}")

        # 提供详细错误分析
        error_msg = str(e).lower()
        if 'no module' in error_msg or 'import' in error_msg:
            logger.error("  → 可能原因: 依赖包缺失")
        elif 'download' in error_msg or 'connection' in error_msg:
            logger.error("  → 可能原因: 模型下载失败（网络问题）")
        elif 'cuda' in error_msg or 'gpu' in error_msg:
            logger.error("  → 可能原因: GPU配置问题（尝试使用CPU）")

        import traceback
        logger.error("\n完整错误堆栈:\n" + traceback.format_exc())
        return False

def test_simple_detection():
    """测试简单检测"""
    logger.info("\n" + "=" * 80)
    logger.info("步骤 5: 测试公式检测功能")
    logger.info("=" * 80)

    try:
        from pix2text import Pix2Text
        from PIL import Image
        import numpy as np

        # 创建一个简单的测试图像（包含公式的页面）
        logger.info("  创建测试图像（空白图像，仅用于测试API）...")
        test_img = Image.new('RGB', (800, 600), color='white')

        # 检查 CUDA 可用性
        try:
            import torch
            cuda_available = torch.cuda.is_available()
        except ImportError:
            cuda_available = False

        providers = ['CPUExecutionProvider']
        if cuda_available:
            providers = ['CUDAExecutionProvider', 'CPUExecutionProvider']

        logger.info("  初始化检测器...")
        p2t = Pix2Text.from_config(
            analyzer_config=dict(model_name='mfd', providers=providers),
            formula_ocr_config=dict(model_name='mfr', model_backend='onnx', providers=providers)
        )

        logger.info("  正在执行检测...")
        result = p2t.recognize_formula(test_img, return_text=True)

        logger.info(f"  ✅ 检测完成，返回类型: {type(result)}")
        logger.info(f"  → 检测到公式数量: {len(result) if isinstance(result, list) else 0}")

        if isinstance(result, list) and len(result) > 0:
            logger.info(f"  → 第一个结果: {result[0]}")

        return True

    except Exception as e:
        logger.error(f"  ❌ 检测测试失败: {e}")
        import traceback
        logger.error("\n完整错误堆栈:\n" + traceback.format_exc())
        return False

def main():
    """主诊断流程"""
    logger.info("\n" + "=" * 80)
    logger.info("pix2text 环境诊断开始")
    logger.info(f"Python 版本: {sys.version}")
    logger.info(f"工作目录: {os.getcwd()}")
    logger.info("=" * 80 + "\n")

    results = {}

    # 步骤1: 检查导入
    results['import'] = check_import()
    if not results['import']:
        logger.error("\n❌ 诊断终止: pix2text 未安装")
        logger.info("\n修复步骤:")
        logger.info("  1. pip install pix2text>=1.0.0")
        logger.info("  2. 或: pip install -r requirements.txt")
        return False

    # 步骤2: 检查依赖
    results['dependencies'] = check_dependencies()

    # 步骤3: 检查模型
    check_model_download()

    # 步骤4: 测试初始化
    results['initialization'] = test_initialization()
    if not results['initialization']:
        logger.error("\n❌ 诊断警告: 初始化失败，请查看上方错误详情")
        return False

    # 步骤5: 测试检测
    results['detection'] = test_simple_detection()

    # 总结
    logger.info("\n" + "=" * 80)
    logger.info("诊断总结")
    logger.info("=" * 80)
    for key, value in results.items():
        status = "✅ 通过" if value else "❌ 失败"
        logger.info(f"  {key:20} {status}")

    if all(results.values()):
        logger.info("\n🎉 所有检查通过！pix2text 环境正常")
        return True
    else:
        logger.warning("\n⚠️ 部分检查未通过，请根据上方日志修复")
        return False

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
