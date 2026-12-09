// Suggests tags for free-text food entries ("oat milk latte", "turkey burger and sweet potato fries").
// Deterministic keyword rules, on the device, no model. Suggestions are shown and can be edited.

import { FOODS } from './foods.js';

// For each tag: phrases removed before matching (things that look like the tag but are not), then keywords.
const RULES = {
  gluten: {
    unless: /\b(gluten[- ]free|gf)\b/,
    strip: [/\brice noodles?\b/g, /\bcorn tortillas?\b/g, /\brice cakes?\b/g, /\brice paper\b/g, /\btamari\b/g, /\broot beer\b/g],
    match:
      /\b(bread|toast|bagels?|buns?|pasta|spaghetti|macaroni|noodles?|pizza|wheat|flour|crackers?|croissants?|muffins?|cakes?|cupcakes?|cheesecakes?|cookies?|biscuits?|beer|barley|rye|couscous|seitan|pretzels?|pancakes?|waffles?|cereal|dumplings?|pastry|pastries|pie|donuts?|doughnuts?|brownies?|tortillas?|wraps?|pita|naan|ramen|udon|soy sauce|breaded|battered|sandwich(es)?|burgers?|cheeseburgers?)\b/,
  },
  dairy: {
    unless: /\b(dairy[- ]free|vegan)\b/,
    strip: [
      /\b(oat|almond|soy|coconut|rice|cashew|pea) milk\b/g,
      /\b(peanut|almond|cashew|sunflower|apple|nut) butter\b/g,
      /\bcream of tartar\b/g,
      /\bbutternut\b/g,
    ],
    match:
      /\b(milk|cheese|cheesy|cheddar|mozzarella|parmesan|feta|ricotta|brie|yogh?urt|butter|cream|creamy|ice cream|cheesecakes?|whey|kefir|ghee|queso|milkshake|cheeseburgers?)\b/,
    // coffee drinks count as dairy unless a plant milk was named
    drinks: /\b(latte|cappuccino|mocha|flat white)\b/,
    plantMilk: /\b(oat|almond|soy|coconut|rice|cashew|pea) milk\b/,
  },
  egg: { match: /\b(eggs?|omelett?e|frittata|quiche|mayo|mayonnaise|meringue)\b/ },
  soy: { match: /\b(soy|soya|tofu|edamame|tempeh|miso|tamari)\b/ },
  nightshade: {
    strip: [
      /\bsweet potato(es)? fries\b/g,
      /\bsweet potato(es)?\b/g,
      /\bblack pepper\b/g,
      /\b(tortilla|pita|corn|chocolate|banana|kale|veggie) chips\b/g,
    ],
    match:
      /\b(tomato(es)?|potato(es)?|fries|chips|crisps|hash browns?|ketchup|salsa|marinara|peppers?|chil(i|li|e)s?|jalape(n|ñ)os?|paprika|cayenne|eggplants?|aubergines?|goji|hot sauce|sriracha)\b/,
  },
  alcohol: {
    strip: [/\bginger ale\b/g, /\bnon[- ]alcoholic\b.*$/g, /\broot beer\b/g],
    match:
      /\b(beers?|wine|vodka|whiske?y|rum|gin|tequila|cocktails?|margaritas?|sake|hard cider|champagne|prosecco|hard seltzer|ale|lager|ipa|mimosa|sangria)\b/,
  },
  caffeine: {
    unless: /\bdecaf\b/,
    strip: [/\b(herbal|chamomile|peppermint|rooibos|ginger|fruit) tea\b/g],
    match:
      /\b(coffee|espresso|latte|cappuccino|americano|mocha|macchiato|cold brew|tea|matcha|chai|cola|energy drinks?|dark chocolate|yerba mate)\b/,
  },
  added_sugar: {
    unless: /\b(sugar[- ]free|zero sugar|unsweetened)\b/,
    strip: [/\bdiet (soda|cola)\b/g],
    match:
      /\b(candy|candies|chocolate|cookies?|cakes?|cupcakes?|cheesecakes?|brownies?|donuts?|doughnuts?|pastry|pastries|ice cream|soda|cola|syrup|honey|jam|jelly|frosting|sweetened|sugary|pie|muffins?|sweets|dessert|milkshake|lemonade|sweet tea|energy drinks?|granola)\b/,
  },
  ultra_processed: {
    match:
      /\b(chips|crisps|hot dogs?|nuggets|instant noodles|ramen|frozen pizza|candy|soda|cola|energy drinks?|protein bar|granola bar|fast food|pepperoni|salami|bologna|deli meat|lunch meat|cereal bar|frozen dinner)\b/,
  },
  processed_meat: {
    match:
      /\b(bacon|ham|sausages?|salami|pepperoni|hot dogs?|bologna|prosciutto|chorizo|deli meat|lunch meat|jerky|corned beef|pastrami|spam)\b/,
  },
  red_meat: {
    strip: [/\b(turkey|veggie|chicken|bean|black bean|salmon|impossible|plant[- ]based) burgers?\b/g],
    match:
      /\b(beef|steak|burgers?|hamburgers?|cheeseburgers?|pork|lamb|veal|venison|meatballs?|brisket|ribs)\b/,
  },
  fried: {
    match:
      /\b(fried|fries|deep[- ]fried|tempura|nuggets|chips|crisps|donuts?|doughnuts?|battered|onion rings|hash browns?)\b/,
  },
  fish: {
    match:
      /\b(fish|salmon|tuna|cod|tilapia|trout|sardines?|mackerel|anchov(y|ies)|halibut|shrimp|prawns?|crab|lobster|scallops?|clams?|mussels?|oysters?|sushi|sashimi|poke)\b/,
  },
  legumes: {
    strip: [/\b(green|jelly|coffee|vanilla|string) beans?\b/g],
    match: /\b(beans?|lentils?|chickpeas?|hummus|falafel|edamame|dal|dhal)\b/,
  },
  whole_grain: {
    strip: [/\boat milk\b/g, /\boat ?latte\b/g],
    match: /\b(whole[- ]wheat|whole[- ]grain|oats?|oatmeal|brown rice|quinoa|bulgur|farro|popcorn|buckwheat|millet)\b/,
  },
  fruit: {
    strip: [/\bfruit (snacks?|loops|punch)\b/g],
    match:
      /\b(apples?|bananas?|berries|strawberr(y|ies)|blueberr(y|ies)|raspberr(y|ies)|oranges?|grapes?|melons?|watermelon|pineapple|mangos?|mangoes|peach(es)?|pears?|plums?|cherr(y|ies)|kiwis?|fruit|grapefruit|clementines?|apricots?)\b/,
  },
  vegetable: {
    strip: [/\bcorn (tortillas?|chips|syrup|dogs?)\b/g],
    match:
      /\b(salad|lettuce|spinach|kale|broccoli|cauliflower|carrots?|celery|cucumbers?|zucchini|squash|green beans|asparagus|cabbage|brussels sprouts|peas|onions?|garlic|mushrooms?|beets?|sweet potato(es)?|vegetables?|veggies|greens|tomato(es)?|bell peppers?|eggplants?|corn)\b/,
  },
  nuts_seeds: {
    match:
      /\b(nuts?|almonds?|walnuts?|cashews?|pecans?|pistachios?|peanuts?|peanut butter|almond butter|seeds?|chia|flax|tahini|trail mix)\b/,
  },
};

/** Tags suggested for a free-text entry. Library matches are merged in. */
export function suggestTags(text) {
  const raw = ` ${String(text).toLowerCase()} `;
  const out = new Set();
  for (const [tag, rule] of Object.entries(RULES)) {
    if (rule.unless?.test(raw)) continue;
    let t = raw;
    for (const re of rule.strip ?? []) t = t.replace(re, ' ');
    if (rule.match.test(t)) out.add(tag);
    else if (rule.drinks?.test(t) && !rule.plantMilk.test(raw)) out.add(tag);
  }
  const lib = FOODS.find((f) => f.name.toLowerCase() === raw.trim());
  if (lib) for (const tg of lib.tags) out.add(tg);
  return [...out].sort();
}
