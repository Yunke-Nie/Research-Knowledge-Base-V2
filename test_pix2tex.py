"""
pix2tex 图片数学公式识别测试脚本
使用 pix2tex 识别图片中的数学公式并转换为 LaTeX 格式
参照 backend/formula_latex_ocr.py 的逻辑实现
"""

import os
from typing import Optional
from PIL import Image
from loguru import logger


def test_pix2tex(image_path: str, model_path: Optional[str] = None) -> Optional[str]:
    """
    使用 pix2tex 识别图片中的数学公式

    Args:
        image_path: 图片路径
        model_path: 模型权重文件路径（可选，例如：./pix2tex_weights/weights.pth）

    Returns:
        str: 识别出的 LaTeX 公式，失败返回 None
    """
    # 检查图片文件是否存在
    if not os.path.exists(image_path):
        logger.error(f"图片文件不存在: {image_path}")
        return None

    try:
        from pix2tex.cli import LatexOCR

        logger.info("正在初始化 pix2tex LaTeX OCR...")

        # 初始化模型（使用三层回退机制，参照 formula_latex_ocr.py）
        model = None

        # 如果指定了模型路径
        if model_path and os.path.exists(model_path):
            logger.info(f"使用指定的模型路径: {model_path}")

            # 方式1：通过 arguments 参数
            try:
                from argparse import Namespace
                args = Namespace()
                args.checkpoint = model_path
                model = LatexOCR(arguments=args)
                logger.info("✅ 使用 arguments 参数初始化成功")
            except Exception as e1:
                logger.debug(f"尝试使用 arguments 参数失败: {e1}")

                # 方式2：设置环境变量后初始化
                try:
                    os.environ['PIX2TEX_CHECKPOINT'] = model_path
                    model = LatexOCR()
                    logger.info("✅ 使用环境变量初始化成功")
                except Exception as e2:
                    logger.debug(f"尝试使用环境变量失败: {e2}")
                    model = None

        # 如果上述方式都失败，或者没有指定模型路径，使用默认初始化
        if model is None:
            logger.info("使用默认模型路径初始化")
            model = LatexOCR()
            logger.info("✅ 使用默认路径初始化成功")

        # 打开并预处理图片
        logger.info(f"正在识别图片: {image_path}")
        image = Image.open(image_path)

        # 转换为RGB模式
        if image.mode != 'RGB':
            image = image.convert('RGB')

        # 检查图片尺寸
        width, height = image.size
        logger.info(f"图片尺寸: {width}x{height}")

        if width < 20 or height < 20:
            logger.warning(f"图片尺寸过小，可能影响识别效果")

        # 识别公式
        latex_code = model(image)

        if latex_code and isinstance(latex_code, str):
            logger.info(f"✅ 识别成功")
            logger.info(f"LaTeX 代码: {latex_code}")
            return latex_code
        else:
            logger.warning("❌ 识别返回空结果")
            return None

    except ImportError:
        logger.error("❌ pix2tex 未安装！请运行: pip install pix2tex")
        return None
    except Exception as e:
        logger.error(f"❌ 识别失败: {type(e).__name__}: {str(e)}")
        import traceback
        traceback.print_exc()
        return None


def main():
    """主函数：演示如何使用 test_pix2tex"""

    print("="*60)
    print("pix2tex 公式识别测试工具")
    print("="*60)

    # 获取图片路径
    image_path = input("\n请输入图片路径: ").strip()
    image_path = image_path.strip('"').strip("'")

    # 询问是否使用自定义模型路径
    use_custom_model = input("是否使用自定义模型路径？(y/n，默认n): ").strip().lower()

    model_path = None
    if use_custom_model == 'y':
        model_path = input("请输入模型权重文件路径 (例如: ./pix2tex_weights/weights.pth): ").strip()
        model_path = model_path.strip('"').strip("'")

        if not os.path.exists(model_path):
            print(f"⚠️  警告: 模型文件不存在 ({model_path})，将使用默认路径")
            model_path = None

    print("\n" + "="*60)

    # 调用识别函数
    result = test_pix2tex(image_path, model_path)

    print("="*60)

    if result:
        print("\n识别结果:")
        print("-"*60)
        print(result)
        print("-"*60)

        # 保存结果到文件
        output_file = "pix2tex_result.txt"
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(f"图片路径: {image_path}\n")
            if model_path:
                f.write(f"模型路径: {model_path}\n")
            f.write(f"LaTeX 公式: {result}\n")

        print(f"\n✅ 结果已保存到: {output_file}")
    else:
        print("\n❌ 识别失败，请检查日志输出")


if __name__ == "__main__":
    main()
