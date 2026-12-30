"""Health Check Routes

Phase 2 重构：健康检查和监控相关的 API 端点。
"""
from datetime import datetime
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check():
    """基础健康检查（K8s liveness probe）"""
    return {"status": "alive", "timestamp": datetime.now().isoformat()}


@router.get("/health/ready")
async def readiness_check():
    """就绪检查（K8s readiness probe）"""
    try:
        from src.services.health import get_health_endpoint
        endpoint = get_health_endpoint()
        return await endpoint.readiness()
    except Exception as e:
        return {"status": "not_ready", "error": str(e)}


@router.get("/health/full")
async def full_health_check():
    """完整健康检查报告"""
    try:
        from src.services.health import get_health_endpoint
        endpoint = get_health_endpoint()
        return await endpoint.full_health()
    except Exception as e:
        return {"error": str(e), "status": "unknown"}


@router.get("/metrics")
async def prometheus_metrics():
    """Prometheus 指标端点

    供 Prometheus 服务器抓取指标数据。
    安装可观测性依赖: pip install paperagent[observability]
    """
    try:
        from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
    except ImportError as exc:
        raise HTTPException(status_code=503, detail="Prometheus client is not installed") from exc
    return Response(content=generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})


@router.get("/api/observability/system")
async def api_observability_system():
    """只返回健康检查器能测量的运行时长。"""
    from src.services.health import get_health_checker

    return {"uptime_seconds": get_health_checker().uptime_seconds}


@router.get("/api/observability/dashboard")
async def api_observability_dashboard():
    return {"system": await api_observability_system(), "timestamp": datetime.now().isoformat()}


@router.get("/api/health")
async def api_health():
    """健康检查API - 返回详细的系统健康状态"""
    try:
        from src.services.health import get_health_checker, HealthStatus
        checker = get_health_checker()
        health = await checker.check_all()

        return {
            "status": health.status.value,
            "timestamp": health.timestamp.isoformat(),
            "uptime_seconds": health.uptime_seconds,
            "components": {c.name: c.to_dict() for c in health.components},
            "summary": {
                "total": len(health.components),
                "healthy": sum(1 for c in health.components if c.status == HealthStatus.HEALTHY),
                "degraded": sum(1 for c in health.components if c.status == HealthStatus.DEGRADED),
                "unhealthy": sum(1 for c in health.components if c.status == HealthStatus.UNHEALTHY),
            }
        }
    except Exception as e:
        return {"error": str(e), "status": "unknown"}


@router.get("/api/health/llm")
async def api_health_llm():
    """LLM服务健康检查 - 包含熔断器状态"""
    try:
        from src.services.llm import get_llm_service
        from src.services.health import get_health_checker

        llm = get_llm_service()
        checker = get_health_checker()

        # 获取LLM组件健康状态
        llm_health = await checker.check_component("llm")

        # 获取熔断器统计
        circuit_stats = llm.get_circuit_stats()

        return {
            "status": llm_health.status.value,
            "message": llm_health.message,
            "latency_ms": llm_health.latency_ms,
            "mode": "cli" if llm.use_cli else "sdk",
            "circuit_breaker": circuit_stats.get("circuit_breaker", {}),
            "call_stats": {
                "total_calls": circuit_stats.get("total_calls", 0),
                "successful_calls": circuit_stats.get("successful_calls", 0),
                "failed_calls": circuit_stats.get("failed_calls", 0),
                "circuit_open_count": circuit_stats.get("circuit_open_count", 0),
            }
        }
    except Exception as e:
        return {"error": str(e), "status": "unknown"}


@router.get("/api/health/resilience")
async def api_health_resilience():
    """可靠性基础设施状态"""
    try:
        from src.services.resilience import get_circuit_registry

        registry = get_circuit_registry()
        stats = registry.get_all_stats()

        return {
            "status": "healthy",
            "circuit_breakers": stats,
            "summary": {
                "total_breakers": len(stats),
                "open_breakers": sum(1 for s in stats.values() if s.get("state") == "open"),
                "half_open_breakers": sum(1 for s in stats.values() if s.get("state") == "half_open"),
            }
        }
    except Exception as e:
        return {"error": str(e), "status": "unknown"}


@router.post("/api/health/resilience/reset")
async def reset_circuit_breakers(name: str | None = None):
    """重置熔断器

    Args:
        name: 指定熔断器名称，不传则重置所有
    """
    try:
        from src.services.resilience import get_circuit_registry
        from src.services.llm import get_llm_service

        registry = get_circuit_registry()
        llm = get_llm_service()

        if name:
            # 如果指定 llm_service，同时重置 LLM 服务的内部熔断器
            if name == "llm_service":
                llm.reset_circuit_breaker()
                return {"status": "ok", "message": f"LLM service circuit breaker reset"}

            breaker = registry.get(name)
            if breaker:
                breaker.reset()
                return {"status": "ok", "message": f"Circuit breaker '{name}' reset"}
            else:
                return {"status": "error", "message": f"Circuit breaker '{name}' not found"}
        else:
            # 重置所有：registry 中的 + LLM 服务的
            registry.reset_all()
            llm.reset_circuit_breaker()
            return {"status": "ok", "message": "All circuit breakers reset (including LLM service)"}
    except Exception as e:
        return {"error": str(e), "status": "unknown"}
