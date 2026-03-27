#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Base64 图片转换工具

从 JSON 文件中读取 base64_image 字段，并将其转换为可视化的图片文件。
"""

import json
import base64
import argparse
from pathlib import Path
from PIL import Image
import io


def load_json_file(json_path: str) -> dict:
    """
    加载 JSON 文件

    Args:
        json_path: JSON 文件路径

    Returns:
        解析后的字典对象
    """
    with open(json_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def decode_base64_image(base64_str: str) -> bytes:
    """
    解码 base64 字符串为图片字节数据

    Args:
        base64_str: base64 编码的字符串

    Returns:
        解码后的字节数据
    """
    return base64.b64decode(base64_str)


def save_image(image_data: bytes, output_path: str) -> None:
    """
    将图片数据保存到文件

    Args:
        image_data: 图片字节数据
        output_path: 输出文件路径
    """
    with open(output_path, 'wb') as f:
        f.write(image_data)
    print(f"✓ 图片已保存到: {output_path}")


def display_image(image_data: bytes) -> None:
    """
    使用 PIL 显示图片

    Args:
        image_data: 图片字节数据
    """
    image = Image.open(io.BytesIO(image_data))
    print(f"✓ 图片尺寸: {image.size[0]} x {image.size[1]} 像素")
    print(f"✓ 图片格式: {image.format}")
    image.show()
    print("✓ 图片已在默认图片查看器中打开")


def main():
    """主函数"""
    parser = argparse.ArgumentParser(
        description='从 JSON 文件中提取并转换 base64 编码的图片',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例用法:
  python view_base64_image.py backend/vector_stores/default/assets/formulas/formula_f77a3e652b79.json
  python view_base64_image.py path/to/file.json --output custom_output.png
  python view_base64_image.py path/to/file.json --no-display
        """
    )

    parser.add_argument(
        'json_file',
        type=str,
        help='JSON 文件路径'
    )

    parser.add_argument(
        '-o', '--output',
        type=str,
        default=None,
        help='输出图片路径（默认：与 JSON 文件同名的 .png 文件）'
    )

    parser.add_argument(
        '--no-display',
        action='store_true',
        help='不显示图片，仅保存到文件'
    )

    parser.add_argument(
        '--field',
        type=str,
        default='base64_image',
        help='JSON 中存储 base64 数据的字段名（默认：base64_image）'
    )

    args = parser.parse_args()

    # 验证文件存在
    json_path = Path(args.json_file)
    if not json_path.exists():
        print(f"✗ 错误: 文件不存在: {args.json_file}")
        return 1

    try:
        # 读取 JSON 文件
        print(f"正在读取 JSON 文件: {args.json_file}")
        data = load_json_file(args.json_file)

        # 提取 base64 字段
        if args.field not in data:
            print(f"✗ 错误: JSON 文件中未找到字段 '{args.field}'")
            print(f"可用字段: {', '.join(data.keys())}")
            return 1

        base64_str = data[args.field]
        print(f"✓ 已提取 {args.field} 字段 (长度: {len(base64_str)} 字符)")

        # 解码 base64
        print("正在解码 base64 数据...")
        image_data = decode_base64_image(base64_str)
        print(f"✓ 解码成功 (大小: {len(image_data)} 字节)")

        # 确定输出路径
        if args.output:
            output_path = args.output
        else:
            output_path = json_path.with_suffix('.png')

        # 保存图片
        save_image(image_data, output_path)

        # 显示图片（如果需要）
        if not args.no_display:
            print("正在打开图片...")
            display_image(image_data)

        # 显示额外信息（如果 JSON 中有）
        if 'raw_text' in data:
            print(f"\n📝 公式文本: {data['raw_text']}")
        if 'latex_code' in data:
            print(f"📐 LaTeX 代码: {data['latex_code']}")
        if 'source' in data:
            print(f"📄 来源: {data['source']}")

        return 0

    except json.JSONDecodeError as e:
        print(f"✗ 错误: JSON 解析失败: {e}")
        return 1
    except base64.binascii.Error as e:
        print(f"✗ 错误: base64 解码失败: {e}")
        return 1
    except Exception as e:
        print(f"✗ 错误: {type(e).__name__}: {e}")
        return 1


if __name__ == '__main__':
    exit(main())
