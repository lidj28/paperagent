"""Regression tests for the agent error handler and result wrapper."""


class TestErrorHandling:
    """测试错误处理机制"""

    def test_error_handler_creation(self):
        """测试错误处理器创建"""
        from src.services.error_handling import (
            ErrorCategory,
            ErrorSeverity,
            get_error_handler,
        )

        handler = get_error_handler()
        assert handler is not None

        error = handler.create_error(
            category=ErrorCategory.VALIDATION_ERROR,
            message="Test validation error",
            severity=ErrorSeverity.WARNING,
        )

        assert error.category == ErrorCategory.VALIDATION_ERROR
        assert error.severity == ErrorSeverity.WARNING
        assert "Test validation error" in error.message

    def test_result_wrapper(self):
        """测试Result包装器"""
        from src.services.error_handling import Result, AgentError, ErrorCategory, ErrorSeverity

        # 成功结果
        success = Result.ok({"data": "test"})
        assert success.success
        assert success.value == {"data": "test"}
        assert success.unwrap() == {"data": "test"}

        # 错误结果
        error = AgentError(
            error_id="test",
            category=ErrorCategory.AGENT_ERROR,
            severity=ErrorSeverity.ERROR,
            message="Test error",
        )
        failure = Result.err(error)
        assert not failure.success
        assert failure.error == error
        assert failure.unwrap_or({"default": True}) == {"default": True}
