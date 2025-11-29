"""
Day 8 - Voice Game Master (D&D-Style Adventure)
A D&D-style Game Master that runs interactive voice adventures with:
- Multiple universe presets (fantasy, cyberpunk, space opera, post-apocalypse)
- JSON world state tracking (characters, locations, events, quests)
- Character sheet with HP, stats, and inventory
- Dice roll mechanics for skill checks
- Save/load game functionality
"""

import json
import logging
import random
from datetime import datetime
from pathlib import Path
from typing import Annotated

from livekit import agents
from livekit.agents import AssistantContext, function_tool

logger = logging.getLogger("game-master-agent")
logger.setLevel(logging.INFO)


class GameMasterAgent:
    """Game Master agent that runs D&D-style voice adventures."""

    def __init__(self):
        """Initialize the Game Master agent."""
        self.data_dir = Path(__file__).parent.parent / "shared-data"
        self.saves_dir = self.data_dir / "game_saves"
        self.saves_dir.mkdir(exist_ok=True)
        
        # Load universe configurations
        universes_path = self.data_dir / "game_universes.json"
        with open(universes_path, "r", encoding="utf-8") as f:
            self.universes = json.load(f)
        
        # Initialize game state
        self._world_state = None
        self._current_universe = "classic_fantasy"  # Default universe
        self._game_started = False
        
        logger.info("Game Master Agent initialized with %d universes", len(self.universes))

    def _initialize_world_state(self, universe_key: str):
        """Initialize a new game world state."""
        universe = self.universes[universe_key]
        
        self._world_state = {
            "universe": universe_key,
            "game_id": datetime.now().strftime("%Y%m%d_%H%M%S"),
            "player": {
                "name": "Adventurer",  # Will be set during intro
                "hp": 20,
                "max_hp": 20,
                "status": "Healthy",
                "stats": {
                    "strength": 12,
                    "intelligence": 12,
                    "dexterity": 12,
                    "charisma": 12,
                    "luck": 12
                },
                "inventory": ["worn cloak", "small pouch with 10 gold coins"],
                "level": 1,
                "experience": 0
            },
            "location": {
                "current": universe["starting_location"]["name"],
                "description": universe["starting_location"]["description"],
                "known_paths": universe["starting_location"]["paths"]
            },
            "npcs": {},  # Will be populated as NPCs are met
            "events": [
                {
                    "turn": 0,
                    "description": "Game started",
                    "timestamp": datetime.now().isoformat()
                }
            ],
            "quests": [],
            "turn_count": 0,
            "flags": {}  # For tracking story flags
        }
        
        logger.info("Initialized world state for universe: %s", universe_key)
        return self._world_state

    def _get_system_prompt(self) -> str:
        """Get the system prompt for the current universe."""
        if not self._world_state:
            self._initialize_world_state(self._current_universe)
        
        universe = self.universes[self._world_state["universe"]]
        base_prompt = universe["system_prompt"]
        
        # Add world state context
        player = self._world_state["player"]
        location = self._world_state["location"]
        
        state_context = f"""

CURRENT GAME STATE:
Player: {player['name']} (Level {player['level']})
HP: {player['hp']}/{player['max_hp']} ({player['status']})
Stats: STR {player['stats']['strength']}, INT {player['stats']['intelligence']}, DEX {player['stats']['dexterity']}, CHA {player['stats']['charisma']}, LUCK {player['stats']['luck']}
Inventory: {', '.join(player['inventory']) if player['inventory'] else 'empty'}
Location: {location['current']}
Active Quests: {len([q for q in self._world_state['quests'] if q['status'] == 'active'])}

Recent Events:
{self._format_recent_events(3)}

IMPORTANT INSTRUCTIONS:
- Use the world state above to maintain continuity
- When NPCs are mentioned, track them with add_npc tool
- When important events occur, record them with record_event tool
- For risky actions, use roll_dice tool to determine outcomes
- Update inventory with give_item/remove_item when appropriate
- Always end your responses asking what the player does next
- Keep responses concise (2-4 sentences) and immersive
"""
        
        return base_prompt + state_context

    def _format_recent_events(self, count: int = 3) -> str:
        """Format recent events for context."""
        if not self._world_state or not self._world_state["events"]:
            return "None yet"
        
        recent = self._world_state["events"][-count:]
        return "\n".join([f"- Turn {e['turn']}: {e['description']}" for e in recent])

    @function_tool
    async def choose_universe(
        self,
        ctx: AssistantContext,
        universe: Annotated[
            str,
            "The universe to play in. Options: classic_fantasy, cyberpunk_city, space_opera, post_apocalypse"
        ]
    ):
        """
        Choose which universe/setting to play in. This sets the tone and world for the adventure.
        Call this at the start before beginning the story.
        """
        if universe not in self.universes:
            return f"Unknown universe '{universe}'. Available: {', '.join(self.universes.keys())}"
        
        self._current_universe = universe
        self._initialize_world_state(universe)
        self._game_started = True
        
        universe_data = self.universes[universe]
        
        return f"Universe set to: {universe_data['name']}. Starting scenario: {universe_data['starting_scenario']}"

    @function_tool
    async def set_player_name(
        self,
        ctx: AssistantContext,
        name: Annotated[str, "The player's character name"]
    ):
        """
        Set the player's character name. Should be done near the start of the adventure.
        """
        if not self._world_state:
            self._initialize_world_state(self._current_universe)
        
        self._world_state["player"]["name"] = name
        self._record_event(f"Player introduced as {name}")
        
        return f"Character name set to: {name}"

    @function_tool
    async def roll_dice(
        self,
        ctx: AssistantContext,
        dice_type: Annotated[
            str,
            "Type of dice to roll. Format: NdM (e.g., '1d20' for one 20-sided die, '2d6' for two 6-sided dice)"
        ],
        stat_modifier: Annotated[
            str | None,
            "Optional stat to add as modifier: strength, intelligence, dexterity, charisma, or luck"
        ] = None,
        difficulty: Annotated[
            int | None,
            "Optional difficulty check (DC). If provided, will determine success/failure"
        ] = None
    ):
        """
        Roll dice for skill checks or random outcomes.
        Returns the roll result, modifiers, and success/failure if DC is provided.
        
        Use this whenever the player attempts something with uncertain outcome:
        - Combat actions
        - Skill checks (persuasion, lockpicking, etc.)
        - Risky maneuvers
        """
        if not self._world_state:
            return "Error: Game not initialized"
        
        # Parse dice notation (e.g., "1d20" or "2d6")
        try:
            num_dice, die_size = dice_type.lower().split('d')
            num_dice = int(num_dice)
            die_size = int(die_size)
        except:
            return f"Invalid dice format: {dice_type}. Use format like '1d20' or '2d6'"
        
        # Roll the dice
        rolls = [random.randint(1, die_size) for _ in range(num_dice)]
        total = sum(rolls)
        
        # Add stat modifier if specified
        modifier = 0
        if stat_modifier:
            stat_value = self._world_state["player"]["stats"].get(stat_modifier.lower(), 10)
            modifier = (stat_value - 10) // 2  # D&D style modifier calculation
            total += modifier
        
        # Build result message
        result = f"🎲 Rolled {dice_type}: {rolls} = {sum(rolls)}"
        if modifier != 0:
            result += f" + {modifier} ({stat_modifier}) = {total}"
        
        # Check against difficulty if provided
        if difficulty:
            if total >= difficulty:
                result += f" ✅ SUCCESS (DC {difficulty})"
                outcome = "success"
            else:
                result += f" ❌ FAILURE (DC {difficulty})"
                outcome = "failure"
            
            self._record_event(f"Dice roll: {total} vs DC {difficulty} - {outcome}")
        
        return result

    @function_tool
    async def check_stats(self, ctx: AssistantContext):
        """
        Show the player's current stats, HP, inventory, and status.
        Use this when the player asks about their character sheet or current condition.
        """
        if not self._world_state:
            return "Game not initialized. Choose a universe first."
        
        player = self._world_state["player"]
        stats = player["stats"]
        
        sheet = f"""
📊 CHARACTER SHEET
Name: {player['name']} (Level {player['level']})
HP: {player['hp']}/{player['max_hp']} ({player['status']})

STATS:
  Strength: {stats['strength']} (modifier: {(stats['strength']-10)//2:+d})
  Intelligence: {stats['intelligence']} (modifier: {(stats['intelligence']-10)//2:+d})
  Dexterity: {stats['dexterity']} (modifier: {(stats['dexterity']-10)//2:+d})
  Charisma: {stats['charisma']} (modifier: {(stats['charisma']-10)//2:+d})
  Luck: {stats['luck']} (modifier: {(stats['luck']-10)//2:+d})

INVENTORY ({len(player['inventory'])} items):
{chr(10).join([f'  - {item}' for item in player['inventory']]) if player['inventory'] else '  (empty)'}

Experience: {player['experience']} XP
"""
        return sheet

    @function_tool
    async def give_item(
        self,
        ctx: AssistantContext,
        item_name: Annotated[str, "Name/description of the item to add to inventory"]
    ):
        """
        Add an item to the player's inventory.
        Use this when the player finds, receives, or purchases an item.
        """
        if not self._world_state:
            return "Error: Game not initialized"
        
        self._world_state["player"]["inventory"].append(item_name)
        self._record_event(f"Acquired item: {item_name}")
        
        return f"✅ Added to inventory: {item_name}"

    @function_tool
    async def remove_item(
        self,
        ctx: AssistantContext,
        item_name: Annotated[str, "Name of the item to remove from inventory"]
    ):
        """
        Remove an item from the player's inventory.
        Use this when the player uses, loses, or gives away an item.
        """
        if not self._world_state:
            return "Error: Game not initialized"
        
        inventory = self._world_state["player"]["inventory"]
        
        # Try to find and remove the item (case-insensitive partial match)
        for i, item in enumerate(inventory):
            if item_name.lower() in item.lower():
                removed = inventory.pop(i)
                self._record_event(f"Lost item: {removed}")
                return f"❌ Removed from inventory: {removed}"
        
        return f"Item not found in inventory: {item_name}"

    @function_tool
    async def update_hp(
        self,
        ctx: AssistantContext,
        amount: Annotated[int, "Amount to change HP by (positive for healing, negative for damage)"],
        reason: Annotated[str, "Brief description of why HP changed"]
    ):
        """
        Update player's hit points.
        Use this for combat damage, healing, or any health changes.
        """
        if not self._world_state:
            return "Error: Game not initialized"
        
        player = self._world_state["player"]
        old_hp = player["hp"]
        player["hp"] = max(0, min(player["max_hp"], player["hp"] + amount))
        actual_change = player["hp"] - old_hp
        
        # Update status based on HP
        hp_percent = (player["hp"] / player["max_hp"]) * 100
        if player["hp"] == 0:
            player["status"] = "Unconscious"
        elif hp_percent < 25:
            player["status"] = "Critical"
        elif hp_percent < 50:
            player["status"] = "Injured"
        else:
            player["status"] = "Healthy"
        
        # Record the event
        if actual_change > 0:
            self._record_event(f"Healed {actual_change} HP: {reason}")
            result = f"💚 Healed {actual_change} HP ({reason}). Current HP: {player['hp']}/{player['max_hp']} ({player['status']})"
        elif actual_change < 0:
            self._record_event(f"Took {abs(actual_change)} damage: {reason}")
            result = f"💔 Took {abs(actual_change)} damage ({reason}). Current HP: {player['hp']}/{player['max_hp']} ({player['status']})"
        else:
            result = f"HP unchanged at {player['hp']}/{player['max_hp']}"
        
        if player["hp"] == 0:
            result += " ⚠️ Player is UNCONSCIOUS!"
        
        return result

    @function_tool
    async def add_npc(
        self,
        ctx: AssistantContext,
        name: Annotated[str, "NPC's name"],
        role: Annotated[str, "NPC's role or description (e.g., 'innkeeper', 'mysterious wizard')"],
        attitude: Annotated[
            str,
            "NPC's attitude toward player: friendly, neutral, hostile, or suspicious"
        ] = "neutral"
    ):
        """
        Add or update an NPC in the world state.
        Use this when introducing new characters or updating their attitude.
        """
        if not self._world_state:
            return "Error: Game not initialized"
        
        npc_id = name.lower().replace(" ", "_")
        
        if npc_id in self._world_state["npcs"]:
            # Update existing NPC
            old_attitude = self._world_state["npcs"][npc_id]["attitude"]
            self._world_state["npcs"][npc_id]["attitude"] = attitude
            self._record_event(f"NPC {name}'s attitude changed from {old_attitude} to {attitude}")
            return f"Updated NPC: {name} is now {attitude}"
        else:
            # Add new NPC
            self._world_state["npcs"][npc_id] = {
                "name": name,
                "role": role,
                "attitude": attitude,
                "first_met_turn": self._world_state["turn_count"]
            }
            self._record_event(f"Met new NPC: {name} ({role})")
            return f"Added NPC: {name} - {role} ({attitude})"

    @function_tool
    async def record_event(
        self,
        ctx: AssistantContext,
        description: Annotated[str, "Description of the important event that happened"]
    ):
        """
        Record an important story event.
        Use this for major plot developments, quest completions, or significant decisions.
        """
        if not self._world_state:
            return "Error: Game not initialized"
        
        self._record_event(description)
        return f"✅ Event recorded: {description}"

    def _record_event(self, description: str):
        """Internal method to record an event."""
        if not self._world_state:
            return
        
        self._world_state["events"].append({
            "turn": self._world_state["turn_count"],
            "description": description,
            "timestamp": datetime.now().isoformat()
        })
        
        # Increment turn count
        self._world_state["turn_count"] += 1

    @function_tool
    async def add_quest(
        self,
        ctx: AssistantContext,
        title: Annotated[str, "Quest title/name"],
        description: Annotated[str, "Quest description or objective"]
    ):
        """
        Add a new quest to the active quest log.
        Use this when the player receives a quest or objective.
        """
        if not self._world_state:
            return "Error: Game not initialized"
        
        quest = {
            "title": title,
            "description": description,
            "status": "active",
            "started_turn": self._world_state["turn_count"]
        }
        
        self._world_state["quests"].append(quest)
        self._record_event(f"New quest: {title}")
        
        return f"📜 New Quest: {title}\n{description}"

    @function_tool
    async def complete_quest(
        self,
        ctx: AssistantContext,
        title: Annotated[str, "Title of the quest to complete"]
    ):
        """
        Mark a quest as completed.
        Use this when the player successfully completes a quest objective.
        """
        if not self._world_state:
            return "Error: Game not initialized"
        
        for quest in self._world_state["quests"]:
            if quest["title"].lower() == title.lower() and quest["status"] == "active":
                quest["status"] = "completed"
                quest["completed_turn"] = self._world_state["turn_count"]
                
                # Award experience
                xp_reward = 50
                self._world_state["player"]["experience"] += xp_reward
                
                self._record_event(f"Completed quest: {title}")
                
                return f"✅ Quest Completed: {title}\n🌟 Gained {xp_reward} XP!"
        
        return f"Quest not found or already completed: {title}"

    @function_tool
    async def change_location(
        self,
        ctx: AssistantContext,
        location_name: Annotated[str, "Name of the new location"],
        description: Annotated[str, "Description of what the location looks like"]
    ):
        """
        Update the current location when the player moves to a new area.
        Use this when the player travels to a new place.
        """
        if not self._world_state:
            return "Error: Game not initialized"
        
        old_location = self._world_state["location"]["current"]
        
        self._world_state["location"]["current"] = location_name
        self._world_state["location"]["description"] = description
        
        self._record_event(f"Traveled from {old_location} to {location_name}")
        
        return f"📍 Location changed to: {location_name}"

    @function_tool
    async def save_game(
        self,
        ctx: AssistantContext,
        save_name: Annotated[str, "Name for this save file"] = None
    ):
        """
        Save the current game state to a JSON file.
        The player can load this later to continue their adventure.
        """
        if not self._world_state:
            return "Error: No active game to save"
        
        if not save_name:
            save_name = f"save_{self._world_state['game_id']}"
        
        # Sanitize filename
        safe_name = "".join(c for c in save_name if c.isalnum() or c in (' ', '_', '-'))
        save_path = self.saves_dir / f"{safe_name}.json"
        
        # Save the world state
        with open(save_path, "w", encoding="utf-8") as f:
            json.dump(self._world_state, f, indent=2)
        
        logger.info("Game saved to: %s", save_path)
        
        return f"💾 Game saved successfully as: {safe_name}\nSaved to: {save_path}"

    @function_tool
    async def load_game(
        self,
        ctx: AssistantContext,
        save_name: Annotated[str, "Name of the save file to load"]
    ):
        """
        Load a previously saved game state.
        This restores the player's progress, inventory, quests, and story.
        """
        # Sanitize filename
        safe_name = "".join(c for c in save_name if c.isalnum() or c in (' ', '_', '-'))
        save_path = self.saves_dir / f"{safe_name}.json"
        
        if not save_path.exists():
            # List available saves
            available = [f.stem for f in self.saves_dir.glob("*.json")]
            if available:
                return f"Save file not found: {save_name}\nAvailable saves: {', '.join(available)}"
            else:
                return "No saved games found."
        
        # Load the world state
        with open(save_path, "r", encoding="utf-8") as f:
            self._world_state = json.load(f)
        
        self._current_universe = self._world_state["universe"]
        self._game_started = True
        
        logger.info("Game loaded from: %s", save_path)
        
        player = self._world_state["player"]
        location = self._world_state["location"]
        
        return f"""💾 Game loaded successfully!

Welcome back, {player['name']}!
You are at: {location['current']}
HP: {player['hp']}/{player['max_hp']} ({player['status']})
Level: {player['level']} | XP: {player['experience']}
Active Quests: {len([q for q in self._world_state['quests'] if q['status'] == 'active'])}

Continue your adventure!"""

    @function_tool
    async def list_saves(self, ctx: AssistantContext):
        """
        List all available saved games.
        Shows save names and when they were created.
        """
        saves = list(self.saves_dir.glob("*.json"))
        
        if not saves:
            return "No saved games found."
        
        result = "💾 Available Saved Games:\n\n"
        for save_path in sorted(saves, key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                with open(save_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    player_name = data["player"]["name"]
                    level = data["player"]["level"]
                    location = data["location"]["current"]
                    universe = self.universes[data["universe"]]["name"]
                    
                result += f"• {save_path.stem}\n"
                result += f"  {player_name} (Lvl {level}) at {location}\n"
                result += f"  Universe: {universe}\n\n"
            except:
                result += f"• {save_path.stem} (corrupted)\n\n"
        
        return result


async def entrypoint(ctx: agents.JobContext):
    """Main entrypoint for the Game Master agent."""
    logger.info("Starting Game Master agent")
    
    # Initialize the agent
    game_master = GameMasterAgent()
    
    # Get initial system prompt
    initial_instructions = game_master._get_system_prompt()
    
    # Create the assistant
    assistant = agents.llm.AssistantAgent(
        model=agents.llm.openai.LLM.with_ollama(
            base_url="https://api.openai.com/v1",
            model="gpt-4o-mini",
        ),
        fnc_ctx=game_master,
        instructions=initial_instructions,
    )
    
    # Connect to the room
    await ctx.connect()
    
    # Start the assistant
    assistant.start(ctx.room)
    
    # Welcome message
    universe_data = game_master.universes[game_master._current_universe]
    welcome_msg = f"""🎭 Welcome to the Voice Game Master!

I can run adventures in multiple universes:
• Classic Fantasy - Dragons, magic, and epic quests
• Cyberpunk City - Neon-lit dystopia and corporate espionage
• Space Opera - Explore alien worlds and cosmic mysteries
• Post-Apocalypse - Survive in the wasteland ruins

Currently set to: {universe_data['name']}

To begin, just start talking and I'll guide you through an adventure! Or say 'choose universe' to pick a different setting.

You can also say 'check stats', 'save game', 'load game', or 'list saves' at any time.

Ready? Let's begin your adventure!"""
    
    await assistant.say(welcome_msg, allow_interruptions=True)
    
    logger.info("Game Master agent started successfully")
