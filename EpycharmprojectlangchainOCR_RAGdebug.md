
### 问题 #14: PDF 表格和公式检测实现（图片化方案） (2025-12-15)

#### 需求概述

在现有 OCR_RAG 系统基础上，增加表格和公式的识别与关联功能，采用图片化方案实现。

**核心思路**：
1. 识别阶段：读取 PDF 时，将表格和公式区域转换为图片并存储
2. 关联逻辑：
   - 表格：识别标题文字（如"表1 年度销售数据"）与文档块中的"表1"进行匹配
   - 公式：识别编号（如"(1)"、"式2"）与文档块中的"公式(1)"进行匹配
3. 展示逻辑：统一以图片形式发送到前端展示

#### 技术方案

- **识别方式**：PyMuPDF 定位区域 + PaddleOCR 识别标题/编号
- **匹配策略**：模糊匹配 + 位置辅助
- **存储结构**：独立目录（tables/ 和 formulas/ 与 images/ 平行）
- **展示形式**：统一以图片形式展示

#### 实施完成情况

##### 1. 后端核心组件（已完成）

**文件1：backend/table_formula_detector.py** ✅
- 功能：表格和公式检测器（基于 PyMuPDF + PaddleOCR）
- 关键方法：
  - `detect_tables()`: 使用 PyMuPDF 的 `find_tables()` 检测表格区域
  - `detect_formulas()`: 基于正则表达式检测公式编号
  - `extract_region_as_image()`: 提取区域为高清图片（3倍分辨率）
  - `recognize_caption()`: 使用 PaddleOCR 识别标题文字
  - `extract_number_from_caption()`: 从标题中提取编号

**文件2：backend/caption_matcher.py** ✅
- 功能：智能匹配器（模糊匹配 + 位置辅助）
- 关键方法：
  - `match_tables()`: 匹配文本块和表格
  - `match_formulas()`: 匹配文本块和公式
  - `_calculate_match_score()`: 计算匹配分数（编号匹配 0.5 + 标题匹配 0.3 + 页面距离 0.2）

**文件3：backend/multimodal_asset_manager.py（已扩展）** ✅
- 新增方法：
  - `save_formula()`, `load_formula()`, `delete_formula()`, `list_formulas()`
  - `batch_load_assets()`: 批量加载图片、表格、公式资产

**文件4：backend/config.py（已扩展）** ✅
- 新增配置项：
  ```python
  enable_table_detection: bool = True
  enable_formula_detection: bool = True
  table_formula_match_threshold: float = 0.6
  table_formula_max_matches: int = 3
  ```

**文件5：backend/pdf_processor.py（已集成）** ✅
- 在 `__init__` 中初始化检测器和匹配器
- 在 `process_pdf_stream` 中添加：
  - 步骤 2.5：表格和公式检测（进度 35%）
  - 步骤 3.5：智能匹配表格和公式（进度 75%）
- 返回结果中添加 `chunk_to_tables` 和 `chunk_to_formulas`

**文件6：backend/vector_store_manager.py（已完成）** ✅
- 已有方法：
  - `save_table_formula_relations()`: 保存文档块与表格/公式的关联关系
  - `load_table_formula_relations()`: 加载关联关系

**文件7：backend/main.py（已扩展）** ✅
- 上传接口中传递 kb_id 参数
- 保存表格和公式关联关系（步骤 5）
- 引用提取逻辑中添加表格和公式加载：
  - 检查文本块的表格关联
  - 检查文本块的公式关联
  - 批量加载表格和公式数据
  - 将表格/公式转换为图片格式返回给前端

##### 2. 前端适配（已完成）

**文件1：src/api/chat.ts** ✅
- 扩展 `ImageReference` 接口：
  ```typescript
  type?: "image" | "table" | "formula"
  caption?: string  // 表格标题
  number?: string   // 公式编号
  ```

**文件2：src/components/消息气泡.tsx** ✅
- 扩展 `ImageReference` 接口定义
- 修改图片渲染逻辑：
  - 添加类型标签（表格/公式）
  - 显示表格标题（caption）
  - 显示公式编号（number）

#### 核心技术点

##### 1. 表格和公式检测流程

```
PDF 输入
  ↓
PyMuPDF 检测表格/公式区域
  ↓
提取区域为高清图片（3倍分辨率）
  ↓
PaddleOCR 识别标题/编号
  ↓
保存到 tables/ 或 formulas/ 目录
  ↓
文本分块
  ↓
智能匹配（模糊+位置）
  ↓
向量化存储
  ↓
检索 + AI 生成
  ↓
提取引用，返回关联图片
  ↓
前端展示
```

##### 2. 智能匹配评分规则

**匹配分数计算**：
- 精确编号匹配：权重 0.5
- 模糊标题匹配：权重 0.3
- 页面距离：权重 0.2

**阈值**：
- 匹配阈值：0.6（可配置）
- 每个文本块最多关联 3 个表格/公式

**页面距离评分**：
- 同一页：+0.2
- 相邻页：+0.1
- 超过 1 页：不加分

##### 3. 数据存储结构

```
vector_stores/{kb_id}/assets/
├── images/
│   └── img_xxx.json
├── tables/                    # ✅ 新增
│   └── tbl_xxx.json
│       {
│         "table_id": "tbl_abc123",
│         "page_number": 5,
│         "base64_image": "iVBORw0KGgo...",
│         "caption": "表1 年度销售数据",
│         "number": "1",
│         "ocr_text": "表1 年度销售数据 2020 100万...",
│         "bbox": {"x0": 100, "y0": 200, "x1": 500, "y1": 600}
│       }
└── formulas/                  # ✅ 新增
    └── formula_xxx.json
        {
          "formula_id": "formula_xyz789",
          "page_number": 8,
          "base64_image": "iVBORw0KGgo...",
          "number": "1",
          "raw_text": "(1)",
          "bbox": {"x0": 150, "y0": 300, "x1": 400, "y1": 350}
        }
```

##### 4. 引用提取增强逻辑

在 `extract_references_from_content()` 函数中：

```python
# 加载表格和公式关联关系
table_formula_relations = vector_store_manager.load_table_formula_relations(kb_id)

for match in matches:
    chunk_id = chunk.get("id")
    
    # 检查表格关联
    if chunk_id in table_formula_relations.get("tables", {}):
        table_ids = table_formula_relations["tables"][chunk_id]
        for table_id in table_ids:
            image_refs_to_load.append(("table", table_id))
    
    # 检查公式关联
    if chunk_id in table_formula_relations.get("formulas", {}):
        formula_ids = table_formula_relations["formulas"][chunk_id]
        for formula_id in formula_ids:
            image_refs_to_load.append(("formula", formula_id))

# 批量加载资产（图片/表格/公式）
for asset_type, asset_id in image_refs_to_load:
    if asset_type == "table":
        table_data = asset_manager.load_table(kb_id, asset_id)
        # 转换为图片格式
        table_image_data = {
            "image_id": table_data["table_id"],
            "base64_data": table_data["base64_image"],
            "type": "table",
            "caption": table_data.get("caption", ""),
            ...
        }
    elif asset_type == "formula":
        formula_data = asset_manager.load_formula(kb_id, asset_id)
        # 转换为图片格式
        formula_image_data = {
            "image_id": formula_data["formula_id"],
            "base64_data": formula_data["base64_image"],
            "type": "formula",
            "number": formula_data.get("number", ""),
            ...
        }
```

#### 涉及文件清单

| 文件路径 | 类型 | 说明 |
|---------|------|------|
| `backend/table_formula_detector.py` | 新建 | 表格和公式检测器（253行） |
| `backend/caption_matcher.py` | 新建 | 智能匹配器（215行） |
| `backend/multimodal_asset_manager.py` | 修改 | 添加公式相关方法（约60行新增） |
| `backend/config.py` | 修改 | 添加配置项（7行新增） |
| `backend/pdf_processor.py` | 修改 | 集成检测和匹配（约130行新增） |
| `backend/main.py` | 修改 | 保存和加载关联关系，引用提取（约90行新增） |
| `src/api/chat.ts` | 修改 | 扩展类型定义（3行新增） |
| `src/components/消息气泡.tsx` | 修改 | 扩展展示逻辑（约40行新增） |

#### 核心改进

✅ **表格检测**：
- 使用 PyMuPDF 内置的 `find_tables()` API
- 过滤过小的表格（宽高 < 50px）
- OCR 识别标题并提取编号
- 保存为高清图片（3倍分辨率）

✅ **公式检测**：
- 基于正则表达式检测编号模式（(1), 式1, 公式1, Formula (1), Eq. (1)）
- 扩展区域包含完整公式（向左右上下扩展）
- 去重（同一页相同编号只保留一次）
- 保存为高清图片

✅ **智能匹配**：
- 三维评分：编号匹配 + 标题匹配 + 页面距离
- 模糊匹配：使用 SequenceMatcher 计算相似度
- 位置辅助：页面距离越近分数越高
- Top-N 选择：每个文本块最多关联 3 个

✅ **前端展示**：
- 类型标签：📊 表格 / 🧮 公式
- 表格显示标题（caption）
- 公式显示编号（number）
- 页码信息

#### 技术亮点

1. **绕过 PaddleOCR 初始化问题**
   - 使用 `use_ocr` 参数控制是否启用 OCR
   - 首次导入时延迟加载，避免启动失败
   - 添加 try-except 捕获导入错误

2. **统一图片化处理**
   - 表格和公式统一转换为图片
   - 前端无需特殊渲染逻辑
   - 保持与现有图片处理一致

3. **灵活的匹配策略**
   - 支持多种编号模式
   - 模糊匹配提高准确率
   - 位置辅助增强关联

4. **完善的错误处理**
   - OCR 识别失败不影响检测
   - 匹配失败不影响向量化
   - 加载失败优雅降级

#### 测试建议

1. **表格检测测试**：
   - 上传包含明显表格的 PDF
   - 检查 `vector_stores/{kb_id}/assets/tables/` 目录
   - 验证表格图片质量和 OCR 识别准确性

2. **公式检测测试**：
   - 上传包含编号公式的 PDF（如 "(1)", "式2"）
   - 检查 `vector_stores/{kb_id}/assets/formulas/` 目录
   - 验证公式图片和编号识别

3. **匹配测试**：
   - 查看后端日志中的匹配分数
   - 验证文本块与表格/公式的关联准确性
   - 检查 `table_formula_relations.json` 文件

4. **前端展示测试**：
   - 提问触发表格或公式引用
   - 点击引用标记查看抽屉
   - 验证类型标签、标题、编号显示正确

#### 总结

本次实现成功添加了 PDF 表格和公式检测功能，采用图片化方案：

✅ **核心成果**：
- 2 个新增核心组件（检测器、匹配器）
- 6 个修改的后端文件
- 2 个修改的前端文件
- 完整的检测→匹配→存储→检索→展示流程

✅ **技术方案**：
- PyMuPDF + PaddleOCR 的混合识别
- 三维评分的智能匹配
- 双层存储架构（向量索引 + 文件系统）
- 统一图片化展示

✅ **用户体验**：
- AI 引用表格/公式时自动显示对应图片
- 清晰的类型标签和描述信息
- 与现有图片引用一致的交互

✅ **代码质量**：
- 代码简洁，模块化设计
- 完善的错误处理和日志
- 向后兼容，不影响其他功能

**修复日期**：2025-12-15

---

