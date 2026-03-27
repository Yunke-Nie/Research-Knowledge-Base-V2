#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
简单的 Base64 图片转换工具
直接读取指定的 JSON 文件并转换为图片
"""

import json
import base64
from pathlib import Path


def main():
    # 指定 JSON 文件路径
    json_file = r"backend\vector_stores\default\assets\formulas\formula_f77a3e652b79.json"

    print(f"正在读取 JSON 文件: {json_file}")

    # 读取 JSON 文件
    with open(json_file, 'r', encoding='utf-8') as f:
        data = json.load(f)

    # 提取 base64 数据
    base64_str = data['base64_image']
    print(f"[OK] 已提取 base64_image 字段 (长度: {len(base64_str)} 字符)")

    # 解码 base64
    print("正在解码 base64 数据...")
    image_data = base64.b64decode(base64_str)
    print(f"[OK] 解码成功 (大小: {len(image_data)} 字节)")

    # 保存为 PNG 文件
    output_file = r"backend\vector_stores\default\assets\formulas\formula_f77a3e652b79.png"
    with open(output_file, 'wb') as f:
        f.write(image_data)

    print(f"[OK] 图片已保存到: {output_file}")

    # 显示额外信息
    if 'raw_text' in data:
        print(f"\n[信息] 公式文本: {data['raw_text']}")
    if 'latex_code' in data:
        print(f"[信息] LaTeX 代码: {data['latex_code']}")
    if 'source' in data:
        print(f"[信息] 来源: {data['source']}")
    if 'page_number' in data:
        print(f"[信息] 页码: {data['page_number']}")


if __name__ == '__main__':
    main()
