"""The misconception library.

Each misconception is a *buggy rule*: a function from a problem's parameters to the answer a
student who holds that rule would give. Because the rule is executable, a diagnosis is a
mechanical comparison, not a model's opinion, and the engine can construct a follow-up item
on which the buggy rule and the correct rule disagree.

Categories follow the product brief: incorrect rule, conceptual misunderstanding, operation
confusion and application error.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as F
from math import lcm
from typing import Callable

Params = dict


@dataclass(frozen=True)
class Misconception:
    id: str
    concept: str
    kind: str                         # problem kind it applies to
    category: str
    name: str
    belief: str                       # what the student believes, in the student's terms
    bug: Callable[[Params], F | None]
    remedy_en: str                    # format fields: problem params + derived values (see `derived`)
    remedy_hi: str
    conflict: Callable[[Params], dict]   # cognitive-conflict question: {"en", "hi", "answer", "after_en", "after_hi"}
    activity: str                     # suggested remedial classroom activity for the teacher


def _safe(fn):
    def run(p):
        try:
            v = fn(p)
            return None if v is None else F(v)
        except (ZeroDivisionError, TypeError, ValueError):
            return None
    return run


def derived(kind: str, p: Params) -> dict:
    """Extra fields for remedy templates: common denominators, scaled numerators, per-hundred steps."""
    d = dict(p)
    if kind in ("frac-add",):
        L = lcm(p["b"], p["d"])
        d.update(L=L, a2=p["a"] * L // p["b"], c2=p["c"] * L // p["d"], s=p["a"] * L // p["b"] + p["c"] * L // p["d"])
        d["ans"] = _fmt(F(d["s"], L))
    if kind == "frac-mul":
        d.update(num=p["a"] * p["c"], den=p["b"] * p["d"], ans=_fmt(F(p["a"] * p["c"], p["b"] * p["d"])))
    if kind == "frac-div":
        d.update(num=p["a"] * p["d"], den=p["b"] * p["c"], ans=_fmt(F(p["a"] * p["d"], p["b"] * p["c"])))
    if kind == "pct":
        d.update(hundreds=_fmt(F(p["n"], 100)), ans=_fmt(F(p["n"] * p["p"], 100)))
        parts = {50: 2, 25: 4, 20: 5, 10: 10}.get(p["p"])
        d["parts"] = parts
    if kind == "pct-change":
        d.update(profit=p["sell"] - p["cost"], ans=_fmt(F(p["sell"] - p["cost"], p["cost"]) * 100))
    if kind in ("lin-eq", "word"):
        d.update(rhs=p["c"] - p["b"], ans=_fmt(F(p["c"] - p["b"], p["a"])))
    if kind == "frac-equiv":
        d.update(k=p["d"] // p["b"], ans=p["a"] * p["d"] // p["b"])
    return d


def _fmt(v: F) -> str:
    return str(v.numerator) if v.denominator == 1 else f"{v.numerator}/{v.denominator}"


def _conflict_add(p):
    return {"en": "Let's test that rule on something we can picture. If you eat half a roti and then another half, "
                  "your rule gives 1/2 + 1/2 = 2/4, which is still half a roti. Did you eat half a roti, or one whole roti?",
            "hi": "Chalo is rule ko ek aasaan cheez par aazmaate hain. Aadhi roti aur phir aadhi roti khayi, to rule se "
                  "1/2 + 1/2 = 2/4 aata hai, yaani phir bhi aadhi. Aapne aadhi roti khayi ya poori ek roti?",
            "answer": F(1),
            "after_en": "It is one whole roti. So adding the bottom numbers cannot be right: it changes the size of the pieces.",
            "after_hi": "Poori ek roti. To neeche ke number jodna sahi nahi ho sakta: isse tukdon ka size badal jaata hai."}


def _conflict_pct(p):
    n, pc = p["n"], p["p"]
    parts = {50: 2, 25: 4, 20: 5, 10: 10}.get(pc)
    if parts:
        return {"en": f"Tell me, if I gave you {n} rupees and asked for {pc}% of it, that is the same as cutting the "
                      f"{n} rupees into {parts} equal parts and taking one. How much is one part?",
                "hi": f"Batao, agar main aapko {n} rupaye doon aur uska {pc}% maangu, to yeh {n} rupaye ko {parts} barabar "
                      f"hisson mein baant kar ek hissa lena hai. Ek hissa kitna hoga?",
                "answer": F(n, parts),
                "after_en": f"So {pc}% of {n} is {_fmt(F(n, parts))}. Per cent means 'out of every hundred', so we "
                            f"multiply by {pc} and divide by 100, not divide {pc} by {n}.",
                "after_hi": f"To {n} ka {pc}% = {_fmt(F(n, parts))}. Percent matlab 'har sau mein', isliye {pc} se guna "
                            f"karke 100 se bhaag dete hain, {pc} ko {n} se bhaag nahi."}
    return {"en": f"{pc}% means {pc} out of every 100. In {n} there are {_fmt(F(n, 100))} hundreds. If you take {pc} from "
                  f"each hundred, how much do you take in all?",
            "hi": f"{pc}% matlab har 100 mein se {pc}. {n} mein {_fmt(F(n, 100))} sau hain. Har sau se {pc} lo, to kul kitna hua?",
            "answer": F(n * pc, 100),
            "after_en": f"So {pc}% of {n} is {_fmt(F(n * pc, 100))}.", "after_hi": f"To {n} ka {pc}% = {_fmt(F(n * pc, 100))}."}


def _conflict_eq(p):
    a, b, c = p["a"], p["b"], p["c"]
    return {"en": f"Let's check with the balance. If x were your number, would {a} times x plus {b} really give {c}? "
                  f"Start simpler: {a}x + {b} = {c}. Take {b} away from both sides. What is left on the right side?",
            "hi": f"Taraazu se check karte hain. {a}x + {b} = {c}. Dono taraf se {b} hatao. Right side par kitna bacha?",
            "answer": F(c - b),
            "after_en": f"We are left with {a}x = {c - b}. Taking {b} away from one side means taking it away from the other too, "
                        f"which is why +{b} becomes -{b} when it 'moves'.",
            "after_hi": f"Bacha {a}x = {c - b}. Ek taraf se {b} hataya to doosri taraf se bhi, isiliye +{b} 'paar' jaakar -{b} banta hai."}


def _conflict_eq_divide(p):
    a, b, c = p["a"], p["b"], p["c"]
    return {"en": f"We have {a}x = {c - b}. {a} groups of x make {c - b}. How big is one group?",
            "hi": f"{a}x = {c - b}. x ke {a} barabar group milkar {c - b} bante hain. Ek group kitna?",
            "answer": F(c - b, a),
            "after_en": f"One group is {_fmt(F(c - b, a))}. When x is multiplied by {a}, we undo it by dividing both sides by {a}.",
            "after_hi": f"Ek group = {_fmt(F(c - b, a))}. x ko {a} se guna kiya gaya hai, isliye dono taraf {a} se bhaag dete hain."}


def _conflict_mul(p):
    return {"en": "Half of a half: if you have half a roti and eat half of it, how much of a whole roti did you eat? Say it as a fraction.",
            "hi": "Aadhe ka aadha: aapke paas aadhi roti hai aur aap uska aadha khaate ho. Poori roti ka kitna hissa khaaya? Fraction mein batao.",
            "answer": F(1, 4),
            "after_en": "One quarter. 1/2 × 1/2 = (1×1)/(2×2) = 1/4: tops multiply and bottoms multiply.",
            "after_hi": "Ek chauthai. 1/2 × 1/2 = (1×1)/(2×2) = 1/4: upar wale aapas mein guna, neeche wale aapas mein guna."}


def _conflict_div(p):
    return {"en": "How many half-litre glasses can you fill from 2 litres of milk?",
            "hi": "2 litre doodh se aadhe-aadhe litre ke kitne glass bharoge?",
            "answer": F(4),
            "after_en": "Four. 2 ÷ 1/2 = 2 × 2/1 = 4. Dividing by a fraction means multiplying by the second fraction turned upside down.",
            "after_hi": "Chaar. 2 ÷ 1/2 = 2 × 2/1 = 4. Fraction se bhaag dene ka matlab doosre fraction ko ulta karke guna."}


def _conflict_profit(p):
    return {"en": f"The seller paid ₹{p['cost']}. He earned ₹{p['sell'] - p['cost']} more than he paid. Out of what he PAID, "
                  f"what fraction is the profit?",
            "hi": f"Sabziwale ne ₹{p['cost']} diye. Usne ₹{p['sell'] - p['cost']} zyada kamaaye. Jo usne DIYA, uska kitna hissa munafa hai?",
            "answer": F(p["sell"] - p["cost"], p["cost"]),
            "after_en": "Profit is compared with the cost price, then multiplied by 100 to make it a percentage.",
            "after_hi": "Munafa cost price se compare karte hain, phir 100 se guna karke pratishat banate hain."}


def _conflict_equiv(p):
    return {"en": "Is 1/2 the same amount as 2/3? With your rule, adding 1 to top and bottom of 1/2 gives 2/3. Picture half a roti and two-thirds of a roti: are they the same, yes or no?",
            "hi": "Kya 1/2 aur 2/3 barabar hain? Aapke rule se 1/2 ke upar-neeche 1 jodo to 2/3 aata hai. Aadhi roti aur do-tihaai roti: barabar hain? haan ya nahi?",
            "answer": F(0),
            "after_en": "No, they are not. To keep the amount the same we multiply top and bottom by the same number; adding changes the amount.",
            "after_hi": "Nahi. Amount wahi rakhne ke liye upar-neeche ek hi number se GUNA karte hain; jodne se amount badal jaata hai."}


LIBRARY: list[Misconception] = [
    # ---------------------------------------------------------------- fraction addition
    Misconception(
        "add-across", "m-frac-add", "frac-add", "Incorrect rule",
        "Adds numerators and adds denominators",
        "a/b + c/d = (a+c)/(b+d)",
        _safe(lambda p: F(p["a"] + p["c"], p["b"] + p["d"])),
        "Adding the bottom numbers changes the size of the pieces. {a}/{b} is {a} pieces of size 1/{b}. Pieces can be counted "
        "together only when they are the same size, so first write both with denominator {L}: {a}/{b} = {a2}/{L} and "
        "{c}/{d} = {c2}/{L}. Now count the pieces: {a2} + {c2} = {s}. The answer is {s}/{L}, which is {ans}.",
        "Neeche ke number jodne se tukdon ka size badal jaata hai. {a}/{b} matlab 1/{b} size ke {a} tukde. Tukde tabhi gin sakte "
        "hain jab ek size ke hon, isliye dono ko {L} denominator mein likho: {a}/{b} = {a2}/{L} aur {c}/{d} = {c2}/{L}. Ab tukde "
        "gino: {a2} + {c2} = {s}. Jawab {s}/{L}, yaani {ans}.",
        _conflict_add,
        "Fraction strips or paper-folding: fold one strip into halves and one into thirds, try to lay them end to end, then "
        "refold both into sixths."),
    Misconception(
        "add-keep-den", "m-frac-add", "frac-add", "Incorrect rule",
        "Adds numerators but keeps one denominator unchanged",
        "a/b + c/d = (a+c)/b, without making the pieces the same size",
        _safe(lambda p: F(p["a"] + p["c"], max(p["b"], p["d"])) if p["b"] != p["d"] else None),
        "You added the tops, which is right only when the pieces are the same size. Here they are not: 1/{b} and 1/{d} are "
        "different sizes. Change both to {L}ths: {a2}/{L} + {c2}/{L} = {s}/{L} = {ans}.",
        "Upar ke number jodna tabhi sahi hai jab tukde ek size ke hon. Yahan 1/{b} aur 1/{d} alag size hain. Dono ko {L} mein "
        "badlo: {a2}/{L} + {c2}/{L} = {s}/{L} = {ans}.",
        _conflict_add,
        "Coins activity: add 1 one-rupee coin and 1 fifty-paise coin; can you say '2 rupees'? Convert both to paise first."),
    Misconception(
        "add-den-multiply-only", "m-frac-add", "frac-add", "Application error",
        "Finds the common denominator but does not scale the numerators",
        "a/b + c/d = (a+c)/(b×d)",
        _safe(lambda p: F(p["a"] + p["c"], p["b"] * p["d"]) if p["b"] != p["d"] else None),
        "Good: you made the denominators the same. But when 1/{b} pieces are cut into smaller {L}ths, each piece becomes "
        "several: {a}/{b} = {a2}/{L}. The top must change too. {a2} + {c2} = {s}, so {s}/{L} = {ans}.",
        "Accha, denominator barabar kar diya. Par jab 1/{b} ke tukde {L} wale chhote tukdon mein kat-te hain, to har tukda kai "
        "tukde ban jaata hai: {a}/{b} = {a2}/{L}. Upar wala number bhi badlega. {a2} + {c2} = {s}, to {s}/{L} = {ans}.",
        _conflict_add,
        "Equivalent-fraction wall: shade 1/3 of a strip, then redraw the strip in sixths and count the shaded sixths."),
    # ---------------------------------------------------------------- multiplication / division
    Misconception(
        "mul-cross", "m-frac-mul", "frac-mul", "Operation confusion",
        "Cross-multiplies when multiplying fractions",
        "a/b × c/d = (a×d)/(b×c), the division rule",
        _safe(lambda p: F(p["a"] * p["d"], p["b"] * p["c"])),
        "Cross-multiplying is a step of division, not multiplication. To multiply, tops multiply and bottoms multiply: "
        "({a}×{c})/({b}×{d}) = {num}/{den} = {ans}.",
        "Cross-multiply bhaag ka tareeka hai, guna ka nahi. Guna mein upar-upar aur neeche-neeche guna: ({a}×{c})/({b}×{d}) = "
        "{num}/{den} = {ans}.",
        _conflict_mul,
        "Area model: shade a/b of a square in one direction and c/d in the other; count the doubly shaded cells."),
    Misconception(
        "mul-keep-den", "m-frac-mul", "frac-mul", "Operation confusion",
        "Multiplies numerators but keeps the denominator, as in addition",
        "a/b × c/d = (a×c)/b",
        _safe(lambda p: F(p["a"] * p["c"], p["b"]) if p["b"] == p["d"] else None),
        "Keeping the denominator is the rule for adding same-size pieces. Multiplying takes a part OF a part, so the pieces "
        "get smaller: ({a}×{c})/({b}×{d}) = {num}/{den} = {ans}.",
        "Denominator wahi rakhna jodne ka rule hai. Guna hisse ka hissa leta hai, isliye tukde aur chhote hote hain: "
        "({a}×{c})/({b}×{d}) = {num}/{den} = {ans}.",
        _conflict_mul,
        "Paper folding: fold a sheet in half, then fold that half into thirds; unfold and count the parts."),
    Misconception(
        "div-no-flip", "m-frac-div", "frac-div", "Operation confusion",
        "Multiplies straight across instead of dividing",
        "a/b ÷ c/d = (a×c)/(b×d)",
        _safe(lambda p: F(p["a"] * p["c"], p["b"] * p["d"])),
        "That is the multiplication rule. Dividing by {c}/{d} asks how many {c}/{d}s fit in {a}/{b}, which is the same as "
        "multiplying by {d}/{c}: {a}/{b} × {d}/{c} = {num}/{den} = {ans}.",
        "Yeh guna ka rule hai. {c}/{d} se bhaag ka matlab {a}/{b} mein kitne {c}/{d} aate hain, jo {d}/{c} se guna ke barabar "
        "hai: {a}/{b} × {d}/{c} = {num}/{den} = {ans}.",
        _conflict_div,
        "Measuring cups: how many 1/4-cups fill 3/4 of a cup? Pour and count, then write the division."),
    Misconception(
        "div-flip-first", "m-frac-div", "frac-div", "Application error",
        "Turns the first fraction upside down instead of the second",
        "a/b ÷ c/d = (b/a) × (c/d)",
        _safe(lambda p: F(p["b"] * p["c"], p["a"] * p["d"])),
        "You remembered to flip, but flipped the wrong one. Keep the first fraction, flip the one you divide BY: "
        "{a}/{b} × {d}/{c} = {num}/{den} = {ans}.",
        "Ulta karna yaad tha, par galat fraction ulta kiya. Pehla waisa hi rakho, jisse bhaag de rahe ho use ulta karo: "
        "{a}/{b} × {d}/{c} = {num}/{den} = {ans}.",
        _conflict_div,
        "Keep-change-flip cards with a check: estimate first (is the answer more or less than 1?) before computing."),
    # ---------------------------------------------------------------- percentages
    Misconception(
        "pct-reverse-division", "m-pct", "pct", "Operation confusion",
        "Divides the percentage by the quantity",
        "p% of N = p ÷ N (the division is reversed)",
        _safe(lambda p: F(p["p"], p["n"])),
        "Per cent means 'out of every hundred'. {p}% of {n} means: from every 100 of the {n}, take {p}. There are "
        "{hundreds} hundreds in {n}, so {p} × {hundreds} = {ans}. In one line: {n} × {p} ÷ 100 = {ans}.",
        "Percent matlab 'har sau mein'. {n} ka {p}% matlab har 100 mein se {p} lo. {n} mein {hundreds} sau hain, to "
        "{p} × {hundreds} = {ans}. Ek line mein: {n} × {p} ÷ 100 = {ans}.",
        _conflict_pct,
        "Hundred-square grids: shade p squares in one grid, then show N as several grids and shade p in each."),
    Misconception(
        "pct-is-amount", "m-pct", "pct", "Conceptual misunderstanding",
        "Treats the percentage as the amount itself",
        "p% of N = p",
        _safe(lambda p: F(p["p"]) if p["n"] != 100 else None),
        "{p}% is a rate, not an amount: {p} for every 100. Only when the whole is exactly 100 is {p}% of it equal to {p}. "
        "Here the whole is {n}, so {p}% of it is {n} × {p} ÷ 100 = {ans}.",
        "{p}% ek dar hai, raashi nahi: har 100 mein {p}. Sirf jab poora 100 ho tab {p}% = {p}. Yahan poora {n} hai, to "
        "{n} × {p} ÷ 100 = {ans}.",
        _conflict_pct,
        "Cricket scorecard: compare 25% of 100 runs with 25% of 200 runs using the same strip model."),
    Misconception(
        "pct-forget-100", "m-pct", "pct", "Application error",
        "Multiplies but forgets to divide by 100",
        "p% of N = p × N",
        _safe(lambda p: F(p["p"] * p["n"])),
        "You multiplied {n} × {p}, which is the right start, but per cent means divide by 100 as well: {n} × {p} ÷ 100 = {ans}. "
        "A quick check: {p}% of something can never be bigger than the thing itself when {p} is under 100.",
        "{n} × {p} sahi shuruaat hai, par percent mein 100 se bhaag bhi dena hai: {n} × {p} ÷ 100 = {ans}. Check: {p} sau se "
        "kam ho to {p}% kabhi poore se bada nahi ho sakta.",
        _conflict_pct,
        "Estimation warm-up: before calculating, say whether the answer is more or less than half of N."),
    Misconception(
        "pct-divide-by-p", "m-pct", "pct", "Operation confusion",
        "Divides the quantity by the percentage",
        "p% of N = N ÷ p",
        _safe(lambda p: F(p["n"], p["p"]) if p["p"] not in (100,) else None),
        "Dividing {n} by {p} tells you how many groups of {p} fit in {n}; that is a different question. {p}% of {n} is "
        "{n} × {p} ÷ 100 = {ans}.",
        "{n} ko {p} se bhaag dena batata hai {n} mein {p} ke kitne group hain; yeh alag sawaal hai. {n} ka {p}% = "
        "{n} × {p} ÷ 100 = {ans}.",
        _conflict_pct,
        "Money model with ₹100 notes: lay out N rupees in hundreds and take p from each note."),
    Misconception(
        "profit-on-sp", "m-pct-change", "pct-change", "Conceptual misunderstanding",
        "Calculates profit percent on the selling price",
        "profit% = profit ÷ selling price × 100",
        _safe(lambda p: F(p["sell"] - p["cost"], p["sell"]) * 100),
        "Profit percent is measured against what the seller paid, the cost price ₹{cost}. Profit = {sell} − {cost} = "
        "{profit}. Profit% = {profit} ÷ {cost} × 100 = {ans}%.",
        "Munafa pratishat khareed ki keemat ₹{cost} par naapte hain. Munafa = {sell} − {cost} = {profit}. "
        "Munafa% = {profit} ÷ {cost} × 100 = {ans}%.",
        _conflict_profit,
        "Role-play a sabzi stall: students buy at cost and sell; record profit against the money they spent."),
    Misconception(
        "profit-amount", "m-pct-change", "pct-change", "Conceptual misunderstanding",
        "Gives the profit in rupees instead of a percentage",
        "profit% = selling price − cost price",
        _safe(lambda p: F(p["sell"] - p["cost"]) if (p["sell"] - p["cost"]) * 100 != (p["sell"] - p["cost"]) * p["cost"] else None),
        "₹{profit} is the profit in rupees. The question asks how big that is compared with the cost: {profit} ÷ {cost} × 100 = {ans}%.",
        "₹{profit} rupaye mein munafa hai. Sawaal hai cost ke mukable kitna: {profit} ÷ {cost} × 100 = {ans}%.",
        _conflict_profit,
        "Two-stall comparison: ₹10 profit on ₹20 versus ₹10 profit on ₹200: which seller did better?"),
    # ---------------------------------------------------------------- linear equations
    Misconception(
        "eq-no-sign-change", "m-lin-eq", "lin-eq", "Incorrect rule",
        "Moves a term across the equals sign without changing its sign",
        "ax + b = c  ->  ax = c + b",
        _safe(lambda p: F(p["c"] + p["b"], p["a"])),
        "When +{b} 'moves' to the other side it becomes −{b}, because what really happens is that we take {b} away from "
        "BOTH sides: {a}x + {b} − {b} = {c} − {b}, so {a}x = {rhs}. Then divide both sides by {a}: x = {ans}.",
        "Jab +{b} doosri taraf 'jaata' hai to −{b} ban jaata hai, kyunki asal mein hum DONO taraf se {b} ghatate hain: "
        "{a}x + {b} − {b} = {c} − {b}, to {a}x = {rhs}. Phir dono taraf {a} se bhaag: x = {ans}.",
        _conflict_eq,
        "Balance scale with cups and counters: remove the same counters from both pans and watch it stay level."),
    Misconception(
        "eq-subtract-coefficient", "m-lin-eq", "lin-eq", "Operation confusion",
        "Subtracts the coefficient instead of dividing by it",
        "ax = k  ->  x = k − a",
        _safe(lambda p: F(p["c"] - p["b"] - p["a"])),
        "{a}x means {a} times x, so we undo it by dividing, not subtracting. {a}x = {rhs}, so x = {rhs} ÷ {a} = {ans}.",
        "{a}x matlab {a} guna x, isliye ulta karne ke liye bhaag dete hain, ghatate nahi. {a}x = {rhs}, to x = {rhs} ÷ {a} = {ans}.",
        _conflict_eq_divide,
        "Bags-of-sweets model: a bags with x sweets each make k sweets; share k equally into a bags."),
    Misconception(
        "eq-divide-wrong-way", "m-lin-eq", "lin-eq", "Operation confusion",
        "Divides the coefficient by the constant",
        "ax = k  ->  x = a ÷ k",
        _safe(lambda p: F(p["a"], p["c"] - p["b"]) if p["c"] != p["b"] else None),
        "To find one x from {a}x = {rhs}, share {rhs} into {a} equal groups: x = {rhs} ÷ {a} = {ans}, not {a} ÷ {rhs}.",
        "{a}x = {rhs} se ek x nikalne ke liye {rhs} ko {a} barabar hisson mein baanto: x = {rhs} ÷ {a} = {ans}, {a} ÷ {rhs} nahi.",
        _conflict_eq_divide,
        "Check by substitution: put the answer back into the equation every time."),
    Misconception(
        "eq-stop-early", "m-lin-eq", "lin-eq", "Application error",
        "Stops after removing the constant and forgets to divide",
        "ax + b = c  ->  x = c − b",
        _safe(lambda p: F(p["c"] - p["b"]) if p["a"] != 1 else None),
        "Nearly there: {a}x = {rhs} is not yet x. There are {a} x's, so divide both sides by {a}: x = {ans}.",
        "Lagbhag ho gaya: {a}x = {rhs} abhi x nahi hai. {a} x hain, to dono taraf {a} se bhaag: x = {ans}.",
        _conflict_eq_divide,
        "Two-step equation ladder: write each step on its own line and check what is left beside x."),
    # ---------------------------------------------------------------- word problems
    Misconception(
        "word-no-sign-change", "m-word", "word", "Incorrect rule",
        "Adds the extra amount instead of taking it away",
        "story ax + b = c solved as x = (c + b) ÷ a",
        _safe(lambda p: F(p["c"] + p["b"], p["a"])),
        "The ₹{b} extra is part of the total, so take it OUT first: {c} − {b} = {rhs}. That is shared across {a}, so the "
        "answer is {rhs} ÷ {a} = {ans}.",
        "{b} extra kul mein shaamil hai, isliye pehle use NIKAALO: {c} − {b} = {rhs}. Yeh {a} mein baraabar baanto: {rhs} ÷ {a} = {ans}.",
        _conflict_eq,
        "Act out the story with play money before writing any equation."),
    Misconception(
        "word-ignore-extra", "m-word", "word", "Application error",
        "Divides the total without removing the extra amount",
        "story ax + b = c solved as x = c ÷ a",
        _safe(lambda p: F(p["c"], p["a"])),
        "The total ₹{c} includes the extra {b}, which is not shared. Remove it first: {c} − {b} = {rhs}, then {rhs} ÷ {a} = {ans}.",
        "Kul {c} mein {b} extra bhi hai jo baanta nahi jaata. Pehle hatao: {c} − {b} = {rhs}, phir {rhs} ÷ {a} = {ans}.",
        _conflict_eq,
        "Underline every number in the story and label it 'shared' or 'extra' before solving."),
    # ---------------------------------------------------------------- equivalent fractions and meaning
    Misconception(
        "equiv-add", "m-frac-equiv", "frac-equiv", "Incorrect rule",
        "Adds the same number to top and bottom to make an equivalent fraction",
        "a/b = (a + k)/(b + k)",
        _safe(lambda p: F(p["a"] + p["d"] - p["b"])),
        "To keep the amount the same we multiply top and bottom by the same number. {b} becomes {d} by multiplying by {k}, so "
        "the top becomes {a} × {k} = {ans}.",
        "Amount wahi rakhne ke liye upar aur neeche ek hi number se guna karte hain. {b} se {d} banane ke liye {k} se guna kiya, "
        "to upar {a} × {k} = {ans}.",
        _conflict_equiv,
        "Fraction wall: find all the strips that line up exactly with 1/2."),
    Misconception(
        "frac-part-to-rest", "m-frac-concept", "frac-concept", "Conceptual misunderstanding",
        "Compares the part with the rest instead of with the whole",
        "a shaded out of b parts = a/(b − a)",
        _safe(lambda p: F(p["a"], p["b"] - p["a"]) if p["b"] != p["a"] else None),
        "A fraction compares the part with the WHOLE. There are {b} equal parts in all and {a} are taken, so it is {a}/{b}.",
        "Fraction hissa aur POORE ka mukabla hai. Kul {b} barabar hisse hain, {a} liye, to {a}/{b}.",
        lambda p: {"en": f"Count all the equal parts, taken and not taken together. How many are there?",
                   "hi": "Saare barabar hisse gino, liye hue aur bache hue milakar. Kitne hain?",
                   "answer": F(p["b"]), "after_en": f"There are {p['b']}. That number goes at the bottom.",
                   "after_hi": f"Kul {p['b']}. Yahi number neeche aata hai."},
        "Fold-and-shade: shade parts of a paper strip and say 'shaded out of all'."),
]

BY_ID = {m.id: m for m in LIBRARY}


def for_kind(kind: str) -> list[Misconception]:
    return [m for m in LIBRARY if m.kind == kind]


def remedy(m: Misconception, params: Params, lang: str) -> str:
    fields = derived(m.kind, params)
    return (m.remedy_hi if lang in ("hi", "hinglish") else m.remedy_en).format(**fields)
