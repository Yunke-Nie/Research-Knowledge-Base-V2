#!/usr/bin/env python3
"""
测试 Pix2Text analyzer API
验证是否可以单独检测公式位置
"""
from pix2text import Pix2Text
from PIL import Image
import fitz
import json
from loguru import logger

logger.info("=" * 80)
logger.info("测试 Pix2Text Analyzer API")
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

# 渲染为图像
logger.info("\n3. 渲染页面为图像...")
mat = fitz.Matrix(2, 2)
pix = page.get_pixmap(matrix=mat)
img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
logger.info(f"✅ 图像尺寸: {img.size}")

# ========== 测试 analyzer 属性 ==========
logger.info("\n" + "=" * 80)
logger.info("测试: p2t.analyzer() 方法")
logger.info("=" * 80)

if hasattr(p2t, 'analyzer'):
    logger.info("✅ p2t 有 analyzer 属性")
    logger.info(f"   类型: {type(p2t.analyzer)}")

    try:
        # 调用 analyzer 检测公式
        logger.info("\n调用 analyzer(img)...")
        mfd_result = p2t.analyzer(img)

        logger.info(f"✅ 返回类型: {type(mfd_result)}")

        # 解析结果
        if isinstance(mfd_result, dict):
            logger.info(f"✅ 返回字典，键: {list(mfd_result.keys())}")

            # 查找公式检测结果
            if 'detected_texts' in mfd_result:
                texts = mfd_result['detected_texts']
                logger.info(f"✅ 检测到 {len(texts)} 个文本/公式区域")

                # 显示前3个
                for i, item in enumerate(texts[:3]):
                    logger.info(f"\n区域 {i}:")
                    logger.info(f"  类型: {item.get('type', '未知')}")
                    logger.info(f"  位置: {item.get('position', item.get('box', item.get('bbox')))}")
                    logger.info(f"  置信度: {item.get('score', '未知')}")

            # 保存完整结果
            with open("test_analyzer_result.json", "w", encoding="utf-8") as f:
                json.dump(mfd_result, f, ensure_ascii=False, indent=2, default=str)
            logger.info("\n✅ 完整结果已保存到 test_analyzer_result.json")

        elif isinstance(mfd_result, list):
            logger.info(f"✅ 返回列表，长度: {len(mfd_result)}")

            # 显示前3个
            for i, item in enumerate(mfd_result[:3]):
                logger.info(f"\n区域 {i}:")
                logger.info(f"  内容: {item}")

            # 保存完整结果
            with open("test_analyzer_result.json", "w", encoding="utf-8") as f:
                json.dump(mfd_result, f, ensure_ascii=False, indent=2, default=str)
            logger.info("\n✅ 完整结果已保存到 test_analyzer_result.json")

        else:
            logger.info(f"返回值: {mfd_result}")

    except Exception as e:
        logger.error(f"❌ analyzer() 调用失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
else:
    logger.error("❌ p2t 没有 analyzer 属性")

logger.info("\n" + "=" * 80)
logger.info("测试完成")
logger.info("=" * 80)
