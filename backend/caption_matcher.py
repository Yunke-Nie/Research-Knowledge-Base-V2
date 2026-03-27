"""
智能匹配器
功能：基于标题/编号进行模糊匹配 + 位置辅助，将表格和公式与文本块关联
"""

import re
import unicodedata
from difflib import SequenceMatcher
from typing import List, Dict
from loguru import logger


class CaptionMatcher:
    """基于标题/编号的智能匹配器（模糊匹配 + 位置辅助）"""

    def __init__(
        self,
        match_threshold: float = 0.6,
        max_matches_per_chunk: int = 3
    ):
        """
        初始化匹配器

        Args:
            match_threshold: 匹配阈值（0-1），低于此分数的匹配将被过滤
            max_matches_per_chunk: 每个文本块最多关联的资产数量
        """
        self.match_threshold = match_threshold
        self.max_matches_per_chunk = max_matches_per_chunk

        logger.info(f"CaptionMatcher 初始化：阈值={match_threshold}, 最大匹配数={max_matches_per_chunk}")

        # 表格编号匹配模式
        self.table_patterns = [
            r'表\s*(\d+(?:\.\d+)?)',  # 表1, 表2.1
            r'[Tt]able\s+(\d+(?:\.\d+)?)',  # Table 1, table 2
            r'表格\s*(\d+(?:\.\d+)?)'  # 表格1
        ]

        # 公式编号匹配模式（支持 (1)/(（1）), (2.1), (A.1), (B.3), (1.2.3) 等格式）
        self.formula_patterns = [
            r'\(([A-Z]?\d+(?:\.\d+)*)\)',  # (1), (2.1), (A.1), (B.3), (1.2.3)
            r'（([A-Z]?\d+(?:\.\d+)*)）',  # （1）
            r'式\s*([A-Z]?\d+(?:\.\d+)*)',  # 式1, 式2.3, 式A.1
            r'公式\s*([A-Z]?\d+(?:\.\d+)*)',  # 公式1, 公式2, 公式B.1
            r'[Ff]ormula\s*\(([A-Z]?\d+(?:\.\d+)*)\)',  # Formula (1), Formula (A.1)
            r'[Ee]q\.\s*\(([A-Z]?\d+(?:\.\d+)*)\)'  # Eq. (1), Eq. (B.2)
        ]

    def _normalize_number(self, number: str) -> str:
        """规范化编号格式：去掉前缀/全角转半角/去除括号"""
        if not number:
            return ""

        norm = unicodedata.normalize("NFKC", number).strip()
        norm = re.sub(r'^(公式|式|Formula|Eq\.?)\s*', '', norm, flags=re.IGNORECASE)
        norm = re.sub(r'^[\(\[\{]\s*(.+?)\s*[\)\]\}]$', r'\1', norm)
        norm = norm.replace(" ", "")

        if norm and norm[0].isalpha():
            norm = norm[0].upper() + norm[1:]

        return norm

    def _looks_like_formula_content(self, text: str) -> bool:
        """Heuristic to judge if the target text itself looks like a formula expression."""
        math_symbols = [
            "=", "+", "-", "×", "÷", "∑", "∫", "√", "∂", "∇", "≈", "≠", "≤", "≥",
            "α", "β", "γ", "π", "σ", "∞", "±", "·", "°", "′", "″", "^", "/", "*"
        ]
        has_math_symbol = any(sym in text for sym in math_symbols)

        # ASCII-style operator sandwich, e.g., A+B or v=n*pi*D/60
        ascii_operator_pattern = re.compile(r"[A-Za-z0-9]\s*[\+\-\*/=\^<>]\s*[A-Za-z0-9]")
        has_ascii_formula = bool(ascii_operator_pattern.search(text))

        chinese_chars = sum(1 for ch in text if '\u4e00' <= ch <= '\u9fff')
        has_little_chinese = chinese_chars < len(text) * 0.5 if text else False

        return (has_math_symbol or has_ascii_formula) and has_little_chinese

    def _has_formula_hint(self, text: str) -> bool:
        """Check if chunk text contains cues that it is talking about a formula."""
        lowered = text.lower()
        keywords = ["公式", "方程", "计算", "代入", "推导", "equation", "formula", "eq."]
        has_keyword = any(kw in lowered for kw in keywords)

        has_symbol = any(sym in text for sym in ["=", "≈", "≥", "≤", "±", "×", "÷", "^", "/"])
        ascii_operator_pattern = re.compile(r"[A-Za-z0-9]\s*[\+\-\*/=\^<>]\s*[A-Za-z0-9]")
        has_ascii_formula = bool(ascii_operator_pattern.search(text))

        return has_keyword or has_symbol or has_ascii_formula

    def match_tables(
        self,
        text_chunks: List[Dict],
        tables: List[Dict]
    ) -> Dict[str, List[str]]:
        """
        匹配文本块和表格

        Args:
            text_chunks: 文本块列表，每个元素包含 id、content、metadata
            tables: 表格列表，每个元素包含 table_id、number、caption、page_number

        Returns:
            {chunk_id: [table_id1, table_id2, ...]}
        """
        chunk_to_tables = {}

        for chunk in text_chunks:
            chunk_text = chunk.get("content", "")
            chunk_page = chunk.get("metadata", {}).get("page_number", 0)
            chunk_id = chunk.get("id", "")

            if not chunk_text or not chunk_id:
                continue

            matched_tables = []

            for table in tables:
                score = self._calculate_match_score(
                    chunk_text=chunk_text,
                    chunk_page=chunk_page,
                    target_number=table.get("number", ""),
                    target_caption=table.get("caption", ""),
                    target_page=table.get("page_number", 0),
                    target_type="table"
                )

                # 特殊处理：如果表格和文本块在同一页，且编号/标题都为空，降低阈值
                is_same_page = (chunk_page == table.get("page_number", 0))
                is_empty_caption = not table.get("number") and not table.get("caption")
                adjusted_threshold = self.match_threshold

                if is_same_page and is_empty_caption:
                    adjusted_threshold = 0.2  # 仅依赖页面位置
                    logger.debug(f"表格标题为空但在同页，降低阈值为 {adjusted_threshold}")

                if score >= adjusted_threshold:
                    matched_tables.append({
                        "table_id": table.get("table_id", ""),
                        "score": score
                    })

            # 按分数排序，保留前 N 个
            matched_tables.sort(key=lambda x: x["score"], reverse=True)

            if matched_tables:
                table_ids = [t["table_id"] for t in matched_tables[:self.max_matches_per_chunk]]
                chunk_to_tables[chunk_id] = table_ids
                logger.debug(f"文本块 {chunk_id} 匹配到 {len(table_ids)} 个表格")

        logger.info(f"表格匹配完成：{len(chunk_to_tables)} 个文本块与表格关联")

        # 新增：详细展示每个关联关系
        if chunk_to_tables:
            logger.info("=" * 80)
            logger.info("表格与文本块关联详情:")
            for chunk_id, table_ids in chunk_to_tables.items():
                logger.info(f"  文本块ID: {chunk_id}")
                for table_id in table_ids:
                    # 找到对应的表格信息
                    table_info = next((t for t in tables if t.get("table_id") == table_id), None)
                    if table_info:
                        page_num = table_info.get("page_number", "未知")
                        caption = table_info.get("caption", "无标题")
                        number = table_info.get("number", "无编号")
                        # 限制标题长度，避免日志过长
                        caption_display = caption[:50] + "..." if len(caption) > 50 else caption
                        logger.info(f"    -> 关联表格: {table_id} | 页码: {page_num} | 编号: {number} | 标题: {caption_display}")
                    else:
                        logger.info(f"    -> 关联表格: {table_id}")
            logger.info("=" * 80)

        return chunk_to_tables

    def match_formulas(
        self,
        text_chunks: List[Dict],
        formulas: List[Dict]
    ) -> Dict[str, List[str]]:
        """
        匹配文本块和公式

        Args:
            text_chunks: 文本块列表，每个元素包含 id、content、metadata
            formulas: 公式列表，每个元素包含 formula_id、number、raw_text、page_number

        Returns:
            {chunk_id: [formula_id1, formula_id2, ...]}
        """
        chunk_to_formulas = {}
        best_candidate_for_formula: Dict[str, Dict[str, object]] = {}

        for chunk in text_chunks:
            chunk_text = chunk.get("content", "")
            chunk_page = chunk.get("metadata", {}).get("page_number", 0)
            chunk_id = chunk.get("id", "")

            if not chunk_text or not chunk_id:
                continue

            matched_formulas = []

            for formula in formulas:
                formula_id = formula.get("formula_id", "")
                score = self._calculate_match_score(
                    chunk_text=chunk_text,
                    chunk_page=chunk_page,
                    target_number=formula.get("number", ""),
                    target_caption=formula.get("raw_text", ""),  # 公式使用 raw_text 作为"标题"
                    target_page=formula.get("page_number", 0),
                    target_type="formula"
                )

                # 记录该公式在所有 chunk 中的最佳候选，用于后续兜底关联
                if formula_id:
                    prev = best_candidate_for_formula.get(formula_id)
                    if prev is None or score > prev.get("score", -1):
                        best_candidate_for_formula[formula_id] = {
                            "chunk_id": chunk_id,
                            "score": score
                        }

                # 特殊处理：如果公式和文本块在同一页，且编号/标题都为空，降低阈值
                is_same_page = (chunk_page == formula.get("page_number", 0))
                is_empty_caption = not formula.get("number") and not formula.get("raw_text")
                adjusted_threshold = self.match_threshold

                if is_same_page and is_empty_caption:
                    adjusted_threshold = 0.2  # 仅依赖页面位置
                    logger.debug(f"公式标题为空但在同页，降低阈值为 {adjusted_threshold}")

                if score >= adjusted_threshold:
                    matched_formulas.append({
                        "formula_id": formula_id,
                        "score": score
                    })

            # 按分数排序，保留前 N 个
            matched_formulas.sort(key=lambda x: x["score"], reverse=True)

            if matched_formulas:
                formula_ids = [f["formula_id"] for f in matched_formulas[:self.max_matches_per_chunk]]
                chunk_to_formulas[chunk_id] = formula_ids
                logger.debug(f"文本块 {chunk_id} 匹配到 {len(formula_ids)} 个公式")

        # 兜底：对“无编号公式”至少关联到一个最可能的 chunk，避免前端完全不可见
        matched_formula_ids = {fid for ids in chunk_to_formulas.values() for fid in ids}
        for formula in formulas:
            formula_id = formula.get("formula_id", "")
            if not formula_id or formula_id in matched_formula_ids:
                continue

            # 仅对无编号公式兜底，避免对有编号但识别失败的情况扩大误匹配范围
            if formula.get("number"):
                continue

            candidate = best_candidate_for_formula.get(formula_id)
            if not candidate:
                continue

            score = float(candidate.get("score", 0.0))
            if score < 0.3:
                continue

            target_chunk_id = str(candidate.get("chunk_id", ""))
            if not target_chunk_id:
                continue

            current = chunk_to_formulas.setdefault(target_chunk_id, [])
            if formula_id in current or len(current) >= self.max_matches_per_chunk:
                continue

            current.append(formula_id)
            matched_formula_ids.add(formula_id)
            logger.debug(f"无编号公式兜底关联: formula_id={formula_id}, chunk_id={target_chunk_id}, score={score:.3f}")

        logger.info(f"公式匹配完成：{len(chunk_to_formulas)} 个文本块与公式关联")

        # 新增：详细展示每个关联关系
        if chunk_to_formulas:
            logger.info("=" * 80)
            logger.info("公式与文本块关联详情:")
            for chunk_id, formula_ids in chunk_to_formulas.items():
                logger.info(f"  文本块ID: {chunk_id}")
                for formula_id in formula_ids:
                    # 找到对应的公式信息
                    formula_info = next((f for f in formulas if f.get("formula_id") == formula_id), None)
                    if formula_info:
                        page_num = formula_info.get("page_number", "未知")
                        number = formula_info.get("number", "无编号")
                        raw_text = formula_info.get("raw_text", "无文本")
                        # 限制原文长度，避免日志过长
                        raw_text_display = raw_text[:50] + "..." if len(raw_text) > 50 else raw_text
                        logger.info(f"    -> 关联公式: {formula_id} | 页码: {page_num} | 编号: {number} | 原文: {raw_text_display}")
                    else:
                        logger.info(f"    -> 关联公式: {formula_id}")
            logger.info("=" * 80)

        return chunk_to_formulas

    def _calculate_match_score(
        self,
        chunk_text: str,
        chunk_page: int,
        target_number: str,
        target_caption: str,
        target_page: int,
        target_type: str  # "table" or "formula"
    ) -> float:
        """??????????????????? + ?????"""
        score = 0.0
        score_details = []
        chunk_text_norm = unicodedata.normalize("NFKC", chunk_text or "")
        target_number_norm = self._normalize_number(target_number)

        # ???????????
        if target_type == "formula" and not target_number_norm:
            logger.debug("??????????????")

            content_score = 0.0

            if self._has_formula_hint(chunk_text):
                content_score += 0.2
                score_details.append("???????+0.2")

            if target_caption and self._looks_like_formula_content(target_caption):
                content_score += 0.2
                score_details.append("???????+0.2")

            if target_caption:
                formula_lines = [line for line in chunk_text.split('\n')
                                if any(sym in line for sym in ['=', '+', '-', '?', '?', '^'])]
                if formula_lines:
                    max_similarity = max(
                        SequenceMatcher(None, target_caption, line).ratio()
                        for line in formula_lines
                    )
                    content_score += max_similarity * 0.2
                    score_details.append(f"?????{max_similarity*0.2:.3f}")

            score += min(content_score, 0.6)

            ascii_operator_pattern = re.compile(r"[A-Za-z0-9]\s*[\+\-\*/=\^<>]\s*[A-Za-z0-9]")
            if ascii_operator_pattern.search(chunk_text):
                score += 0.2
                score_details.append("?????+0.2")

            page_diff = abs(chunk_page - target_page)
            if page_diff == 0:
                score += 0.2
                score_details.append("??+0.2")
            elif page_diff == 1:
                score += 0.1
                score_details.append("???+0.1")
            else:
                score_details.append(f"????{page_diff}????")

            final_score = min(score, 1.0)

            logger.debug(
                f"????????? chunk_page={chunk_page}, target_page={target_page}, "
                f"??={final_score:.3f} ({', '.join(score_details)})"
            )

            return final_score

        # 1. ?????????0.8?
        patterns = self.table_patterns if target_type == "table" else self.formula_patterns

        if target_number_norm:
            for pattern in patterns:
                matches = re.findall(pattern, chunk_text_norm)
                normalized_matches = {self._normalize_number(m) for m in matches}
                if target_number_norm in normalized_matches:
                    score += 0.8
                    score_details.append("????+0.8")
                    break

            if score == 0:
                score_details.append(f"??'{target_number_norm}'???")
        else:
            score_details.append("?????????")

        # 2. ??????? 0.2?
        page_diff = abs(chunk_page - target_page)

        if page_diff == 0:
            score += 0.2
            score_details.append("??+0.2")
        elif page_diff == 1:
            score += 0.1
            score_details.append("???+0.1")
        else:
            score_details.append(f"????{page_diff}????")

        final_score = min(score, 1.0)

        if final_score > 0:
            logger.debug(
                f"{target_type} ??: chunk_page={chunk_page}, target_page={target_page}, "
                f"target_number='{target_number_norm}', ??={final_score:.3f} ({', '.join(score_details)})"
            )

        return final_score

        # 1. ?????????0.8?
        patterns = self.table_patterns if target_type == "table" else self.formula_patterns

        if target_number_norm:
            for pattern in patterns:
                matches = re.findall(pattern, chunk_text_norm)
                normalized_matches = {self._normalize_number(m) for m in matches}
                if target_number_norm in normalized_matches:
                    score += 0.8

                    score_details.append("????+0.8")
                    break

            if score == 0:
                score_details.append(f"??'{target_number_norm}'???")
        else:
            score_details.append("?????????")

        # 2. ??????? 0.2?
        page_diff = abs(chunk_page - target_page)

        if page_diff == 0:
            score += 0.2
            score_details.append("??+0.2")
        elif page_diff == 1:
            score += 0.1
            score_details.append("???+0.1")
        else:
            score_details.append(f"????{page_diff}????")

        final_score = min(score, 1.0)

        if final_score > 0:
            logger.debug(
                f"{target_type} ??: chunk_page={chunk_page}, target_page={target_page}, "
                f"target_number='{target_number_norm}', ??={final_score:.3f} ({', '.join(score_details)})"
            )

        return final_score
