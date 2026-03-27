#!/usr/bin/env python3
"""
PDF 处理方法对比测试脚本

对比两种方法处理同一 PDF 文件的效果：
1. UnstructuredLoader + Tesseract OCR（本地）
2. GPT-4o Vision Model（在线 API）
"""

import os
import sys
import time
import asyncio
from pathlib import Path
from typing import List, Dict, Any
import base64
import io

# 添加当前目录到路径
sys.path.insert(0, str(Path(__file__).parent))

# 导入环境配置
from env_config import setup_environment
setup_environment()

from dotenv import load_dotenv
from loguru import logger
import fitz  # PyMuPDF
from PIL import Image

# LangChain imports
from langchain_unstructured import UnstructuredLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage

# 加载环境变量
load_dotenv(override=True)

# ============ 配置部分 ============
PDF_PATH = "/root/why/langchain/OCR_RAG/test_data/GB 17761-2024（最重要之一）.pdf"
MAX_PAGES_FOR_VISION = 10  # GPT-4o 处理的最大页数（避免成本过高）

# ============ 工具函数 ============

def detect_garbled_text(text: str) -> float:
    """
    检测文本中的乱码比例
    返回乱码字符占比（0.0-1.0）
    """
    if not text:
        return 1.0

    # 常见乱码特征
    garbled_chars = 0
    total_chars = len(text)

    for char in text:
        # 检测不可打印字符、特殊符号等
        if ord(char) > 127 and not ('\u4e00' <= char <= '\u9fff'):  # 非中文且超出 ASCII
            garbled_chars += 1

    return garbled_chars / total_chars if total_chars > 0 else 0


def calculate_text_quality(text: str) -> Dict[str, Any]:
    """
    计算文本质量指标
    """
    return {
        "total_chars": len(text),
        "total_lines": len(text.split('\n')),
        "garbled_ratio": detect_garbled_text(text),
        "has_content": len(text.strip()) > 0
    }


# ============ 方法 1：UnstructuredLoader + OCR ============

def method1_unstructured_ocr(pdf_path: str) -> Dict[str, Any]:
    """
    使用 UnstructuredLoader + Tesseract OCR 处理 PDF
    """
    logger.info("=" * 60)
    logger.info("方法 1：UnstructuredLoader + Tesseract OCR")
    logger.info("=" * 60)

    start_time = time.time()

    try:
        # 配置 UnstructuredLoader（与 pdf_processor.py 一致）
        loader = UnstructuredLoader(
            file_path=pdf_path,
            partition_via_api=False,
            strategy="hi_res",
            extract_images_in_pdf=True,
            infer_table_structure=True,
            languages=["chi_sim"],  # 使用简体中文 OCR
            chunking_strategy="by_title"
        )

        # 加载文档
        logger.info("开始加载 PDF...")
        documents = []
        for doc in loader.lazy_load():
            documents.append(doc)

        # 合并文本
        full_text = "\n\n".join([doc.page_content for doc in documents])

        # 文本分割
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=200,
            separators=["\n\n", "\n", " ", ""]
        )
        text_chunks = text_splitter.split_text(full_text)

        elapsed_time = time.time() - start_time

        # 计算质量指标
        quality = calculate_text_quality(full_text)

        logger.info(f"✅ 处理完成！耗时：{elapsed_time:.2f} 秒")
        logger.info(f"   提取字符数：{quality['total_chars']:,}")
        logger.info(f"   文本块数：{len(text_chunks)}")
        logger.info(f"   乱码比例：{quality['garbled_ratio']:.2%}")

        return {
            "method": "UnstructuredLoader + OCR",
            "success": True,
            "elapsed_time": elapsed_time,
            "full_text": full_text,
            "text_chunks": text_chunks,
            "document_count": len(documents),
            "chunk_count": len(text_chunks),
            "quality": quality,
            "cost": 0.0,  # 本地处理，免费
            "preview": full_text[:500] if full_text else ""
        }

    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"❌ 方法 1 失败：{e}")
        return {
            "method": "UnstructuredLoader + OCR",
            "success": False,
            "elapsed_time": elapsed_time,
            "error": str(e),
            "full_text": "",
            "quality": {"total_chars": 0, "garbled_ratio": 1.0}
        }


# ============ 方法 2：GPT-4o Vision Model ============

def extract_pdf_pages_as_images(pdf_path: str, max_pages: int = 10) -> List[str]:
    """
    将 PDF 每页转换为 base64 编码的图像
    """
    try:
        pdf_document = fitz.open(pdf_path)
        total_pages = len(pdf_document)
        pages_to_extract = min(max_pages, total_pages)

        logger.info(f"PDF 总页数：{total_pages}，将处理前 {pages_to_extract} 页")

        images = []
        for page_num in range(pages_to_extract):
            page = pdf_document.load_page(page_num)

            # 提高分辨率以获得更好的 OCR 效果
            mat = fitz.Matrix(2.0, 2.0)  # 2倍缩放
            pix = page.get_pixmap(matrix=mat)

            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

            # 转换为 base64
            buffer = io.BytesIO()
            img.save(buffer, format="PNG")
            base64_image = base64.b64encode(buffer.getvalue()).decode("utf-8")
            images.append(base64_image)

            logger.info(f"  已转换第 {page_num + 1}/{pages_to_extract} 页")

        pdf_document.close()
        return images

    except Exception as e:
        logger.error(f"PDF 转图像失败：{e}")
        return []


async def method2_gpt4o_vision(pdf_path: str, max_pages: int = 10) -> Dict[str, Any]:
    """
    使用 GPT-4o Vision Model 处理 PDF
    """
    logger.info("=" * 60)
    logger.info("方法 2：GPT-4o Vision Model")
    logger.info("=" * 60)

    start_time = time.time()

    try:
        # 1. 转换 PDF 为图像
        logger.info("步骤 1：转换 PDF 页面为图像...")
        images = extract_pdf_pages_as_images(pdf_path, max_pages)

        if not images:
            raise Exception("无法提取 PDF 图像")

        # 2. 初始化 GPT-4o 模型
        logger.info("步骤 2：初始化 GPT-4o 模型...")
        model = ChatOpenAI(
            model="gpt-4o",
            api_key=os.getenv("OPENAI_API_KEY"),
            base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            temperature=0.1,  # 降低温度以获得更准确的提取
            max_tokens=4096
        )

        # 3. 逐页发送图像并提取文本
        logger.info("步骤 3：使用 GPT-4o 提取文本...")
        extracted_pages = []
        total_tokens = 0

        for i, base64_img in enumerate(images):
            logger.info(f"  处理第 {i + 1}/{len(images)} 页...")

            # 构建多模态消息
            message = HumanMessage(
                content=[
                    {
                        "type": "text",
                        "text": """请仔细识别这个PDF页面中的所有文本内容，并按照原始格式返回。

要求：
1. 提取所有可见的文字，包括标题、正文、表格、图表说明等
2. 尽可能保持原始排版格式（如换行、段落）
3. 如果有表格，请保留表格结构
4. 不要添加任何解释或注释，只返回提取的文本
5. 如果某些字符不清晰，使用[?]标记

直接返回提取的文本："""
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{base64_img}"
                        }
                    }
                ]
            )

            # 发送请求
            response = await model.ainvoke([message])
            page_text = response.content

            # 估算 token 使用（粗略估算：图像约1000 tokens，文本按字符数）
            estimated_tokens = 1000 + len(page_text) // 4
            total_tokens += estimated_tokens

            extracted_pages.append(f"--- 第 {i + 1} 页 ---\n{page_text}")
            logger.info(f"    提取了 {len(page_text)} 个字符")

        # 4. 合并所有页面
        full_text = "\n\n".join(extracted_pages)

        elapsed_time = time.time() - start_time

        # 计算质量指标
        quality = calculate_text_quality(full_text)

        # 估算成本（GPT-4o 价格：输入 $2.5/1M tokens，输出 $10/1M tokens）
        input_cost = (total_tokens * 0.8) * 2.5 / 1_000_000  # 80% 是输入
        output_cost = (total_tokens * 0.2) * 10 / 1_000_000  # 20% 是输出
        total_cost = input_cost + output_cost

        logger.info(f"✅ 处理完成！耗时：{elapsed_time:.2f} 秒")
        logger.info(f"   处理页数：{len(images)}")
        logger.info(f"   提取字符数：{quality['total_chars']:,}")
        logger.info(f"   估算 tokens：{total_tokens:,}")
        logger.info(f"   估算成本：${total_cost:.4f}")
        logger.info(f"   乱码比例：{quality['garbled_ratio']:.2%}")

        return {
            "method": "GPT-4o Vision",
            "success": True,
            "elapsed_time": elapsed_time,
            "full_text": full_text,
            "pages_processed": len(images),
            "quality": quality,
            "tokens_estimated": total_tokens,
            "cost": total_cost,
            "preview": full_text[:500] if full_text else ""
        }

    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.error(f"❌ 方法 2 失败：{e}")
        import traceback
        traceback.print_exc()
        return {
            "method": "GPT-4o Vision",
            "success": False,
            "elapsed_time": elapsed_time,
            "error": str(e),
            "full_text": "",
            "quality": {"total_chars": 0, "garbled_ratio": 1.0}
        }


# ============ 对比分析 ============

def compare_results(result1: Dict[str, Any], result2: Dict[str, Any]):
    """
    对比两种方法的结果
    """
    print("\n" + "=" * 80)
    print(" " * 25 + "PDF 处理方法对比报告")
    print("=" * 80)
    print(f"\n测试文件：{PDF_PATH}")
    print(f"测试时间：{time.strftime('%Y-%m-%d %H:%M:%S')}")

    # 方法 1 结果
    print("\n" + "-" * 80)
    print("【方法 1：UnstructuredLoader + Tesseract OCR】")
    print("-" * 80)
    if result1['success']:
        print(f"✅ 状态：成功")
        print(f"⏱️  处理时间：{result1['elapsed_time']:.2f} 秒")
        print(f"📄 提取字符数：{result1['quality']['total_chars']:,}")
        print(f"📑 文档块数：{result1.get('document_count', 0)}")
        print(f"✂️  分块数：{result1.get('chunk_count', 0)}")
        print(f"🔍 乱码比例：{result1['quality']['garbled_ratio']:.2%}")
        print(f"💰 成本：免费（本地处理）")
        print(f"\n📝 文本预览（前 500 字符）：\n{result1['preview']}")
    else:
        print(f"❌ 状态：失败")
        print(f"⚠️  错误：{result1.get('error', 'Unknown error')}")

    # 方法 2 结果
    print("\n" + "-" * 80)
    print("【方法 2：GPT-4o Vision Model】")
    print("-" * 80)
    if result2['success']:
        print(f"✅ 状态：成功")
        print(f"⏱️  处理时间：{result2['elapsed_time']:.2f} 秒")
        print(f"📄 提取字符数：{result2['quality']['total_chars']:,}")
        print(f"📑 处理页数：{result2.get('pages_processed', 0)}")
        print(f"🔍 乱码比例：{result2['quality']['garbled_ratio']:.2%}")
        print(f"🤖 估算 Tokens：{result2.get('tokens_estimated', 0):,}")
        print(f"💰 估算成本：${result2.get('cost', 0):.4f}")
        print(f"\n📝 文本预览（前 500 字符）：\n{result2['preview']}")
    else:
        print(f"❌ 状态：失败")
        print(f"⚠️  错误：{result2.get('error', 'Unknown error')}")

    # 对比分析
    print("\n" + "=" * 80)
    print("【对比分析】")
    print("=" * 80)

    if result1['success'] and result2['success']:
        # 速度对比
        faster = "方法 1" if result1['elapsed_time'] < result2['elapsed_time'] else "方法 2"
        speedup = max(result1['elapsed_time'], result2['elapsed_time']) / min(result1['elapsed_time'], result2['elapsed_time'])
        print(f"⚡ 速度对比：{faster} 更快（快 {speedup:.2f}x）")

        # 文本长度对比
        len1 = result1['quality']['total_chars']
        len2 = result2['quality']['total_chars']
        print(f"📏 文本长度：方法1 {len1:,} vs 方法2 {len2:,} 字符")

        # 质量对比
        garbled1 = result1['quality']['garbled_ratio']
        garbled2 = result2['quality']['garbled_ratio']
        better_quality = "方法 1" if garbled1 < garbled2 else "方法 2"
        print(f"✨ 文本质量：{better_quality} 更好（乱码更少）")

        # 成本对比
        print(f"💵 成本：方法1 免费 vs 方法2 ${result2.get('cost', 0):.4f}")

        # 推荐
        print("\n【推荐使用】")
        if garbled1 < 0.1 and result1['elapsed_time'] < result2['elapsed_time']:
            print("✅ 推荐使用「方法 1：UnstructuredLoader + OCR」")
            print("   理由：免费、速度快、质量可接受")
        elif garbled2 < garbled1 * 0.5:  # 方法2 乱码显著更少
            print("✅ 推荐使用「方法 2：GPT-4o Vision」")
            print("   理由：文本质量明显更好，值得付费")
        else:
            print("⚖️  两种方法各有优劣，建议根据具体需求选择")
    else:
        print("⚠️  无法完整对比（某个方法失败）")

    print("\n" + "=" * 80)


# ============ 主函数 ============

async def main():
    """
    主测试流程
    """
    logger.info("开始 PDF 处理方法对比测试")
    logger.info(f"测试文件：{PDF_PATH}")

    # 检查文件是否存在
    if not os.path.exists(PDF_PATH):
        logger.error(f"❌ 文件不存在：{PDF_PATH}")
        print(f"\n❌ 错误：找不到测试文件")
        print(f"   请确认路径：{PDF_PATH}")
        return

    # 执行方法 1
    result1 = method1_unstructured_ocr(PDF_PATH)

    # 执行方法 2
    result2 = await method2_gpt4o_vision(PDF_PATH, max_pages=MAX_PAGES_FOR_VISION)

    # 对比结果
    compare_results(result1, result2)

    # 保存详细结果（可选）
    output_dir = Path(__file__).parent / "comparison_results"
    output_dir.mkdir(exist_ok=True)

    if result1['success']:
        with open(output_dir / "method1_unstructured.txt", "w", encoding="utf-8") as f:
            f.write(result1['full_text'])
        logger.info(f"方法1 完整文本已保存到：{output_dir / 'method1_unstructured.txt'}")

    if result2['success']:
        with open(output_dir / "method2_gpt4o.txt", "w", encoding="utf-8") as f:
            f.write(result2['full_text'])
        logger.info(f"方法2 完整文本已保存到：{output_dir / 'method2_gpt4o.txt'}")

    logger.info("✅ 对比测试完成！")


if __name__ == "__main__":
    asyncio.run(main())
