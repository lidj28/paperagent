"""Health Check Routes

Phase 2 重构：健康检查和监控相关的 API 端点。
"""
from datetime import datetime
from fastapi import APIRouter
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
        from src.services.observability import get_observability_service
        obs = get_observability_service()
        return Response(
            content=obs.get_prometheus_metrics(),
            media_type=obs.get_prometheus_content_type(),
        )
    except Exception as e:
        return Response(
            content=f"# Error: {e}\n".encode(),
            media_type="text/plain",
        )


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
