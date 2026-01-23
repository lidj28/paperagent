"""Safe IO and XSS Protection Tests

Phase 4 质量保障：文件安全操作和 XSS 防护测试。
"""
import pytest
import tempfile
import os
from pathlib import Path

from src.services.safe_io import (
    atomic_write,
    atomic_write_json,
    safe_read,
    safe_read_json,
    FileLock,
    file_lock,
    backup_file,
)
from src.services.xss_protection import (
    escape_html,
    unescape_html,
    strip_tags,
    sanitize_html,
    sanitize_input,
    is_safe_url,
    sanitize_url,
    safe_json_string,
    sanitize_dict,
    generate_csp_header,
)


# =============================================================================
# Atomic Write Tests
# =============================================================================

class TestAtomicWrite:
    """原子写入测试"""

    def test_atomic_write_text(self, tmp_path):
        """测试原子写入文本"""
        file_path = tmp_path / "test.txt"
        content = "Hello, World!"

        result = atomic_write(file_path, content)

        assert result is True
        assert file_path.exists()
        assert file_path.read_text() == content

    def test_atomic_write_unicode(self, tmp_path):
        """测试原子写入 Unicode"""
        file_path = tmp_path / "unicode.txt"
        content = "你好，世界！🌍"

        result = atomic_write(file_path, content, encoding="utf-8")

        assert result is True
        assert file_path.read_text(encoding="utf-8") == content

    def test_atomic_write_creates_parent_dirs(self, tmp_path):
        """测试创建父目录"""
        file_path = tmp_path / "subdir" / "deep" / "test.txt"
        content = "nested content"

        result = atomic_write(file_path, content)

        assert result is True
        assert file_path.exists()

    def test_atomic_write_json(self, tmp_path):
        """测试原子写入 JSON"""
        file_path = tmp_path / "data.json"
        data = {"key": "value", "number": 42, "list": [1, 2, 3]}

        result = atomic_write_json(file_path, data)

        assert result is True
        assert file_path.exists()

        import json
        loaded = json.loads(file_path.read_text())
        assert loaded == data

    def test_atomic_write_overwrites(self, tmp_path):
        """测试覆盖写入"""
        file_path = tmp_path / "test.txt"
        file_path.write_text("old content")

        result = atomic_write(file_path, "new content")

        assert result is True
        assert file_path.read_text() == "new content"


# =============================================================================
# Safe Read Tests
# =============================================================================

class TestSafeRead:
    """安全读取测试"""

    def test_safe_read_existing_file(self, tmp_path):
        """测试读取存在的文件"""
        file_path = tmp_path / "test.txt"
        file_path.write_text("content")

        result = safe_read(file_path)

        assert result == "content"

    def test_safe_read_nonexistent_file(self, tmp_path):
        """测试读取不存在的文件"""
        file_path = tmp_path / "nonexistent.txt"

        result = safe_read(file_path, default="default")

        assert result == "default"

    def test_safe_read_json(self, tmp_path):
        """测试安全读取 JSON"""
        file_path = tmp_path / "data.json"
        file_path.write_text('{"key": "value"}')

        result = safe_read_json(file_path)

        assert result == {"key": "value"}

    def test_safe_read_json_invalid(self, tmp_path):
        """测试读取无效 JSON"""
        file_path = tmp_path / "invalid.json"
        file_path.write_text("not json")

        result = safe_read_json(file_path, default={"default": True})

        assert result == {"default": True}


# =============================================================================
# File Lock Tests
# =============================================================================

class TestFileLock:
    """文件锁测试"""

    def test_file_lock_basic(self, tmp_path):
        """测试基本文件锁"""
        file_path = tmp_path / "locked.txt"

        with file_lock(file_path):
            # 在锁内可以操作文件
            file_path.write_text("content")

        assert file_path.read_text() == "content"
        # 锁文件应该被清理
        assert not (file_path.with_suffix(".txt.lock")).exists()

    def test_file_lock_context_manager(self, tmp_path):
        """测试上下文管理器"""
        file_path = tmp_path / "test.txt"

        lock = FileLock(file_path)
        with lock:
            assert lock.lock_path.exists()

        assert not lock.lock_path.exists()


# =============================================================================
# Backup Tests
# =============================================================================

class TestBackupFile:
    """文件备份测试"""

    def test_backup_creates_file(self, tmp_path):
        """测试创建备份文件"""
        file_path = tmp_path / "original.txt"
        file_path.write_text("original content")

        backup_path = backup_file(file_path, max_backups=3)

        assert backup_path is not None
        assert backup_path.exists()
        assert backup_path.read_text() == "original content"

    def test_backup_nonexistent_file(self, tmp_path):
        """测试备份不存在的文件"""
        file_path = tmp_path / "nonexistent.txt"

        backup_path = backup_file(file_path)

        assert backup_path is None


# =============================================================================
# HTML Escape Tests
# =============================================================================

class TestHTMLEscape:
    """HTML 转义测试"""

    def test_escape_special_chars(self):
        """测试转义特殊字符"""
        text = '<script>alert("xss")</script>'
        result = escape_html(text)
        assert "<" not in result
        assert ">" not in result
        assert "&lt;script&gt;" in result

    def test_escape_quotes(self):
        """测试转义引号"""
        text = 'He said "hello"'
        result = escape_html(text)
        assert '"' not in result
        assert "&quot;" in result

    def test_escape_ampersand(self):
        """测试转义 &"""
        text = "Tom & Jerry"
        result = escape_html(text)
        assert "&amp;" in result

    def test_unescape(self):
        """测试反转义"""
        text = "&lt;script&gt;"
        result = unescape_html(text)
        assert result == "<script>"


# =============================================================================
# Strip Tags Tests
# =============================================================================

class TestStripTags:
    """移除标签测试"""

    def test_strip_basic_tags(self):
        """测试移除基本标签"""
        text = "<p>Hello</p>"
        result = strip_tags(text)
        assert result == "Hello"

    def test_strip_nested_tags(self):
        """测试移除嵌套标签"""
        text = "<div><p><strong>Hello</strong></p></div>"
        result = strip_tags(text)
        assert result == "Hello"

    def test_strip_script_tags(self):
        """测试移除脚本标签"""
        text = '<script>alert("xss")</script>Hello'
        result = strip_tags(text)
        # strip_tags 只移除标签，保留内容
        assert "<script>" not in result
        assert "</script>" not in result
        # 注意：strip_tags 不会移除标签内的文本，使用 sanitize_html 来完全移除危险标签
        assert "Hello" in result


# =============================================================================
# Sanitize HTML Tests
# =============================================================================

class TestSanitizeHTML:
    """HTML 清理测试"""

    def test_remove_script_tags(self):
        """测试移除脚本标签"""
        text = '<script>alert("xss")</script><p>Safe</p>'
        result = sanitize_html(text)
        assert "<script>" not in result
        assert "alert" not in result
        assert "<p>" in result

    def test_remove_onclick(self):
        """测试移除 onclick 属性"""
        text = '<a href="#" onclick="evil()">Link</a>'
        result = sanitize_html(text)
        assert "onclick" not in result

    def test_remove_javascript_protocol(self):
        """测试移除 javascript: 协议"""
        text = '<a href="javascript:alert(1)">Click</a>'
        result = sanitize_html(text)
        assert "javascript:" not in result

    def test_keep_safe_tags(self):
        """测试保留安全标签"""
        text = "<p><strong>Bold</strong> and <em>italic</em></p>"
        result = sanitize_html(text)
        assert "<p>" in result
        assert "<strong>" in result
        assert "<em>" in result


# =============================================================================
# Sanitize Input Tests
# =============================================================================

class TestSanitizeInput:
    """输入清理测试"""

    def test_remove_html(self):
        """测试移除 HTML"""
        text = "<p>Hello</p>"
        result = sanitize_input(text)
        assert result == "Hello"

    def test_normalize_whitespace(self):
        """测试标准化空白"""
        text = "Hello   \n\n  World"
        result = sanitize_input(text)
        assert result == "Hello World"

    def test_max_length(self):
        """测试长度限制"""
        text = "A" * 1000
        result = sanitize_input(text, max_length=100)
        assert len(result) == 100


# =============================================================================
# URL Validation Tests
# =============================================================================

class TestURLValidation:
    """URL 验证测试"""

    def test_safe_http_url(self):
        """测试安全的 HTTP URL"""
        assert is_safe_url("http://example.com") is True
        assert is_safe_url("https://example.com") is True

    def test_unsafe_javascript_url(self):
        """测试危险的 javascript URL"""
        assert is_safe_url("javascript:alert(1)") is False

    def test_unsafe_data_url(self):
        """测试危险的 data URL"""
        assert is_safe_url("data:text/html,<script>") is False

    def test_empty_url(self):
        """测试空 URL"""
        assert is_safe_url("") is False
        assert is_safe_url(None) is False

    def test_sanitize_url(self):
        """测试 URL 清理"""
        result = sanitize_url("javascript:alert(1)")
        assert result == ""

        result = sanitize_url("  https://example.com  ")
        assert result == "https://example.com"


# =============================================================================
# JSON Safety Tests
# =============================================================================

class TestJSONSafety:
    """JSON 安全测试"""

    def test_escape_html_in_json(self):
        """测试 JSON 中的 HTML 转义"""
        text = '<script>alert("xss")</script>'
        result = safe_json_string(text)
        assert "<" not in result
        assert ">" not in result

    def test_escape_newlines(self):
        """测试换行符转义"""
        text = "line1\nline2"
        result = safe_json_string(text)
        assert "\\n" in result

    def test_sanitize_dict(self):
        """测试字典清理"""
        data = {
            "name": "<script>evil</script>",
            "nested": {"value": "<b>bold</b>"}
        }
        result = sanitize_dict(data)
        assert "<script>" not in result["name"]
        assert "&lt;script&gt;" in result["name"]


# =============================================================================
# CSP Header Tests
# =============================================================================

class TestCSPHeader:
    """CSP 头测试"""

    def test_basic_csp(self):
        """测试基本 CSP"""
        csp = generate_csp_header()
        assert "default-src 'self'" in csp

    def test_csp_with_options(self):
        """测试带选项的 CSP"""
        csp = generate_csp_header(
            script_src="'self' 'unsafe-inline'",
            style_src="'self' https://fonts.googleapis.com",
        )
        assert "script-src" in csp
        assert "style-src" in csp

    def test_csp_frame_none(self):
        """测试禁止 iframe"""
        csp = generate_csp_header(frame_src="'none'")
        assert "frame-src 'none'" in csp


# =============================================================================
# Run tests
# =============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
