"""MCP Client Test Script"""
import asyncio
import sys
import traceback

async def test_mcp():
    print("=" * 60)
    print("MCP Client Test")
    print("=" * 60)
    
    # 1. Test imports
    print("\n1. Testing imports...")
    try:
        from src.services.mcp.config import MCPConfig
        from src.services.mcp.client import MCPClient
        print("   ✓ Imports OK")
    except Exception as e:
        print(f"   ✗ Import error: {e}")
        return
    
    # 2. Load config
    print("\n2. Loading config...")
    try:
        config = MCPConfig.load()
        servers = config.list_servers()
        print(f"   ✓ Found {len(servers)} servers")
    except Exception as e:
        print(f"   ✗ Config error: {e}")
        return
    
    # 3. Test each server
    for server_config in servers:
        name = server_config.name
        print(f"\n3. Testing server: {name}")
        print(f"   Command: {server_config.command} {' '.join(server_config.args)}")
        print(f"   Enabled: {server_config.enabled}")
        
        if not server_config.enabled:
            print("   ⏭ Skipped (disabled)")
            continue
        
        print("\n4. Connecting...")
        client = MCPClient(server_config)
        
        try:
            # Add timeout
            await asyncio.wait_for(client.connect(), timeout=30)
            print("   ✓ Connected!")
            
            # Get logs
            logs = client.get_logs()
            print(f"\n5. Client logs ({len(logs)} entries):")
            for log in logs[-5:]:
                print(f"   [{log['level']}] {log['message']}")
            
            # List tools
            print("\n6. Listing tools...")
            tools = await client.list_tools()
            print(f"   ✓ Found {len(tools)} tools:")
            for tool in tools[:5]:
                print(f"      - {tool.name}: {tool.description[:50]}...")
            
            # Disconnect
            await client.disconnect()
            print("\n7. Disconnected")
            
        except asyncio.TimeoutError:
            print("   ✗ Connection timeout (30s)")
            logs = client.get_logs()
            print(f"\n   Last logs:")
            for log in logs[-5:]:
                print(f"   [{log['level']}] {log['message']}")
        except Exception as e:
            print(f"   ✗ Error: {e}")
            traceback.print_exc()
            logs = client.get_logs()
            print(f"\n   Last logs:")
            for log in logs[-5:]:
                print(f"   [{log['level']}] {log['message']}")

if __name__ == "__main__":
    asyncio.run(test_mcp())
