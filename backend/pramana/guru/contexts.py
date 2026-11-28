"""Local contexts: the same concept taught through things a student in India already knows.

Each context gives, per problem kind, a question template (English and Hinglish) and a one-
line analogy used when explaining. Templates are filled from the problem's parameters, so the
numbers a student hears are always the ones the code computed the answer from.

Everything in this module is an ILLUSTRATIVE example and is labelled so in the interface;
textbook statements come only from `guru.grounding`.
"""
from __future__ import annotations

CONTEXTS = {
    "neutral": {"label": "Plain numbers", "words": []},
    "cricket": {"label": "Cricket", "words": ["cricket", "match", "over", "batsman", "batter", "run"]},
    "market": {"label": "Sabzi market", "words": ["market", "sabzi", "vegetable", "shop", "dukaan", "bazaar", "money", "rupee", "paisa"]},
    "farm": {"label": "Farm and fields", "words": ["farm", "field", "khet", "kheti", "land", "crop", "fertiliser", "acre"]},
    "kitchen": {"label": "Kitchen", "words": ["kitchen", "roti", "chapati", "food", "cooking", "milk", "doodh", "pizza", "cake"]},
}

# {kind: {context: (english, hinglish)}}; fields come from Problem.params plus derived values
TEMPLATES: dict[str, dict[str, tuple[str, str]]] = {
    "frac-add": {
        "neutral": ("What is {a}/{b} + {c}/{d}?", "{a}/{b} + {c}/{d} kitna hoga?"),
        "kitchen": ("Asha ate {a}/{b} of a roti in the morning and {c}/{d} of a roti in the evening. How much roti did she eat in all?",
                    "Asha ne subah {a}/{b} roti khayi aur shaam ko {c}/{d} roti. Kul kitni roti khayi?"),
        "farm": ("A farmer sows wheat on {a}/{b} of his field and rice on {c}/{d} of it. What fraction of the field is sown?",
                 "Kisan ne khet ke {a}/{b} hisse mein gehun aur {c}/{d} hisse mein chawal boya. Kul kitna hissa boya gaya?"),
        "market": ("You buy {a}/{b} kg of tomatoes and {c}/{d} kg of onions. How many kilograms is that together?",
                   "Aapne {a}/{b} kg tamatar aur {c}/{d} kg pyaaz kharida. Kul kitne kg hue?"),
        "cricket": ("A bowler bowled {a}/{b} of an over before rain and {c}/{d} of an over after it. What fraction of an over did he bowl?",
                    "Baarish se pehle bowler ne {a}/{b} over daala aur baad mein {c}/{d} over. Kul kitna over daala?"),
    },
    "frac-mul": {
        "neutral": ("What is {a}/{b} × {c}/{d}?", "{a}/{b} guna {c}/{d} kitna hoga?"),
        "kitchen": ("A jug holds {c}/{d} litre of milk. You pour out {a}/{b} of it. How many litres did you pour?",
                    "Jug mein {c}/{d} litre doodh hai. Aapne uska {a}/{b} hissa nikala. Kitne litre nikale?"),
        "farm": ("{c}/{d} of a field has crops, and {a}/{b} of that part is wheat. What fraction of the whole field is wheat?",
                 "Khet ke {c}/{d} hisse mein fasal hai, aur us hisse ka {a}/{b} gehun hai. Poore khet ka kitna hissa gehun hai?"),
        "market": ("A shopkeeper has {c}/{d} kg of sugar and sells {a}/{b} of it. How many kg did he sell?",
                   "Dukaandaar ke paas {c}/{d} kg cheeni hai, usne uska {a}/{b} hissa becha. Kitne kg beche?"),
    },
    "frac-div": {
        "neutral": ("What is {a}/{b} ÷ {c}/{d}?", "{a}/{b} ko {c}/{d} se bhaag dene par kya aayega?"),
        "kitchen": ("You have {a}/{b} litre of milk and each glass takes {c}/{d} litre. How many glasses can you fill?",
                    "Aapke paas {a}/{b} litre doodh hai aur ek glass mein {c}/{d} litre aata hai. Kitne glass bharenge?"),
        "farm": ("A rope {a}/{b} metre long is cut into pieces of {c}/{d} metre. How many pieces?",
                 "{a}/{b} metre ki rassi ko {c}/{d} metre ke tukdon mein kaata. Kitne tukde bane?"),
    },
    "frac-equiv": {
        "neutral": ("Fill in the blank: {a}/{b} = ?/{d}", "Khaali jagah bharo: {a}/{b} = ?/{d}"),
        "kitchen": ("A roti is cut into {b} equal pieces and you take {a}. If the same roti were cut into {d} pieces, how many would you take to have the same amount?",
                    "Roti ke {b} barabar tukde hain, aapne {a} liye. Agar wahi roti {d} tukdon mein kaati jaaye, to utni hi roti ke liye kitne tukde loge?"),
    },
    "frac-concept": {
        "neutral": ("A shape is divided into {b} equal parts and {a} are shaded. What fraction is shaded?",
                    "Ek aakaar ke {b} barabar hisse hain aur {a} rangeen hain. Kitna hissa rangeen hai?"),
        "kitchen": ("A pizza is cut into {b} equal slices and you eat {a}. What fraction of the pizza did you eat?",
                    "Pizza ke {b} barabar slice hain aur aapne {a} khaaye. Pizza ka kitna hissa khaaya?"),
        "cricket": ("An over has 6 balls. Rahul faced {a} of the {b} balls of an over. What fraction of the over did he face?",
                    "Ek over ke {b} balls mein se Rahul ne {a} khele. Over ka kitna hissa khela?"),
    },
    "pct": {
        "neutral": ("What is {p}% of {n}?", "{n} ka {p}% kitna hoga?"),
        "cricket": ("The team scored {n} runs and the captain made {p}% of them. How many runs did the captain score?",
                    "Team ne {n} run banaye aur captain ne unka {p}% banaya. Captain ne kitne run banaye?"),
        "market": ("A shirt costs ₹{n} and there is a {p}% discount. How many rupees is the discount?",
                   "Shirt ₹{n} ki hai aur {p}% discount hai. Discount kitne rupaye ka hai?"),
        "farm": ("A farmer has {n} mango trees and {p}% of them gave fruit this year. How many trees gave fruit?",
                 "Kisan ke paas {n} aam ke ped hain aur unme se {p}% ne is saal phal diye. Kitne pedon ne phal diye?"),
        "kitchen": ("A recipe needs {n} grams of flour and {p}% of it is for the topping. How many grams is that?",
                    "Recipe mein {n} gram aata lagta hai aur uska {p}% topping ke liye hai. Kitne gram?"),
    },
    "pct-change": {
        "neutral": ("Something bought for ₹{cost} is sold for ₹{sell}. What is the profit percent?",
                    "₹{cost} mein khareedi cheez ₹{sell} mein bechi. Munafa kitne pratishat hai?"),
        "market": ("A vegetable seller buys tomatoes for ₹{cost} and sells them for ₹{sell}. What is his profit percent?",
                   "Sabziwala tamatar ₹{cost} mein khareedta hai aur ₹{sell} mein bechta hai. Uska munafa kitne pratishat hai?"),
        "cricket": ("A batter scored {cost} runs last season and {sell} runs this season. By what percent did his runs increase?",
                    "Pichhle season {cost} run, is season {sell} run. Run kitne pratishat badhe?"),
    },
    "lin-eq": {
        "neutral": ("Solve for x: {a}x + {b} = {c}", "x nikalo: {a}x + {b} = {c}"),
        "market": ("You buy {a} kg of potatoes at ₹x per kg and pay ₹{b} for the bag. The total is ₹{c}. What is x?",
                   "Aapne {a} kg aloo ₹x prati kg ke hisaab se liye aur ₹{b} thaile ke diye. Kul ₹{c} hue. x kya hai?"),
        "cricket": ("A team scores x runs in each of {a} overs and gets {b} extras. The total is {c}. What is x?",
                    "Team har over mein x run banati hai, {a} over khele aur {b} extra mile. Kul {c} run. x kya hai?"),
    },
    "word": {
        "neutral": ("Think of a number, multiply it by {a} and add {b}. You get {c}. What was the number?",
                    "Ek number socho, use {a} se guna karo aur {b} jodo. {c} aata hai. Number kya tha?"),
        "market": ("Meena buys {a} notebooks at the same price and a pen for ₹{b}. She pays ₹{c} in all. What does one notebook cost?",
                   "Meena ne ek jaisi {a} copiyan aur ₹{b} ka pen kharida. Kul ₹{c} diye. Ek copy kitne ki hai?"),
        "farm": ("A farmer plants {a} equal rows of saplings and {b} extra saplings at the gate: {c} saplings in all. How many in each row?",
                 "Kisan ne {a} barabar kataron mein paudhe lagaye aur {b} paudhe gate par: kul {c}. Har katar mein kitne?"),
        "cricket": ("A batter hit the same number of runs in each of {a} overs and then {b} more off the last ball, {c} in all. How many runs per over?",
                    "Batter ne {a} overs mein har over barabar run banaye aur aakhri ball par {b} aur: kul {c}. Har over kitne run?"),
    },
    "arith": {
        "neutral": ("What is {a} × {b}?", "{a} guna {b} kitna hai?"),
        "market": ("Each mango costs ₹{b}. What do {a} mangoes cost?", "Ek aam ₹{b} ka hai. {a} aam kitne ke?"),
    },
}

# One-line analogies used when explaining a concept, per context.
ANALOGIES: dict[str, dict[str, tuple[str, str]]] = {
    "m-frac-add": {
        "kitchen": ("Think of rotis cut into pieces: you can only count pieces together when they are the same size.",
                    "Roti ke tukde socho: tukde tabhi gin sakte ho jab sab ek hi size ke hon."),
        "cricket": ("An over has 6 balls. Half an over is 3 balls and a third of an over is 2 balls, so together they are 5 balls: 5/6 of an over.",
                    "Ek over mein 6 ball. Aadha over = 3 ball, ek-tihaai over = 2 ball. Milakar 5 ball, yaani 5/6 over."),
        "neutral": ("Fractions can be added only when they count pieces of the same size, so we first make the denominators equal.",
                    "Fractions tabhi jud sakte hain jab tukde ek size ke hon, isliye pehle denominator barabar karte hain."),
    },
    "m-pct": {
        "cricket": ("Per cent means 'per hundred'. A strike rate of 150 means 150 runs per 100 balls.",
                    "Percent ka matlab 'har sau mein'. Strike rate 150 matlab har 100 ball par 150 run."),
        "market": ("A 10% discount means ₹10 off for every ₹100 of the price.", "10% discount matlab har ₹100 par ₹10 kam."),
        "neutral": ("p% of a number means p out of every 100 of it, so multiply by p and divide by 100.",
                    "Kisi number ka p% matlab har 100 mein se p, yaani p se guna karke 100 se bhaag."),
    },
    "m-lin-eq": {
        "market": ("An equation is a balanced weighing scale at the sabzi shop: whatever you remove from one pan, remove from the other.",
                   "Equation sabzi wale ka taraazu hai: ek palde se jo hatao, doosre se bhi hatao."),
        "neutral": ("An equation is a balance: do the same thing to both sides and it stays true.",
                    "Equation ek taraazu hai: dono taraf ek jaisa karo to barabar rehta hai."),
    },
    "m-frac-mul": {
        "kitchen": ("'Of' means multiply: half of a half-litre jug is a quarter litre.", "'Ka' matlab guna: aadhe litre ka aadha = paav litre."),
        "neutral": ("Multiplying by a fraction takes a part of a part, so the answer can be smaller than both.",
                    "Fraction se guna karna hisse ka hissa lena hai, isliye jawab chhota ho sakta hai."),
    },
    "m-frac-div": {
        "kitchen": ("Dividing 3/4 litre into 1/8-litre glasses asks: how many 1/8s fit in 3/4?",
                    "3/4 litre ko 1/8 litre ke glass mein baantna = 3/4 mein kitne 1/8 aate hain?"),
        "neutral": ("Dividing by a fraction asks how many of it fit, which is the same as multiplying by its reciprocal.",
                    "Fraction se bhaag = kitni baar fit hota hai = ulta karke guna."),
    },
    "m-pct-change": {
        "market": ("Profit percent is always worked out on what the seller PAID (the cost price), not on what he sells for.",
                   "Munafa pratishat hamesha khareed ki keemat (cost price) par nikalte hain."),
        "neutral": ("A percentage change is measured against the original amount.", "Pratishat badlaav hamesha shuruaati raashi se naapte hain."),
    },
    "m-word": {
        "neutral": ("Call the unknown x, turn each sentence of the story into part of the equation, then solve.",
                    "Anjaan ko x maano, kahani ke har vaakya ko equation mein badlo, phir hal karo."),
    },
}


def detect_context(text: str) -> str | None:
    """'Explain this using a cricket example' -> 'cricket'."""
    low = text.lower()
    for cid, c in CONTEXTS.items():
        if any(w in low for w in c["words"]):
            return cid
    return None


def template(kind: str, context: str, lang: str) -> tuple[str, str]:
    """(template, context actually used); falls back to neutral when a context has no template for this kind."""
    by_ctx = TEMPLATES[kind]
    used = context if context in by_ctx else "neutral"
    en, hi = by_ctx[used]
    return (hi if lang in ("hi", "hinglish") else en), used


def analogy(concept_id: str, context: str, lang: str) -> str | None:
    opts = ANALOGIES.get(concept_id, {})
    pair = opts.get(context) or opts.get("neutral")
    if not pair:
        return None
    return pair[1] if lang in ("hi", "hinglish") else pair[0]
