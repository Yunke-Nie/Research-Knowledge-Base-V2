"""
表格和公式检测器
功能：使用 PyMuPDF 检测表格和公式区域，提取为高清图片，OCR 识别标题和编号
"""

import re
import base64
import io
from typing import List, Dict, Optional
from PIL import Image
from loguru import logger
import fitz  # PyMuPDF
import unicodedata  # 用于 normalize_number() 方法中的字符规范化

# ML公式检测器（可选）
try:
    from formula_detector_ml import Pix2TextFormulaDetector, HybridFormulaDetector
    ML_DETECTOR_AVAILABLE = True
except ImportError:
    ML_DETECTOR_AVAILABLE = False
    logger.debug("formula_detector_ml未安装，将使用布局分析方法")


class TableFormulaDetector:
    """表格和公式检测器（基于 PyMuPDF + PaddleOCR）"""

    def __init__(self, use_ocr: bool = True, enable_ml: bool = True, use_gpu: bool = True):
        """
        初始化检测器

        Args:
            use_ocr: 是否启用 OCR 识别标题（默认开启）
            enable_ml: 是否启用 ML公式检测（默认开启）
            use_gpu: 是否使用GPU加速ML检测（默认开启）
        """
        self.use_ocr = use_ocr

        # 检测 PyMuPDF 版本
        self._check_pymupdf_version()

        # 初始化 pdfplumber（降级方案）
        self.pdfplumber = None
        if not self.has_find_tables:
            try:
                import pdfplumber
                self.pdfplumber = pdfplumber
                logger.info(f"PyMuPDF {self.pymupdf_version} 不支持 find_tables()，已启用 pdfplumber 降级方案")
            except ImportError:
                logger.warning("pdfplumber 未安装！表格检测功能将受限。请运行: pip install pdfplumber")

        # 初始化 OCR 引擎
        if self.use_ocr:
            try:
                from paddleocr import PaddleOCR
                logger.info("正在初始化 PaddleOCR...")
                logger.info("⚠️ 首次运行会自动下载中文OCR模型（约100MB），请确保网络畅通...")

                self.ocr_engine = PaddleOCR(
                    use_angle_cls=True,
                    lang="ch",
                    show_log=False,
                    det_db_thresh=0.3,        # 降低检测阈值，提高小文本检出率
                    det_db_box_thresh=0.5,    # 降低框选阈值（默认0.6）
                    rec_batch_num=6,          # 批处理识别数量
                )
                logger.info("✅ PaddleOCR 初始化成功（用于表格/公式标题识别）")

            except ImportError:
                logger.error("❌ PaddleOCR 未安装！请运行: pip install paddlepaddle paddleocr")
                logger.error("→ 或者在 config.py 中设置 enable_image_ocr=False 禁用OCR")
                self.use_ocr = False
                self.ocr_engine = None

            except Exception as e:
                logger.error(f"❌ PaddleOCR 初始化失败: {e}")
                logger.error("可能原因：")
                logger.error("  1. 首次运行，正在下载中文模型但网络不通")
                logger.error("  2. 缺少语言模型文件")
                logger.error("  3. GPU/CPU 配置问题")
                logger.error("  4. 临时目录权限不足")
                logger.error("→ 解决建议: 检查网络连接，或手动下载模型文件")
                self.use_ocr = False
                self.ocr_engine = None
        else:
            logger.warning("⚠️ OCR 引擎已在配置中禁用 (enable_image_ocr=False)")
            logger.warning("→ 表格标题识别将受影响，可能导致匹配准确率下降")
            self.ocr_engine = None

        # 初始化公式专用OCR引擎（如果启用）
        self.formula_ocr_engine = None
        if self.use_ocr:
            try:
                from config import settings

                if settings.formula_ocr_engine == "pix2tex":
                    try:
                        from formula_latex_ocr import FormulaLatexOCR
                        logger.info("正在初始化 pix2tex 公式OCR...")

                        # 使用配置中的模型路径
                        model_path = getattr(settings, 'pix2tex_model_path', None)
                        self.formula_ocr_engine = FormulaLatexOCR(model_path=model_path)

                        logger.info("✅ pix2tex 公式OCR初始化成功")
                    except ImportError:
                        logger.warning("⚠️ pix2tex 未安装，将使用 PaddleOCR 作为公式识别引擎")
                        logger.warning("→ 安装命令: pip install 'pix2tex[gui]'")
                        self.formula_ocr_engine = None
                    except Exception as e:
                        logger.error(f"❌ pix2tex 初始化失败: {e}")
                        self.formula_ocr_engine = None
            except Exception as e:
                logger.debug(f"无法加载配置，将使用默认OCR引擎: {e}")

        # 初始化ML公式检测器
        self.ml_detector = None
        self.hybrid_detector = None

        logger.info(f"🔧 ML公式检测配置: enable_ml={enable_ml}, ML_DETECTOR_AVAILABLE={ML_DETECTOR_AVAILABLE}")

        if enable_ml and ML_DETECTOR_AVAILABLE:
            try:
                logger.info("📦 正在初始化 ML 公式检测器...")
                self.ml_detector = Pix2TextFormulaDetector(use_gpu=use_gpu)

                if self.ml_detector.enabled:
                    self.hybrid_detector = HybridFormulaDetector(self.ml_detector)
                    logger.info("✅ ML公式检测已启用（混合模式）")
                else:
                    logger.warning("⚠️ ML检测器初始化成功但未启用，将仅使用布局分析")
                    self.ml_detector = None

            except Exception as e:
                logger.warning(f"⚠️ ML检测器初始化失败: {e}, 将使用布局分析方法")
                self.ml_detector = None
                self.hybrid_detector = None

        elif enable_ml and not ML_DETECTOR_AVAILABLE:
            logger.warning("⚠️ formula_detector_ml 模块不可用")
            logger.warning("   可能原因: pix2text 未安装")
            logger.warning("   → 安装: pip install pix2text>=1.0.0")
            logger.warning("   → 将使用布局分析方法作为后备")
        else:
            logger.info("ℹ️ ML公式检测已在配置中禁用 (enable_ml=False)")

    def _check_pymupdf_version(self):
        """检测 PyMuPDF 版本和 find_tables() 支持"""
        try:
            version_str = fitz.version[0]  # 例如 "1.20.2" 或 "1.26.4"
            self.pymupdf_version = version_str

            # 解析版本号
            version_parts = [int(x) for x in version_str.split('.')]

            # find_tables() 在 1.23.0 版本添加
            self.has_find_tables = (version_parts[0] > 1 or
                                   (version_parts[0] == 1 and version_parts[1] >= 23))

            if self.has_find_tables:
                logger.info(f"PyMuPDF {version_str} 支持 find_tables() 表格检测")
            else:
                logger.warning(f"PyMuPDF {version_str} 不支持 find_tables()（需要 >= 1.23.0）")

        except Exception as e:
            logger.error(f"检测 PyMuPDF 版本失败: {e}")
            self.pymupdf_version = "unknown"
            self.has_find_tables = False

        # 编号匹配模式
        self.table_patterns = [
            r'表\s*(\d+(?:\.\d+)?)',  # 表1, 表2.1
            r'[Tt]able\s+(\d+(?:\.\d+)?)',  # Table 1, table 2
            r'表格\s*(\d+(?:\.\d+)?)'  # 表格1
        ]

        # 公式编号匹配模式：支持全/半角括号和“公式/式”前缀
        self.formula_patterns = [
            r"\(([A-Z]?\d+(?:\.\d+)*)\)",  # (1), (2.1), (A.1), (B.3), (1.2.3)
            r"（([A-Z]?\d+(?:\.\d+)*)）",  # （1），全角括号
            r"式\s*[（(]?\s*([A-Z]?\d+(?:\.\d+)*)\s*[）)]?",  # 式（1）/式1
            r"公式\s*[（(]?\s*([A-Z]?\d+(?:\.\d+)*)\s*[）)]?",  # 公式（1）/公式1
            r"[Ff]ormula\s*[（(]?\s*([A-Z]?\d+(?:\.\d+)*)\s*[）)]?",  # Formula (1)
            r"[Ee]q\.\s*[（(]?\s*([A-Z]?\d+(?:\.\d+)*)\s*[）)]?",  # Eq. (1)
        ]

        # 规范化后的编号判定
        self.formula_number_regex = re.compile(r"^[A-Z]?\d+(?:\.\d+)*$")

    def normalize_number(self, number: str) -> str:
        """
        统一公式/表格编号格式：兼容全半角、去掉前缀和外层括号。
        """
        if not number:
            return ""

        norm = unicodedata.normalize("NFKC", number).strip()
        norm = re.sub(r'^(公式|式|Formula|Eq\.?)\s*', '', norm, flags=re.IGNORECASE)
        norm = re.sub(r'^[\(\[\{]\s*(.+?)\s*[\)\]\}]$', r'\1', norm)
        norm = norm.replace(" ", "")

        if norm and norm[0].isalpha():
            norm = norm[0].upper() + norm[1:]

        return norm

    def is_valid_formula_number(self, number: str) -> bool:
        """判断编号是否形如 A.1 或 3.2.1（可选字母前缀 + 数字层级）"""
        return bool(self.formula_number_regex.match(number)) if number else False

    def _clamp_bbox(self, bbox: Dict, page_rect) -> Dict:
        """将bbox限制在页面范围内。"""
        return {
            "x0": max(0.0, min(bbox["x0"], page_rect.width)),
            "y0": max(0.0, min(bbox["y0"], page_rect.height)),
            "x1": max(0.0, min(bbox["x1"], page_rect.width)),
            "y1": max(0.0, min(bbox["y1"], page_rect.height)),
        }

    def expand_bbox(
        self,
        bbox: Dict,
        page_rect,
        expand_top: int = 0,
        expand_bottom: int = 0,
        expand_left: int = 0,
        expand_right: int = 0,
    ) -> Dict:
        """返回扩展并裁剪后的bbox，不直接截图。"""
        expanded = {
            "x0": bbox["x0"] - expand_left,
            "y0": bbox["y0"] - expand_top,
            "x1": bbox["x1"] + expand_right,
            "y1": bbox["y1"] + expand_bottom,
        }
        return self._clamp_bbox(expanded, page_rect)

    def build_number_search_region(
        self,
        formula_bbox: Dict,
        page_rect,
        right_width: int = 300,      # 向右扩展300px（符合用户需求200-300px）
        vertical_padding: int = 10,
    ) -> Optional[Dict]:
        """
        构造用于识别编号的右侧搜索带（可选上下留白）。
        如果搜索带宽/高过小则返回 None。
        """
        candidate = {
            "x0": formula_bbox["x1"],
            "y0": formula_bbox["y0"] - vertical_padding,
            "x1": formula_bbox["x1"] + right_width,
            "y1": formula_bbox["y1"] + vertical_padding,
        }
        band_bbox = self._clamp_bbox(candidate, page_rect)

        if band_bbox["x1"] - band_bbox["x0"] < 5 or band_bbox["y1"] - band_bbox["y0"] < 5:
            return None

        return band_bbox

    def detect_tables(self, pdf_page, pdf_path: str = None) -> List[Dict]:
        """
        检测页面中的表格区域（支持 PyMuPDF 1.23+ 和 pdfplumber 降级方案）

        Args:
            pdf_page: PyMuPDF 页面对象
            pdf_path: PDF 文件路径（pdfplumber 需要）

        Returns:
            表格区域列表，每个元素包含 bbox、page、type
        """
        tables = []

        # 方案1：使用 PyMuPDF 1.23+ 的 find_tables()
        if self.has_find_tables:
            try:
                page_tables = pdf_page.find_tables()

                for table in page_tables:
                    bbox = table.bbox  # (x0, y0, x1, y1)

                    # 过滤过小的表格（可能是误检测）
                    width = bbox[2] - bbox[0]
                    height = bbox[3] - bbox[1]

                    if width < 50 or height < 50:
                        logger.debug(f"跳过过小的表格区域: {width}x{height}")
                        continue

                    tables.append({
                        "bbox": {
                            "x0": bbox[0],
                            "y0": bbox[1],
                            "x1": bbox[2],
                            "y1": bbox[3]
                        },
                        "page": pdf_page.number + 1,  # 转为 1-based 页码
                        "type": "table"
                    })

                logger.debug(f"第 {pdf_page.number + 1} 页检测到 {len(tables)} 个表格（PyMuPDF）")

            except Exception as e:
                logger.error(f"PyMuPDF 表格检测失败: {e}")

        # 方案2：使用 pdfplumber 降级方案
        elif self.pdfplumber and pdf_path:
            try:
                with self.pdfplumber.open(pdf_path) as pdf:
                    page_num = pdf_page.number
                    if page_num < len(pdf.pages):
                        plumber_page = pdf.pages[page_num]
                        page_tables = plumber_page.find_tables()

                        for table in page_tables:
                            bbox = table.bbox  # (x0, top, x1, bottom)

                            # 过滤过小的表格
                            width = bbox[2] - bbox[0]
                            height = bbox[3] - bbox[1]

                            if width < 50 or height < 50:
                                logger.debug(f"跳过过小的表格区域: {width}x{height}")
                                continue

                            tables.append({
                                "bbox": {
                                    "x0": bbox[0],
                                    "y0": bbox[1],
                                    "x1": bbox[2],
                                    "y1": bbox[3]
                                },
                                "page": pdf_page.number + 1,
                                "type": "table"
                            })

                        logger.debug(f"第 {pdf_page.number + 1} 页检测到 {len(tables)} 个表格（pdfplumber）")

            except Exception as e:
                logger.error(f"pdfplumber 表格检测失败: {e}")

        else:
            logger.warning("表格检测不可用：PyMuPDF 版本过低且 pdfplumber 未安装")

        return tables

    def detect_formulas(self, pdf_page, page_text: str) -> List[Dict]:
        """
        检测页面中的公式区域（支持两种模式）

        Args:
            pdf_page: PyMuPDF 页面对象
            page_text: 页面文本内容

        Returns:
            公式区域列表，每个元素包含 bbox、page、type、number、raw_text
        """
        try:
            from config import settings

            if settings.formula_detection_method == "enhanced":
                return self.detect_formulas_enhanced(pdf_page, page_text)
            else:
                return self.detect_formulas_legacy(pdf_page, page_text)
        except Exception as e:
            logger.warning(f"无法加载配置，使用默认检测方法: {e}")
            return self.detect_formulas_legacy(pdf_page, page_text)

    def detect_formulas_legacy(self, pdf_page, page_text: str) -> List[Dict]:
        """
        检测页面中的公式区域（基于编号，原有逻辑）

        Args:
            pdf_page: PyMuPDF 页面对象
            page_text: 页面文本内容

        Returns:
            公式区域列表，每个元素包含 bbox、page、type、number、raw_text
        """
        formulas = []
        seen_numbers = set()  # 用于去重

        try:
            for pattern in self.formula_patterns:
                for match in re.finditer(pattern, page_text):
                    formula_number = match.group(1)

                    # 去重（同一页相同编号只保留一次）
                    if formula_number in seen_numbers:
                        continue

                    seen_numbers.add(formula_number)

                    # 获取公式在页面上的位置（通过搜索文本）
                    search_text = match.group(0)
                    areas = pdf_page.search_for(search_text)

                    for rect in areas:
                        # 直接使用PyMuPDF返回的原始bbox，不进行扩展
                        formulas.append({
                            "bbox": {
                                "x0": rect.x0,
                                "y0": rect.y0,
                                "x1": rect.x1,
                                "y1": rect.y1
                            },
                            "page": pdf_page.number + 1,
                            "type": "formula",
                            "number": formula_number,
                            "raw_text": search_text
                        })

                        break  # 只取第一个匹配位置

            logger.debug(f"第 {pdf_page.number + 1} 页检测到 {len(formulas)} 个公式")

        except Exception as e:
            logger.error(f"公式检测失败: {e}")

        return formulas

    def _contains_math_symbols(self, text: str) -> bool:
        """
        检查文本是否包含数学符号

        Args:
            text: 要检查的文本

        Returns:
            是否包含足够的数学符号
        """
        math_symbols = [
            "=", "+", "-", "×", "÷", "∑", "∫", "√", "∂", "∇",
            "≈", "≠", "≤", "≥", "∈", "∉", "⊂", "⊃",
            "α", "β", "γ", "δ", "ε", "θ", "λ", "π", "σ", "ω"
        ]
        # 至少包含 2 个数学符号，避免误判
        symbol_count = sum(1 for symbol in math_symbols if symbol in text)
        return symbol_count >= 2

    def detect_formulas_by_layout(self, pdf_page) -> List[Dict]:
        """
        基于布局分析检测公式（检测居中的包含数学符号的文本块）

        原理：
        1. 提取页面文本块的布局信息
        2. 筛选居中且包含数学符号的文本行
        3. ✅ 新增：向上下查找相邻行并合并bbox，捕获完整的多行公式（如求和、分式等）
        4. 返回这些区域作为公式候选

        Args:
            pdf_page: PyMuPDF 页面对象

        Returns:
            公式区域列表
        """
        page_dict = pdf_page.get_text("dict")
        page_width = pdf_page.rect.width
        formulas = []

        for block in page_dict["blocks"]:
            if block["type"] == 0:  # 文本块
                lines = block["lines"]
                visited = set()  # 记录已处理的行索引

                for i, line in enumerate(lines):
                    if i in visited:
                        continue

                    line_bbox = line["bbox"]

                    # 检查是否居中（左右边距差小于 50px）
                    left_margin = line_bbox[0]
                    right_margin = page_width - line_bbox[2]
                    is_centered = abs(left_margin - right_margin) < 50

                    # 检查是否较短（不超过页面宽度的 60%）
                    is_short = (line_bbox[2] - line_bbox[0]) < page_width * 0.6

                    if is_centered and is_short:
                        # 提取文本内容
                        line_text = "".join(span["text"] for span in line["spans"])

                        # 检查是否包含数学符号
                        if self._contains_math_symbols(line_text):
                            visited.add(i)

                            # ✅ 新增：向上下查找相邻的公式行并合并bbox
                            merged_lines = [i]  # 包含当前行
                            all_text = line_text

                            # 向下查找相邻行（捕获下标、分母等）
                            for j in range(i + 1, len(lines)):
                                if j in visited:
                                    break

                                next_line = lines[j]
                                next_bbox = next_line["bbox"]
                                next_text = "".join(span["text"] for span in next_line["spans"])

                                # 判断是否是同一公式的一部分
                                # 条件1：垂直间距小于20px（紧邻）
                                vertical_gap = next_bbox[1] - line_bbox[3]
                                if vertical_gap > 20:
                                    break

                                # 条件2：水平位置有重叠或接近
                                horizontal_overlap = min(next_bbox[2], line_bbox[2]) - max(next_bbox[0], line_bbox[0])
                                if horizontal_overlap < -30:  # 允许30px的间隔
                                    break

                                # 条件3：包含数学符号或者是短行（可能是符号/下标）
                                is_math_related = (
                                    self._contains_math_symbols(next_text) or
                                    len(next_text.strip()) < 8  # 短行可能是数学符号
                                )

                                if is_math_related:
                                    merged_lines.append(j)
                                    visited.add(j)
                                    all_text += " " + next_text
                                    # 更新line_bbox为合并后的范围
                                    line_bbox = (
                                        min(line_bbox[0], next_bbox[0]),
                                        min(line_bbox[1], next_bbox[1]),
                                        max(line_bbox[2], next_bbox[2]),
                                        max(line_bbox[3], next_bbox[3])
                                    )
                                else:
                                    break

                            # 向上查找相邻行（捕获上标、求和上界等）
                            for j in range(i - 1, -1, -1):
                                if j in visited:
                                    break

                                prev_line = lines[j]
                                prev_bbox = prev_line["bbox"]
                                prev_text = "".join(span["text"] for span in prev_line["spans"])

                                # 判断是否是同一公式的一部分
                                vertical_gap = line_bbox[1] - prev_bbox[3]
                                if vertical_gap > 20:
                                    break

                                horizontal_overlap = min(prev_bbox[2], line_bbox[2]) - max(prev_bbox[0], line_bbox[0])
                                if horizontal_overlap < -30:
                                    break

                                is_math_related = (
                                    self._contains_math_symbols(prev_text) or
                                    len(prev_text.strip()) < 8
                                )

                                if is_math_related:
                                    merged_lines.append(j)
                                    visited.add(j)
                                    all_text = prev_text + " " + all_text
                                    # 更新line_bbox为合并后的范围
                                    line_bbox = (
                                        min(line_bbox[0], prev_bbox[0]),
                                        min(line_bbox[1], prev_bbox[1]),
                                        max(line_bbox[2], prev_bbox[2]),
                                        max(line_bbox[3], prev_bbox[3])
                                    )
                                else:
                                    break

                            # 添加合并后的公式区域
                            formulas.append({
                                "bbox": {
                                    "x0": line_bbox[0],
                                    "y0": line_bbox[1],
                                    "x1": line_bbox[2],
                                    "y1": line_bbox[3]
                                },
                                "page": pdf_page.number + 1,
                                "type": "formula",
                                "raw_text": all_text.strip(),
                                "number": "",  # 后续匹配
                                "merged_lines": len(merged_lines)  # 记录合并了多少行
                            })

                            logger.debug(
                                f"检测到公式区域：合并了 {len(merged_lines)} 行，"
                                f"bbox高度={(line_bbox[3] - line_bbox[1]):.1f}px"
                            )

        return formulas

    def detect_formulas_enhanced(self, pdf_page, page_text: str) -> List[Dict]:
        """
        增强公式检测：优先使用ML检测，布局分析作为补充

        步骤：
        1. 使用Pix2Text ML检测（如果启用）
        2. 使用布局分析找到候选公式区域（作为补充）
        3. 合并两种检测结果（去重）
        4. 右扩/下扩在截图时处理（见 pdf_processor）
        5. 编号提取交给 OCR，失败再兜底近邻搜索

        Args:
            pdf_page: PyMuPDF 页面对象
            page_text: 页面文本内容

        Returns:
            公式区域列表
        """
        logger.debug(f"开始增强公式检测（页面 {pdf_page.number + 1}）")

        # 策略1: ML检测（优先）
        ml_formulas = []
        if self.ml_detector and self.ml_detector.enabled:
            try:
                logger.debug("  → 执行 ML 检测...")
                ml_results = self.ml_detector.detect_formulas_in_page(pdf_page)

                # 转换为统一格式
                for ml_formula in ml_results:
                    bbox = ml_formula["bbox"]
                    ml_formulas.append({
                        "bbox": {
                            "x0": bbox[0],
                            "y0": bbox[1],
                            "x1": bbox[2],
                            "y1": bbox[3]
                        },
                        "page": pdf_page.number + 1,
                        "type": "formula",
                        "raw_text": "",  # ML检测没有原始文本
                        "number": "",  # 后续匹配
                        "confidence": ml_formula.get("confidence", 1.0),
                        "latex": ml_formula.get("latex", ""),
                        "formula_type": ml_formula.get("type", "unknown"),
                        "source": "ml"
                    })

                logger.info(f"  ✅ ML检测完成: {len(ml_formulas)} 个公式")

            except Exception as e:
                logger.error(f"  ❌ ML检测异常: {e}")
                import traceback
                logger.debug(traceback.format_exc())
        else:
            logger.debug("  ⊗ ML检测器未启用，跳过")

        # 策略2: 布局分析（作为补充）
        logger.debug("  → 执行布局分析...")
        layout_formulas = self.detect_formulas_by_layout(pdf_page)
        logger.info(f"  ✅ 布局分析完成: {len(layout_formulas)} 个公式候选区域")

        # 合并两种检测结果
        if self.hybrid_detector and ml_formulas:
            # 将layout_formulas转换为ML格式进行合并
            layout_for_merge = []
            for lf in layout_formulas:
                bbox_dict = lf["bbox"]
                layout_for_merge.append({
                    "bbox": (bbox_dict["x0"], bbox_dict["y0"], bbox_dict["x1"], bbox_dict["y1"]),
                    **lf
                })

            ml_for_merge = []
            for mf in ml_formulas:
                bbox_dict = mf["bbox"]
                ml_for_merge.append({
                    "bbox": (bbox_dict["x0"], bbox_dict["y0"], bbox_dict["x1"], bbox_dict["y1"]),
                    **mf
                })

            # 合并
            merged = self.hybrid_detector.merge_detections(layout_for_merge, ml_for_merge)

            # 转换回统一格式
            all_formulas = []
            for formula in merged:
                if isinstance(formula.get("bbox"), tuple):
                    bbox = formula["bbox"]
                    formula["bbox"] = {
                        "x0": bbox[0],
                        "y0": bbox[1],
                        "x1": bbox[2],
                        "y1": bbox[3]
                    }
                all_formulas.append(formula)

            logger.info(f"合并后共 {len(all_formulas)} 个公式")
            return all_formulas
        elif ml_formulas:
            # 只有ML检测结果
            logger.info(f"使用ML检测结果：{len(ml_formulas)} 个公式")
            return ml_formulas
        else:
            # 只有布局分析结果
            logger.info(f"使用布局分析结果：{len(layout_formulas)} 个公式")
            return layout_formulas

    def extract_numbered_titles(self, pdf_page, page_text: str) -> List[Dict]:
        """
        从页面文本中提取所有编号位置，供兜底匹配使用（避免每个公式重复全页搜索）。
        """
        numbered_titles = []
        for pattern in self.formula_patterns:
            for match in re.finditer(pattern, page_text):
                areas = pdf_page.search_for(match.group(0))
                for rect in areas:
                    num = self.normalize_number(match.group(1))
                    if not num:
                        continue
                    numbered_titles.append({
                        "number": num,
                        "bbox": {
                            "x0": rect.x0,
                            "y0": rect.y0,
                            "x1": rect.x1,
                            "y1": rect.y1
                        }
                    })
        return numbered_titles

    def find_nearby_formula_number(
        self,
        pdf_page,
        formula_bbox: Dict,
        numbered_titles: List[Dict]
    ) -> str:
        """
        在公式区域附近寻找最近的编号（右侧优先，其次上方），失败返回空字符串。
        """
        if not numbered_titles:
            logger.debug("页面中未找到任何编号文本")
            return ""

        page_rect = pdf_page.rect
        page_width = page_rect.width
        page_height = page_rect.height

        horizontal_threshold = max(150.0, page_width * 0.15)
        vertical_threshold = max(50.0, page_height * 0.06)
        vertical_center_tolerance = max(25.0, page_height * 0.03)

        formula_top = formula_bbox["y0"]
        formula_center_y = (formula_bbox["y0"] + formula_bbox["y1"]) / 2
        formula_right = formula_bbox["x1"]

        closest_title = None
        min_distance = float('inf')

        for title in numbered_titles:
            title_bbox = title["bbox"]
            title_bottom = title_bbox["y1"]
            title_center_y = (title_bbox["y0"] + title_bbox["y1"]) / 2
            title_left = title_bbox["x0"]

            # 右侧编号：同一水平附近且水平距离在阈值内
            if abs(title_center_y - formula_center_y) <= vertical_center_tolerance and title_left >= formula_right:
                horizontal_distance = title_left - formula_right
                if horizontal_distance <= horizontal_threshold and horizontal_distance < min_distance:
                    min_distance = horizontal_distance
                    closest_title = title
                    logger.debug(f"找到右侧编号候选: {title['number']}，距离={horizontal_distance:.1f}px")
                continue

            # 上方编号：垂直距离在阈值内
            if title_bottom <= formula_top:
                vertical_distance = formula_top - title_bottom
                if vertical_distance <= vertical_threshold and vertical_distance < min_distance:
                    min_distance = vertical_distance
                    closest_title = title
                    logger.debug(f"找到上方编号候选: {title['number']}，距离={vertical_distance:.1f}px")

        if closest_title:
            logger.info(f"兜底找到公式编号: {closest_title['number']} (距离={min_distance:.1f}px)")
            return closest_title["number"]

        logger.debug("兜底逻辑未找到附近的编号")
        return ""

    def extract_region_as_image(
        self,
        pdf_page,
        bbox: Dict,
        resolution_scale: int = 3,
        expand_top: int = 0,      # 向上扩展像素数
        expand_bottom: int = 0,   # 向下扩展像素数
        expand_left: int = 0,     # 向左扩展像素数
        expand_right: int = 0     # 向右扩展像素数
    ) -> bytes:
        """
        提取指定区域为高清图片（支持边界扩展以捕获标题）

        Args:
            pdf_page: PyMuPDF 页面对象
            bbox: 区域边界框 {"x0", "y0", "x1", "y1"}
            resolution_scale: 分辨率倍数（默认 3 倍，提高清晰度）
            expand_top: 向上扩展像素数（用于捕获标题，默认0）
            expand_bottom: 向下扩展像素数（默认0）
            expand_left: 向左扩展像素数（默认0）
            expand_right: 向右扩展像素数（默认0）

        Returns:
            PNG 格式的图片字节数据
        """
        try:
            import fitz

            # 应用扩展参数
            x0 = bbox["x0"] - expand_left
            y0 = bbox["y0"] - expand_top
            x1 = bbox["x1"] + expand_right
            y1 = bbox["y1"] + expand_bottom

            # 边界检查，确保不超出页面范围
            page_rect = pdf_page.rect
            x0 = max(0, x0)
            y0 = max(0, y0)
            x1 = min(page_rect.width, x1)
            y1 = min(page_rect.height, y1)

            # 添加调试日志
            if expand_top > 0 or expand_bottom > 0 or expand_left > 0 or expand_right > 0:
                logger.debug(
                    f"提取图片区域: 原始bbox=({bbox['x0']:.1f},{bbox['y0']:.1f},{bbox['x1']:.1f},{bbox['y1']:.1f}), "
                    f"扩展后=({x0:.1f},{y0:.1f},{x1:.1f},{y1:.1f}), 尺寸={int(x1-x0)}x{int(y1-y0)}"
                )

            # 构建矩形区域（使用扩展后的bbox）
            rect = fitz.Rect(x0, y0, x1, y1)

            # 渲染为高分辨率图片
            mat = fitz.Matrix(resolution_scale, resolution_scale)
            pix = pdf_page.get_pixmap(clip=rect, matrix=mat)

            # 转换为 PNG 字节
            img_bytes = pix.tobytes("png")

            return img_bytes

        except Exception as e:
            logger.error(f"提取区域图片失败: {e}")
            return b""

    def recognize_caption(self, image_bytes: bytes) -> str:
        """
        使用 OCR 识别图片中的标题文字

        Args:
            image_bytes: 图片字节数据

        Returns:
            识别的文本内容
        """
        if not self.use_ocr or self.ocr_engine is None:
            return ""

        try:
            # 转换为 PIL Image
            image = Image.open(io.BytesIO(image_bytes))

            # 转换为 RGB 模式
            if image.mode != 'RGB':
                image = image.convert('RGB')

            # OCR预检查：验证图片尺寸
            width, height = image.size
            min_size = 20  # 最小边长（像素）
            min_area = 400  # 最小面积（像素²）

            if width < min_size or height < min_size:
                logger.warning(f"图片尺寸过小 ({width}x{height})，跳过OCR识别")
                return ""

            if width * height < min_area:
                logger.warning(f"图片面积过小 ({width*height}px²)，跳过OCR识别")
                return ""

            # 转换为numpy array（PaddleOCR兼容性更好）
            import numpy as np
            image_array = np.array(image)

            if image_array.size == 0:
                logger.warning("图片数据为空，跳过OCR识别")
                return ""

            logger.debug(f"准备OCR识别: 图片尺寸={width}x{height}, 面积={width*height}px²")

            # OCR 识别
            result = self.ocr_engine.ocr(image_array, cls=True)

            # 提取文字
            texts = []
            if result and result[0]:
                for line in result[0]:
                    try:
                        # 验证结构完整性
                        if line and len(line) > 1 and isinstance(line[1], (tuple, list)) and len(line[1]) > 0:
                            text = line[1][0]  # line[1][0] 是识别的文字
                            if isinstance(text, str) and text.strip():  # 确保是非空字符串
                                texts.append(text)
                    except (IndexError, TypeError) as e:
                        # 跳过格式异常的行，继续处理其他行
                        logger.debug(f"跳过异常OCR结果行: {e}")
                        continue

            caption = " ".join(texts)
            logger.debug(f"OCR 识别结果: {caption[:100]}...")

            return caption

        except Exception as e:
            logger.error(f"OCR 识别失败: {type(e).__name__}: {str(e)}")
            logger.debug(f"OCR 识别失败详情", exc_info=True)  # 添加完整堆栈
            return ""

    def recognize_formula_latex(self, image_bytes: bytes) -> (str, float):
        """
        ???????OCR??LaTeX?????(LaTeX, ???)?
        """
        if not self.formula_ocr_engine:
            caption = self.recognize_caption(image_bytes)
            return caption or "", 0.0

        try:
            latex_code: Optional[str] = ""
            latex_confidence: float = 0.0

            if hasattr(self.formula_ocr_engine, "recognize_formula_with_confidence"):
                latex_code, latex_confidence = self.formula_ocr_engine.recognize_formula_with_confidence(image_bytes)
            else:
                latex_code = self.formula_ocr_engine.recognize_formula(image_bytes)
                latex_confidence = 0.8 if latex_code else 0.0

            if latex_code:
                return latex_code, latex_confidence

            caption = self.recognize_caption(image_bytes)
            return caption or "", 0.0

        except Exception as e:
            logger.error(f"pix2tex ???????? PaddleOCR: {e}")
            return self.recognize_caption(image_bytes), 0.0

    def extract_number_from_caption(self, caption: str, item_type: str) -> str:
        """
        从标题中提取编号

        Args:
            caption: 标题文本
            item_type: 类型（"table" 或 "formula"）

        Returns:
            提取的编号，如果未找到则返回空字符串
        """
        patterns = self.table_patterns if item_type == "table" else self.formula_patterns

        for pattern in patterns:
            match = re.search(pattern, caption)
            if match:
                return self.normalize_number(match.group(1))

        return ""
