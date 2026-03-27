"""
数学公式LaTeX OCR识别器（基于 pix2tex）
"""
import os
from typing import Optional, Tuple
from PIL import Image, ImageOps
import io
from loguru import logger


class FormulaLatexOCR:
    """数学公式LaTeX OCR识别器"""

    def __init__(self, model_path: Optional[str] = None):
        """
        初始化pix2tex模型

        Args:
            model_path: 模型权重文件路径（可选）
        """
        try:
            from pix2tex.cli import LatexOCR
            from pix2tex.cli import in_model_path

            logger.info("正在初始化 pix2tex LaTeX OCR...")

            # 如果指定了模型路径，则设置环境变量或使用 arguments
            if model_path:
                logger.info(f"使用指定的模型路径: {model_path}")

                # 方式1：通过 arguments 参数（创建配置对象）
                try:
                    from argparse import Namespace
                    args = Namespace()
                    args.checkpoint = model_path
                    self.model = LatexOCR(arguments=args)
                except Exception as e1:
                    logger.debug(f"尝试使用 arguments 参数失败: {e1}")

                    # 方式2：设置环境变量后初始化
                    try:
                        # 设置 pix2tex 的模型路径环境变量
                        os.environ['PIX2TEX_CHECKPOINT'] = model_path
                        self.model = LatexOCR()
                    except Exception as e2:
                        logger.debug(f"尝试使用环境变量失败: {e2}")

                        # 方式3：直接初始化（pix2tex 会从默认路径加载）
                        logger.warning("无法指定模型路径，使用默认路径")
                        self.model = LatexOCR()
            else:
                logger.info("使用默认模型路径")
                self.model = LatexOCR()

            logger.info("✅ pix2tex LaTeX OCR 初始化成功")

        except ImportError:
            logger.error("❌ pix2tex 未安装！请运行: pip install 'pix2tex[gui]'")
            raise ImportError("pix2tex 未安装")
        except Exception as e:
            logger.error(f"❌ pix2tex 初始化失败: {e}")
            logger.error(f"→ 错误详情: {type(e).__name__}")
            if model_path:
                logger.error(f"→ 指定的模型路径: {model_path}")
            raise

    def _prepare_image(self, image: Image.Image) -> Image.Image:
        """基础预处理：灰度+自动对比度+尺寸归一化，提升pix2tex输入质量。"""
        gray = image.convert("L")
        gray = ImageOps.autocontrast(gray)

        longest = max(gray.size)
        min_target = 512
        max_target = 1280
        scale = 1.0

        if longest < min_target:
            scale = min_target / float(longest)
        elif longest > max_target:
            scale = max_target / float(longest)

        if scale != 1.0:
            new_size = (int(gray.width * scale), int(gray.height * scale))
            gray = gray.resize(new_size, Image.Resampling.LANCZOS)

        return gray.convert("RGB")

    def recognize_formula(self, image_bytes: bytes) -> Optional[str]:
        """
        识别图片中的数学公式，返回LaTeX代码

        Args:
            image_bytes: 图片字节数据

        Returns:
            LaTeX 代码字符串，失败返回 None
        """
        try:
            # 转换为PIL Image
            image = Image.open(io.BytesIO(image_bytes))

            # OCR预检查：验证图片尺寸
            width, height = image.size
            min_size = 20
            min_area = 400

            if width < min_size or height < min_size:
                logger.warning(f"图片尺寸过小 ({width}x{height})，跳过公式识别")
                return None

            if width * height < min_area:
                logger.warning(f"图片面积过小 ({width*height}px²)，跳过公式识别")
                return None

            # 轻量预处理：自适应对比度 + 合理缩放
            image = self._prepare_image(image)
            width, height = image.size

            logger.debug(f"准备识别公式: 预处理后尺寸={width}x{height}")

            # 识别公式
            latex_code = self.model(image)

            if latex_code and isinstance(latex_code, str):
                logger.debug(f"公式识别结果: {latex_code[:100]}...")
                return latex_code
            else:
                logger.warning("公式识别返回空结果")
                return None

        except Exception as e:
            logger.error(f"公式识别失败: {type(e).__name__}: {str(e)}")
            logger.debug(f"公式识别失败详情", exc_info=True)
            return None

    def recognize_formula_with_confidence(self, image_bytes: bytes) -> Tuple[Optional[str], float]:
        """
        返回 (LaTeX, 置信度)。pix2tex 未提供原生置信度时使用启发式。
        """
        latex = self.recognize_formula(image_bytes)
        return latex, (0.8 if latex else 0.0)
