export function orderingTutorial(base: string) {
  return `import asyncio, os, httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def main():
    headers = {"Authorization": "Bearer " + os.environ["TWIGGY_MCP_TOKEN"]}
    async with httpx.AsyncClient(headers=headers, timeout=30) as http:
        async with streamable_http_client("${base}/mcp", http_client=http) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                async def call(name, **params):
                    result = await session.call_tool(name, {"params": params} if params else {})
                    if result.is_error or result.structured_content is None:
                        raise RuntimeError(f"{name} failed. Inspect server state before continuing.")
                    return result.structured_content

                if (await call("view_cart"))["items"]:
                    raise RuntimeError("Start with a fresh evaluation identity.")
                await call("set_order_constraints", diet="veg", additional_allergens=["peanut"])
                results = (await call("search_restaurants", quantity=2, limit=3))["results"]
                if not results:
                    return print("No eligible matches.")
                for index, dish in enumerate(results, 1):
                    print(index, dish)
                choice = int(input("Choose an option number: "))
                if not 1 <= choice <= len(results):
                    return
                dish = results[choice - 1]
                menu = await call("get_menu", restaurant_id=dish["restaurant_id"], limit=100)
                if not any(item["dish_id"] == dish["dish_id"] and item["is_available"]
                           for item in menu["items"]):
                    return print("Selection unavailable. Search again.")
                await call("add_to_cart", dish_id=dish["dish_id"], quantity=1)
                cart = await call("view_cart")
                print(cart)
                quantity = int(input("New quantity (2–50): "))
                if not 2 <= quantity <= 50:
                    return
                await call("update_cart_item", item_or_dish_id=dish["dish_id"],
                           quantity=quantity, expected_cart_version=cart["cart_version"])
                preview = await call("preview_order")
                print({k: v for k, v in preview.items() if k != "confirmation_id"})
                if input("Type PLACE to approve this simulated order: ") != "PLACE":
                    return
                order = await call("place_order", confirmation_id=preview["confirmation_id"])
                if order["status"] == "SECOND_APPROVAL_REQUIRED":
                    print("Total in paise:", order["total_paise"])
                    if input("Type APPROVE AGAIN to confirm the high total: ") != "APPROVE AGAIN":
                        return
                    order = await call("place_order", confirmation_id=order["second_confirmation_id"])
                if order["order_id"]:
                    print(await call("track_order", order_id=order["order_id"]))

asyncio.run(main())`;
}
