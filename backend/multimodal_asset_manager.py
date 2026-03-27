"""
多模态资产管理器
功能：管理图片和表格的文件系统存储
"""

import json
import uuid
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from loguru import logger


class MultimodalAssetManager:
    """多模态资产管理器：管理图片和表格的文件系统存储"""

    def __init__(self, base_dir: str = "backend/vector_stores"):
        """
        初始化资产管理器

        Args:
            base_dir: 向量存储的基础目录
        """
        self.base_dir = Path(base_dir)

    def save_image(self, kb_id: str, image_data: Dict) -> str:
        """
        保存图片资产到文件系统

        Args:
            kb_id: 知识库ID
            image_data: 图片数据字典

        Returns:
            image_id: 图片的唯一标识符
        """
        # 生成图片ID
        image_id = f"img_{uuid.uuid4().hex[:12]}"

        # 创建assets/images目录
        images_dir = self.base_dir / kb_id / "assets" / "images"
        images_dir.mkdir(parents=True, exist_ok=True)

        # 添加image_id到数据中
        image_data["image_id"] = image_id

        # 保存为JSON文件
        image_file = images_dir / f"{image_id}.json"
        with open(image_file, 'w', encoding='utf-8') as f:
            json.dump(image_data, f, ensure_ascii=False, indent=2)

        logger.debug(f"图片资产已保存: {image_file}")
        return image_id

    def save_table(self, kb_id: str, table_data: Dict) -> str:
        """
        保存表格资产到文件系统

        Args:
            kb_id: 知识库ID
            table_data: 表格数据字典

        Returns:
            table_id: 表格的唯一标识符
        """
        # 生成表格ID
        table_id = f"tbl_{uuid.uuid4().hex[:12]}"

        # 创建assets/tables目录
        tables_dir = self.base_dir / kb_id / "assets" / "tables"
        tables_dir.mkdir(parents=True, exist_ok=True)

        # 添加table_id到数据中
        table_data["table_id"] = table_id

        # 保存为JSON文件
        table_file = tables_dir / f"{table_id}.json"
        with open(table_file, 'w', encoding='utf-8') as f:
            json.dump(table_data, f, ensure_ascii=False, indent=2)

        logger.debug(f"表格资产已保存: {table_file}")
        return table_id

    def load_image(self, kb_id: str, image_id: str) -> Optional[Dict]:
        """
        加载图片资产

        Args:
            kb_id: 知识库ID
            image_id: 图片ID

        Returns:
            图片数据字典，如果不存在返回None
        """
        image_file = self.base_dir / kb_id / "assets" / "images" / f"{image_id}.json"

        if not image_file.exists():
            logger.warning(f"图片资产不存在: {image_file}")
            return None

        try:
            with open(image_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"加载图片资产失败: {e}")
            return None

    def load_table(self, kb_id: str, table_id: str) -> Optional[Dict]:
        """
        加载表格资产

        Args:
            kb_id: 知识库ID
            table_id: 表格ID

        Returns:
            表格数据字典，如果不存在返回None
        """
        table_file = self.base_dir / kb_id / "assets" / "tables" / f"{table_id}.json"

        if not table_file.exists():
            logger.warning(f"表格资产不存在: {table_file}")
            return None

        try:
            with open(table_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"加载表格资产失败: {e}")
            return None

    def batch_load_assets(
        self,
        kb_id: str,
        asset_refs: List[Tuple[str, str]]
    ) -> Dict:
        """
        批量加载资产

        Args:
            kb_id: 知识库ID
            asset_refs: 资产引用列表，格式为 [("image", "img_001"), ("table", "tbl_001"), ("formula", "formula_001"), ...]

        Returns:
            {
                "images": [image_data, ...],
                "tables": [table_data, ...],
                "formulas": [formula_data, ...]
            }
        """
        images = []
        tables = []
        formulas = []

        for asset_type, asset_id in asset_refs:
            if asset_type == "image":
                image_data = self.load_image(kb_id, asset_id)
                if image_data:
                    images.append(image_data)
            elif asset_type == "table":
                table_data = self.load_table(kb_id, asset_id)
                if table_data:
                    tables.append(table_data)
            elif asset_type == "formula":
                formula_data = self.load_formula(kb_id, asset_id)
                if formula_data:
                    formulas.append(formula_data)

        logger.debug(f"批量加载资产完成: {len(images)} 张图片, {len(tables)} 个表格, {len(formulas)} 个公式")

        return {
            "images": images,
            "tables": tables,
            "formulas": formulas
        }

    def delete_image(self, kb_id: str, image_id: str) -> bool:
        """
        删除图片资产

        Args:
            kb_id: 知识库ID
            image_id: 图片ID

        Returns:
            是否删除成功
        """
        image_file = self.base_dir / kb_id / "assets" / "images" / f"{image_id}.json"

        if image_file.exists():
            try:
                image_file.unlink()
                logger.debug(f"图片资产已删除: {image_file}")
                return True
            except Exception as e:
                logger.error(f"删除图片资产失败: {e}")
                return False
        return False

    def delete_table(self, kb_id: str, table_id: str) -> bool:
        """
        删除表格资产

        Args:
            kb_id: 知识库ID
            table_id: 表格ID

        Returns:
            是否删除成功
        """
        table_file = self.base_dir / kb_id / "assets" / "tables" / f"{table_id}.json"

        if table_file.exists():
            try:
                table_file.unlink()
                logger.debug(f"表格资产已删除: {table_file}")
                return True
            except Exception as e:
                logger.error(f"删除表格资产失败: {e}")
                return False
        return False

    def list_images(self, kb_id: str) -> List[str]:
        """
        列出知识库中的所有图片ID

        Args:
            kb_id: 知识库ID

        Returns:
            图片ID列表
        """
        images_dir = self.base_dir / kb_id / "assets" / "images"

        if not images_dir.exists():
            return []

        return [f.stem for f in images_dir.glob("*.json")]

    def list_tables(self, kb_id: str) -> List[str]:
        """
        列出知识库中的所有表格ID

        Args:
            kb_id: 知识库ID

        Returns:
            表格ID列表
        """
        tables_dir = self.base_dir / kb_id / "assets" / "tables"

        if not tables_dir.exists():
            return []

        return [f.stem for f in tables_dir.glob("*.json")]

    def save_formula(self, kb_id: str, formula_data: Dict) -> str:
        """
        保存公式资产到文件系统（包含JSON和PNG图片）

        Args:
            kb_id: 知识库ID
            formula_data: 公式数据字典

        Returns:
            formula_id: 公式的唯一标识符
        """
        import base64

        # 生成公式ID
        formula_id = f"formula_{uuid.uuid4().hex[:12]}"

        # 创建assets/formulas目录
        formulas_dir = self.base_dir / kb_id / "assets" / "formulas"
        formulas_dir.mkdir(parents=True, exist_ok=True)

        # 添加formula_id到数据中
        formula_data["formula_id"] = formula_id

        # ✅ 新增：保存原始公式PNG图片文件
        # 优先使用 base64_image_original（原始公式区域）
        # 如果不存在则降级使用 base64_image（扩展区域）
        image_b64 = formula_data.get("base64_image_original") or formula_data.get("base64_image")

        if image_b64:
            try:
                img_bytes = base64.b64decode(image_b64)
                png_file = formulas_dir / f"{formula_id}.png"
                with open(png_file, 'wb') as f:
                    f.write(img_bytes)

                # 标注使用的图片类型
                image_type = "original" if formula_data.get("base64_image_original") else "expanded"
                logger.debug(f"公式PNG已保存 ({image_type}): {png_file}")
            except Exception as e:
                logger.warning(f"保存公式PNG失败（继续保存JSON）: {e}")

        # 保存为JSON文件
        formula_file = formulas_dir / f"{formula_id}.json"
        with open(formula_file, 'w', encoding='utf-8') as f:
            json.dump(formula_data, f, ensure_ascii=False, indent=2)

        logger.debug(f"公式资产已保存: {formula_file}")
        return formula_id

    def load_formula(self, kb_id: str, formula_id: str) -> Optional[Dict]:
        """
        加载公式资产

        Args:
            kb_id: 知识库ID
            formula_id: 公式ID

        Returns:
            公式数据字典，如果不存在返回None
        """
        formula_file = self.base_dir / kb_id / "assets" / "formulas" / f"{formula_id}.json"

        if not formula_file.exists():
            logger.warning(f"公式资产不存在: {formula_file}")
            return None

        try:
            with open(formula_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"加载公式资产失败: {e}")
            return None

    def delete_formula(self, kb_id: str, formula_id: str) -> bool:
        """
        删除公式资产

        Args:
            kb_id: 知识库ID
            formula_id: 公式ID

        Returns:
            是否删除成功
        """
        formula_file = self.base_dir / kb_id / "assets" / "formulas" / f"{formula_id}.json"

        if formula_file.exists():
            try:
                formula_file.unlink()
                logger.debug(f"公式资产已删除: {formula_file}")
                return True
            except Exception as e:
                logger.error(f"删除公式资产失败: {e}")
                return False
        return False

    def list_formulas(self, kb_id: str) -> List[str]:
        """
        列出知识库中的所有公式ID

        Args:
            kb_id: 知识库ID

        Returns:
            公式ID列表
        """
        formulas_dir = self.base_dir / kb_id / "assets" / "formulas"

        if not formulas_dir.exists():
            return []

        return [f.stem for f in formulas_dir.glob("*.json")]
