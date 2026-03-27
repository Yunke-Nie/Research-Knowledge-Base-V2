import fitz
from loguru import logger
from formula_detector_ml import Pix2TextFormulaDetector


def test_pix2text_detection(pdf_path: str):
    """测试Pix2Text检测"""
    logger.info("=" * 60)
    logger.info("开始测试Pix2Text公式检测")
    logger.info(f"PDF文件: {pdf_path}")
    logger.info("=" * 60)

    # 初始化检测器
    detector = Pix2TextFormulaDetector(use_gpu=True)

    if not detector.enabled:
        logger.error("❌ Pix2Text初始化失败，无法进行测试")
        return

    # 打开PDF
    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        logger.error(f"❌ 打开PDF失败: {e}")
        return

    total_formulas = 0

    # 遍历每一页
    for page_num, page in enumerate(doc):
        logger.info(f"\n{'='*60}")
        logger.info(f"测试页面 {page_num + 1}/{len(doc)}")
        logger.info(f"{'='*60}")

        # 检测公式
        formulas = detector.detect_formulas_in_page(page)
        total_formulas += len(formulas)

        if not formulas:
            logger.info("  未检测到公式")
            continue

        # 打印每个检测到的公式
        for i, formula in enumerate(formulas, 1):
            logger.info(f"\n  公式 {i}:")
            logger.info(f"    位置: {formula['bbox']}")
            logger.info(f"    置信度: {formula['confidence']:.2f}")
            logger.info(f"    类型: {formula.get('type', 'unknown')}")

            latex = formula.get('latex', 'N/A')
            if latex and len(latex) > 100:
                latex = latex[:100] + "..."
            logger.info(f"    LaTeX: {latex}")

    # 总结
    logger.info(f"\n{'='*60}")
    logger.info(f"测试完成")
    logger.info(f"总页数: {len(doc)}")
    logger.info(f"检测到公式总数: {total_formulas}")
    logger.info(f"{'='*60}")

    doc.close()


if __name__ == "__main__":
    import sys
    import os

    # 如果提供了命令行参数，使用参数指定的PDF路径
    if len(sys.argv) > 1:
        pdf_path = sys.argv[1]
    else:
        # 默认使用test_data中的PDF（如果存在）
        test_pdf_dir = os.path.join(os.path.dirname(__file__), "..", "test_data")

        # 查找第一个PDF文件
        pdf_path = None
        if os.path.exists(test_pdf_dir):
            for file in os.listdir(test_pdf_dir):
                if file.endswith(".pdf"):
                    pdf_path = os.path.join(test_pdf_dir, file)
                    break

        if not pdf_path:
            logger.error("❌ 未找到测试PDF文件")
            logger.info("用法: python test_formula_detection.py <PDF文件路径>")
            sys.exit(1)

    # 检查文件是否存在
    if not os.path.exists(pdf_path):
        logger.error(f"❌ PDF文件不存在: {pdf_path}")
        sys.exit(1)

    # 运行测试
    test_pix2text_detection(pdf_path)
