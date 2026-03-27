import base64
import io
import fitz  # PyMuPDF
from PIL import Image
from typing import List, Dict, Any, Iterator, Tuple
from langchain_unstructured import UnstructuredLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document
from loguru import logger
import tempfile
import os
from datetime import datetime
from pathlib import Path

# from backend.image_processor import ImageProcessor
# from backend.table_processor import TableProcessor
# from backend.multimodal_asset_manager import MultimodalAssetManager
# from backend.config import settings

from image_processor import ImageProcessor
from table_processor import TableProcessor
from multimodal_asset_manager import MultimodalAssetManager
from config import settings
from table_formula_detector import TableFormulaDetector
from caption_matcher import CaptionMatcher


class PDFProcessor:
    """PDF文档处理器（增强版：支持图片OCR和表格提取）"""

    def __init__(self):
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=200,
            separators=["\n\n", "\n", " ", ""]
        )  #### 常用的文本切分器

        # 初始化多模态处理组件
        self.image_processor = ImageProcessor(
            use_gpt4v=settings.enable_image_description,
            use_ocr=settings.enable_image_ocr
        )
        self.table_processor = TableProcessor()
        self.asset_manager = MultimodalAssetManager(base_dir=settings.vector_store_dir)

        # ✅ 新增：初始化表格和公式检测器
        self.table_formula_detector = TableFormulaDetector(
            use_ocr=settings.enable_image_ocr,
            enable_ml=settings.enable_ml_formula_detection,
            use_gpu=settings.use_gpu_for_formula
        )

        # ✅ 新增：初始化智能匹配器
        self.caption_matcher = CaptionMatcher(
            match_threshold=settings.table_formula_match_threshold,
            max_matches_per_chunk=settings.table_formula_max_matches
        )
    
    async def process_pdf_stream(self, file_content: bytes, filename: str, kb_id: str = "default", doc_id: str = None) -> Iterator[Dict[str, Any]]:
        """
        流式处理PDF文档（增强版：支持图片OCR和表格提取）

        Args:
            file_content: PDF文件内容
            filename: 文件名
            kb_id: 知识库ID

        Yields:
            处理进度和结果
        """
        try:
            # Step 1: 保存临时文件
            yield {
                "type": "progress",
                "step": "saving_file",
                "message": f"正在保存文件 {filename}...",
                "progress": 10
            }
            
            # 创建临时文件
            with tempfile.NamedTemporaryFile(delete=False, suffix='.pdf') as tmp_file:
                tmp_file.write(file_content)
                tmp_file_path = tmp_file.name
            
            try:
                # Step 2: 提取PDF中的图片
                yield {
                    "type": "progress",
                    "step": "extracting_images",
                    "message": "正在提取PDF图片...",
                    "progress": 20
                }

                # 提取所有图片
                pdf_images = self.extract_images_from_pdf(file_content)
                logger.info(f"提取到 {len(pdf_images)} 张图片")

                # 处理图片：OCR识别和描述生成
                processed_images = []
                if settings.enable_image_ocr or settings.enable_image_description:
                    total_images = len(pdf_images)

                    for idx, img in enumerate(pdf_images):
                        # 推送细化的进度（每张图片）
                        yield {
                            "type": "progress",
                            "step": "processing_images",
                            "message": f"正在处理图片 {idx+1}/{total_images}（OCR识别）...",
                            "progress": 30 + int((idx / total_images) * 10)  # 30-40%
                        }

                        try:
                            # 调用图片处理器
                            processed_img = await self.image_processor.process_image(
                                base64_image=img["base64_data"],
                                page_number=img["page_number"],
                                source=filename,
                                context=f"{filename} 第{img['page_number']}页"
                            )

                            # 合并原始图片信息
                            processed_img.update({
                                "image_index": img["image_index"],
                                "width": img["width"],
                                "height": img["height"],
                                "image_type": img.get("image_type", "png")
                            })

                            # 保存图片资产到文件系统
                            image_id = self.asset_manager.save_image(kb_id, processed_img)
                            processed_img["image_id"] = image_id

                            processed_images.append(processed_img)
                        except Exception as e:
                            logger.error(f"处理图片失败: {e}")

                    logger.info(f"图片处理完成：{len(processed_images)} 张")
                else:
                    # 如果不启用图片处理，直接使用原始图片
                    for img in pdf_images:
                        img["image_id"] = f"img_{img['page_number']}_{img['image_index']}"
                        img["ocr_text"] = ""
                        img["description"] = ""
                        img["searchable_text"] = ""
                        processed_images.append(img)

                # 创建页码到图片的映射
                images_by_page = {}
                for img in processed_images:
                    page_num = img["page_number"]
                    if page_num not in images_by_page:
                        images_by_page[page_num] = []
                    images_by_page[page_num].append(img)

                # ✅ Step 2.5: 表格和公式检测（新增）
                detected_tables = []
                detected_formulas = []

                if settings.enable_table_detection or settings.enable_formula_detection:
                    yield {
                        "type": "progress",
                        "step": "detecting_tables_formulas",
                        "message": "正在检测表格和公式...",
                        "progress": 35
                    }

                    pdf_doc = fitz.open(stream=file_content, filetype="pdf")

                    try:
                        for page_idx, page in enumerate(pdf_doc):
                            page_number = page_idx + 1
                            page_rect = page.rect

                            # 检测表格
                            if settings.enable_table_detection:
                                page_tables = self.table_formula_detector.detect_tables(page, pdf_path=tmp_file_path)

                                for table_region in page_tables:
                                    try:
                                        # 提取区域为图片（向上扩展50px以包含表格标题）
                                        img_bytes = self.table_formula_detector.extract_region_as_image(
                                            page,
                                            table_region["bbox"],
                                            expand_top=50  # 向上扩展以包含"表1"等标题
                                        )

                                        if not img_bytes:
                                            continue

                                        # Base64 编码
                                        b64_image = base64.b64encode(img_bytes).decode()

                                        # OCR 识别标题
                                        caption = self.table_formula_detector.recognize_caption(img_bytes)

                                        # 提取编号
                                        number = self.table_formula_detector.extract_number_from_caption(
                                            caption, "table"
                                        )

                                        # 构建表格数据
                                        table_data = {
                                            "page_number": page_number,
                                            "base64_image": b64_image,
                                            "caption": caption,
                                            "number": number,
                                            "ocr_text": caption,  # OCR 识别的完整文本
                                            "bbox": table_region["bbox"],
                                            "source": filename
                                        }

                                        # 保存到文件系统
                                        table_id = self.asset_manager.save_table(kb_id, table_data)
                                        table_data["table_id"] = table_id
                                        detected_tables.append(table_data)

                                    except Exception as e:
                                        logger.error(f"处理表格区域失败: {e}")

                            # 检测公式
                            if settings.enable_formula_detection:
                                page_text = page.get_text()
                                numbered_titles = self.table_formula_detector.extract_numbered_titles(page, page_text)
                                page_formulas = self.table_formula_detector.detect_formulas(page, page_text)

                                for formula_region in page_formulas:
                                    try:
                                        original_bbox = formula_region["bbox"]

                                        # ✅ 先提取公式主体区域用于LaTeX识别（不扩展）
                                        formula_main_bytes = self.table_formula_detector.extract_region_as_image(
                                            page,
                                            original_bbox  # 只提取公式主体，无编号干扰
                                        )

                                        # ✅ 对公式主体识别LaTeX
                                        latex_code, latex_confidence = self.table_formula_detector.recognize_formula_latex(formula_main_bytes)
                                        logger.debug(f"公式LaTeX识别结果: {latex_code[:100] if latex_code else '(空)'}")

                                        # ✅ 再提取扩展后的区域（用于保存完整图片，包含编号）
                                        expanded_bbox = self.table_formula_detector.expand_bbox(
                                            original_bbox,
                                            page_rect,
                                            expand_right=300,  # 向右扩展以包含编号
                                            expand_bottom=20   # 向下扩展以包含多行公式
                                        )
                                        img_bytes = self.table_formula_detector.extract_region_as_image(
                                            page,
                                            expanded_bbox
                                        )

                                        if not img_bytes:
                                            continue

                                        b64_image = base64.b64encode(img_bytes).decode()

                                        # ✅ 新增：同时编码原始公式区域图片（用于保存PNG）
                                        b64_original_image = base64.b64encode(formula_main_bytes).decode() if formula_main_bytes else ""

                                        number_search_bbox = self.table_formula_detector.build_number_search_region(
                                            original_bbox, page_rect, right_width=300, vertical_padding=10  # 增加到300px
                                        )
                                        number_band_text = ""
                                        band_number = ""
                                        if number_search_bbox:
                                            number_band_bytes = self.table_formula_detector.extract_region_as_image(
                                                page,
                                                number_search_bbox
                                            )
                                            if number_band_bytes:
                                                number_band_text = self.table_formula_detector.recognize_caption(number_band_bytes)
                                                band_number = self.table_formula_detector.extract_number_from_caption(
                                                    number_band_text, "formula"
                                                )

                                                if band_number and not self.table_formula_detector.is_valid_formula_number(band_number):
                                                    band_number = ""

                                        caption = self.table_formula_detector.recognize_caption(img_bytes)
                                        logger.debug(f"??OCR????????????: {caption[:100] if caption else '(?)'}")

                                        ocr_number = self.table_formula_detector.extract_number_from_caption(
                                            caption, "formula"
                                        )

                                        if ocr_number and not self.table_formula_detector.is_valid_formula_number(ocr_number):
                                            ocr_number = ""

                                        final_number = ""
                                        number_confidence = 0.0
                                        number_source = "none"

                                        if band_number:
                                            final_number = band_number
                                            number_confidence = 0.85
                                            number_source = "band_ocr"
                                        elif ocr_number:
                                            final_number = ocr_number
                                            number_confidence = 0.65
                                            number_source = "crop_ocr"
                                        else:
                                            fallback_number = self.table_formula_detector.find_nearby_formula_number(
                                                page,
                                                original_bbox,
                                                numbered_titles
                                            )
                                            final_number = fallback_number
                                            if fallback_number:
                                                number_confidence = 0.4
                                                number_source = "nearby_text"
                                                logger.info(f"OCR??????????????????: {fallback_number}")
                                            else:
                                                logger.warning("?????????OCR??????????????")

                                        formula_data = {
                                            "page_number": page_number,
                                            "base64_image": b64_image,  # 扩展后的图片（包含编号，用于显示）
                                            "base64_image_original": b64_original_image,  # ✅ 新增：原始公式区域图片（用于调试）
                                            "number": final_number,
                                            "number_source": number_source,
                                            "number_confidence": number_confidence,
                                            "number_ocr_text": number_band_text,
                                            "raw_text": formula_region.get("raw_text", ""),
                                            "ocr_text": caption,
                                            "latex_code": latex_code,
                                            "latex_confidence": latex_confidence,
                                            "bbox": original_bbox,
                                            "crop_bbox": expanded_bbox,
                                            "number_bbox": number_search_bbox,
                                            "source": filename
                                        }

                                        formula_id = self.asset_manager.save_formula(kb_id, formula_data)
                                        formula_data["formula_id"] = formula_id
                                        detected_formulas.append(formula_data)

                                    except Exception as e:
                                        logger.error(f"处理公式区域失败: {e}")

                        logger.info(f"检测完成：{len(detected_tables)} 个表格，{len(detected_formulas)} 个公式")

                        # 添加 OCR 状态检查
                        if self.table_formula_detector.use_ocr:
                            logger.info("✅ OCR 引擎状态：已启用并准备就绪")
                        else:
                            logger.warning("⚠️ OCR 引擎状态：未启用或初始化失败")
                            logger.warning("→ 影响：表格标题将无法识别，可能导致智能匹配失败")
                            logger.warning("→ 解决：检查 config.py 中 enable_image_ocr 设置和 PaddleOCR 安装")

                    finally:
                        pdf_doc.close()

                # Step 3: 加载PDF文档
                yield {
                    "type": "progress",
                    "step": "loading_pdf",
                    "message": "正在分析PDF结构...",
                    "progress": 40
                }

                # 使用UnstructuredLoader加载PDF（完整OCR配置）
                loader = UnstructuredLoader(
                    file_path=tmp_file_path,
                    partition_via_api=False,  # 本地处理，不使用API
                    strategy="hi_res",  # 高分辨率策略，更好地处理复杂PDF
                    extract_images_in_pdf=True,  # 启用图像提取
                    infer_table_structure=True,  # 启用表格推断
                    languages=["chi_sim"],  # 使用中文OCR（简体中文）
                    chunking_strategy="by_title"  # 按标题分块
                )

                # 加载文档
                documents = []
                for doc in loader.lazy_load():
                    documents.append(doc)

                logger.info(f"PDF加载完成，共 {len(documents)} 个文档块")

                # 提取表格（新增）
                tables = []
                if settings.enable_table_extraction:
                    yield {
                        "type": "progress",
                        "step": "extracting_tables",
                        "message": "正在提取表格数据...",
                        "progress": 50
                    }

                    tables = self.table_processor.extract_tables_from_documents(
                        documents=documents,
                        source=filename
                    )

                    # 保存表格资产到文件系统
                    for table in tables:
                        try:
                            table_id = self.asset_manager.save_table(kb_id, table)
                            table["table_id"] = table_id
                        except Exception as e:
                            logger.error(f"保存表格失败: {e}")

                    logger.info(f"表格提取完成：{len(tables)} 个")

                # Step 3: 文本分块
                yield {
                    "type": "progress",
                    "step": "splitting_text",
                    "message": f"正在切分文本，共 {len(documents)} 个原始块...",
                    "progress": 60
                }
                
                # 合并所有文档内容并调试输出
                full_text = "\n\n".join([doc.page_content for doc in documents])
                logger.info(f"合并后文本长度: {len(full_text)} 字符")

                # 调试：输出前200个字符看看提取到了什么
                preview = full_text[:200] if full_text else "空内容"
                logger.info(f"文本预览: {repr(preview)}")

                # 检查文档元数据
                for i, doc in enumerate(documents):
                    logger.info(f"文档{i}: 长度={len(doc.page_content)}, 元数据={doc.metadata}")
                    if doc.page_content:
                        logger.info(f"文档{i}预览: {repr(doc.page_content[:100])}")

                # 使用RecursiveCharacterTextSplitter进行智能分块
                # 重要修复：使用split_documents而不是split_text，以保留page_number元数据
                split_docs = self.text_splitter.split_documents(documents)
                logger.info(f"文本分块完成，共 {len(split_docs)} 个块")

                # 从split_docs提取纯文本chunks（保持向后兼容）
                text_chunks = [doc.page_content for doc in split_docs]

                # ✅ Step 3.5: 智能匹配表格和公式（新增）
                chunk_to_tables = {}
                chunk_to_formulas = {}

                # ✅ 修复：提前定义 id_prefix，确保在所有地方都使用统一的ID前缀
                # 使用 doc_id，如果未提供则使用 filename（向后兼容）
                id_prefix = doc_id if doc_id else filename
                logger.info(f"使用 ID 前缀: {id_prefix}")

                if detected_tables or detected_formulas:
                    yield {
                        "type": "progress",
                        "step": "matching_tables_formulas",
                        "message": "正在关联表格和公式...",
                        "progress": 75
                    }

                    # 准备文本块数据（用于匹配）
                    temp_text_chunks = []

                    for i, doc in enumerate(split_docs):
                        if doc.page_content.strip():
                            # 直接从文档元数据中获取页码
                            page_number = doc.metadata.get('page_number', 1)

                            temp_text_chunks.append({
                                "id": f"{id_prefix}_text_{i}",
                                "content": doc.page_content.strip(),
                                "metadata": {
                                    "page_number": page_number
                                }
                            })

                    # 执行智能匹配
                    if detected_tables:
                        chunk_to_tables = self.caption_matcher.match_tables(
                            temp_text_chunks, detected_tables
                        )

                    if detected_formulas:
                        chunk_to_formulas = self.caption_matcher.match_formulas(
                            temp_text_chunks, detected_formulas
                        )

                    # 添加详细的调试日志
                    logger.info(f"检测到的表格数量: {len(detected_tables)}")
                    for i, table in enumerate(detected_tables[:3]):  # 只显示前3个
                        logger.debug(f"表格{i}: page={table.get('page_number')}, number='{table.get('number')}', caption='{table.get('caption', '')[:50]}'")

                    logger.info(f"检测到的公式数量: {len(detected_formulas)}")
                    for i, formula in enumerate(detected_formulas[:3]):  # 只显示前3个
                        logger.debug(f"公式{i}: page={formula.get('page_number')}, number='{formula.get('number')}', raw_text='{formula.get('raw_text', '')[:50]}'")

                    logger.info(f"文本块数量: {len(temp_text_chunks)}")
                    for i, chunk in enumerate(temp_text_chunks[:3]):  # 只显示前3个
                        logger.debug(f"文本块{i}: page={chunk.get('metadata', {}).get('page_number')}, content_preview='{chunk.get('content', '')[:50]}'")

                    logger.info(
                        f"智能匹配完成：{len(chunk_to_tables)} 个文本块关联表格，"
                        f"{len(chunk_to_formulas)} 个文本块关联公式"
                    )

                # Step 4: 构建文档块
                yield {
                    "type": "progress",
                    "step": "building_chunks",
                    "message": f"正在构建 {len(text_chunks)} 个文档块...",
                    "progress": 80
                }
                
                # 构建增强型文档块（包含文本块、图片块、表格块）
                enhanced_chunks = []
                text_to_images = {}  # ✅ 新增：存储文本块与图片的关联关系

                # 5.1 文本块（增强：添加图片关联）
                for i, chunk in enumerate(text_chunks):
                    if chunk.strip():  # 过滤空块
                        # 尝试从原始文档块中获取页码信息
                        page_number = 1  # 默认页码
                        if documents:
                            # 寻找包含此chunk内容的原始文档块
                            for doc in documents:
                                if hasattr(doc, 'metadata') and 'page_number' in doc.metadata:
                                    if chunk.strip()[:50] in doc.page_content:
                                        page_number = doc.metadata.get('page_number', 1)
                                        break

                        # ✅ 新增：建立文本块与图片的关联关系
                        page_images = images_by_page.get(page_number, [])
                        if page_images:
                            image_ids = [img["image_id"] for img in page_images]
                            text_to_images[i] = image_ids
                            logger.debug(f"文本块 {i} (第{page_number}页) 关联了 {len(image_ids)} 张图片")

                        text_chunk = {
                            "id": f"{id_prefix}_text_{i}",  # ✅ 修复：使用 id_prefix 而不是 filename
                            "content": chunk.strip(),
                            "metadata": {
                                "type": "text",
                                "source": filename,
                                "chunk_id": i,
                                "chunk_size": len(chunk),
                                "total_chunks": len(text_chunks),
                                "page_number": page_number,
                                "reference_id": f"[{i+1}]",
                                "source_info": f"{filename} - 第{page_number}页"
                            }
                        }
                        enhanced_chunks.append(text_chunk)

                # 5.2 图片块（新增）
                for img in processed_images:
                    if img.get("searchable_text"):  # 只有有可搜索文本的图片才创建块
                        image_chunk = {
                            "id": f"{id_prefix}_image_{img['image_id']}",  # ✅ 修复：使用 id_prefix 而不是 filename
                            "content": img["searchable_text"],  # 用于向量化的文本
                            "metadata": {
                                "type": "image",
                                "source": filename,
                                "page_number": img["page_number"],
                                "image_ref": img["image_id"],  # 引用ID（用于加载完整数据）
                                "reference_id": f"[图{img['page_number']}-{img['image_index']}]",
                                # 保留OCR文本（用于语义相似度计算）
                                "ocr_text": img.get("ocr_text", ""),
                                # bbox处理：拆分为独立字段（Chroma兼容）
                                "bbox_x0": img.get("bbox", {}).get("x0") if img.get("bbox") else None,
                                "bbox_y0": img.get("bbox", {}).get("y0") if img.get("bbox") else None,
                                "bbox_x1": img.get("bbox", {}).get("x1") if img.get("bbox") else None,
                                "bbox_y1": img.get("bbox", {}).get("y1") if img.get("bbox") else None,
                            }
                        }
                        enhanced_chunks.append(image_chunk)

                # 5.3 表格块（新增）
                for table in tables:
                    if table.get("searchable_text"):  # 只有有可搜索文本的表格才创建块
                        table_chunk = {
                            "id": f"{id_prefix}_table_{table['table_id']}",  # ✅ 修复：使用 id_prefix 而不是 filename
                            "content": table["searchable_text"],  # 用于向量化的文本
                            "metadata": {
                                "type": "table",
                                "source": filename,
                                "page_number": table["page_number"],
                                "table_ref": table["table_id"],  # 引用ID（用于加载完整数据）
                                "row_count": table.get("row_count", 0),
                                "col_count": table.get("col_count", 0),
                                "reference_id": f"[表{table['page_number']}]"
                            }
                        }
                        enhanced_chunks.append(table_chunk)
                
                # Step 5: 完成处理
                yield {
                    "type": "progress",
                    "step": "completed",
                    "message": f"处理完成！共生成 {len(enhanced_chunks)} 个文档块（文本:{len(text_chunks)}, 图片:{len(processed_images)}, 表格:{len(tables)}），"
                              f"检测到 {len(detected_tables)} 个表格图片、{len(detected_formulas)} 个公式图片，"
                              f"建立 {len(text_to_images)} 个文本-图片关联",
                    "progress": 100
                }

                # 返回处理结果
                yield {
                    "type": "result",
                    "chunks": enhanced_chunks,
                    "chunk_to_images": text_to_images,  # ✅ 文本-图片关联关系
                    "chunk_to_tables": chunk_to_tables,  # ✅ 新增：文本-表格关联关系
                    "chunk_to_formulas": chunk_to_formulas,  # ✅ 新增：文本-公式关联关系
                    "summary": {
                        "filename": filename,
                        "total_chunks": len(enhanced_chunks),
                        "text_chunks": len(text_chunks),
                        "image_chunks": len(processed_images),
                        "table_chunks": len(tables),
                        "detected_table_images": len(detected_tables),  # ✅ 新增：检测到的表格图片数
                        "detected_formula_images": len(detected_formulas),  # ✅ 新增：检测到的公式图片数
                        "total_characters": sum(len(chunk["content"]) for chunk in enhanced_chunks),
                        "total_images": len(pdf_images),
                        "processing_strategy": "hi_res",
                        "chunk_relations_count": len(text_to_images)  # ✅ 新增：关联关系统计
                    }
                }

            ### 6. 清理与错误处理（第 152-162 行）， finally:块确保临时文件被删除
            finally:
                # 清理临时文件
                if os.path.exists(tmp_file_path):
                    os.unlink(tmp_file_path)
                    
        except Exception as e:
            logger.error(f"PDF处理失败: {str(e)}")
            yield {
                "type": "error",
                "error": f"PDF处理失败: {str(e)}"
            }
    
    def pdf_page_to_base64(self, pdf_content: bytes, page_number: int) -> str:
        """
        将PDF的某一页转为base64编码的图像
        用于多模态模型处理
        """
        try:
            # 从内存中打开PDF
            ##   实现步骤：
        # 1. 使用 PyMuPDF (fitz) 从内存打开 PDF
        # 2. 加载指定页面（注意页码从 0 开始）
        # 3. 渲染为像素图（pixmap）
        # 4. 转换为 PIL 图像对象
        # 5. 保存为 PNG 格式并 base64 编码
        # 6. 关闭 PDF 文档释放资源

            pdf_document = fitz.open(stream=pdf_content, filetype="pdf")
            page = pdf_document.load_page(page_number - 1)  # 0-based indexing
            pix = page.get_pixmap()
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            
            buffer = io.BytesIO()
            img.save(buffer, format="PNG")
            pdf_document.close()
            
            return base64.b64encode(buffer.getvalue()).decode("utf-8")
            
        except Exception as e:
            logger.error(f"PDF页面转图像失败: {str(e)}")
            raise
    
    async def extract_pdf_pages_as_images(self, file_content: bytes, max_pages: int = 5) -> List[str]:
        """
       提取 PDF 前 N 页作为图像列表（默认前 5 页）。用于多模态处理
        """
        try:
            pdf_document = fitz.open(stream=file_content, filetype="pdf")
            total_pages = len(pdf_document)
            pages_to_extract = min(max_pages, total_pages)

            images = []
            for page_num in range(pages_to_extract):
                page = pdf_document.load_page(page_num)
                pix = page.get_pixmap()
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

                buffer = io.BytesIO()
                img.save(buffer, format="PNG")
                base64_image = base64.b64encode(buffer.getvalue()).decode("utf-8")
                images.append(base64_image)

            pdf_document.close()
            logger.info(f"提取了 {len(images)} 页PDF图像")
            return images

        except Exception as e:
            logger.error(f"PDF图像提取失败: {str(e)}")
            raise

    def extract_images_from_pdf(self, file_content: bytes) -> List[Dict[str, Any]]:
        """
        从PDF中提取所有嵌入的图片对象
        返回图片列表，每个图片包含：
        - page_number: 所在页码
        - image_index: 在该页的图片索引
        - base64_data: base64编码的图片数据
        - width: 图片宽度
        - height: 图片高度
        - image_type: 图片格式（如'png', 'jpeg'等）
        """
        try:
            pdf_document = fitz.open(stream=file_content, filetype="pdf")
            total_pages = len(pdf_document)
            extracted_images = []

            for page_num in range(total_pages):
                page = pdf_document.load_page(page_num)
                image_list = page.get_images(full=True)

                for img_index, img_info in enumerate(image_list):
                    xref = img_info[0]  # 图片的xref引用

                    # 获取图片bbox坐标
                    bbox_dict = None
                    try:
                        # 方法1（推荐）：使用 page.get_image_bbox()
                        bbox = page.get_image_bbox(xref)  # 返回 fitz.Rect(x0, y0, x1, y1)

                        # 如果方法1返回None，尝试方法2
                        if bbox is None:
                            rects = page.get_image_rects(xref)
                            bbox = rects[0] if rects else None

                        # 构造bbox字典
                        if bbox:
                            bbox_dict = {
                                "x0": float(bbox.x0),
                                "y0": float(bbox.y0),
                                "x1": float(bbox.x1),
                                "y1": float(bbox.y1)
                            }

                    except Exception as e:
                        logger.warning(f"获取图片bbox失败 (xref={xref}): {e}")
                        bbox_dict = None

                    try:
                        # 提取图片字节数据
                        base_image = pdf_document.extract_image(xref)
                        image_bytes = base_image["image"]
                        image_ext = base_image["ext"]  # 图片格式扩展名

                        # 将图片加载为PIL Image以获取尺寸信息
                        img = Image.open(io.BytesIO(image_bytes))
                        width, height = img.size

                        # 压缩大图片以节省存储和传输
                        max_dimension = 1024  # 最大边长
                        if width > max_dimension or height > max_dimension:
                            ratio = min(max_dimension / width, max_dimension / height)
                            new_size = (int(width * ratio), int(height * ratio))
                            img = img.resize(new_size, Image.Resampling.LANCZOS)
                            width, height = new_size

                            # 重新编码压缩后的图片
                            buffer = io.BytesIO()
                            img.save(buffer, format='PNG', optimize=True)
                            image_bytes = buffer.getvalue()
                            image_ext = 'png'

                        # 转换为base64
                        base64_data = base64.b64encode(image_bytes).decode("utf-8")

                        # 只保存有效大小的图片（过滤太小的图标等）1
                        if width >= 50 and height >= 50:
                            extracted_images.append({
                                "page_number": page_num + 1,  # 转为1-based
                                "image_index": img_index,
                                "base64_data": base64_data,
                                "width": width,
                                "height": height,
                                "image_type": image_ext,
                                "size_bytes": len(image_bytes),
                                "bbox": bbox_dict  # 新增：bbox坐标
                            })

                    except Exception as img_error:
                        logger.warning(f"提取第{page_num + 1}页第{img_index}张图片失败: {str(img_error)}")
                        continue

            pdf_document.close()
            logger.info(f"从PDF中提取了 {len(extracted_images)} 张图片")
            return extracted_images

        except Exception as e:
            logger.error(f"PDF图片提取失败: {str(e)}")
            return []

    def export_text_chunks_to_file(
        self,
        kb_id: str,
        text_chunks: List[Dict],
        base_dir: Path = None
    ) -> str:
        """
        导出文本块到txt文件，方便查验

        Args:
            kb_id: 知识库ID
            text_chunks: 文本块列表 [{"id": ..., "content": ..., "metadata": {...}}, ...]
            base_dir: 基础目录，默认使用vector_stores/kb_id/

        Returns:
            导出文件的绝对路径
        """
        try:
            if base_dir is None:
                base_dir = Path(settings.vector_store_dir) / kb_id
            else:
                base_dir = Path(base_dir)

            base_dir.mkdir(parents=True, exist_ok=True)

            output_file = base_dir / "text_chunks.txt"

            with open(output_file, "w", encoding="utf-8") as f:
                f.write("=" * 100 + "\n")
                f.write(f"文本块导出文件 - 知识库ID: {kb_id}\n")
                f.write(f"导出时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"文本块总数: {len(text_chunks)}\n")
                f.write("=" * 100 + "\n\n")

                for i, chunk in enumerate(text_chunks, 1):
                    chunk_id = chunk.get("id", f"未知ID_{i}")
                    content = chunk.get("content", "")
                    metadata = chunk.get("metadata", {})
                    page_number = metadata.get("page_number", "未知")

                    f.write(f"{'=' * 100}\n")
                    f.write(f"[文本块 {i}/{len(text_chunks)}]\n")
                    f.write(f"ID: {chunk_id}\n")
                    f.write(f"页码: {page_number}\n")
                    f.write(f"字符数: {len(content)}\n")
                    f.write(f"{'-' * 100}\n")
                    f.write(f"{content}\n")
                    f.write(f"{'-' * 100}\n\n")

            logger.info(f"✅ 文本块已导出到: {output_file.absolute()}")
            return str(output_file.absolute())

        except Exception as e:
            logger.error(f"❌ 文本块导出失败: {str(e)}")
            raise 
