"""tool_use 参数解析里的 LaTeX 反斜杠两个坑

实测来源：库里 58 条 analysis_findings 有 4 条正文带控制字符（"3.3<TAB>imes"），
另有 6 次工具调用因非法转义整块解析失败、参数全丢（_search_paper() missing
1 required positional argument: 'paper_id' 之类）。
"""
import json

from src.services.mcp.prompt_tool_use.parser import parse_tool_use


def _args(arguments_json: str) -> dict:
    calls = parse_tool_use(
        f"<tool_use><name>record_finding</name>"
        f"<arguments>{arguments_json}</arguments></tool_use>"
    )
    assert len(calls) == 1
    return calls[0].arguments


def test_valid_escape_that_silently_mangles_latex():
    """\\times / \\tau 是合法 JSON 转义 —— 不报错，但文本已经坏了"""
    raw = '{"claim": "GenEnv 用 3.3\\times 数据, E[g|\\tau] 在 p=1/2 最大", "anchors": ["[p.12]"]}'
    # 先确认原始 json.loads 确实会把它吃成控制符（这就是线上看到的坏数据）
    assert "\t" in json.loads(raw)["claim"]

    args = _args(raw)
    assert args["claim"] == "GenEnv 用 3.3\\times 数据, E[g|\\tau] 在 p=1/2 最大"
    assert args["anchors"] == ["[p.12]"]


def test_backspace_and_formfeed_always_restored():
    """\\beta → BS+eta、\\forall → FF+orall，这两个控制符没有正当用途"""
    args = _args('{"claim": "\\beta>0 且 \\forall x 成立", "confidence": "high"}')
    assert args["claim"] == "\\beta>0 且 \\forall x 成立"
    assert args["confidence"] == "high"


def test_invalid_escape_no_longer_loses_all_arguments():
    """\\alpha 不是合法 JSON 转义；修好前整块解析失败 → arguments 变成 {}"""
    raw = '{"claim": "\\alpha=0.5 与 \\gamma 的取值", "confidence": "medium"}'
    try:
        json.loads(raw)
        raise AssertionError("这条本该是非法 JSON")
    except json.JSONDecodeError:
        pass

    args = _args(raw)
    assert args["claim"] == "\\alpha=0.5 与 \\gamma 的取值"
    assert args["confidence"] == "medium"


def test_code_indentation_tabs_survive():
    """execute_code 的缩进 TAB 跟在换行/TAB 之后，不能被当成坏掉的 LaTeX"""
    args = _args('{"code": "def f():\\n\\tif x:\\n\\t\\treturn 1\\n"}')
    assert args["code"] == "def f():\n\tif x:\n\t\treturn 1\n"


def test_leading_tab_survives():
    args = _args('{"code": "\\tpass"}')
    assert args["code"] == "\tpass"


def test_ordinary_arguments_untouched():
    args = _args('{"pages": "8-10", "n": 3, "flag": true, "list": ["a", "b"], "z": null}')
    assert args == {"pages": "8-10", "n": 3, "flag": True, "list": ["a", "b"], "z": None}


def test_windows_line_endings_untouched():
    """CRLF 里的 CR 后面跟的是 \\n 不是字母，不该被动"""
    args = _args('{"claim": "line1\\r\\nline2"}')
    assert args["claim"] == "line1\r\nline2"
