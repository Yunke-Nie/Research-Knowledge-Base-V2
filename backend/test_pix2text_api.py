#!/usr/bin/env python3
"""
测试 pix2text API 用法
用于确定正确的 API 调用方式和返回格式
"""
from pix2text import Pix2Text
from PIL import Image, ImageEnhance
import fitz
import json
from loguru import logger

logger.info("=" * 80)
logger.info("测试 Pix2Text API")
logger.info("=" * 80)

# 初始化 Pix2Text
logger.info("\n1. 初始化 Pix2Text...")
p2t = Pix2Text.from_config(
    analyzer_config=dict(
        model_name='mfd',
        providers=['CUDAExecutionProvider', 'CPUExecutionProvider']
    ),
    formula_ocr_config=dict(
        model_name='mfr',
        model_backend='onnx',
        providers=['CUDAExecutionProvider', 'CPUExecutionProvider']
    )
)
logger.info("✅ 初始化完成")

# 打开测试 PDF
logger.info("\n2. 读取测试 PDF...")
pdf_path = "../test_data/test_01.pdf"
pdf = fitz.open(pdf_path)
page = pdf[0]
logger.info(f"✅ 打开 PDF: {pdf_path}, 页数: {len(pdf)}")

# 渲染为图像
logger.info("\n3. 渲染页面为图像...")
mat = fitz.Matrix(2, 2)
pix = page.get_pixmap(matrix=mat)
img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
logger.info(f"✅ 图像尺寸: {img.size}")

# 图像预处理
logger.info("\n4. 图像预处理...")
enhancer = ImageEnhance.Contrast(img)
img = enhancer.enhance(1.5)
enhancer = ImageEnhance.Sharpness(img)
img = enhancer.enhance(1.2)
logger.info("✅ 对比度和锐度增强完成")

# ========== 测试1：recognize() 方法 ==========
logger.info("\n" + "=" * 80)
logger.info("测试1: recognize() 方法（完整识别）")
logger.info("=" * 80)
try:
    result = p2t.recognize(img, resized_shape=768)
    logger.info(f"✅ 返回类型: {type(result)}")
    logger.info(f"✅ 返回结果结构:")

    if isinstance(result, dict):
        logger.info(f"   字典键: {list(result.keys())}")
        for key, value in result.items():
            if key == 'mfds' and isinstance(value, list):
                logger.info(f"   → {key}: 列表，长度={len(value)}")
                if len(value) > 0:
                    logger.info(f"      第一个元素: {value[0]}")
            else:
                value_str = str(value)[:100] + "..." if len(str(value)) > 100 else str(value)
                logger.info(f"   → {key}: {type(value).__name__} = {value_str}")
    elif isinstance(result, list):
        logger.info(f"   列表，长度={len(result)}")
        if len(result) > 0:
            logger.info(f"   第一个元素: {result[0]}")
    else:
        logger.info(f"   {result}")

    # 保存结果到文件
    with open("test_recognize_result.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, default=str)
    logger.info("✅ 结果已保存到 test_recognize_result.json")

except Exception as e:
    logger.error(f"❌ recognize() 失败: {e}")
    import traceback
    logger.error(traceback.format_exc())

# ========== 测试2：recognize_formula() 方法 ==========
logger.info("\n" + "=" * 80)
logger.info("测试2: recognize_formula() 方法（单个公式识别）")
logger.info("=" * 80)
try:
    result = p2t.recognize_formula(img, return_text=True)
    logger.info(f"✅ 返回类型: {type(result)}")
    logger.info(f"✅ 返回值: {result}")
except Exception as e:
    logger.error(f"❌ recognize_formula() 失败: {e}")
    import traceback
    logger.error(traceback.format_exc())

# ========== 测试3：analyzer 属性检查 ==========
logger.info("\n" + "=" * 80)
logger.info("测试3: 检查 analyzer 属性")
logger.info("=" * 80)
try:
    if hasattr(p2t, 'analyzer'):
        logger.info("✅ p2t 有 analyzer 属性")
        logger.info(f"   类型: {type(p2t.analyzer)}")

        # 尝试调用 analyzer
        try:
            mfd_result = p2t.analyzer(img)
            logger.info(f"✅ analyzer() 返回类型: {type(mfd_result)}")
            if isinstance(mfd_result, list):
                logger.info(f"   列表长度: {len(mfd_result)}")
                if len(mfd_result) > 0:
                    logger.info(f"   第一个元素: {mfd_result[0]}")
            else:
                logger.info(f"   值: {mfd_result}")
        except Exception as e:
            logger.warning(f"⚠️ analyzer() 调用失败: {e}")
    else:
        logger.warning("⚠️ p2t 没有 analyzer 属性")
except Exception as e:
    logger.error(f"❌ 检查 analyzer 失败: {e}")

# ========== 总结 ==========
logger.info("\n" + "=" * 80)
logger.info("测试完成")
logger.info("=" * 80)
logger.info("请查看 test_recognize_result.json 了解 recognize() 方法的详细返回格式")
