from typing import List, Dict, Optional, Tuple
import numpy as np
from PIL import Image
import fitz  # PyMuPDF
from loguru import logger
from pix2text import Pix2Text, MathFormulaDetector  # ✅ 导入Pix2Text和MFD类


class Pix2TextFormulaDetector:
    """基于Pix2Text的公式检测器"""

    def __init__(self, use_gpu: bool = True):
        """
        初始化Pix2Text检测器

        Args:
            use_gpu: 是否使用GPU加速
        """
        self.enabled = False  # 先设为False

        try:
            # ✅ 确保使用国内镜像下载模型
            import os
            if not os.environ.get('HF_ENDPOINT'):
                os.environ['HF_ENDPOINT'] = 'https://hf-mirror.com'
                logger.info(f"🌐 设置HuggingFace镜像: {os.environ['HF_ENDPOINT']}")
            else:
                logger.info(f"🌐 HuggingFace镜像已配置: {os.environ['HF_ENDPOINT']}")

            logger.info("📦 正在初始化 Pix2Text 公式检测器...")
            logger.info(f"   GPU模式: {use_gpu}")

            # 根据GPU可用性选择providers
            providers = []
            if use_gpu:
                try:
                    import torch
                    if torch.cuda.is_available():
                        providers = ['CUDAExecutionProvider', 'CPUExecutionProvider']
                        logger.info("   ✅ 检测到CUDA，将使用GPU加速")
                    else:
                        providers = ['CPUExecutionProvider']
                        logger.warning("   ⚠️ CUDA不可用，回退到CPU")
                except ImportError:
                    providers = ['CPUExecutionProvider']
                    logger.warning("   ⚠️ PyTorch未安装，使用CPU")
            else:
                providers = ['CPUExecutionProvider']
                logger.info("   ℹ️ 使用CPU模式")

            # 初始化Pix2Text（会自动从配置的镜像下载模型）
            logger.info("   正在加载模型（首次运行会下载，请稍候）...")
            self.p2t = Pix2Text.from_config(
                analyzer_config=dict(
                    model_name='mfd',  # MFD: Math Formula Detection
                    providers=providers
                ),
                formula_ocr_config=dict(
                    model_name='mfr',  # MFR: Math Formula Recognition
                    model_backend='onnx',  # ONNX更稳定
                    providers=providers
                ),
            )

            # ✅ 新增：单独初始化 MFD 检测器用于公式位置检测
            logger.info("   正在初始化 MathFormulaDetector...")
            self.mfd = MathFormulaDetector()
            logger.info("   ✅ MathFormulaDetector 初始化成功")

            self.enabled = True
            logger.info(f"✅ Pix2Text 公式检测器初始化成功 (Provider: {providers[0]})")

        except ImportError as e:
            logger.error(f"❌ Pix2Text 导入失败: {e}")
            logger.error("→ 请安装: pip install pix2text>=1.0.0")
            logger.warning("⚠️ 将回退到布局分析方法")

        except Exception as e:
            logger.error(f"❌ Pix2Text 初始化失败: {e}")
            logger.error(f"   错误类型: {type(e).__name__}")

            # 详细错误分析
            error_msg = str(e).lower()
            if 'download' in error_msg or 'connection' in error_msg:
                logger.error("   可能原因: 模型下载失败")
                logger.error("   → 检查网络连接")
                logger.error(f"   → 确认镜像配置: HF_ENDPOINT={os.environ.get('HF_ENDPOINT', '未设置')}")
            elif 'cuda' in error_msg or 'tensorrt' in error_msg:
                logger.error("   可能原因: GPU/CUDA配置问题")
                logger.error("   → 尝试设置 use_gpu=False 使用CPU")
            elif 'onnx' in error_msg:
                logger.error("   可能原因: ONNX Runtime 未安装或版本不兼容")
                logger.error("   → 安装: pip install onnxruntime>=1.15.0")

            logger.warning("⚠️ 将回退到布局分析方法")

            # 打印完整堆栈（调试用）
            import traceback
            logger.debug(f"完整错误堆栈:\n{traceback.format_exc()}")

    def detect_formulas_in_page(
        self,
        pdf_page: fitz.Page,
        confidence_threshold: float = 0.5
    ) -> List[Dict]:
        """
        在PDF页面中检测公式

        Args:
            pdf_page: PyMuPDF页面对象
            confidence_threshold: 置信度阈值

        Returns:
            公式列表，每个公式包含:
            {
                "bbox": (x0, y0, x1, y1),  # 原始PDF坐标
                "confidence": float,
                "latex": str,  # LaTeX表达式(可选)
                "type": "inline" | "display"  # 行内/独立公式
            }
        """
        if not self.enabled:
            logger.debug("Pix2Text未启用，跳过ML检测")
            return []

        try:
            # 渲染页面为图像(2x分辨率)
            logger.debug(f"  渲染页面 {pdf_page.number + 1} 为图像（2x分辨率）...")
            mat = fitz.Matrix(2, 2)
            pix = pdf_page.get_pixmap(matrix=mat)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            logger.debug(f"  原始图像尺寸: {img.size}")

            # ✅ 图像预处理：提高检测准确率
            from PIL import ImageEnhance

            # 增强对比度
            enhancer = ImageEnhance.Contrast(img)
            img = enhancer.enhance(1.5)
            logger.debug("  ✓ 已增强对比度 (1.5x)")

            # 增强锐度
            enhancer = ImageEnhance.Sharpness(img)
            img = enhancer.enhance(1.2)
            logger.debug("  ✓ 已增强锐度 (1.2x)")

            # ✅ 新方案：使用 MathFormulaDetector.detect() 检测公式位置
            logger.debug(f"  调用 MathFormulaDetector 检测公式位置（置信度阈值={confidence_threshold}）...")
            mfd_result = self.mfd.detect(img)
            logger.debug(f"  MFD 返回类型: {type(mfd_result)}, 数量: {len(mfd_result) if isinstance(mfd_result, list) else 'N/A'}")

            formulas = []
            filtered_count = 0  # 置信度过滤计数
            content_filtered = 0  # 内容过滤计数

            # 处理 MFD 返回结果（应该是列表）
            if isinstance(mfd_result, list):
                logger.debug(f"  检测到 {len(mfd_result)} 个候选区域")

                for i, detection in enumerate(mfd_result):
                    # 获取置信度
                    score = detection.get('score', detection.get('confidence', 1.0))

                    # 过滤低置信度
                    if score < confidence_threshold:
                        filtered_count += 1
                        logger.debug(f"    ⊗ 跳过公式 {i}: 置信度 {score:.3f} < {confidence_threshold}")
                        continue

                    # 获取边界框
                    # 注意：box 是4个点的坐标数组 [[x0,y0], [x1,y1], [x2,y2], [x3,y3]]
                    box = detection.get('box', detection.get('bbox', detection.get('position')))
                    if box is None or len(box) < 4:
                        logger.warning(f"    ⚠️ 公式 {i} 缺少有效的 bbox")
                        continue

                    # 转换4点坐标为 bbox (x_min, y_min, x_max, y_max)
                    try:
                        if isinstance(box[0], (list, tuple, np.ndarray)):
                            # 格式：[[x0,y0], [x1,y1], [x2,y2], [x3,y3]]
                            box_array = np.array(box)
                            x_coords = box_array[:, 0]
                            y_coords = box_array[:, 1]
                            x_min, x_max = float(x_coords.min()), float(x_coords.max())
                            y_min, y_max = float(y_coords.min()), float(y_coords.max())
                        else:
                            # 格式：[x0, y0, x1, y1] (不太可能，但保留兼容)
                            x_min, y_min, x_max, y_max = float(box[0]), float(box[1]), float(box[2]), float(box[3])

                    except (IndexError, ValueError, TypeError) as e:
                        logger.warning(f"    ⚠️ 公式 {i} bbox 解析失败: {e}, box={box}")
                        continue

                    # 边界检查
                    x_min, y_min = max(0, x_min), max(0, y_min)
                    x_max, y_max = min(img.width, x_max), min(img.height, y_max)

                    if x_max <= x_min or y_max <= y_min:
                        logger.warning(f"    ⚠️ 公式 {i} bbox 无效: ({x_min}, {y_min}, {x_max}, {y_max})")
                        continue

                    # 裁剪公式区域
                    formula_img = img.crop((int(x_min), int(y_min), int(x_max), int(y_max)))
                    logger.debug(f"    裁剪区域: ({int(x_min)}, {int(y_min)}, {int(x_max)}, {int(y_max)}), 尺寸: {formula_img.size}")

                    # ✅ 使用 Pix2Text.recognize_formula() 识别单个公式的 LaTeX
                    try:
                        latex_result = self.p2t.recognize_formula(formula_img)

                        # 处理不同的返回格式
                        if isinstance(latex_result, dict):
                            latex = latex_result.get('text', latex_result.get('latex', ''))
                        elif isinstance(latex_result, str):
                            latex = latex_result
                        else:
                            latex = str(latex_result)

                        latex = latex.strip()

                    except Exception as e:
                        logger.warning(f"    ⚠️ 公式 {i} LaTeX 识别失败: {e}")
                        latex = ''

                    # ✅ 内容过滤：过滤单符号物理量
                    from config import settings
                    if settings.enable_formula_filter and latex:
                        if not is_complete_formula(latex, settings.formula_filter_min_length):
                            content_filtered += 1
                            logger.debug(f"    ⊗ 过滤公式 {i}: 简单符号 - {latex}")
                            continue  # 跳过该公式

                    # 转换回 PDF 坐标（除以2，因为渲染时用了2x）
                    pdf_bbox = (x_min / 2, y_min / 2, x_max / 2, y_max / 2)

                    # 判断公式类型
                    formula_type = self._classify_formula_type(pdf_bbox, pdf_page)

                    formulas.append({
                        'bbox': pdf_bbox,
                        'confidence': score,
                        'latex': latex,
                        'type': formula_type
                    })

                    logger.debug(f"    ✓ 公式 {i}: bbox={[f'{x:.1f}' for x in pdf_bbox]}, conf={score:.3f}, latex={latex[:50] if latex else 'N/A'}...")

            else:
                logger.error(f"  ❌ MFD 返回格式异常: {type(mfd_result)}")
                logger.debug(f"  原始结果: {mfd_result}")

            logger.info(
                f"✅ 公式检测完成: {len(formulas)} 个公式"
                f"（阈值={confidence_threshold}，置信度过滤={filtered_count}，内容过滤={content_filtered}）"
            )

            if len(formulas) == 0:
                if filtered_count > 0:
                    logger.warning(f"⚠️ 检测到 {filtered_count} 个公式但全部被置信度阈值过滤")
                    logger.warning(f"   → 当前阈值: {confidence_threshold}")
                    logger.warning(f"   → 建议：尝试降低阈值到 0.3 或更低")
                else:
                    logger.warning("⚠️ 未检测到任何公式，可能原因:")
                    logger.warning("   1. 页面确实无公式")
                    logger.warning("   2. 图像质量不够（尝试提高渲染分辨率）")
                    logger.warning("   3. 模型未正确加载或不适用")

            return formulas

        except Exception as e:
            logger.error(f"❌ Pix2Text 检测失败: {e}")
            import traceback
            logger.debug(f"完整错误堆栈:\n{traceback.format_exc()}")
            return []

    def _classify_formula_type(
        self,
        bbox: Tuple[float, float, float, float],
        page: fitz.Page
    ) -> str:
        """
        分类公式类型

        Args:
            bbox: 公式边界框
            page: PDF页面

        Returns:
            "inline" 或 "display"
        """
        # 获取页面尺寸
        page_width = page.rect.width

        # 公式宽度
        formula_width = bbox[2] - bbox[0]

        # 启发式规则:
        # 1. 居中且宽度较大 -> display
        # 2. 靠边且宽度较小 -> inline
        center_x = (bbox[0] + bbox[2]) / 2
        page_center_x = page_width / 2

        # 距离页面中心的偏移
        offset_ratio = abs(center_x - page_center_x) / page_width

        if offset_ratio < 0.2 and formula_width > page_width * 0.3:
            return "display"
        else:
            return "inline"


def is_complete_formula(latex: str, min_length: int = 5) -> bool:
    """
    判断LaTeX表达式是否为完整公式(非单个符号)

    过滤规则(OR逻辑):
    1. 包含关系运算符(=, ≠, ≤, ≥, ≈等)
    2. 包含复杂数学结构(\sum, \int, \frac, \sqrt等)
    3. 长度足够且非单符号

    Args:
        latex: LaTeX表达式字符串
        min_length: 最小长度阈值(默认5)

    Returns:
        True=保留该公式, False=过滤
    """
    import re

    if not latex or not latex.strip():
        return False

    latex = latex.strip()

    # 规则1: 包含关系运算符
    relation_operators = [
        '=',           # 等号
        r'\\neq',      # 不等号
        r'\\approx',   # 约等于
        r'\\leq',      # 小于等于
        r'\\geq',      # 大于等于
        '<', '>',      # 大于小于
        r'\\sim',      # 相似
        r'\\equiv',    # 恒等
    ]
    has_operator = any(re.search(op, latex) for op in relation_operators)

    # 规则2: 包含复杂数学结构
    complex_structures = [
        r'\\frac',      # 分式
        r'\\sum',       # 求和
        r'\\int',       # 积分
        r'\\sqrt',      # 根号
        r'\\lim',       # 极限
        r'\\prod',      # 连乘
        r'\\partial',   # 偏导
        r'\\nabla',     # 梯度
    ]
    has_complex = any(re.search(struct, latex) for struct in complex_structures)

    # 规则3: 检查是否为单个符号
    simple_patterns = [
        r'^[a-zA-Z]$',                              # 单字母: n, x
        r'^[a-zA-Z]_\{?[a-zA-Z0-9]+\}?$',          # 字母+下标: T_n, L_{i}
        r'^\\[a-zA-Z]+$',                           # 单LaTeX符号: \sigma
        r'^\\[a-zA-Z]+_\{?[a-zA-Z0-9]+\}?$',       # LaTeX符号+下标: \sigma_i
        r'^\([^)]+\)$',                             # 括号内容: (n), (\mu H)
    ]
    is_simple = any(re.match(pattern, latex) for pattern in simple_patterns)

    # 判断逻辑
    if has_operator or has_complex:
        return True  # 满足规则1或2,直接保留

    if is_simple:
        return False  # 匹配单符号模式,过滤

    return len(latex) >= min_length  # 长度判断


class HybridFormulaDetector:
    """混合公式检测器:结合布局分析和ML检测"""

    def __init__(self, ml_detector: Optional[Pix2TextFormulaDetector] = None):
        self.ml_detector = ml_detector

    def merge_detections(
        self,
        layout_formulas: List[Dict],
        ml_formulas: List[Dict],
        iou_threshold: float = 0.5
    ) -> List[Dict]:
        """
        合并两种检测结果，去重

        Args:
            layout_formulas: 布局分析检测的公式
            ml_formulas: ML检测的公式
            iou_threshold: IoU阈值，超过则认为是同一个公式

        Returns:
            合并后的公式列表
        """
        if not ml_formulas:
            return layout_formulas

        if not layout_formulas:
            return ml_formulas

        merged = []
        used_ml_indices = set()

        # 对于每个布局检测结果，找最匹配的ML结果
        for layout_formula in layout_formulas:
            layout_bbox = layout_formula["bbox"]
            best_match_idx = None
            best_iou = 0

            for i, ml_formula in enumerate(ml_formulas):
                if i in used_ml_indices:
                    continue

                ml_bbox = ml_formula["bbox"]
                iou = self._calculate_iou(layout_bbox, ml_bbox)

                if iou > best_iou:
                    best_iou = iou
                    best_match_idx = i

            # 如果找到匹配
            if best_match_idx is not None and best_iou > iou_threshold:
                # 合并信息(优先使用ML的bbox和latex)
                ml_formula = ml_formulas[best_match_idx]
                merged_formula = {
                    **layout_formula,
                    "bbox": ml_formula["bbox"],  # 使用ML的bbox(更准确)
                    "latex": ml_formula.get("latex", ""),
                    "confidence": ml_formula.get("confidence", 1.0),
                    "source": "hybrid"
                }
                merged.append(merged_formula)
                used_ml_indices.add(best_match_idx)
            else:
                # 没有匹配，保留布局检测结果
                merged.append({
                    **layout_formula,
                    "source": "layout"
                })

        # 添加未匹配的ML检测结果
        for i, ml_formula in enumerate(ml_formulas):
            if i not in used_ml_indices:
                merged.append({
                    **ml_formula,
                    "source": "ml"
                })

        logger.info(
            f"合并检测结果: 布局={len(layout_formulas)}, "
            f"ML={len(ml_formulas)}, 合并后={len(merged)}"
        )

        return merged

    def _calculate_iou(
        self,
        bbox1: Tuple[float, float, float, float],
        bbox2: Tuple[float, float, float, float]
    ) -> float:
        """计算两个bbox的IoU"""
        # 计算交集
        x1 = max(bbox1[0], bbox2[0])
        y1 = max(bbox1[1], bbox2[1])
        x2 = min(bbox1[2], bbox2[2])
        y2 = min(bbox1[3], bbox2[3])

        if x2 < x1 or y2 < y1:
            return 0.0

        intersection = (x2 - x1) * (y2 - y1)

        # 计算并集
        area1 = (bbox1[2] - bbox1[0]) * (bbox1[3] - bbox1[1])
        area2 = (bbox2[2] - bbox2[0]) * (bbox2[3] - bbox2[1])
        union = area1 + area2 - intersection

        return intersection / union if union > 0 else 0.0
