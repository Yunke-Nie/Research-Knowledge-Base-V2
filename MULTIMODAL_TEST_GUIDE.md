# 多模态RAG功能测试指南

## 快速开始

### 前置条件

1. **安装依赖**（如果尚未安装）：
   ```bash
   cd E:\pycharmproject\langchain\OCR_RAG
   pip install -r backend/requirements.txt
   ```

2. **配置环境变量**：
   确保 `.env` 文件中已配置 `OPENAI_API_KEY`

3. **启动后端服务**：
   ```bash
   python start.py
   ```
   等待看到 `✅ 向量存储管理器初始化成功` 和 `✅ 任务管理器已启动`

### 方法一：使用自动化测试脚本（推荐）

在新的终端窗口中运行：

```bash
cd E:\pycharmproject\langchain\OCR_RAG\backend

# 测试包含图片和表格的PDF
python test_multimodal.py --pdf-with-images "your_image.pdf" --pdf-with-tables "your_table.pdf"
```

**测试脚本会自动**：
- ✅ 检查后端服务是否运行
- ✅ 创建测试知识库
- ✅ 上传PDF并提取图片/表格
- ✅ 验证OCR识别效果
- ✅ 验证表格Markdown转换
- ✅ 执行多模态查询测试
- ✅ 清理测试数据

### 方法二：手动测试

#### 步骤1：创建测试知识库

使用前端界面或API：
```bash
curl -X POST http://localhost:8030/api/knowledge-base/create \
  -H "Content-Type: application/json" \
  -d '{
    "kb_id": "test_multimodal",
    "kb_name": "多模态测试",
    "description": "测试图片和表格功能"
  }'
```

#### 步骤2：上传包含图片的PDF

通过前端"知识库管理"界面上传，或使用API：
```python
import base64
import requests

# 读取PDF
with open("your_pdf.pdf", "rb") as f:
    pdf_bytes = f.read()

pdf_base64 = base64.b64encode(pdf_bytes).decode()

# 上传（异步）
response = requests.post(
    "http://localhost:8030/api/knowledge-base/test_multimodal/upload/async",
    json={
        "content": f"data:application/pdf;base64,{pdf_base64}",
        "filename": "test.pdf"
    }
)

task_id = response.json()["task_id"]
print(f"任务ID: {task_id}")
```

#### 步骤3：查看处理进度

访问SSE流查看实时进度：
```
http://localhost:8030/api/tasks/{task_id}/stream
```

#### 步骤4：检查资产存储

查看生成的图片和表格文件：
```bash
# 图片资产
dir backend\vector_stores\test_multimodal\assets\images

# 表格资产
dir backend\vector_stores\test_multimodal\assets\tables
```

#### 步骤5：测试查询

在前端选择 `test_multimodal` 知识库，然后提问：
- "这个文档中的图片显示了什么？"
- "表格中的数据是什么？"
- "根据图表，销售趋势如何？"

观察AI回答是否引用了图片和表格。

## 验证检查清单

### ✅ 图片OCR功能

- [ ] PDF中的图片被正确提取
- [ ] `assets/images/` 目录下生成了JSON文件
- [ ] JSON文件包含以下字段：
  - `ocr_text`: OCR识别的文字
  - `searchable_text`: 可搜索的文本
  - `base64_data`: 原始图片数据
  - `page_number`, `width`, `height`
- [ ] 向量预览API显示 `type: "image"` 的文档块
- [ ] 查询图片内容时能检索到相关图片

### ✅ 表格提取功能

- [ ] PDF中的表格被正确识别
- [ ] `assets/tables/` 目录下生成了JSON文件
- [ ] JSON文件包含以下字段：
  - `markdown`: Markdown格式的表格
  - `searchable_text`: 可搜索的文本
  - `row_count`, `col_count`: 表格尺寸
  - `page_number`
- [ ] 向量预览API显示 `type: "table"` 的文档块
- [ ] 查询表格数据时能检索到相关表格

### ✅ 多模态检索

- [ ] 查询相关内容时，AI回答中包含引用标记（如[1]、[2]）
- [ ] 流式响应中返回 `type: "image_reference"` 事件
- [ ] 流式响应中返回 `type: "table_reference"` 事件
- [ ] 前端正确显示图片引用
- [ ] 前端正确显示表格引用（如果已实现）

## 常见问题

### Q1: PaddleOCR首次运行很慢

**原因**：首次运行需要下载OCR模型文件（约几百MB）

**解决**：
- 等待下载完成（仅首次）
- 或设置镜像加速：`export HF_ENDPOINT=https://hf-mirror.com`

### Q2: OCR识别准确率不高

**可能原因**：
- 图片分辨率太低
- 图片中文字不清晰
- 语言设置不匹配

**解决**：
- 检查配置：`config.py` 中的 `ocr_languages = ["ch", "en"]`
- 可选择开启GPT-4V描述：设置 `enable_image_description = True`

### Q3: 表格提取失败

**可能原因**：
- 表格结构过于复杂（合并单元格、嵌套表格）
- PDF中的表格是图片而非结构化数据

**解决**：
- UnstructuredLoader会尽力提取，但复杂表格可能不完整
- 检查生成的Markdown是否保留了主要内容
- 对于图片表格，OCR会尝试识别文字

### Q4: 查询时没有返回图片/表格引用

**可能原因**：
- 向量检索相似度过低
- 查询内容与图片/表格内容不匹配

**调试步骤**：
1. 检查向量预览API，确认图片/表格块已存储
2. 查看 `searchable_text` 字段内容
3. 调整查询语句，使用图片/表格中的关键词
4. 降低相似度阈值：`config.py` 中的 `similarity_threshold`

### Q5: 后端服务启动失败

**检查项**：
- PaddleOCR依赖是否安装成功：`pip list | grep paddle`
- OpenAI API密钥是否配置：检查 `.env` 文件
- 端口8030是否被占用：`netstat -ano | findstr 8030`

## 性能优化建议

### 1. OCR性能优化

如果处理速度较慢，可以：
- 仅对必要的PDF启用图片OCR
- 图片过多时考虑采样（仅处理部分图片）
- 使用GPU加速PaddleOCR（需安装paddlepaddle-gpu）

### 2. 存储空间优化

- 图片已自动压缩到最大边长1024px
- 定期清理不再使用的知识库
- 考虑使用对象存储（S3/OSS）替代本地文件系统

### 3. 检索性能优化

- 合理设置 `retrieval_top_k` 参数（默认5）
- 使用 `max_images_in_context` 限制上下文中的图片数量
- 对于大型知识库，考虑分库存储

## 下一步

完成基础测试后，您可以：

1. **集成到前端**：
   - 在引用抽屉中显示表格（参考debug.md中的前端修改）
   - 为图片引用添加OCR文字显示

2. **启用GPT-4V**（可选）：
   - 修改 `.env`: `ENABLE_IMAGE_DESCRIPTION=true`
   - 重启后端服务
   - 测试图片描述生成效果

3. **生产环境部署**：
   - 评估OCR和检索性能
   - 监控API调用成本
   - 配置日志和监控

## 支持

如有问题，请查看：
- `debug.md` - 详细的实现文档和问题记录
- 后端日志：`logs/app.log`
- API文档：`http://localhost:8030/docs`
