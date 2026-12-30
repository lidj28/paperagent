"""Apply saved model options to the request that actually goes to the provider."""

from dataclasses import dataclass

from src.services.llm_provider import estimate_tokens


class ModelSettingsError(ValueError):
    """Changing transport or retrying cannot resolve a model configuration error."""


def selected_model(provider: dict | None, model_id: str | None) -> dict:
    if not provider or provider.get("enabled") is False:
        raise ModelSettingsError("模型服务不存在或已停用，请重新选择")
    models = provider.get("models") or []
    if not models:
        # Older providers may supply the model ID directly without a catalog.
        return {}
    for model in models:
        if (model.get("id") or model.get("name")) == model_id and model.get("enabled") is not False:
            return model
    raise ModelSettingsError("当前模型已移除或已停用，请重新选择")


def _estimate(value) -> int:
    # Include schema, tool calls and results. Never tokenize an inline image/PDF as text.
    if value is None:
        return 0
    if isinstance(value, str):
        return estimate_tokens(value)
    if isinstance(value, (list, tuple)):
        return sum(_estimate(item) for item in value)
    if isinstance(value, dict):
        return sum(
            _estimate(name) + _estimate(part) + 1
            for name, part in value.items()
            if name not in {"image_url", "file_data"} and not (name == "data" and value.get("type") == "base64")
        )
    if hasattr(value, "__dict__"):
        return _estimate(vars(value))
    return 1


@dataclass(frozen=True)
class ModelLimits:
    context: int | None = None
    output: int | None = None

    @classmethod
    def from_model(cls, model: dict):
        def read(key: str) -> int | None:
            value = model.get(key)
            if value is None:
                return None
            if type(value) is not int or value < 1:
                raise ModelSettingsError("请将模型的上下文和最大输出长度设为正整数")
            return value

        return cls(read("contextLength"), read("maxOutputTokens"))

    def limit(self, requested: int | None, *inputs) -> int | None:
        if not (self.context or self.output):
            return requested
        limit = requested or 8192
        if self.output:
            limit = min(limit, self.output)
        if self.context:
            available = self.context - _estimate(inputs)
            if available <= 0:
                raise ModelSettingsError(f"输入估算超过模型上下文长度（{self.context} tokens），请缩短输入或更换模型")
            limit = min(limit, available)
        return limit
