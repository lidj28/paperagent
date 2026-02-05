"""MCP Manager Test Script"""
import asyncio
import sys
import traceback

async def test_manager():
    print("=" * 60)
    print("MCP Manager Test")
    print("=" * 60)
    
    from src.services.mcp.config import MCPConfig
    from src.services.mcp.manager import MCPServerManager
    
    manager = MCPServerManager()
    await manager.initialize()
    
    # 检查服务器状态
    servers = manager.list_servers()
    print("Server statuses:")
    for server in servers:
        print(f"  {server['name']}: running={server['running']}, tools={server.get('tool_count', 0)}")
    
    # 启动不运行的服务器
    for server in servers:
        if not server['running'] and server['enabled']:
            name = server['name']
            print(f"\nStarting {name} server...")
            try:
                await manager.start_server(name)
                print(f"Started {name}!")
            except Exception as e:
                print(f"Error starting server: {e}")
                traceback.print_exc()
    
    # 再次检查状态
    servers = manager.list_servers()
    print("\nAfter start:")
    for server in servers:
        print(f"  {server['name']}: running={server['running']}, tools={server.get('tool_count', 0)}")
    
    # 获取工具列表
    tools = manager.get_tools()
    print(f"\nTotal tools registered: {len(tools)}")
    for tool in tools[:5]:
        print(f"  - {tool['name']}")
    
    await manager.shutdown()


if __name__ == "__main__":
    asyncio.run(test_manager())
