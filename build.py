import json,re,csv,sys,collections
# usage: python build.py [folder_with_rows.json] [output_folder]   (defaults: current folder)
W=sys.argv[1] if len(sys.argv)>1 else '.'
OUT=sys.argv[2] if len(sys.argv)>2 else '.'
with open(W+'/rows.json',encoding='utf-8') as f: rows=json.load(f)
CATS={
 'rice_grain':r'\b(rice|palay|grain|corn|maize|millet|oats?|wheat|flour|cereal|porridge|gruel)\b',
 'fish_seafood':r'\b(fish|shrimps?|crabs?|clams?|oysters?|squid|eel|mussels?|prawns?|shellfish|sardines?|anchov\w+|mollusk|seaweed|lobster|snails?|sea food)\b',
 'meat_poultry':r'\b(meat|pork|beef|chicken|carabao meat|fowl|egg|eggs|intestines|tripe|blood stew|liver|sausage|bacon|ham|goat|duck)\b',
 'vegetable':r'\b(vegetables?|squash|eggplant|tomato(es)?|onions?|garlic|ginger|beans?|peas|cabbage|lettuce|radish|okra|gourd|cucumber|spinach|mustard|sweet potato|potato(es)?|taro|yam|cassava|camote|string bean|pepper|chili|chilli|bamboo shoots?|edible leaves|greens)\b',
 'fruit':r'\b(fruits?|banana|mango(es)?|papaya|pineapple|jackfruit|guava|orange|lemon|lime|citrus|melon|watermelon|coconut|tamarind|avocado|grapes?|pomelo|berry|berries|durian|apple|calamansi|sugar cane|sugarcane|nuts?|peanuts?)\b',
 'cooking_method':r'\b(to cook|cook(ed|ing)?|to boil|boil(ed)?|to fry|fry|fried|to roast|roast(ed)?|to broil|broil(ed)?|to grill|to steam|to bake|baked|to stew|stew|to saute|to simmer|to pickle|to season|to marinate|to ferment|fermented|to peel|to chop|to slice|to grate|to pound rice|to husk)\b',
 'dish_prepared':r'\b(dish|viand|soup|broth|stew|salad|sauce|gravy|dessert|cake|rice cake|candy|sweets?|pudding|snack|delicacy|bread|noodles?|pancake|dumplings?|fritters?|pastry|jam|jelly|sandwich|biscuit|cookies?|ice cream|food|meal|breakfast|lunch|dinner|supper)\b',
 'beverage':r'\b(drink|beverage|coffee|tea|wine|beer|liquor|juice|milk|cocoa|chocolate|alcohol|soda|vinegar|sugar cane wine|basi|to quench thirst)\b',
 'seasoning_condiment':r'\b(salt|salty|spice|spices|seasoning|condiment|vinegar|sugar|syrup|honey|soy|fish sauce|bagoong|oil|lard|pepper|flavor(ing)?|sweet|sour|bitter|savory|spicy|taste|tasty)\b',
 'utensil_kitchen':r'\b(pot|pan|ladle|spoon|fork|plates?|bowl|cups?|glass(es)?|dishes|kettle|stove|kitchen|cooking vessel|jar|jug|bottle|mortar|pestle|strainer|grater|tray|basket for rice|skillet|wok|oven|frying|saucer|chopsticks?|cauldron|earthen)\b',
 'eating_drinking_act':r'\b(to eat|eat(ing|en)?|to drink|to chew|to swallow|to taste|to devour|to nibble|to sip|to gulp|hungry|hunger|thirst(y)?|appetite|to dine|to feast|to digest|full from eating|satiated)\b',
}
STRONG={'rice_grain','fish_seafood','meat_poultry','vegetable','fruit','dish_prepared','beverage','cooking_method','utensil_kitchen','eating_drinking_act'}
WEAK={'seasoning_condiment'}
# words that make a match unreliable
NEG=r'\b(transplant|seedlings?|stalk|straw|smell(ing)?|slimy|vapor|exhalation|dizzy|rotten|leaves? (of|used)|flowers?|midrib|to hit|to strike|pepper tree|water (buffalo)|fish\s?hook|fishing|fish trap|fishnet|fish net|to catch fish|boat|plant(s)? that|tree|shrub|vine|hair|skin|insect|bird|beetle|worm|moth|ant|lizard|snake|bee|wasp|fly|bug|fleas?|lice|louse|mosquito)\b'
def classify(r):
    d=(r['definition'] or '').lower()
    # primary gloss text only (first 3 senses), strip parentheticals for matching
    glosses=' | '.join(d.split(' | ')[:4])
    g=re.sub(r'\([^)]*\)','',glosses)
    hits=[]
    for c,p in CATS.items():
        if re.search(p,g): hits.append(c)
    return hits,g
SKIP_POS_REFS=lambda r: bool(re.match(r'^(see|var\.|pl\.)',r['raw_entry'])) and not r['pos']
out=[];food=[]
for r in rows:
    raw=r['raw_entry']
    m=re.match(r'^\[pl\.\s*([^\]]+)\]\s*,?\s*(.*)$',raw)
    plural=''
    if m:
        plural=m.group(1).strip();
        r['definition']=re.sub(r'^\[pl\.\s*[^\]]+\]\s*,?\s*','',raw)
        r['examples']=''
    pl2=re.findall(r'\[pl\.\s*([^\]]+)\]',raw)
    plural=plural or ('; '.join(pl2) if pl2 else '')
    if re.match(r'^see under',raw): etype='cross_reference'
    elif re.match(r'^(var\.|pl\.)',raw): etype='variant_form'
    elif r['headword'].endswith('-') or r['headword'].startswith('-'): etype='affix'
    else: etype='main'
    hits,g=classify(r)
    neg=bool(re.search(NEG,g))
    strong=[h for h in hits if h in STRONG]
    # require: at least one strong hit, not a pure negative-context hit
    isfood = bool(strong) and etype in ('main','variant_form')
    if isfood and neg and len(strong)<=2: isfood=False
    cats=strong if isfood else []
    conf=''
    if isfood:
        hi=re.search(r'\b(edible|eaten|to eat|to drink|to cook|dish|food|soup|viand|rice cake|noodles?|vegetable|fruit|breakfast|beverage|delicacy|sweet|stew|fish|meat|banana|ginger|squash|coconut|wine|basi)\b',g) and len(cats)<=3
        conf='high' if hi else 'medium'
    row=dict(entry_id=r['entry_id'],headword=r['headword'],homonym_no=r['homonym_no'],entry_type=etype,
        origin_language=r['origin_language'],pronunciation=r['pronunciation'],pos=r['pos'],
        affixes=r['affixes'],definition=r['definition'],sense_count=r['sense_count'],
        examples=r['examples'],plural_form=plural,synonyms=r['synonyms'],antonyms=r['antonyms'],
        variants=r['variants'],see_also=r['see_also'],page=r['page'],
        is_food_related='yes' if isfood else 'no',food_category='; '.join(cats),food_confidence=conf,raw_entry=raw)
    out.append(row)
    if isfood: food.append(row)
cols=list(out[0].keys())
def w(path,rows_,header_note):
    with open(path,'w',encoding='utf-8-sig',newline='') as f:
        cw=csv.DictWriter(f,fieldnames=cols,quoting=csv.QUOTE_MINIMAL); cw.writeheader(); cw.writerows(rows_)
w(OUT+'/ilokano_dictionary_full.csv',out,'')
w(OUT+'/ilokano_dictionary_food.csv',food,'')
print(len(out),len(food)); print(collections.Counter(c for r in food for c in r['food_category'].split('; ')))
with open(W+'/food.json','w',encoding='utf-8') as f: json.dump(food,f,ensure_ascii=False)