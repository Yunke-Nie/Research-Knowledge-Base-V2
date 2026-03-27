"""
公式过滤器单元测试
测试 is_complete_formula() 函数的过滤规则
"""
from formula_detector_ml import is_complete_formula


def test_filter_cases():
    """测试各种过滤场景"""

    # 应该保留的完整公式(返回True)
    should_keep = [
        ('E = mc^2', '简单等式'),
        (r'{\boldsymbol T}_{\mathrm{\tiny~ n}}={\boldsymbol F} \, \bullet\, {\boldsymbol r}', '向量等式'),
        (r'\overline{{L}}=\sum_{i}^{n} \frac{L_{i}} {n}', '求和+分式'),
        (r'\sigma=\! \sqrt{\sum_{i=1}^{n} \, \frac{( L_{\, i}-\overline{{L}} \, )^{2}} {n-1}}', '等号+根号+求和'),
        (r'c_{\mathrm{v}}=\frac{\sigma} {L}', '等号+分式'),
        (r'\sum_{i=1}^{n} x_i', '求和结构'),
        (r'\frac{a}{b}', '分式结构'),
        (r'\int_0^1 f(x) dx', '积分'),
        (r'\sqrt{a^2 + b^2}', '根号'),
        ('F(x) = ax + b', '函数定义'),
        (r'\lim_{x \to \infty} f(x)', '极限'),
        (r'a \leq b < c', '关系运算符'),
    ]

    # 应该被过滤的单符号(返回False)
    should_filter = [
        ('n', '单字母'),
        ('T_n', '字母+下标(无花括号)'),
        (r'T_{\mathfrak{n}}', '字母+花括号下标'),
        (r'\mathit{F}', '单个斜体字母'),
        (r'\sigma', '单个希腊字母'),
        (r'\sigma_i', '希腊字母+下标'),
        ('L_i', '字母+下标'),
        (r'L_{i}', '字母+花括号下标'),
        (r'c_{\textrm{v}}', '字母+文本下标'),
        ('(n)', '括号+字母'),
        (r'( n', '左括号+字母'),
        (r'( \mathrm{~} 5', '括号+数字'),
        (r'( \mu\mathrm{H} )', '单位符号'),
        (r'\overline{{L}}', '单个带线符号'),
    ]

    print("=" * 70)
    print("公式过滤器单元测试")
    print("=" * 70)

    print("\n✅ 应该保留的完整公式:")
    pass_count = 0
    fail_count = 0
    for latex, desc in should_keep:
        result = is_complete_formula(latex)
        status = "✅ PASS" if result else "❌ FAIL"
        if result:
            pass_count += 1
        else:
            fail_count += 1
        print(f"  {status}: [{desc:20s}] {latex[:60]}")

    print(f"\n  统计: {pass_count} 通过, {fail_count} 失败")

    print("\n⊗ 应该过滤的单符号:")
    pass_count = 0
    fail_count = 0
    for latex, desc in should_filter:
        result = is_complete_formula(latex)
        status = "✅ PASS" if not result else "❌ FAIL"
        if not result:
            pass_count += 1
        else:
            fail_count += 1
        print(f"  {status}: [{desc:20s}] {latex[:60]}")

    print(f"\n  统计: {pass_count} 通过, {fail_count} 失败")
    print("\n" + "=" * 70)

    # 测试边界情况
    print("\n🔍 边界情况测试:")
    edge_cases = [
        ('', '空字符串', False),
        ('   ', '空白字符', False),
        ('abc', '纯文本', False),
        ('x + y', '简单加法(无特殊结构)', False),
        ('x + y = z', '简单等式', True),
        (r'\alpha\beta', '多个希腊字母', False),
        (r'\alpha + \beta', '希腊字母相加', False),
        (r'\alpha = \beta', '希腊字母等式', True),
    ]

    for latex, desc, expected in edge_cases:
        result = is_complete_formula(latex)
        status = "✅" if result == expected else "❌"
        print(f"  {status}: [{desc:20s}] {latex[:40]:40s} -> {result} (期望: {expected})")

    print("\n" + "=" * 70)
    print("测试完成!")


if __name__ == "__main__":
    test_filter_cases()
