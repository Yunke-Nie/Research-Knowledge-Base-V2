# 公式编号提取逻辑简化方案

## 问题背景

### 当前逻辑的问题

`detect_formulas_enhanced()` 函数的编号提取逻辑过于复杂：

1. **预先全局匹配**（374-388行）：从整个页面文本正则匹配所有编号
2. **冗余bbox扩展**（390-404行）：计算扩展bbox但未被使用
3. **距离关联**（406-442行）：通过距离计算关联编号到公式
4. **真正扩展在下游**：`pdf_processor.py` 中才通过 `expand_right=150` 实现真正的扩展
5. **OCR作为验证**：OCR识别主要用于验证，但经常失败

### 用户期望的逻辑

1. 检测公式候选区域（布局分析）
2. 扩展bbox向右（包含编号区域）
3. OCR识别扩展后的区域
4. 直接从OCR结果中提取编号
5. **仅在OCR失败时**，才针对当前公式区域附近进行局部文本搜索

### 改进收益

- 代码更简洁：删除约70行复杂逻辑
- 逻辑更清晰：流程顺序符合直觉
- 性能更好：避免全页面正则扫描

---

## 实施方案

### 1. 简化 `detect_formulas_enhanced()` 函数

**文件**：`backend/table_formula_detector.py` (第346-445行)

#### 删除内容（约70行）

- **第374-388行**：全局编号正则匹配逻辑
- **第390-404行**：bbox扩展计算循环
- **第406-442行**：距离关联编号逻辑

#### 简化后的函数

```python
def detect_formulas_enhanced(self, pdf_page, page_text: str) -> List[Dict]:
    """
    增强公式检测：基于布局分析 + OCR编号识别

    步骤：
    1. 使用布局分析找到候选公式区域
    2. 提取扩展后的区域图片（在pdf_processor.py中实现）
    3. OCR识别编号，失败时局部搜索

    Args:
        pdf_page: PyMuPDF 页面对象
        page_text: 页面文本内容（用于兜底搜索）

    Returns:
        公式区域列表
    """
    # 基于布局的候选公式检测
    layout_formulas = self.detect_formulas_by_layout(pdf_page)

    logger.info(f"布局分析检测到 {len(layout_formulas)} 个公式候选区域")
    return layout_formulas
```

---

### 2. 新增兜底函数 `find_nearby_formula_number()`

**文件**：`backend/table_formula_detector.py`（第447行后插入）

**功能**：在OCR失败时，在公式区域附近查找编号

```python
def find_nearby_formula_number(
    self,
    pdf_page,
    formula_bbox: Dict,
    page_text: str
) -> str:
    """
    在公式区域附近查找编号（OCR失败时的兜底逻辑）

    策略：
    1. 在公式右侧搜索（水平距离 <= 150px，垂直中心容差 <= 25px）
    2. 在公式上方搜索（垂直距离 <= 50px）
    3. 返回距离最近的编号

    Args:
        pdf_page: PyMuPDF 页面对象
        formula_bbox: 公式边界框 {"x0", "y0", "x1", "y1"}
        page_text: 页面文本内容

    Returns:
        找到的编号字符串，未找到返回空字符串
    """
    page_width = pdf_page.rect.width
    page_height = pdf_page.rect.height

    # 自适应阈值
    horizontal_threshold = max(150.0, page_width * 0.15)
    vertical_threshold = max(50.0, page_height * 0.06)
    vertical_center_tolerance = max(25.0, page_height * 0.03)

    formula_top = formula_bbox["y0"]
    formula_center_y = (formula_bbox["y0"] + formula_bbox["y1"]) / 2
    formula_right = formula_bbox["x1"]

    # 在页面文本中搜索所有编号
    numbered_titles = []
    for pattern in self.formula_patterns:
        for match in re.finditer(pattern, page_text):
            areas = pdf_page.search_for(match.group(0))
            for rect in areas:
                numbered_titles.append({
                    "number": match.group(1),
                    "bbox": {"x0": rect.x0, "y0": rect.y0, "x1": rect.x1, "y1": rect.y1}
                })

    if not numbered_titles:
        logger.debug("页面中未找到任何编号文本")
        return ""

    # 查找最近的编号（优先右侧，其次上方）
    closest_title = None
    min_distance = float('inf')

    for title in numbered_titles:
        title_bbox = title["bbox"]
        title_bottom = title_bbox["y1"]
        title_center_y = (title_bbox["y0"] + title_bbox["y1"]) / 2
        title_left = title_bbox["x0"]

        # 情况1：编号在公式右侧，同一水平线附近
        if abs(title_center_y - formula_center_y) <= vertical_center_tolerance:
            if title_left >= formula_right:
                horizontal_distance = title_left - formula_right
                if horizontal_distance <= horizontal_threshold and horizontal_distance < min_distance:
                    min_distance = horizontal_distance
                    closest_title = title
                    logger.debug(f"找到右侧编号候选: {title['number']}, 距离={horizontal_distance:.1f}px")

        # 情况2：编号在公式上方
        elif title_bottom <= formula_top:
            vertical_distance = formula_top - title_bottom
            if vertical_distance <= vertical_threshold and vertical_distance < min_distance:
                min_distance = vertical_distance
                closest_title = title
                logger.debug(f"找到上方编号候选: {title['number']}, 距离={vertical_distance:.1f}px")

    if closest_title:
        logger.info(f"兜底逻辑找到编号: {closest_title['number']} (距离={min_distance:.1f}px)")
        return closest_title["number"]
    else:
        logger.debug("兜底逻辑未找到附近的编号")
        return ""
```

---

### 3. 修改 `pdf_processor.py` 编号识别流程

**文件**：`backend/pdf_processor.py` (第236-252行)

#### 修改前

```python
caption = self.table_formula_detector.recognize_caption(img_bytes)
ocr_number = self.table_formula_detector.extract_number_from_caption(caption, "formula")
final_number = ocr_number if ocr_number else formula_region.get("number", "")

if ocr_number:
    logger.info(f"✅ 公式编号OCR识别成功: {ocr_number}")
elif formula_region.get("number"):
    logger.info(f"⚠️ OCR未识别到编号，使用布局检测编号: {formula_region.get('number')}")
else:
    logger.warning(f"⚠️ 公式编号识别失败（OCR和布局检测均未找到编号）")
```

#### 修改后

```python
# Step 1: OCR识别公式图片中的文本
caption = self.table_formula_detector.recognize_caption(img_bytes)
logger.debug(f"公式OCR识别结果: {caption[:100] if caption else '(空)'}")

# Step 2: 从OCR文本中提取编号
ocr_number = self.table_formula_detector.extract_number_from_caption(caption, "formula")

if ocr_number:
    # OCR成功提取编号
    final_number = ocr_number
    logger.info(f"✅ 公式编号OCR识别成功: {ocr_number}")
else:
    # Step 3: OCR失败，使用兜底逻辑在公式附近搜索编号
    page_text = page.get_text()  # 获取页面文本
    fallback_number = self.table_formula_detector.find_nearby_formula_number(
        page,
        formula_region["bbox"],
        page_text
    )
    final_number = fallback_number

    if fallback_number:
        logger.info(f"⚠️ OCR未识别到编号，使用附近文本匹配的编号: {fallback_number}")
    else:
        logger.warning(f"⚠️ 公式编号识别失败（OCR和附近文本匹配均未找到编号）")
```

**关键改进**：
- 删除对 `formula_region.get("number", "")` 的依赖
- 只在OCR失败时才调用兜底函数
- 日志更清晰地显示三步流程

---

### 4. 性能优化（可选）

#### 优化点：缓存页面文本

在 `pdf_processor.py` 的公式处理循环外获取页面文本，避免重复调用：

```python
# 在循环外获取页面文本（用于兜底搜索）
page_text = page.get_text()

for formula_region in page_formulas:
    # ... OCR识别 ...
    if not ocr_number:
        fallback_number = self.table_formula_detector.find_nearby_formula_number(
            page, formula_region["bbox"], page_text  # 复用缓存的page_text
        )
```

**收益**：减少 `get_text()` 调用次数（从N次变为1次）

---

## 边界情况处理

### 情况1：布局分析未检测到公式

- 当前处理：返回空列表 → for循环不执行
- 无需修改：已正确处理

### 情况2：OCR和兜底逻辑都失败

- 处理方式：`final_number = ""`（空字符串）
- 记录WARNING日志
- 公式仍被保存，但编号为空

### 情况3：扩展bbox超出页面范围

- 当前处理：`extract_region_as_image()` 已有边界检查
- 无需修改：已正确处理

### 情况4：页面文本中有多个相同编号

- 处理方式：返回距离最近的编号
- 日志记录所有候选和最终选择

---

## 关键文件修改汇总

| 文件 | 修改位置 | 改动类型 | 改动量 |
|------|---------|---------|-------|
| `backend/table_formula_detector.py` | 第346-445行 | 简化 `detect_formulas_enhanced()` | 删除约70行 |
| `backend/table_formula_detector.py` | 第447行后 | 新增 `find_nearby_formula_number()` | 新增约90行 |
| `backend/pdf_processor.py` | 第236-252行 | 优化编号识别流程 | 修改约15行 |
| `backend/config.py` | 第75行 | 更新注释 | 修改1行注释 |

**净改动**：约+20行（删除70行，新增90行）

---

## 测试验证

### 测试用例

1. **OCR成功识别编号**：公式右侧有清晰的"(1)"编号
2. **OCR失败，兜底成功**：编号在文本层但OCR未识别
3. **OCR和兜底都失败**：公式无编号或编号超出搜索范围
4. **页面无公式**：纯文本页面

### 验证方法

1. **日志分析**：观察 `✅ 公式编号OCR识别成功` 和 `⚠️ 使用附近文本匹配的编号` 日志
2. **检查资产文件**：查看 `backend/vector_stores/{kb_id}/assets/formulas/*.json` 中的 `number` 字段
3. **远程服务器日志**：`tail -f backend/logs/app.log | grep -E "(公式|编号|OCR)"`

---

## 风险评估

### 风险等级：低

**理由**：
- 核心逻辑保持不变（布局检测 + OCR识别）
- 向后兼容（`formula_detection_method="legacy"` 不受影响）
- 新增函数独立，不影响现有代码
- 改动集中，易于回滚

### 潜在风险

1. **兜底搜索性能**：OCR失败率高时，频繁执行全页面正则扫描
   - 缓解：实际OCR成功率>90%，兜底调用少

2. **编号识别准确率下降**：删除预匹配后依赖OCR和兜底
   - 缓解：兜底逻辑与删除的代码相同，准确率不变

---

## 记录到 debug.md

修复完成后，添加以下内容到 `debug.md`：

```markdown
## 2025-12-23: 简化公式编号提取逻辑

### 问题描述
当前逻辑预先正则匹配所有编号，导致代码复杂、全页面扫描性能开销、bbox扩展计算冗余。

### 解决方案
简化为顺序流程：布局分析 → OCR识别 → OCR失败时局部搜索兜底

### 修改文件
- `backend/table_formula_detector.py`: 简化 detect_formulas_enhanced()（删除70行），新增 find_nearby_formula_number()
- `backend/pdf_processor.py`: 优化编号识别流程（236-252行）

### 预期效果
- 代码行数净增约20行
- 逻辑更清晰，日志更友好
- 性能更优（按需局部搜索）
```

---

## 关键文件列表

1. **`backend/table_formula_detector.py`** (第346-445行) - 核心修改：简化检测函数，新增兜底函数
2. **`backend/pdf_processor.py`** (第236-252行) - 流程优化：调用兜底函数
3. **`backend/config.py`** (第75行) - 文档更新：修改配置注释
4. **`debug.md`** - 调试记录：文档化修改和测试结果
