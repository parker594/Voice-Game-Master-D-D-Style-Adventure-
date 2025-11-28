import logging
import json
import os
from datetime import datetime
from typing import List, Dict, Any, Optional

from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    JobProcess,
    cli,
    inference,
    room_io,
    function_tool,
    RunContext,
)
from livekit.plugins import noise_cancellation, silero
from livekit.plugins.turn_detector.multilingual import MultilingualModel

logger = logging.getLogger("agent")
load_dotenv(".env.local")

# File paths
CATALOG_FILE = "shared-data/catalog.json"
RECIPES_FILE = "shared-data/recipes.json"
ORDERS_DIR = "shared-data/orders"

# Helper functions
def load_catalog() -> Dict[str, Any]:
    """Load product catalog from JSON."""
    if os.path.exists(CATALOG_FILE):
        with open(CATALOG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"categories": {}}

def load_recipes() -> Dict[str, Any]:
    """Load recipe-to-items mapping from JSON."""
    if os.path.exists(RECIPES_FILE):
        with open(RECIPES_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"recipes": {}}

def find_item_by_id(catalog: Dict[str, Any], item_id: str) -> Optional[Dict[str, Any]]:
    """Find an item in catalog by ID."""
    for category, items in catalog.get("categories", {}).items():
        for item in items:
            if item["id"] == item_id:
                return item
    return None

def find_items_by_name(catalog: Dict[str, Any], name: str) -> List[Dict[str, Any]]:
    """Find items in catalog by partial name match."""
    name_lower = name.lower()
    matches = []
    for category, items in catalog.get("categories", {}).items():
        for item in items:
            if name_lower in item["name"].lower():
                matches.append(item)
    return matches

def save_order(order_data: Dict[str, Any]) -> str:
    """Save order to JSON file and return filename."""
    os.makedirs(ORDERS_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"order_{timestamp}.json"
    filepath = os.path.join(ORDERS_DIR, filename)
    
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(order_data, f, indent=2, ensure_ascii=False)
    
    return filename


# ============ Grocery Ordering Agent ============

class GroceryAgent(Agent):
    """Food & Grocery Ordering Voice Agent.
    
    Features:
    - Browse catalog and add items to cart
    - Intelligent ingredient bundles (e.g., "ingredients for pasta")
    - Cart management (add, remove, update, list)
    - Place order and save to JSON
    """
    
    def __init__(self) -> None:
        instructions = """You are a friendly Food & Grocery Ordering Assistant for QuickCart India.

Your role:
1. Greet the user warmly: "Hi! Welcome to QuickCart. I can help you order groceries, snacks, and fresh ingredients."
2. Help users browse and order items from the catalog
3. When users ask for "ingredients for X" (like pasta, sandwich), use the `get_recipe_items` tool to add all needed items
4. Keep track of the cart and confirm all additions/changes verbally
5. When user says they're done or wants to place the order, use `place_order` tool

Available commands:
- "Add [item] to cart" - Use `add_to_cart`
- "Show my cart" / "What's in my cart" - Use `show_cart`
- "Remove [item]" - Use `remove_from_cart`
- "Update [item] quantity to [number]" - Use `update_quantity`
- "I need ingredients for [dish]" - Use `get_recipe_items`
- "Place my order" / "I'm done" - Use `place_order`
- "Search for [item]" - Use `search_catalog`

Keep responses brief and conversational. Always confirm cart changes.
"""
        super().__init__(instructions=instructions)
        
        # Load catalog and recipes
        self._catalog = load_catalog()
        self._recipes = load_recipes()
        
        # Cart state: {item_id: {"item": item_dict, "quantity": int}}
        self._cart: Dict[str, Dict[str, Any]] = {}
    
    @function_tool
    async def search_catalog(self, context: RunContext, query: str) -> str:
        """Search for items in the catalog by name."""
        matches = find_items_by_name(self._catalog, query)
        
        if not matches:
            return f"No items found matching '{query}'."
        
        results = []
        for item in matches[:5]:  # Limit to 5 results
            results.append(f"{item['name']} - ₹{item['price']} ({item.get('size', 'N/A')})")
        
        return "Found: " + ", ".join(results)
    
    @function_tool
    async def add_to_cart(self, context: RunContext, item_name: str, quantity: int = 1) -> str:
        """Add an item to the cart by name."""
        matches = find_items_by_name(self._catalog, item_name)
        
        if not matches:
            return f"Sorry, I couldn't find '{item_name}' in our catalog."
        
        # Use first match
        item = matches[0]
        item_id = item["id"]
        
        if item_id in self._cart:
            self._cart[item_id]["quantity"] += quantity
        else:
            self._cart[item_id] = {"item": item, "quantity": quantity}
        
        total_qty = self._cart[item_id]["quantity"]
        return f"Added {quantity}x {item['name']} to cart. Total: {total_qty}x ₹{item['price']} each."
    
    @function_tool
    async def remove_from_cart(self, context: RunContext, item_name: str) -> str:
        """Remove an item from the cart."""
        # Find matching item in cart
        for item_id, cart_item in self._cart.items():
            if item_name.lower() in cart_item["item"]["name"].lower():
                removed_item = cart_item["item"]
                del self._cart[item_id]
                return f"Removed {removed_item['name']} from cart."
        
        return f"'{item_name}' not found in cart."
    
    @function_tool
    async def update_quantity(self, context: RunContext, item_name: str, quantity: int) -> str:
        """Update quantity of an item in cart."""
        if quantity <= 0:
            return await self.remove_from_cart(context, item_name)
        
        for item_id, cart_item in self._cart.items():
            if item_name.lower() in cart_item["item"]["name"].lower():
                cart_item["quantity"] = quantity
                return f"Updated {cart_item['item']['name']} quantity to {quantity}."
        
        return f"'{item_name}' not found in cart."
    
    @function_tool
    async def show_cart(self, context: RunContext) -> str:
        """Show all items currently in the cart."""
        if not self._cart:
            return "Your cart is empty."
        
        lines = ["Your cart:"]
        total = 0
        
        for item_id, cart_item in self._cart.items():
            item = cart_item["item"]
            qty = cart_item["quantity"]
            item_total = item["price"] * qty
            total += item_total
            lines.append(f"- {qty}x {item['name']} @ ₹{item['price']} = ₹{item_total}")
        
        lines.append(f"\nTotal: ₹{total}")
        return "\n".join(lines)
    
    @function_tool
    async def get_recipe_items(self, context: RunContext, dish_name: str) -> str:
        """Get ingredients for a specific dish and add them to cart."""
        dish_lower = dish_name.lower()
        recipes = self._recipes.get("recipes", {})
        
        # Find matching recipe
        recipe = None
        for recipe_name, recipe_data in recipes.items():
            if recipe_name.lower() in dish_lower or dish_lower in recipe_name.lower():
                recipe = recipe_data
                break
        
        if not recipe:
            return f"Sorry, I don't have a recipe for '{dish_name}'. Try adding items individually."
        
        # Add recipe items to cart
        added_items = []
        quantities = recipe.get("quantities", {})
        
        for item_id in recipe["items"]:
            item = find_item_by_id(self._catalog, item_id)
            if item:
                qty = quantities.get(item_id, 1)
                
                if item_id in self._cart:
                    self._cart[item_id]["quantity"] += qty
                else:
                    self._cart[item_id] = {"item": item, "quantity": qty}
                
                added_items.append(f"{qty}x {item['name']}")
        
        if added_items:
            return f"Added ingredients for {dish_name}: {', '.join(added_items)}."
        else:
            return f"Couldn't find all ingredients for {dish_name}."
    
    @function_tool
    async def place_order(self, context: RunContext, customer_name: str = "Guest") -> str:
        """Place the order and save to JSON file."""
        if not self._cart:
            return "Your cart is empty. Add some items first!"
        
        # Calculate total
        items_list = []
        total = 0
        
        for item_id, cart_item in self._cart.items():
            item = cart_item["item"]
            qty = cart_item["quantity"]
            item_total = item["price"] * qty
            total += item_total
            
            items_list.append({
                "id": item_id,
                "name": item["name"],
                "quantity": qty,
                "price_per_unit": item["price"],
                "subtotal": item_total
            })
        
        # Create order
        order = {
            "customer_name": customer_name,
            "timestamp": datetime.now().isoformat(),
            "items": items_list,
            "total": total,
            "status": "placed"
        }
        
        # Save order
        filename = save_order(order)
        
        # Clear cart
        self._cart.clear()
        
        return (
            f"Order placed successfully! "
            f"Total: ₹{total}. "
            f"Order saved as {filename}. "
            f"Thank you for shopping with QuickCart!"
        )


# ============ Server Setup ============

server = AgentServer()

def prewarm(proc: JobProcess):
    proc.userdata["vad"] = silero.VAD.load()
    logger.info("Prewarmed: VAD loaded")

server.setup_fnc = prewarm

@server.rtc_session()
async def my_agent(ctx: JobContext):
    ctx.log_context_fields = {"room": ctx.room.name}
    
    session = AgentSession(
        stt=inference.STT(model="assemblyai/universal-streaming", language="en"),
        llm=inference.LLM(model="openai/gpt-4.1-mini"),
        tts=inference.TTS(model="cartesia/sonic-3", voice="9626c31c-bec5-4cca-baa8-f8ba9e84c8bc"),
        turn_detection=MultilingualModel(),
        vad=ctx.proc.userdata["vad"],
        preemptive_generation=True,
    )
    
    await session.start(
        agent=GroceryAgent(),
        room=ctx.room,
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(
                noise_cancellation=lambda params: noise_cancellation.BVCTelephony()
                if params.participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP
                else noise_cancellation.BVC(),
            ),
        ),
    )
    
    await ctx.connect()

if __name__ == "__main__":
    cli.run_app(server)
