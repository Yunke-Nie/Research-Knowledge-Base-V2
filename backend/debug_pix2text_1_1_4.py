"""
调试 pix2text 1.1.4 的 API
用于确认正确的公式检测和识别方法
"""
import os
import sys
from pathlib import Path

# 配置国内镜像
if not os.environ.get('HF_ENDPOINT'):
    os.environ['HF_ENDPOINT'] = 'https://hf-mirror.com'

print("=" * 80)
print("Pix2Text 1.1.4 API 调试脚本")
print("=" * 80)

# ============================================================================
# 第一部分：测试 Pix2Text 初始化和方法
# ============================================================================

print("\n" + "=" * 80)
print("第一部分：测试 Pix2Text")
print("=" * 80)

try:
    from pix2text import Pix2Text
    print("✅ 成功导入 Pix2Text")

    # 初始化
    print("\n初始化 Pix2Text...")
    p2t = Pix2Text.from_config(
        analyzer_config=dict(
            model_name='mfd',
            providers=['CPUExecutionProvider']
        ),
        formula_ocr_config=dict(
            model_name='mfr',
            model_backend='onnx',
            providers=['CPUExecutionProvider']
        ),
    )
    print("✅ Pix2Text 初始化成功")
    print(f"   类型: {type(p2t)}")

    # 列出所有公开方法和属性
    print("\n📋 Pix2Text 对象的所有属性和方法:")
    all_attrs = dir(p2t)
    public_attrs = [attr for attr in all_attrs if not attr.startswith('_')]

    methods = []
    properties = []
    for attr in public_attrs:
        obj = getattr(p2t, attr, None)
        if callable(obj):
            methods.append(attr)
        else:
            properties.append(attr)

    print(f"\n   方法 ({len(methods)} 个):")
    for method in sorted(methods):
        print(f"   - {method}()")

    print(f"\n   属性 ({len(properties)} 个):")
    for prop in sorted(properties):
        prop_value = getattr(p2t, prop, None)
        print(f"   - {prop}: {type(prop_value).__name__}")

    # 检查关键属性
    print("\n🔍 检查关键属性:")
    key_attrs = [
        'analyzer', 'mfd', 'latex_detector', 'formula_detector',
        'text_formula_ocr', 'recognizer', 'formula_ocr', 'latex_ocr',
        'mfd_model', 'mfr_model'
    ]
    for attr in key_attrs:
        has_attr = hasattr(p2t, attr)
        if has_attr:
            attr_type = type(getattr(p2t, attr)).__name__
            print(f"   ✓ {attr}: 存在 (类型: {attr_type})")
        else:
            print(f"   ✗ {attr}: 不存在")

except Exception as e:
    print(f"❌ Pix2Text 测试失败: {e}")
    import traceback
    print(traceback.format_exc())


# ============================================================================
# 第二部分：测试 MathFormulaDetector
# ============================================================================

print("\n" + "=" * 80)
print("第二部分：测试 MathFormulaDetector")
print("=" * 80)

try:
    from pix2text import MathFormulaDetector
    print("✅ 成功导入 MathFormulaDetector")

    # 初始化
    print("\n初始化 MathFormulaDetector...")
    mfd = MathFormulaDetector()
    print("✅ MathFormulaDetector 初始化成功")
    print(f"   类型: {type(mfd)}")

    # 列出所有公开方法
    print("\n📋 MathFormulaDetector 可用方法:")
    mfd_methods = [m for m in dir(mfd) if not m.startswith('_') and callable(getattr(mfd, m))]
    for method in sorted(mfd_methods):
        print(f"   - {method}()")

    # 列出所有属性
    print("\n📋 MathFormulaDetector 属性:")
    mfd_props = [p for p in dir(mfd) if not p.startswith('_') and not callable(getattr(mfd, p))]
    for prop in sorted(mfd_props):
        prop_value = getattr(mfd, prop, None)
        print(f"   - {prop}: {type(prop_value).__name__}")

except Exception as e:
    print(f"❌ MathFormulaDetector 测试失败: {e}")
    import traceback
    print(traceback.format_exc())


# ============================================================================
# 第三部分：实际测试检测
# ============================================================================

print("\n" + "=" * 80)
print("第三部分：实际测试检测")
print("=" * 80)

# 查找测试 PDF
test_pdf_path = None
search_dirs = [
    Path(__file__).parent.parent / "test_data",
    Path(__file__).parent / "test_data",
    Path(__file__).parent,
]

for search_dir in search_dirs:
    if search_dir.exists():
        for pdf_file in search_dir.glob("*.pdf"):
            test_pdf_path = str(pdf_file)
            break
    if test_pdf_path:
        break

if not test_pdf_path and len(sys.argv) > 1:
    test_pdf_path = sys.argv[1]

if not test_pdf_path or not os.path.exists(test_pdf_path):
    print("⚠️ 未找到测试 PDF 文件")
    print("用法: python debug_pix2text_1_1_4.py <PDF文件路径>")
    print("\n可以继续测试其他功能，但跳过实际检测测试")
else:
    print(f"📄 使用测试 PDF: {test_pdf_path}")

    try:
        import fitz
        from PIL import Image

        # 打开 PDF
        doc = fitz.open(test_pdf_path)
        page = doc[0]
        print(f"   PDF 页数: {len(doc)}")
        print(f"   测试第 1 页")

        # 渲染页面为图像
        mat = fitz.Matrix(2, 2)
        pix = page.get_pixmap(matrix=mat)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        print(f"   图像尺寸: {img.size}")

        # ====================================================================
        # 测试1: MathFormulaDetector.detect()
        # ====================================================================
        if 'mfd' in locals():
            print("\n" + "-" * 80)
            print("测试1: MathFormulaDetector.detect()")
            print("-" * 80)

            try:
                result1 = mfd.detect(img)
                print(f"✅ detect() 调用成功")
                print(f"   返回类型: {type(result1)}")

                if isinstance(result1, list):
                    print(f"   返回列表长度: {len(result1)}")

                    if len(result1) > 0:
                        print(f"\n   第一个检测结果:")
                        first = result1[0]
                        print(f"   - 元素类型: {type(first)}")

                        if isinstance(first, dict):
                            print(f"   - 字典键: {list(first.keys())}")
                            for key, value in first.items():
                                if key in ['box', 'bbox', 'position']:
                                    print(f"   - {key}: {value}")
                                elif key in ['score', 'confidence', 'prob']:
                                    print(f"   - {key}: {value:.3f}")
                                else:
                                    value_str = str(value)
                                    if len(value_str) > 50:
                                        value_str = value_str[:50] + "..."
                                    print(f"   - {key}: {value_str}")
                        else:
                            print(f"   - 内容: {first}")
                    else:
                        print("   未检测到任何结果")

                elif isinstance(result1, dict):
                    print(f"   返回字典键: {list(result1.keys())}")

                else:
                    print(f"   返回内容: {result1}")

            except Exception as e:
                print(f"❌ detect() 调用失败: {e}")
                import traceback
                print(traceback.format_exc())

        # ====================================================================
        # 测试2: Pix2Text.recognize()
        # ====================================================================
        if 'p2t' in locals():
            print("\n" + "-" * 80)
            print("测试2: Pix2Text.recognize()")
            print("-" * 80)

            try:
                result2 = p2t.recognize(img, resized_shape=768)
                print(f"✅ recognize() 调用成功")
                print(f"   返回类型: {type(result2)}")

                if isinstance(result2, str):
                    print(f"   返回字符串长度: {len(result2)}")
                    print(f"   前 200 字符:")
                    print(f"   {result2[:200]}")

                    # 检查是否包含 LaTeX
                    if '$$' in result2 or '$' in result2:
                        print(f"\n   ✓ 包含 LaTeX 公式标记")
                        import re
                        display_formulas = re.findall(r'\$\$(.+?)\$\$', result2, re.DOTALL)
                        inline_formulas = re.findall(r'(?<!\$)\$(?!\$)(.+?)\$(?!\$)', result2)
                        print(f"   - 独立公式数量: {len(display_formulas)}")
                        print(f"   - 行内公式数量: {len(inline_formulas)}")

                        if display_formulas:
                            print(f"\n   第一个独立公式:")
                            print(f"   $${display_formulas[0][:100]}$$")

                elif isinstance(result2, dict):
                    print(f"   返回字典键: {list(result2.keys())}")
                    for key, value in result2.items():
                        value_str = str(value)
                        if len(value_str) > 100:
                            value_str = value_str[:100] + "..."
                        print(f"   - {key}: {value_str}")

                else:
                    print(f"   返回内容: {result2}")

            except Exception as e:
                print(f"❌ recognize() 调用失败: {e}")
                import traceback
                print(traceback.format_exc())

        # ====================================================================
        # 测试3: 尝试 recognize_formula() (如果存在)
        # ====================================================================
        if 'p2t' in locals() and hasattr(p2t, 'recognize_formula'):
            print("\n" + "-" * 80)
            print("测试3: Pix2Text.recognize_formula()")
            print("-" * 80)

            try:
                # 裁剪一小块测试
                test_crop = img.crop((100, 100, 400, 200))
                print(f"   使用裁剪图像测试: {test_crop.size}")

                result3 = p2t.recognize_formula(test_crop)
                print(f"✅ recognize_formula() 调用成功")
                print(f"   返回类型: {type(result3)}")

                if isinstance(result3, dict):
                    print(f"   返回字典键: {list(result3.keys())}")
                    for key, value in result3.items():
                        print(f"   - {key}: {value}")
                else:
                    print(f"   返回内容: {result3}")

            except Exception as e:
                print(f"❌ recognize_formula() 调用失败: {e}")
                import traceback
                print(traceback.format_exc())

        # ====================================================================
        # 测试4: 尝试其他可能的属性和方法
        # ====================================================================
        if 'p2t' in locals():
            print("\n" + "-" * 80)
            print("测试4: 探索 Pix2Text 内部组件")
            print("-" * 80)

            # 尝试访问可能存在的内部检测器
            possible_detectors = [
                ('text_formula_ocr', 'detect_text_formula'),
                ('text_formula_ocr', 'recognize'),
                ('latex_ocr', 'recognize'),
                ('formula_ocr', 'recognize'),
            ]

            for attr_name, method_name in possible_detectors:
                if hasattr(p2t, attr_name):
                    attr_obj = getattr(p2t, attr_name)
                    print(f"\n   发现属性: {attr_name} (类型: {type(attr_obj).__name__})")

                    if hasattr(attr_obj, method_name):
                        print(f"   - 包含方法: {method_name}()")

                        # 尝试调用
                        try:
                            if method_name == 'detect_text_formula':
                                test_result = getattr(attr_obj, method_name)(img)
                            else:
                                test_crop = img.crop((100, 100, 400, 200))
                                test_result = getattr(attr_obj, method_name)(test_crop)

                            print(f"   - 调用成功! 返回类型: {type(test_result)}")

                            if isinstance(test_result, list) and len(test_result) > 0:
                                print(f"   - 返回列表，长度: {len(test_result)}")
                                print(f"   - 第一个元素类型: {type(test_result[0])}")
                            elif isinstance(test_result, dict):
                                print(f"   - 返回字典，键: {list(test_result.keys())}")

                        except Exception as e:
                            print(f"   - 调用失败: {e}")

        doc.close()

    except Exception as e:
        print(f"❌ 实际检测测试失败: {e}")
        import traceback
        print(traceback.format_exc())


# ============================================================================
# 总结
# ============================================================================

print("\n" + "=" * 80)
print("调试总结")
print("=" * 80)

print("""
基于以上测试结果，请检查以下关键信息：

1. MathFormulaDetector.detect() 的返回格式
   - 是否返回列表？
   - 每个元素包含哪些键？(box/bbox/position, score/confidence)
   - bbox 的格式是什么？

2. Pix2Text.recognize() 的返回格式
   - 返回字符串还是字典？
   - 如果是字符串，是否包含 LaTeX 标记？
   - 如果是字典，包含哪些键？

3. 是否存在 recognize_formula() 方法？
   - 返回格式是什么？

4. 内部组件
   - 是否有 text_formula_ocr 等属性？
   - 这些属性是否有有用的方法？

请将上述输出结果反馈，以便确定正确的实现方案。
""")

print("=" * 80)
print("调试脚本执行完毕")
print("=" * 80)
