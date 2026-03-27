"""
OCR 引擎对比测试脚本
对比 PaddleOCR 和 pix2tex 的公式识别效果
"""

import os
import time
from typing import Optional, Dict, Any
from PIL import Image
from loguru import logger


class OCRComparator:
    """OCR 引擎对比测试工具"""

    def __init__(self, pix2tex_weights_path: Optional[str] = None):
        """
        初始化对比工具

        Args:
            pix2tex_weights_path: pix2tex 权重文件目录
        """
        self.pix2tex_weights_path = pix2tex_weights_path
        self.paddleocr_engine = None
        self.pix2tex_engine = None

        # 初始化 PaddleOCR
        self._init_paddleocr()

        # 初始化 pix2tex
        self._init_pix2tex()

    def _init_paddleocr(self):
        """初始化 PaddleOCR"""
        try:
            from paddleocr import PaddleOCR

            logger.info("正在初始化 PaddleOCR...")
            self.paddleocr_engine = PaddleOCR(
                use_angle_cls=True,
                lang="ch",  # 中文模型
                show_log=False
            )
            logger.info("✅ PaddleOCR 初始化成功")

        except ImportError:
            logger.error("❌ PaddleOCR 未安装！请运行: pip install paddlepaddle paddleocr")
            self.paddleocr_engine = None
        except Exception as e:
            logger.error(f"❌ PaddleOCR 初始化失败: {e}")
            self.paddleocr_engine = None

    def _init_pix2tex(self):
        """初始化 pix2tex"""
        try:
            from pix2tex.cli import LatexOCR
            from argparse import Namespace

            logger.info("正在初始化 pix2tex...")

            # 使用三层回退机制
            model = None

            if self.pix2tex_weights_path:
                weights_file = os.path.join(self.pix2tex_weights_path, "weights.pth")

                if os.path.exists(weights_file):
                    logger.info(f"使用指定的权重路径: {weights_file}")

                    # 方式1：通过 arguments 参数
                    try:
                        args = Namespace()
                        args.checkpoint = weights_file
                        model = LatexOCR(arguments=args)
                        logger.info("✅ pix2tex 使用 arguments 参数初始化成功")
                    except Exception as e1:
                        logger.debug(f"尝试使用 arguments 参数失败: {e1}")

                        # 方式2：设置环境变量
                        try:
                            os.environ['PIX2TEX_CHECKPOINT'] = weights_file
                            model = LatexOCR()
                            logger.info("✅ pix2tex 使用环境变量初始化成功")
                        except Exception as e2:
                            logger.debug(f"尝试使用环境变量失败: {e2}")
                            model = None

            # 方式3：默认初始化
            if model is None:
                logger.info("使用默认路径初始化 pix2tex")
                model = LatexOCR()
                logger.info("✅ pix2tex 使用默认路径初始化成功")

            self.pix2tex_engine = model

        except ImportError:
            logger.error("❌ pix2tex 未安装！请运行: pip install pix2tex")
            self.pix2tex_engine = None
        except Exception as e:
            logger.error(f"❌ pix2tex 初始化失败: {e}")
            import traceback
            traceback.print_exc()
            self.pix2tex_engine = None

    def recognize_with_paddleocr(self, image_path: str) -> Dict[str, Any]:
        """
        使用 PaddleOCR 识别图片

        Args:
            image_path: 图片路径

        Returns:
            识别结果字典
        """
        result = {
            "engine": "PaddleOCR",
            "success": False,
            "text": None,
            "time_ms": 0,
            "error": None
        }

        if self.paddleocr_engine is None:
            result["error"] = "PaddleOCR 未初始化"
            return result

        try:
            logger.info(f"PaddleOCR 开始识别: {image_path}")
            start_time = time.time()

            # 执行 OCR
            ocr_result = self.paddleocr_engine.ocr(image_path, cls=True)

            end_time = time.time()
            result["time_ms"] = int((end_time - start_time) * 1000)

            # 提取文本
            if ocr_result and len(ocr_result) > 0:
                texts = []
                for line in ocr_result[0]:
                    if line and len(line) > 1:
                        text = line[1][0]  # line[1] 是 (text, confidence)
                        confidence = line[1][1]
                        texts.append(f"{text} (置信度: {confidence:.2f})")

                result["text"] = "\n".join(texts)
                result["success"] = True
                logger.info(f"✅ PaddleOCR 识别成功，耗时 {result['time_ms']}ms")
            else:
                result["error"] = "未检测到文本"
                logger.warning("⚠️ PaddleOCR 未检测到文本")

        except Exception as e:
            result["error"] = str(e)
            logger.error(f"❌ PaddleOCR 识别失败: {e}")
            import traceback
            traceback.print_exc()

        return result

    def recognize_with_pix2tex(self, image_path: str) -> Dict[str, Any]:
        """
        使用 pix2tex 识别图片

        Args:
            image_path: 图片路径

        Returns:
            识别结果字典
        """
        result = {
            "engine": "pix2tex",
            "success": False,
            "text": None,
            "time_ms": 0,
            "error": None
        }

        if self.pix2tex_engine is None:
            result["error"] = "pix2tex 未初始化"
            return result

        try:
            logger.info(f"pix2tex 开始识别: {image_path}")
            start_time = time.time()

            # 打开图片
            image = Image.open(image_path)

            # 转换为 RGB
            if image.mode != 'RGB':
                image = image.convert('RGB')

            # 识别公式
            latex_code = self.pix2tex_engine(image)

            end_time = time.time()
            result["time_ms"] = int((end_time - start_time) * 1000)

            if latex_code and isinstance(latex_code, str):
                result["text"] = latex_code
                result["success"] = True
                logger.info(f"✅ pix2tex 识别成功，耗时 {result['time_ms']}ms")
            else:
                result["error"] = "识别返回空结果"
                logger.warning("⚠️ pix2tex 识别返回空结果")

        except Exception as e:
            result["error"] = str(e)
            logger.error(f"❌ pix2tex 识别失败: {e}")
            import traceback
            traceback.print_exc()

        return result

    def compare(self, image_path: str) -> Dict[str, Any]:
        """
        对比测试两个 OCR 引擎

        Args:
            image_path: 图片路径

        Returns:
            对比结果字典
        """
        logger.info("="*70)
        logger.info(f"开始对比测试")
        logger.info(f"测试图片: {image_path}")
        logger.info("="*70)

        # 检查图片是否存在
        if not os.path.exists(image_path):
            logger.error(f"❌ 图片文件不存在: {image_path}")
            return {
                "image_path": image_path,
                "error": "图片文件不存在"
            }

        # 获取图片信息
        try:
            img = Image.open(image_path)
            width, height = img.size
            logger.info(f"图片尺寸: {width}x{height}, 模式: {img.mode}")
        except Exception as e:
            logger.error(f"❌ 无法读取图片: {e}")
            return {
                "image_path": image_path,
                "error": f"无法读取图片: {e}"
            }

        # 测试 PaddleOCR
        logger.info("\n" + "-"*70)
        logger.info("【测试 1】 PaddleOCR")
        logger.info("-"*70)
        paddleocr_result = self.recognize_with_paddleocr(image_path)

        # 测试 pix2tex
        logger.info("\n" + "-"*70)
        logger.info("【测试 2】 pix2tex")
        logger.info("-"*70)
        pix2tex_result = self.recognize_with_pix2tex(image_path)

        # 汇总结果
        comparison_result = {
            "image_path": image_path,
            "image_size": f"{width}x{height}",
            "paddleocr": paddleocr_result,
            "pix2tex": pix2tex_result
        }

        return comparison_result


def print_comparison_result(result: Dict[str, Any]):
    """打印对比结果"""
    print("\n" + "="*70)
    print("OCR 引擎对比测试结果")
    print("="*70)

    print(f"\n📁 测试图片: {result.get('image_path', 'N/A')}")
    print(f"📐 图片尺寸: {result.get('image_size', 'N/A')}")

    # PaddleOCR 结果
    print("\n" + "-"*70)
    print("【引擎 1】 PaddleOCR")
    print("-"*70)
    paddle_result = result.get("paddleocr", {})
    if paddle_result.get("success"):
        print(f"✅ 识别成功")
        print(f"⏱️  耗时: {paddle_result.get('time_ms', 0)}ms")
        print(f"\n识别结果:")
        print(paddle_result.get("text", "N/A"))
    else:
        print(f"❌ 识别失败")
        print(f"错误信息: {paddle_result.get('error', 'N/A')}")

    # pix2tex 结果
    print("\n" + "-"*70)
    print("【引擎 2】 pix2tex")
    print("-"*70)
    pix2tex_result = result.get("pix2tex", {})
    if pix2tex_result.get("success"):
        print(f"✅ 识别成功")
        print(f"⏱️  耗时: {pix2tex_result.get('time_ms', 0)}ms")
        print(f"\nLaTeX 公式:")
        print(pix2tex_result.get("text", "N/A"))
    else:
        print(f"❌ 识别失败")
        print(f"错误信息: {pix2tex_result.get('error', 'N/A')}")

    # 对比分析
    print("\n" + "="*70)
    print("📊 对比分析")
    print("="*70)

    paddle_success = paddle_result.get("success", False)
    pix2tex_success = pix2tex_result.get("success", False)

    if paddle_success and pix2tex_success:
        paddle_time = paddle_result.get("time_ms", 0)
        pix2tex_time = pix2tex_result.get("time_ms", 0)

        print(f"✅ 两个引擎都识别成功")
        print(f"\n速度对比:")
        print(f"  - PaddleOCR: {paddle_time}ms")
        print(f"  - pix2tex:   {pix2tex_time}ms")

        if paddle_time < pix2tex_time:
            diff = pix2tex_time - paddle_time
            print(f"  → PaddleOCR 快 {diff}ms ({diff/pix2tex_time*100:.1f}%)")
        else:
            diff = paddle_time - pix2tex_time
            print(f"  → pix2tex 快 {diff}ms ({diff/paddle_time*100:.1f}%)")

        print(f"\n输出格式:")
        print(f"  - PaddleOCR: 纯文本（带置信度）")
        print(f"  - pix2tex:   LaTeX 格式（专用于数学公式）")

    elif paddle_success:
        print(f"⚠️ 只有 PaddleOCR 识别成功")
        print(f"   pix2tex 可能更适合数学公式图片")

    elif pix2tex_success:
        print(f"⚠️ 只有 pix2tex 识别成功")
        print(f"   该图片可能包含数学公式")

    else:
        print(f"❌ 两个引擎都识别失败")

    print("="*70)


def save_comparison_result(result: Dict[str, Any], output_file: str = "ocr_comparison_result.txt"):
    """保存对比结果到文件"""
    with open(output_file, "w", encoding="utf-8") as f:
        f.write("="*70 + "\n")
        f.write("OCR 引擎对比测试结果\n")
        f.write("="*70 + "\n\n")

        f.write(f"测试图片: {result.get('image_path', 'N/A')}\n")
        f.write(f"图片尺寸: {result.get('image_size', 'N/A')}\n\n")

        # PaddleOCR 结果
        f.write("-"*70 + "\n")
        f.write("【引擎 1】 PaddleOCR\n")
        f.write("-"*70 + "\n")
        paddle_result = result.get("paddleocr", {})
        if paddle_result.get("success"):
            f.write(f"状态: ✅ 识别成功\n")
            f.write(f"耗时: {paddle_result.get('time_ms', 0)}ms\n\n")
            f.write(f"识别结果:\n{paddle_result.get('text', 'N/A')}\n\n")
        else:
            f.write(f"状态: ❌ 识别失败\n")
            f.write(f"错误: {paddle_result.get('error', 'N/A')}\n\n")

        # pix2tex 结果
        f.write("-"*70 + "\n")
        f.write("【引擎 2】 pix2tex\n")
        f.write("-"*70 + "\n")
        pix2tex_result = result.get("pix2tex", {})
        if pix2tex_result.get("success"):
            f.write(f"状态: ✅ 识别成功\n")
            f.write(f"耗时: {pix2tex_result.get('time_ms', 0)}ms\n\n")
            f.write(f"LaTeX 公式:\n{pix2tex_result.get('text', 'N/A')}\n\n")
        else:
            f.write(f"状态: ❌ 识别失败\n")
            f.write(f"错误: {pix2tex_result.get('error', 'N/A')}\n\n")

        f.write("="*70 + "\n")

    logger.info(f"✅ 对比结果已保存到: {output_file}")


def main():
    """主函数"""
    # 指定的测试参数
    test_image = "./eroor/微信图片_20251223135703_374_30.png"
    pix2tex_weights = "./pix2tex_weights"

    # 如果在远程服务器上，使用绝对路径
    if not os.path.exists(test_image):
        test_image = "/root/why/langchain/OCR_RAG/eroor/微信图片_20251223135703_374_30.png"
        pix2tex_weights = "/root/why/langchain/OCR_RAG/pix2tex_weights"

    logger.info("="*70)
    logger.info("OCR 引擎对比测试工具")
    logger.info("="*70)
    logger.info(f"测试图片: {test_image}")
    logger.info(f"pix2tex 权重: {pix2tex_weights}")
    logger.info("="*70 + "\n")

    # 创建对比工具
    comparator = OCRComparator(pix2tex_weights_path=pix2tex_weights)

    # 执行对比测试
    result = comparator.compare(test_image)

    # 打印结果
    print_comparison_result(result)

    # 保存结果
    save_comparison_result(result)


if __name__ == "__main__":
    main()
