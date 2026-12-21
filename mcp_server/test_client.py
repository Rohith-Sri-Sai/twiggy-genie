
import asyncio
import os

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():
    token = os.getenv("TWIGGY_TOKEN")

    if not token:
        raise RuntimeError(
            "Set TWIGGY_TOKEN to a token returned by /api/eval/token"
        )

    headers = {
        "Authorization": f"Bearer {token}"
    }

    async with streamablehttp_client(
        "http://127.0.0.1:8001/mcp",
        headers=headers,
    ) as (read_stream, write_stream, _):

        async with ClientSession(
            read_stream,
            write_stream,
        ) as session:

            await session.initialize()

            print("\nCONNECTED TO TWIGGY GENIE MCP\n")

            tools = await session.list_tools()

            print("AVAILABLE TOOLS:")
            for tool in tools.tools:
                print(f"- {tool.name}: {tool.description}")

            print("\nTESTING RESTAURANT SEARCH:")

            result = await session.call_tool(
                "search_restaurants",
                arguments={
                    "open_only": True
                },
            )

            for content in result.content:
                if hasattr(content, "text"):
                    print(content.text)

            print("\nTESTING CART:")

            result = await session.call_tool(
                "view_cart",
                arguments={},
            )

            for content in result.content:
                if hasattr(content, "text"):
                    print(content.text)


if __name__ == "__main__":
    asyncio.run(main())
