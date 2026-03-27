"""
formula_detector_ml.py 的多种可能修改方案
根据 debug_pix2text_1_1_4.py 的输出结果选择合适的方案
"""

# ==============================================================================
# 方案A：使用 MathFormulaDetector.detect() + Pix2Text.recognize_formula()
# ==============================================================================
# 适用条件：
# 1. MathFormulaDetector.detect() 返回列表，包含 box/bbox 和 score
# 2. Pix2Text 有 recognize_formula() 方法

def solution_a_init(self, use_gpu=True):
    """在 __init__ 方法中添加"""
    from pix2text import MathFormulaDetector

    # 原有的 Pix2Text 初始化
    self.p2t = Pix2Text.from_config(...)

    # ✅ 新增：单独初始化 MFD 检测器
    self.mfd = MathFormulaDetector()
    logger.info("✅ MathFormulaDetector 初始化成功")


def solution_a_detect(self, pdf_page, confidence_threshold=0.5):
    """替换 detect_formulas_in_page 方法中第142-196行"""

    # 步骤1: 使用 MFD 检测公式位置
    logger.debug(f"  调用 MathFormulaDetector 检测公式位置...")
    mfd_result = self.mfd.detect(img)
    logger.debug(f"  MFD 返回类型: {type(mfd_result)}")

    formulas = []
    filtered_count = 0

    # 处理 MFD 返回结果
    if isinstance(mfd_result, list):
        logger.debug(f"  检测到 {len(mfd_result)} 个候选区域")

        for i, detection in enumerate(mfd_result):
            # 获取置信度（可能的键名：score, confidence, prob）
            score = detection.get('score', detection.get('confidence', 1.0))

            # 过滤低置信度
            if score < confidence_threshold:
                filtered_count += 1
                logger.debug(f"    ⊗ 跳过公式 {i}: 置信度 {score:.3f} < {confidence_threshold}")
                continue

            # 获取边界框（可能的键名：box, bbox, position）
            bbox = detection.get('box', detection.get('bbox', detection.get('position')))
            if not bbox or len(bbox) < 4:
                logger.warning(f"    ⚠️ 公式 {i} 缺少有效的 bbox")
                continue

            # 裁剪公式区域
            x0, y0, x1, y1 = [int(coord) for coord in bbox]

            # 边界检查
            x0, y0 = max(0, x0), max(0, y0)
            x1, y1 = min(img.width, x1), min(img.height, y1)

            if x1 <= x0 or y1 <= y0:
                logger.warning(f"    ⚠️ 公式 {i} bbox 无效: {bbox}")
                continue

            formula_img = img.crop((x0, y0, x1, y1))

            # 步骤2: 使用 Pix2Text 识别单个公式的 LaTeX
            try:
                latex_result = self.p2t.recognize_formula(formula_img)

                # 处理不同的返回格式
                if isinstance(latex_result, dict):
                    latex = latex_result.get('text', latex_result.get('latex', ''))
                elif isinstance(latex_result, str):
                    latex = latex_result
                else:
                    latex = str(latex_result)

            except Exception as e:
                logger.warning(f"    ⚠️ 公式 {i} LaTeX 识别失败: {e}")
                latex = ''

            # 转换回 PDF 坐标（除以2，因为渲染时用了2x）
            pdf_bbox = tuple(coord / 2 for coord in bbox)

            # 判断公式类型
            formula_type = self._classify_formula_type(pdf_bbox, pdf_page)

            formulas.append({
                'bbox': pdf_bbox,
                'confidence': score,
                'latex': latex,
                'type': formula_type
            })

            logger.debug(f"    ✓ 公式 {i}: bbox={[f'{x:.1f}' for x in pdf_bbox]}, conf={score:.3f}, latex={latex[:50] if latex else 'N/A'}...")

    logger.info(f"✅ 公式检测完成: {len(formulas)} 个公式（阈值={confidence_threshold}，过滤={filtered_count}）")
    return formulas


# ==============================================================================
# 方案B：使用 Pix2Text 内部组件
# ==============================================================================
# 适用条件：
# Pix2Text 对象有 text_formula_ocr 或类似的属性，且有检测方法

def solution_b_detect(self, pdf_page, confidence_threshold=0.5):
    """如果 p2t 有 text_formula_ocr 等内部组件"""

    logger.debug(f"  调用 Pix2Text 内部组件检测公式...")

    # 尝试不同的可能属性
    if hasattr(self.p2t, 'text_formula_ocr'):
        detector = self.p2t.text_formula_ocr
        result = detector.detect_text_formula(img)  # 或其他方法名
    elif hasattr(self.p2t, 'latex_detector'):
        detector = self.p2t.latex_detector
        result = detector.detect(img)
    else:
        logger.error("未找到合适的内部检测器")
        return []

    # 解析结果（格式取决于实际返回）
    formulas = []
    # ... 根据实际返回格式解析
    return formulas


# ==============================================================================
# 方案C：解析 Markdown 字符串（备选方案）
# ==============================================================================
# 适用条件：
# 1. 没有其他可用的检测方法
# 2. recognize() 返回 Markdown 字符串，包含 $ 或 $$ 标记
#
# 缺点：无法获取精确的 bbox，只能识别 LaTeX 内容

def solution_c_detect(self, pdf_page, confidence_threshold=0.5):
    """从 Markdown 字符串中提取 LaTeX（无 bbox）"""
    import re

    logger.debug(f"  调用 Pix2Text.recognize() 获取 Markdown...")
    markdown_result = self.p2t.recognize(img, resized_shape=768)

    if not isinstance(markdown_result, str):
        logger.error(f"unexpected result type: {type(markdown_result)}")
        return []

    logger.debug(f"  Markdown 长度: {len(markdown_result)}")

    # 提取独立公式 $$...$$
    display_formulas = re.findall(r'\$\$(.+?)\$\$', markdown_result, re.DOTALL)

    # 提取行内公式 $...$
    inline_formulas = re.findall(r'(?<!\$)\$(?!\$)(.+?)\$(?!\$)', markdown_result)

    logger.info(f"  从 Markdown 中提取: {len(display_formulas)} 个独立公式, {len(inline_formulas)} 个行内公式")

    formulas = []

    # 添加独立公式（无 bbox）
    for latex in display_formulas:
        formulas.append({
            'bbox': (0, 0, 0, 0),  # ⚠️ 无法获取精确位置
            'confidence': 1.0,
            'latex': latex.strip(),
            'type': 'display'
        })

    # 添加行内公式（无 bbox）
    for latex in inline_formulas:
        formulas.append({
            'bbox': (0, 0, 0, 0),  # ⚠️ 无法获取精确位置
            'confidence': 1.0,
            'latex': latex.strip(),
            'type': 'inline'
        })

    logger.warning(f"⚠️ 使用 Markdown 解析方案，无法获取精确的 bbox 位置")
    return formulas


# ==============================================================================
# 方案D：混合方案（MFD 检测 + recognize 识别）
# ==============================================================================
# 适用条件：
# 1. MathFormulaDetector.detect() 可以检测位置
# 2. 但 recognize_formula() 不存在或不可用
# 3. 只能用 recognize() 识别整页，然后匹配

def solution_d_detect(self, pdf_page, confidence_threshold=0.5):
    """MFD 检测位置 + recognize 识别内容，然后匹配"""
    import re

    # 步骤1: 使用 MFD 检测所有公式位置
    logger.debug(f"  步骤1: MFD 检测公式位置...")
    mfd_result = self.mfd.detect(img)

    detected_bboxes = []
    for detection in mfd_result:
        score = detection.get('score', 1.0)
        if score < confidence_threshold:
            continue

        bbox = detection.get('box', detection.get('bbox'))
        if bbox and len(bbox) >= 4:
            detected_bboxes.append({
                'bbox': bbox,
                'score': score
            })

    logger.debug(f"  检测到 {len(detected_bboxes)} 个公式区域")

    # 步骤2: 使用 recognize 识别整页内容
    logger.debug(f"  步骤2: recognize 识别整页内容...")
    markdown_result = self.p2t.recognize(img, resized_shape=768)

    # 提取所有 LaTeX
    all_latex = []
    all_latex.extend(re.findall(r'\$\$(.+?)\$\$', markdown_result, re.DOTALL))
    all_latex.extend(re.findall(r'(?<!\$)\$(?!\$)(.+?)\$(?!\$)', markdown_result))

    logger.debug(f"  提取到 {len(all_latex)} 个 LaTeX 表达式")

    # 步骤3: 尝试匹配（简单方案：按顺序对应）
    formulas = []
    for i, bbox_info in enumerate(detected_bboxes):
        latex = all_latex[i] if i < len(all_latex) else ''

        pdf_bbox = tuple(coord / 2 for coord in bbox_info['bbox'])

        formulas.append({
            'bbox': pdf_bbox,
            'confidence': bbox_info['score'],
            'latex': latex.strip(),
            'type': self._classify_formula_type(pdf_bbox, pdf_page)
        })

    logger.warning(f"⚠️ 使用混合匹配方案，LaTeX 可能不完全对应 bbox")
    return formulas


# ==============================================================================
# 使用说明
# ==============================================================================
"""
根据 debug_pix2text_1_1_4.py 的输出结果选择方案：

1. 如果调试显示：
   - MathFormulaDetector.detect() 返回包含 box 和 score 的列表
   - Pix2Text 有 recognize_formula() 方法
   → 使用方案A（推荐）

2. 如果调试显示：
   - Pix2Text 有 text_formula_ocr 或类似属性
   - 该属性有检测方法
   → 使用方案B

3. 如果调试显示：
   - 只有 recognize() 方法返回 Markdown 字符串
   - 没有其他检测方法
   → 使用方案C（功能受限，无法获取 bbox）

4. 如果调试显示：
   - MFD 可以检测位置
   - 但只能用 recognize() 识别整页
   → 使用方案D（混合方案）

请运行调试脚本后，将关键输出信息反馈，我会选择最佳方案进行实施。
"""
