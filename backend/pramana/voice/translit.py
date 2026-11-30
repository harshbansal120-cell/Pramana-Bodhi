"""Roman-script Hindi (Hinglish) -> Devanagari, so a Hindi voice pronounces it properly.

Browser Hindi voices read "Bilkul sahi! Shabaash" letter by letter, which sounds robotic and wrong; written as
"बिलकुल सही! शाबाश" the same voice sounds natural. Gnani (code-mix) and Gemini Live read Roman Hindi well already, so this
is used for the browser voice and as a fallback.

A dictionary covers the everyday words Guru uses; anything else goes through phonetic rules (aa -> ा, ee -> ी, final a -> ा,
nasal n -> ं, consonant clusters with halant). English words that Indians say in English (fraction, teacher, percent...)
stay in Latin script, which Hindi voices read the Indian-English way.
"""
from __future__ import annotations

import re

WORDS = {
    "namaste": "नमस्ते", "chalo": "चलो", "chaliye": "चलिए", "saath": "साथ", "mein": "में", "me": "में", "seekhte": "सीखते", "seekho": "सीखो",
    "seekhna": "सीखना", "seekha": "सीखा", "hain": "हैं", "hai": "है", "ho": "हो", "hoon": "हूँ", "hun": "हूँ", "tha": "था", "thi": "थी", "the": "थे",
    "yeh": "यह", "ye": "ये", "woh": "वह", "wo": "वो", "karo": "करो", "kariye": "करिए", "kijiye": "कीजिए", "karein": "करें", "kar": "कर",
    "kiya": "किया", "kiye": "किए", "karna": "करना", "karte": "करते", "bilkul": "बिलकुल", "sahi": "सही", "shabaash": "शाबाश", "shabash": "शाबाश",
    "jawab": "जवाब", "jawaab": "जवाब", "kaise": "कैसे", "kaisa": "कैसा", "nikala": "निकाला", "nikalo": "निकालो", "apne": "अपने", "apna": "अपना",
    "batao": "बताओ", "bataiye": "बताइए", "bata": "बता", "badhiya": "बढ़िया", "soch": "सोच", "socho": "सोचो", "theek": "ठीक", "thik": "ठीक",
    "dilchasp": "दिलचस्प", "aapne": "आपने", "aap": "आप", "aapka": "आपका", "aapki": "आपकी", "aapke": "आपके", "aapko": "आपको", "kaha": "कहा",
    "tareeka": "तरीका", "tarika": "तरीका", "lag": "लग", "raha": "रहा", "rahi": "रही", "rahe": "रहे", "hisaab": "हिसाब", "dobara": "दोबारा",
    "dekho": "देखो", "dekhte": "देखते", "ek": "एक", "do": "दो", "teen": "तीन", "chaar": "चार", "char": "चार", "paanch": "पाँच", "baar": "बार",
    "aur": "और", "main": "मैं", "mai": "मैं", "pakka": "पक्का", "chahta": "चाहता", "chahti": "चाहती", "ya": "या", "maaf": "माफ़", "sunai": "सुनाई",
    "nahi": "नहीं", "nahin": "नहीं", "diya": "दिया", "di": "दी", "phir": "फिर", "fir": "फिर", "se": "से", "bolo": "बोलो", "boliye": "बोलिए",
    "aise": "ऐसे", "hota": "होता", "hoti": "होती", "udaharan": "उदाहरण", "isse": "इसे", "aasaan": "आसान", "asaan": "आसान", "banaate": "बनाते",
    "wala": "वाला", "wali": "वाली", "wale": "वाले", "galti": "ग़लती", "na": "न", "samajhne": "समझने", "samajh": "समझ", "samjho": "समझो",
    "samjhao": "समझाओ", "samjhaate": "समझाते", "ki": "की", "ka": "का", "ke": "के", "ko": "को", "behtar": "बेहतर", "hui": "हुई", "hua": "हुआ",
    "aage": "आगे", "sakte": "सकते", "sakta": "सकता", "pehle": "पहले", "jaldi": "जल्दी", "dohra": "दोहरा", "lete": "लेते", "jo": "जो",
    "humne": "हमने", "hum": "हम", "accha": "अच्छा", "achha": "अच्छा", "wapas": "वापस", "par": "पर", "sawaal": "सवाल", "sawal": "सवाल",
    "aaj": "आज", "kal": "कल", "bahut": "बहुत", "kaam": "काम", "yaad": "याद", "rakhunga": "रखूँगा", "kahan": "कहाँ", "ruke": "रुके",
    "abhi": "अभी", "bhi": "भी", "thoda": "थोड़ा", "thodi": "थोड़ी", "mushkil": "मुश्किल", "maine": "मैंने", "taaki": "ताकि", "koi": "कोई",
    "baat": "बात", "nikaalte": "निकालते", "ab": "अब", "sabse": "सबसे", "zyada": "ज़्यादा", "mehnat": "मेहनत", "chahiye": "चाहिए",
    "kuch": "कुछ", "tumne": "तुमने", "tum": "तुम", "tumhari": "तुम्हारी", "tumhe": "तुम्हें", "baari": "बारी", "roti": "रोटी", "tukde": "टुकड़े",
    "tukda": "टुकड़ा", "liye": "लिए", "neeche": "नीचे", "upar": "ऊपर", "hissa": "हिस्सा", "hisse": "हिस्से", "kitna": "कितना", "kitne": "कितने",
    "kitni": "कितनी", "kul": "कुल", "jodo": "जोड़ो", "jod": "जोड़", "guna": "गुणा", "bhaag": "भाग", "barabar": "बराबर", "dono": "दोनों",
    "taraf": "तरफ़", "pehla": "पहला", "doosra": "दूसरा", "agla": "अगला", "aadha": "आधा", "aadhi": "आधी", "poora": "पूरा", "poori": "पूरी",
    "kyunki": "क्योंकि", "kyun": "क्यों", "kya": "क्या", "haan": "हाँ", "ji": "जी", "kaun": "कौन", "swagat": "स्वागत", "gaya": "गया",
    "ban": "बन", "banaun": "बनाऊँ", "naya": "नया", "naam": "नाम", "bachche": "बच्चे", "bachcha": "बच्चा", "mila": "मिला", "mili": "मिली",
    "khaaya": "खाया", "khayi": "खाई", "bachi": "बची", "bacha": "बचा", "ghar": "घर", "pe": "पे", "hi": "ही", "sab": "सब", "isliye": "इसलिए",
    "lekin": "लेकिन", "magar": "मगर", "matlab": "मतलब", "yaani": "यानी", "tukka": "तुक्का", "ulta": "उल्टा", "chhota": "छोटा", "bada": "बड़ा",
    "kam": "कम", "aaya": "आया", "aayega": "आएगा", "hoga": "होगा", "raho": "रहो", "kaafi": "काफ़ी", "shuru": "शुरू", "khatam": "ख़त्म",
}
# said in English by Hindi speakers: keep Latin so the voice says them the Indian-English way
ENGLISH = set("""fraction fractions denominator denominators numerator numerators percent percentage percentages equation equations
profit loss discount teacher student parent parents profile practice hint hints step steps topic topics number numbers test quiz
homework class lesson report message messages pizza cricket over overs rupees rupee minutes minute okay ok sure voice school maths math
question questions answer answers mode phone tablet group sorry please thank thanks hello bye repeat simple next explain example
equivalent multiply multiplication divide division reciprocal common total right wrong done team score app screen word problem
x try check by
students teachers classes classroom section content material materials notes pdf video videos textbook worksheet chapter chapters
list file files upload uploads link links screen screens diagnostic mock exam exams marks assignment assignments attendance present
absent subject subjects science english hindi revision journey progress level levels mastery mastered concept concepts skill skills
code codes guru lab mind browser internet offline online download sync device devices mic microphone speaker speed slow slower faster
start stop pause continue type types chart graph table picture diagram visual analogy experiment card cards goal goals week weekly
today tomorrow monday tuesday wednesday thursday friday saturday sunday morning evening name names number problems mistake mistakes
batch plan schedule summary update updates meeting dashboard overview settings language english tamil telugu bengali marathi kannada
malayalam gujarati punjabi odia percent ratio decimal decimals integer integers whole half quarter linear variable value values""".split())

CONS = [("chh", "छ"), ("ksh", "क्ष"), ("shr", "श्र"), ("kh", "ख"), ("gh", "घ"), ("ch", "च"), ("jh", "झ"), ("th", "थ"), ("dh", "ध"), ("ph", "फ"),
        ("bh", "भ"), ("sh", "श"), ("gy", "ज्ञ"), ("k", "क"), ("g", "ग"), ("c", "क"), ("j", "ज"), ("t", "त"), ("d", "द"), ("n", "न"), ("p", "प"),
        ("f", "फ़"), ("b", "ब"), ("m", "म"), ("y", "य"), ("r", "र"), ("l", "ल"), ("v", "व"), ("w", "व"), ("s", "स"), ("h", "ह"), ("z", "ज़"),
        ("q", "क"), ("x", "क्स")]
VOW = [("aa", "आ", "ा"), ("ai", "ऐ", "ै"), ("au", "औ", "ौ"), ("ee", "ई", "ी"), ("ii", "ई", "ी"), ("oo", "ऊ", "ू"), ("uu", "ऊ", "ू"),
       ("a", "अ", ""), ("i", "इ", "ि"), ("u", "उ", "ु"), ("e", "ए", "े"), ("o", "ओ", "ो")]


def _rule(word: str) -> str:
    w = word.lower()
    out, i, prev_cons = [], 0, False
    while i < len(w):
        v = next(((r, ind, mat) for r, ind, mat in VOW if w.startswith(r, i)), None)
        if v:
            r, ind, mat = v
            last = i + len(r) == len(w)
            if prev_cons:
                out.append("ा" if (r == "a" and last and len(w) > 2) else mat)
            else:
                out.append(ind)
            i += len(r)
            prev_cons = False
            continue
        c = next(((r, d) for r, d in CONS if w.startswith(r, i)), None)
        if not c:
            out.append(w[i])
            i += 1
            prev_cons = False
            continue
        r, d = c
        nxt = w[i + len(r):i + len(r) + 1]
        if r == "n" and prev_cons is False and out and (not nxt or nxt not in "aeiou"):
            out.append("ं")                    # nasal after a vowel: hain -> हैं, main -> मैं
            i += 1
            continue
        if prev_cons:
            out.append("्")                    # consonant cluster: halant
        out.append(d)
        i += len(r)
        prev_cons = True
    return "".join(out)


def to_devanagari(text: str) -> str:
    """Hinglish sentence -> Devanagari (English words, numbers and punctuation kept)."""
    def conv(m: re.Match) -> str:
        w = m.group(0)
        low = w.lower()
        if low in ENGLISH or len(w) == 1 and low not in WORDS:
            return w
        return WORDS.get(low) or _rule(w)
    return re.sub(r"[A-Za-z]+", conv, text or "")


def is_roman_hindi(text: str) -> bool:
    from ..agent import lang as LANG

    return LANG.detect(text) == "hinglish"
