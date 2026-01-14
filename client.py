"""Simple client to test the calculator MCP server"""
import asyncio
from fastmcp import Client

async def main():
    # Connect to the MCP server
    async with Client("server.py") as client:
        # List available tools
        tools = await client.list_tools()
        print("Available tools:")
        for tool in tools:
            print(f"  - {tool.name}: {tool.description}")

        # Test the calculator
        print("\nCalculations:")
        result = await client.call_tool("add", {"a": 5, "b": 3})
        print(f"  5 + 3 = {result.content[0].text}")

        result = await client.call_tool("multiply", {"a": 4, "b": 7})
        print(f"  4 * 7 = {result.content[0].text}")

        result = await client.call_tool("divide", {"a": 10, "b": 2})
        print(f"  10 / 2 = {result.content[0].text}")

if __name__ == "__main__":
    asyncio.run(main())
