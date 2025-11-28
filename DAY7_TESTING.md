# Food & Grocery Ordering Agent - Day 7

## ✅ Setup Complete

**Files Created:**
- `shared-data/catalog.json` - 30+ items across 7 categories
- `shared-data/recipes.json` - Recipe-to-ingredients mapping
- `src/agent.py` - GroceryAgent with cart management
- Orders saved to: `shared-data/orders/order_YYYYMMDD_HHMMSS.json`

## Test Scenarios

### Scenario 1: Add Individual Items
**Say:**
1. "Add milk to cart"
2. "Add 2 packets of bread"
3. "Show my cart"
4. "Place my order"

**Expected:** Items added, cart displayed with total, order saved

---

### Scenario 2: Search and Add
**Say:**
1. "Search for cheese"
2. "Add cheese to my cart"
3. "What's in my cart?"

**Expected:** Finds cheese slices, adds to cart, shows cart

---

### Scenario 3: Intelligent Ingredients (Recipe Bundles)
**Say:**
1. "I need ingredients for pasta"
2. "Show my cart"

**Expected:** Adds penne pasta + pasta sauce automatically

**Other recipe phrases:**
- "I need ingredients for a peanut butter sandwich"
- "Get me ingredients for breakfast"
- "I need stuff for a cheese sandwich"

---

### Scenario 4: Update and Remove
**Say:**
1. "Add eggs to cart"
2. "Add milk"
3. "Update milk quantity to 3"
4. "Remove eggs"
5. "Show cart"
6. "Place order"

**Expected:** Milk quantity updated to 3, eggs removed, order placed

---

### Scenario 5: Browse Categories
**Say:**
1. "Search for snacks"
2. "Add chips"
3. "Search for beverages"
4. "Add orange juice"
5. "Place my order"

**Expected:** Multiple categories browsed, items added

---

## Catalog Categories

- **Groceries:** Bread, Milk, Eggs, Butter, Cheese, Rice, Flour, Sugar, Salt
- **Vegetables:** Tomatoes, Onions, Potatoes, Carrots, Cucumber
- **Snacks:** Chips, Biscuits, Cookies, Namkeen
- **Prepared Food:** Pizza, Sandwiches, Burger, Pasta
- **Beverages:** Water, Juice, Cola, Tea
- **Condiments:** Ketchup, Mayo, Peanut Butter, Jam, Pasta Sauce
- **Pasta:** Penne Pasta

## Recipe Mappings

- **"pasta"** → Penne Pasta + Pasta Sauce
- **"pasta for two"** → 2x Penne + 1x Sauce
- **"peanut butter sandwich"** → Bread + Peanut Butter
- **"cheese sandwich"** → Bread + Cheese + Butter
- **"breakfast"** → Eggs + Bread + Butter + Milk
- **"sandwich"** → Bread + Cheese + Tomato + Cucumber

## Run the Agent

```cmd
.\run_agent.bat dev
```

Then open http://localhost:3000

## Check Orders

After placing orders, check the saved files:

```cmd
dir shared-data\orders
```

View order JSON:

```cmd
type shared-data\orders\order_*.json
```
