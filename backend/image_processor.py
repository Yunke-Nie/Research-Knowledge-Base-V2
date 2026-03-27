"""
图片处理器
功能：提取图片中的文字内容（OCR）和可选的图片描述（GPT-4V）
"""

import base64
import io
from typing import Dict, Optional
from pathlib import Path
from PIL import Image
from loguru import logger


class ImageProcessor:
    """图片处理器：OCR文字提取 + 可选的GPT-4V描述生成"""

    def __init__(self, use_gpt4v: bool = False, use_ocr: bool = True):
        """
        初始化图片处理器

        Args:
            use_gpt4v: 是否使用GPT-4V生成图片描述（默认关闭）
            use_ocr: 是否使用OCR提取图片文字（默认开启）
        """
        self.use_gpt4v = use_gpt4v
        self.use_ocr = use_ocr

        # 初始化OCR引擎
        if self.use_ocr:
            try:
                from paddleocr import PaddleOCR
                self.ocr_engine = PaddleOCR(
                    use_angle_cls=True,
                    lang="ch",
                    show_log=False
                )
                logger.info("PaddleOCR 初始化成功")
            except ImportError:
                logger.warning("PaddleOCR 未安装，OCR功能将被禁用")
                self.use_ocr = False
                self.ocr_engine = None

        # 初始化GPT-4V客户端
        if self.use_gpt4v:
            try:
                from openai import AsyncOpenAI
                from backend.env_config import OPENAI_API_KEY, OPENAI_BASE_URL
                self.openai_client = AsyncOpenAI(
                    api_key=OPENAI_API_KEY,
                    base_url=OPENAI_BASE_URL
                )
                logger.info("GPT-4V 客户端初始化成功")
            except ImportError:
                logger.warning("OpenAI 客户端未安装，GPT-4V功能将被禁用")
                self.use_gpt4v = False
                self.openai_client = None

    async def process_image(
        self,
        base64_image: str,
        page_number: int,
        source: str = "",
        context: str = ""
    ) -> Dict:
        """
        处理单张图片，提取OCR文字和生成描述

        Args:
            base64_image: 图片的base64编码数据
            page_number: 图片所在页码
            source: 来源文件名
            context: 上下文信息（如文档标题）

        Returns:
            {
                "ocr_text": "图片中识别的文字",
                "description": "GPT-4V生成的描述（如果启用）",
                "searchable_text": "用于向量化的文本",
                "base64_data": "原始base64数据",
                "page_number": 页码,
                "source": "来源文件"
            }
        """
        result = {
            "ocr_text": "",
            "description": "",
            "searchable_text": "",
            "base64_data": base64_image,
            "page_number": page_number,
            "source": source
        }

        # 1. OCR文字提取
        if self.use_ocr:
            try:
                ocr_text = self._extract_text_from_image(base64_image)
                result["ocr_text"] = ocr_text
                logger.debug(f"OCR提取文字成功：{len(ocr_text)} 字符")
            except Exception as e:
                logger.error(f"OCR提取失败: {e}")

        # 2. GPT-4V图片描述生成
        if self.use_gpt4v:
            try:
                description = await self._generate_image_description(
                    base64_image,
                    context
                )
                result["description"] = description
                logger.debug(f"GPT-4V描述生成成功：{len(description)} 字符")
            except Exception as e:
                logger.error(f"GPT-4V描述生成失败: {e}")

        # 3. 生成可搜索文本
        result["searchable_text"] = self._generate_searchable_text(
            page_number=page_number,
            ocr_text=result["ocr_text"],
            description=result["description"]
        )

        return result

    def _extract_text_from_image(self, base64_image: str) -> str:
        """
        使用PaddleOCR提取图片中的文字

        Args:
            base64_image: base64编码的图片数据

        Returns:
            提取的文字内容
        """
        if not self.use_ocr or self.ocr_engine is None:
            return ""

        try:
            # 解码base64图片
            image_bytes = base64.b64decode(base64_image)
            image = Image.open(io.BytesIO(image_bytes))

            # 转换为RGB模式（PaddleOCR要求）
            if image.mode != 'RGB':
                image = image.convert('RGB')

            # OCR识别
            result = self.ocr_engine.ocr(image, cls=True)

            # 提取文字
            texts = []
            if result and result[0]:
                for line in result[0]:
                    try:
                        # 验证结构完整性
                        if line and len(line) > 1 and isinstance(line[1], (tuple, list)) and len(line[1]) > 0:
                            text = line[1][0]  # line[1][0]是识别的文字
                            if isinstance(text, str) and text.strip():  # 确保是非空字符串
                                texts.append(text)
                    except (IndexError, TypeError) as e:
                        # 跳过格式异常的行
                        logger.debug(f"跳过异常OCR结果行: {e}")
                        continue

            return " ".join(texts)

        except Exception as e:
            logger.error(f"OCR 提取失败: {type(e).__name__}: {str(e)}")
            logger.debug(f"OCR 提取失败详情", exc_info=True)
            return ""

    async def _generate_image_description(
        self,
        base64_image: str,
        context: str
    ) -> str:
        """
        使用GPT-4V生成图片内容描述

        Args:
            base64_image: base64编码的图片数据
            context: 上下文信息

        Returns:
            图片描述
        """
        if not self.use_gpt4v or self.openai_client is None:
            return ""

        prompt = f"""请详细描述这张图片的内容，重点关注：
1. 图表类型（折线图、柱状图、饼图、流程图等）
2. 数据趋势和关键数值
3. 图片中的文字内容
4. 其他重要的视觉信息

上下文：{context}

请用简洁的语言描述，不超过200字。"""

        try:
            response = await self.openai_client.chat.completions.create(
                model="gpt-4o",
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{base64_image}"
                                }
                            }
                        ]
                    }
                ],
                max_tokens=300
            )

            return response.choices[0].message.content
        except Exception as e:
            logger.error(f"GPT-4V API调用失败: {e}")
            return ""

    def _generate_searchable_text(
        self,
        page_number: int,
        ocr_text: str,
        description: str
    ) -> str:
        """
        生成用于向量化的可搜索文本

        Args:
            page_number: 页码
            ocr_text: OCR识别的文字
            description: 图片描述

        Returns:
            可搜索文本
        """
        parts = [f"[图片内容-第{page_number}页]"]

        if ocr_text:
            parts.append(f"\nOCR识别文字: {ocr_text}")

        if description:
            parts.append(f"\n图片描述: {description}")

        # 如果既没有OCR也没有描述，添加默认文本
        if not ocr_text and not description:
            parts.append("\n图片内容无法识别")

        return "".join(parts)
