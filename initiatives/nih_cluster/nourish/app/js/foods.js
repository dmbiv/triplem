// Food tags and a starter food library. Tags are a logging convenience: every item's tags are shown to the
// person and can be changed, so the library never has the last word on what someone ate.

export const TAGS = {
  // Possible triggers people commonly ask about
  gluten: { label: 'Gluten', group: 'exposure' },
  dairy: { label: 'Dairy', group: 'exposure' },
  egg: { label: 'Egg', group: 'exposure' },
  soy: { label: 'Soy', group: 'exposure' },
  nightshade: { label: 'Nightshades', group: 'exposure' },
  alcohol: { label: 'Alcohol', group: 'exposure' },
  caffeine: { label: 'Caffeine', group: 'exposure' },
  added_sugar: { label: 'Added sugar', group: 'exposure' },
  ultra_processed: { label: 'Ultra-processed', group: 'exposure' },
  processed_meat: { label: 'Processed meat', group: 'exposure' },
  red_meat: { label: 'Red meat', group: 'exposure' },
  fried: { label: 'Fried', group: 'exposure' },
  // Food groups for the nutrition snapshot
  fruit: { label: 'Fruit', group: 'nutrition' },
  vegetable: { label: 'Vegetables', group: 'nutrition' },
  whole_grain: { label: 'Whole grains', group: 'nutrition' },
  legumes: { label: 'Beans & lentils', group: 'nutrition' },
  fish: { label: 'Fish & seafood', group: 'nutrition' },
  nuts_seeds: { label: 'Nuts & seeds', group: 'nutrition' },
};

export const TAG_IDS = Object.keys(TAGS);

export function tagLabel(id) {
  return TAGS[id]?.label ?? id;
}

// [name, tags, note?]
const RAW = [
  // Breakfast
  ['Oatmeal', 'whole_grain', 'Oats are naturally gluten-free but are often cross-contaminated with wheat.'],
  ['Granola', 'whole_grain added_sugar'],
  ['Sweetened breakfast cereal', 'added_sugar ultra_processed'],
  ['Whole-wheat toast', 'gluten whole_grain'],
  ['White toast', 'gluten'],
  ['Gluten-free bread', ''],
  ['Bagel', 'gluten'],
  ['Croissant', 'gluten dairy'],
  ['Pancakes', 'gluten dairy egg'],
  ['Waffles', 'gluten dairy egg'],
  ['Muffin', 'gluten dairy egg added_sugar'],
  ['Eggs', 'egg'],
  ['Omelet with cheese', 'egg dairy'],
  ['Bacon', 'processed_meat'],
  ['Breakfast sausage', 'processed_meat'],
  ['Yogurt, plain', 'dairy'],
  ['Yogurt, flavored', 'dairy added_sugar'],
  ['Greek yogurt', 'dairy'],
  ['Cottage cheese', 'dairy'],
  ['Peanut butter', 'nuts_seeds'],
  // Fruit
  ['Banana', 'fruit'],
  ['Apple', 'fruit'],
  ['Berries', 'fruit'],
  ['Orange', 'fruit'],
  ['Grapes', 'fruit'],
  ['Melon', 'fruit'],
  ['Orange juice (100%)', 'fruit'],
  ['Smoothie (fruit)', 'fruit'],
  ['Avocado', ''],
  // Drinks
  ['Coffee', 'caffeine'],
  ['Coffee with milk', 'caffeine dairy'],
  ['Latte', 'caffeine dairy'],
  ['Black tea', 'caffeine'],
  ['Green tea', 'caffeine'],
  ['Herbal tea', ''],
  ['Cola', 'caffeine added_sugar ultra_processed'],
  ['Diet cola', 'caffeine ultra_processed'],
  ['Soda (non-cola)', 'added_sugar ultra_processed'],
  ['Energy drink', 'caffeine added_sugar ultra_processed'],
  ['Sports drink', 'added_sugar ultra_processed'],
  ['Milk', 'dairy'],
  ['Oat milk', ''],
  ['Soy milk', 'soy'],
  ['Almond milk', ''],
  ['Beer', 'alcohol gluten'],
  ['Wine', 'alcohol'],
  ['Spirits or cocktail', 'alcohol'],
  // Mains
  ['Sandwich on wheat bread', 'gluten'],
  ['Turkey sandwich (deli meat)', 'gluten processed_meat'],
  ['Ham and cheese sandwich', 'gluten processed_meat dairy'],
  ['Grilled cheese', 'gluten dairy'],
  ['Peanut butter and jelly sandwich', 'gluten nuts_seeds added_sugar'],
  ['Hamburger', 'gluten red_meat'],
  ['Cheeseburger', 'gluten red_meat dairy'],
  ['Hot dog', 'gluten processed_meat ultra_processed'],
  ['Pizza', 'gluten dairy nightshade'],
  ['Frozen pizza', 'gluten dairy nightshade ultra_processed'],
  ['Pasta with tomato sauce', 'gluten nightshade'],
  ['Pasta with cream sauce', 'gluten dairy'],
  ['Mac and cheese', 'gluten dairy'],
  ['Instant noodles', 'gluten ultra_processed'],
  ['Chicken noodle soup', 'gluten'],
  ['White rice', ''],
  ['Brown rice', 'whole_grain'],
  ['Quinoa', 'whole_grain'],
  ['Flour tortilla', 'gluten'],
  ['Corn tortilla', ''],
  ['Beef tacos', 'red_meat'],
  ['Bean and cheese burrito', 'gluten legumes dairy'],
  ['Chicken, grilled or baked', ''],
  ['Fried chicken', 'fried gluten'],
  ['Chicken nuggets', 'fried gluten ultra_processed'],
  ['Steak', 'red_meat'],
  ['Ground beef', 'red_meat'],
  ['Pork chop', 'red_meat'],
  ['Salmon', 'fish'],
  ['Tuna', 'fish'],
  ['Shrimp', 'fish'],
  ['White fish (cod, tilapia)', 'fish'],
  ['Fish sticks', 'fish fried gluten ultra_processed'],
  ['Sushi', 'fish'],
  ['Soy sauce', 'soy gluten', 'Most soy sauce is brewed with wheat; tamari is often wheat-free.'],
  ['Tofu', 'soy'],
  ['Edamame', 'soy legumes'],
  ['Black beans', 'legumes'],
  ['Lentils', 'legumes'],
  ['Hummus', 'legumes'],
  ['Chili with beans and beef', 'legumes red_meat nightshade'],
  ['Stir-fry with soy sauce', 'soy gluten vegetable'],
  // Vegetables
  ['Green salad', 'vegetable'],
  ['Caesar salad', 'vegetable dairy gluten'],
  ['Broccoli', 'vegetable'],
  ['Spinach', 'vegetable'],
  ['Kale', 'vegetable'],
  ['Carrots', 'vegetable'],
  ['Green beans', 'vegetable'],
  ['Zucchini', 'vegetable'],
  ['Cauliflower', 'vegetable'],
  ['Mushrooms', 'vegetable'],
  ['Sweet potato', 'vegetable'],
  ['Corn', 'vegetable'],
  ['Peas', 'vegetable'],
  ['Tomato', 'vegetable nightshade'],
  ['Potato, baked or boiled', 'vegetable nightshade'],
  ['Bell pepper', 'vegetable nightshade'],
  ['Eggplant', 'vegetable nightshade'],
  ['Salsa', 'vegetable nightshade'],
  ['French fries', 'nightshade fried'],
  // Snacks and desserts
  ['Potato chips', 'nightshade fried ultra_processed'],
  ['Tortilla chips', 'fried'],
  ['Crackers', 'gluten'],
  ['Pretzels', 'gluten'],
  ['Popcorn', 'whole_grain'],
  ['Nuts (almonds, walnuts)', 'nuts_seeds'],
  ['Seeds (chia, flax, sunflower)', 'nuts_seeds'],
  ['Trail mix', 'nuts_seeds added_sugar'],
  ['Cheese', 'dairy'],
  ['Ice cream', 'dairy added_sugar'],
  ['Milk chocolate', 'dairy added_sugar'],
  ['Dark chocolate', 'added_sugar caffeine'],
  ['Cookies', 'gluten added_sugar'],
  ['Cake', 'gluten dairy egg added_sugar'],
  ['Donut', 'gluten fried added_sugar'],
  ['Candy', 'added_sugar ultra_processed'],
  ['Granola bar', 'added_sugar ultra_processed'],
  ['Protein bar', 'ultra_processed'],
  ['Ketchup', 'nightshade added_sugar'],
  ['Mayonnaise', 'egg'],
  ['Butter', 'dairy'],
];

function slug(name) {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '');
}

export const FOODS = RAW.map(([name, tags, note]) => ({
  id: `lib:${slug(name)}`,
  name,
  tags: tags ? tags.split(' ') : [],
  ...(note ? { note } : {}),
}));

/** Library and custom foods matching a query, best matches first. */
export function searchFoods(query, custom = [], limit = 8) {
  const q = query.trim().toLowerCase();
  if (!q) return [];
  const all = [...custom, ...FOODS];
  const scored = [];
  for (const f of all) {
    const n = f.name.toLowerCase();
    let score = -1;
    if (n === q) score = 0;
    else if (n.startsWith(q)) score = 1;
    else if (n.split(/[^a-z0-9]+/).some((w) => w.startsWith(q))) score = 2;
    else if (n.includes(q)) score = 3;
    if (score >= 0) scored.push([score, n.length, f]);
  }
  scored.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  return scored.slice(0, limit).map((s) => s[2]);
}
