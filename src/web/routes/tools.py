"""Tools Routes

API endpoints for tool management and audit.
"""
from typing import Optional
from datetime import datetime, timedelta

from fastapi import APIRouter

router = APIRouter(prefix="/api/tools", tags=["tools"])


@router.get("/list")
async def api_list_tools():
    """List all available tools"""
    try:
        from src.services.tools import get_tool_executor
        executor = get_tool_executor()

        tools = []
        for name, tool in executor._tools.items():
            tools.append({
                "name": tool.name,
                "description": tool.description,
                "category": tool.category.value,
                "security_level": tool.security_level.value,
                "parameters": [
                    {
                        "name": p.name,
                        "type": p.type,
                        "description": p.description,
                        "required": p.required,
                    }
                    for p in tool.parameters
                ],
                "stats": tool.get_stats(),
            })

        return {"success": True, "tools": tools}
    except Exception as e:
        return {"success": False, "error": str(e), "tools": []}


@router.get("/permissions")
async def api_get_permissions():
    """Get role-tool permission mappings"""
    try:
        from src.services.tools import ROLE_TOOL_PERMISSIONS, ToolSecurityLevel

        permissions = {}
        for role, perms in ROLE_TOOL_PERMISSIONS.items():
            permissions[role] = {
                "categories": perms["categories"],
                "security_levels": [
                    level.value if isinstance(level, ToolSecurityLevel) else level
                    for level in perms["security_levels"]
                ],
            }

        return {"success": True, "permissions": permissions}
    except Exception as e:
        return {"success": False, "error": str(e), "permissions": {}}


@router.get("/stats")
async def api_get_tool_stats():
    """Get tool usage statistics"""
    try:
        from src.services.tools import get_tool_executor
        executor = get_tool_executor()

        return {
            "success": True,
            "tool_stats": executor.get_all_stats(),
            "audit_stats": executor.get_audit_stats(),
            "session_stats": executor.get_session_stats(),
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


@router.get("/audit")
async def api_get_audit_logs(
    tool_name: Optional[str] = None,
    agent_role: Optional[str] = None,
    hours: int = 24,
    limit: int = 100,
):
    """Get tool audit logs"""
    try:
        from src.services.tools import get_tool_executor
        executor = get_tool_executor()

        since = datetime.now() - timedelta(hours=hours)
        records = executor.get_audit_records(
            tool_name=tool_name,
            agent_role=agent_role,
            since=since,
            limit=limit,
        )

        return {
            "success": True,
            "records": [r.to_dict() for r in records],
            "total": len(records),
        }
    except Exception as e:
        return {"success": False, "error": str(e), "records": []}


@router.get("/governance")
async def api_get_governance_config():
    """Get tool governance configuration"""
    try:
        from src.services.tools import get_tool_executor, OFFICIAL_DOMAIN_WHITELIST
        executor = get_tool_executor()
        config = executor.config

        return {
            "success": True,
            "config": {
                "max_tool_rounds": config.max_tool_rounds,
                "max_total_tool_time": config.max_total_tool_time,
                "duplicate_threshold": config.duplicate_threshold,
                "duplicate_window": config.duplicate_window,
                "web_tools_enabled": config.web_tools_enabled,
                "audit_enabled": config.audit_enabled,
                "audit_retention_days": config.audit_retention_days,
                "code_timeout": config.code_timeout,
                "code_output_limit": config.code_output_limit,
            },
            "domain_whitelist": list(OFFICIAL_DOMAIN_WHITELIST),
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


@router.post("/governance/web-tools")
async def api_toggle_web_tools(enabled: bool):
    """Enable or disable web tools"""
    try:
        from src.services.tools import get_tool_executor
        executor = get_tool_executor()
        executor.config.web_tools_enabled = enabled

        return {"success": True, "web_tools_enabled": enabled}
    except Exception as e:
        return {"success": False, "error": str(e)}
