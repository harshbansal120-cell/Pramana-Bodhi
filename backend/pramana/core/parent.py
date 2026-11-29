"""Parent engagement and the home learning bridge.

"Mera bachcha is hafte kya seekha?" -> what the child learned this week, what they are doing well, where they need
support, and what to practise at home, in the parent's language. Home activities need no device: a roti, coins, the
local shop, a cricket score.
"""
from __future__ import annotations

import time

from ..db import DB
from ..guru import curriculum, memory
from ..service import load_model, today

HOME = {
    "m-frac-concept": ("Cut a roti into 4 equal pieces and ask: if you eat 1, what part did you eat? What part is left?",
                       "Roti ke 4 barabar tukde kijiye aur poochhiye: 1 khaya to kitna hissa khaya? Kitna bacha?"),
    "m-frac-equiv": ("Fold a paper in half, then in half again: is 1 of the 2 halves the same as 2 of the 4 parts?",
                     "Kaagaz ko aadha mod kar phir aadha modiye: kya 2 mein se 1 hissa, 4 mein se 2 hisson ke barabar hai?"),
    "m-frac-add": ("Use half a roti and a quarter roti: how much is that together? (Cut both into quarters first.)",
                   "Aadhi roti aur chauthai roti: milakar kitni hui? (Pehle dono ko chauthai tukdon mein kaatiye.)"),
    "m-frac-mul": ("Pour half a glass of water, then drink half of it: how much of a full glass did you drink?",
                   "Aadha glass paani bhariye, phir uska aadha piyiye: poore glass ka kitna piya?"),
    "m-frac-div": ("How many quarter-cups of rice fit into 2 cups? Fill and count together.",
                   "2 cup chawal mein kitne chauthai-cup aayenge? Saath mein bhar kar giniye."),
    "m-pct": ("At the shop: a ₹200 item has 10% off. How many rupees is that? (10 for every 100.)",
              "Dukaan par: ₹200 ki cheez par 10% chhoot. Kitne rupaye? (Har 100 par 10.)"),
    "m-pct-change": ("If sugar was ₹40 a kg and is now ₹50, by what percent did it go up? Compare the change with the old price.",
                     "Cheeni ₹40 kilo thi, ab ₹50 hai: kitne pratishat badhi? Badlaav ko purani keemat se milaiye."),
    "m-lin-eq": ("Hide some coins in your hand: 'I have 3 more than x, and 10 in all. What is x?'",
                 "Mutthi mein sikke chhupaiye: 'x se 3 zyada hain, kul 10. x kya hai?'"),
    "m-word": ("Make a shopping story together: 3 pencils and a ₹5 eraser cost ₹20. What does one pencil cost?",
               "Saath mein dukaan ki kahani banaiye: 3 pencil aur ₹5 ka rubber, kul ₹20. Ek pencil kitne ki?"),
    "m-arith": ("Count the cost of 3 items at the local shop together.", "Dukaan par 3 cheezon ki keemat saath mein jodiye."),
}


def home_activities(concepts: list[str], lang: str = "en") -> list[dict]:
    i = 1 if lang != "en" else 0
    return [{"concept": curriculum.BY_ID[c]["name"], "activity": HOME[c][i]} for c in concepts if c in HOME]


def weekly(db: DB, student_id: str, lang: str = "en") -> dict:
    s = db.one("SELECT name FROM students WHERE id=?", (student_id,))
    if not s:
        raise KeyError(student_id)
    name = s["name"].replace(" (demo)", "").split()[0]
    hi = lang != "en"
    week = time.time() - 7 * 86400
    g = curriculum.graph()
    model = load_model(db, student_id, g)
    t = today()
    seen = [r["concept_id"] for r in db.q("SELECT DISTINCT concept_id FROM guru_attempts WHERE student_id=? AND ts>=?", (student_id, week))]
    learned = [c for c in seen if c in curriculum.BY_ID]
    good = [c for c in learned if model.p_now(c, t) >= 0.75]
    support = [c for c in learned if model.p_now(c, t) < 0.5]
    open_m = [p for p in memory.profile(db, student_id) if p["status"] == "confirmed"]
    acts = home_activities((support or learned or ["m-frac-concept"])[:2], lang)
    nm = lambda cs: ", ".join(curriculum.BY_ID[c]["name"].lower() for c in cs)   # noqa: E731
    if hi:
        say = (f"Is hafte {name} ne {nm(learned)} par kaam kiya. " if learned else f"Is hafte {name} ne abhi kuch practice nahi kiya. ") + \
              (f"{nm(good)} achha chal raha hai. " if good else "") + (f"{nm(support)} mein madad chahiye. " if support else "") + \
              (f"Ghar par: {acts[0]['activity']}" if acts else "")
    else:
        say = (f"This week {name} worked on {nm(learned)}. " if learned else f"{name} has not practised this week yet. ") + \
              (f"Doing well in {nm(good)}. " if good else "") + (f"Needs support with {nm(support)}. " if support else "") + \
              (f"At home: {acts[0]['activity']}" if acts else "")
    return {"learned": [curriculum.BY_ID[c]["name"] for c in learned], "doing_well": [curriculum.BY_ID[c]["name"] for c in good],
            "needs_support": [curriculum.BY_ID[c]["name"] for c in support] + [p["concept"] for p in open_m if p["concept_id"] not in support][:2],
            "home_activities": acts, "say": say.strip()}
