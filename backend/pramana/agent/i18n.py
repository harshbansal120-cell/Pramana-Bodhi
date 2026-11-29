"""Built-in phrases for signing in by voice in every supported Indian language, so the first conversation works in the
person's own language even without a model. Also the words that reveal role, yes/no and a name in each language.
"""
from __future__ import annotations

import re

KEYS = ("hello", "ask_role", "ask_name", "confirm_existing", "ask_child", "child_not_found", "confirm_new", "parent_of", "no_problem",
        "welcome", "created")

P: dict[str, dict[str, str]] = {
    "en": {"hello": "Hello! Are you a student, a teacher or a parent? And what is your name?", "ask_role": "Are you a student, a teacher or a parent?",
           "ask_name": "What is your name?", "confirm_existing": "Are you {name}, {role}? Please say yes or no.", "ask_child": "{name}, what is your child's name?",
           "child_not_found": "I couldn't find a student called {child}. Please say your child's name again.",
           "confirm_new": "Shall I make a new profile: {name}, {role}{extra}? Please say yes or no.", "parent_of": ", parent of {child}",
           "no_problem": "No problem. Tell me again, who are you?", "welcome": "Welcome, {name}!", "created": "Done! Your profile is ready, {name}."},
    "hinglish": {"hello": "Namaste! Bataiye, aap student hain, teacher hain ya parent? Aur aapka naam kya hai?", "ask_role": "Aap student hain, teacher hain ya parent?",
                 "ask_name": "Aapka naam kya hai?", "confirm_existing": "Kya aap {name} hain, {role}? Haan ya na boliye.", "ask_child": "{name} ji, aapke bachche ka naam kya hai?",
                 "child_not_found": "{child} naam ka koi student nahi mila. Bachche ka naam phir se boliye?",
                 "confirm_new": "Naya profile banaun: {name}, {role}{extra}? Haan ya na boliye.", "parent_of": ", {child} ke parent",
                 "no_problem": "Koi baat nahi. Phir se bataiye, aap kaun hain?", "welcome": "Swagat hai {name}!", "created": "Ho gaya! Aapka profile ban gaya, {name}."},
    "hi": {"hello": "नमस्ते! क्या आप विद्यार्थी हैं, शिक्षक हैं या अभिभावक? और आपका नाम क्या है?", "ask_role": "आप विद्यार्थी हैं, शिक्षक हैं या अभिभावक?",
           "ask_name": "आपका नाम क्या है?", "confirm_existing": "क्या आप {name} हैं, {role}? हाँ या ना बोलिए।", "ask_child": "{name} जी, आपके बच्चे का नाम क्या है?",
           "child_not_found": "{child} नाम का कोई विद्यार्थी नहीं मिला। बच्चे का नाम फिर से बोलिए।",
           "confirm_new": "नया प्रोफ़ाइल बनाऊँ: {name}, {role}{extra}? हाँ या ना बोलिए।", "parent_of": ", {child} के अभिभावक",
           "no_problem": "कोई बात नहीं। फिर से बताइए, आप कौन हैं?", "welcome": "स्वागत है, {name}!", "created": "हो गया! आपका प्रोफ़ाइल बन गया, {name}।"},
    "mr": {"hello": "नमस्कार! तुम्ही विद्यार्थी आहात, शिक्षक आहात की पालक? आणि तुमचं नाव काय आहे?", "ask_role": "तुम्ही विद्यार्थी आहात, शिक्षक आहात की पालक?",
           "ask_name": "तुमचं नाव काय आहे?", "confirm_existing": "तुम्ही {name}, {role} आहात का? होय किंवा नाही सांगा.", "ask_child": "{name}, तुमच्या मुलाचं नाव काय आहे?",
           "child_not_found": "{child} नावाचा विद्यार्थी सापडला नाही. कृपया मुलाचं नाव पुन्हा सांगा.",
           "confirm_new": "नवीन प्रोफाइल तयार करू का: {name}, {role}{extra}? होय किंवा नाही सांगा.", "parent_of": ", {child} चे पालक",
           "no_problem": "काही हरकत नाही. पुन्हा सांगा, तुम्ही कोण आहात?", "welcome": "स्वागत आहे, {name}!", "created": "झालं! तुमचं प्रोफाइल तयार आहे, {name}."},
    "bn": {"hello": "নমস্কার! আপনি কি ছাত্র, শিক্ষক না অভিভাবক? আর আপনার নাম কী?", "ask_role": "আপনি কি ছাত্র, শিক্ষক না অভিভাবক?",
           "ask_name": "আপনার নাম কী?", "confirm_existing": "আপনি কি {name}, {role}? হ্যাঁ বা না বলুন।", "ask_child": "{name}, আপনার সন্তানের নাম কী?",
           "child_not_found": "{child} নামে কোনো ছাত্র পাওয়া যায়নি। অনুগ্রহ করে সন্তানের নাম আবার বলুন।",
           "confirm_new": "নতুন প্রোফাইল তৈরি করব: {name}, {role}{extra}? হ্যাঁ বা না বলুন।", "parent_of": ", {child}-এর অভিভাবক",
           "no_problem": "কোনো অসুবিধা নেই। আবার বলুন, আপনি কে?", "welcome": "স্বাগতম, {name}!", "created": "হয়ে গেছে! আপনার প্রোফাইল তৈরি, {name}।"},
    "ta": {"hello": "வணக்கம்! நீங்கள் மாணவரா, ஆசிரியரா அல்லது பெற்றோரா? உங்கள் பெயர் என்ன?", "ask_role": "நீங்கள் மாணவரா, ஆசிரியரா அல்லது பெற்றோரா?",
           "ask_name": "உங்கள் பெயர் என்ன?", "confirm_existing": "நீங்கள் {name}, {role} தானா? ஆம் அல்லது இல்லை என்று சொல்லுங்கள்.",
           "ask_child": "{name}, உங்கள் குழந்தையின் பெயர் என்ன?", "child_not_found": "{child} என்ற மாணவர் இல்லை. குழந்தையின் பெயரை மீண்டும் சொல்லுங்கள்.",
           "confirm_new": "புதிய சுயவிவரம் உருவாக்கட்டுமா: {name}, {role}{extra}? ஆம் அல்லது இல்லை என்று சொல்லுங்கள்.", "parent_of": ", {child} இன் பெற்றோர்",
           "no_problem": "பரவாயில்லை. மீண்டும் சொல்லுங்கள், நீங்கள் யார்?", "welcome": "வரவேற்கிறோம், {name}!", "created": "முடிந்தது! உங்கள் சுயவிவரம் தயார், {name}."},
    "te": {"hello": "నమస్కారం! మీరు విద్యార్థా, ఉపాధ్యాయులా లేదా తల్లిదండ్రులా? మీ పేరు ఏమిటి?", "ask_role": "మీరు విద్యార్థా, ఉపాధ్యాయులా లేదా తల్లిదండ్రులా?",
           "ask_name": "మీ పేరు ఏమిటి?", "confirm_existing": "మీరు {name}, {role} నా? అవును లేదా కాదు అని చెప్పండి.", "ask_child": "{name}, మీ పిల్లల పేరు ఏమిటి?",
           "child_not_found": "{child} అనే విద్యార్థి కనిపించలేదు. దయచేసి పిల్లల పేరు మళ్ళీ చెప్పండి.",
           "confirm_new": "కొత్త ప్రొఫైల్ తయారు చేయనా: {name}, {role}{extra}? అవును లేదా కాదు అని చెప్పండి.", "parent_of": ", {child} తల్లిదండ్రులు",
           "no_problem": "పర్వాలేదు. మళ్ళీ చెప్పండి, మీరు ఎవరు?", "welcome": "స్వాగతం, {name}!", "created": "అయిపోయింది! మీ ప్రొఫైల్ సిద్ధంగా ఉంది, {name}."},
    "kn": {"hello": "ನಮಸ್ಕಾರ! ನೀವು ವಿದ್ಯಾರ್ಥಿಯೇ, ಶಿಕ್ಷಕರೇ ಅಥವಾ ಪೋಷಕರೇ? ನಿಮ್ಮ ಹೆಸರೇನು?", "ask_role": "ನೀವು ವಿದ್ಯಾರ್ಥಿಯೇ, ಶಿಕ್ಷಕರೇ ಅಥವಾ ಪೋಷಕರೇ?",
           "ask_name": "ನಿಮ್ಮ ಹೆಸರೇನು?", "confirm_existing": "ನೀವು {name}, {role} ಅಲ್ಲವೇ? ಹೌದು ಅಥವಾ ಇಲ್ಲ ಎಂದು ಹೇಳಿ.", "ask_child": "{name}, ನಿಮ್ಮ ಮಗುವಿನ ಹೆಸರೇನು?",
           "child_not_found": "{child} ಎಂಬ ವಿದ್ಯಾರ್ಥಿ ಸಿಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮಗುವಿನ ಹೆಸರನ್ನು ಮತ್ತೆ ಹೇಳಿ.",
           "confirm_new": "ಹೊಸ ಪ್ರೊಫೈಲ್ ಮಾಡಲೇ: {name}, {role}{extra}? ಹೌದು ಅಥವಾ ಇಲ್ಲ ಎಂದು ಹೇಳಿ.", "parent_of": ", {child} ಅವರ ಪೋಷಕರು",
           "no_problem": "ಪರವಾಗಿಲ್ಲ. ಮತ್ತೆ ಹೇಳಿ, ನೀವು ಯಾರು?", "welcome": "ಸ್ವಾಗತ, {name}!", "created": "ಆಯಿತು! ನಿಮ್ಮ ಪ್ರೊಫೈಲ್ ಸಿದ್ಧವಾಗಿದೆ, {name}."},
    "ml": {"hello": "നമസ്കാരം! നിങ്ങൾ വിദ്യാർത്ഥിയാണോ, അധ്യാപകനാണോ, അതോ രക്ഷിതാവാണോ? നിങ്ങളുടെ പേര് എന്താണ്?",
           "ask_role": "നിങ്ങൾ വിദ്യാർത്ഥിയാണോ, അധ്യാപകനാണോ, അതോ രക്ഷിതാവാണോ?", "ask_name": "നിങ്ങളുടെ പേര് എന്താണ്?",
           "confirm_existing": "നിങ്ങൾ {name}, {role} ആണോ? അതെ അല്ലെങ്കിൽ അല്ല എന്ന് പറയൂ.", "ask_child": "{name}, നിങ്ങളുടെ കുട്ടിയുടെ പേര് എന്താണ്?",
           "child_not_found": "{child} എന്ന വിദ്യാർത്ഥിയെ കണ്ടെത്തിയില്ല. ദയവായി കുട്ടിയുടെ പേര് വീണ്ടും പറയൂ.",
           "confirm_new": "പുതിയ പ്രൊഫൈൽ ഉണ്ടാക്കട്ടെ: {name}, {role}{extra}? അതെ അല്ലെങ്കിൽ അല്ല എന്ന് പറയൂ.", "parent_of": ", {child}യുടെ രക്ഷിതാവ്",
           "no_problem": "കുഴപ്പമില്ല. വീണ്ടും പറയൂ, നിങ്ങൾ ആരാണ്?", "welcome": "സ്വാഗതം, {name}!", "created": "കഴിഞ്ഞു! നിങ്ങളുടെ പ്രൊഫൈൽ തയ്യാറാണ്, {name}."},
    "gu": {"hello": "નમસ્તે! તમે વિદ્યાર્થી છો, શિક્ષક છો કે વાલી? અને તમારું નામ શું છે?", "ask_role": "તમે વિદ્યાર્થી છો, શિક્ષક છો કે વાલી?",
           "ask_name": "તમારું નામ શું છે?", "confirm_existing": "શું તમે {name}, {role} છો? હા કે ના કહો.", "ask_child": "{name}, તમારા બાળકનું નામ શું છે?",
           "child_not_found": "{child} નામનો કોઈ વિદ્યાર્થી મળ્યો નહીં. કૃપા કરીને બાળકનું નામ ફરી કહો.",
           "confirm_new": "નવી પ્રોફાઇલ બનાવું: {name}, {role}{extra}? હા કે ના કહો.", "parent_of": ", {child}ના વાલી",
           "no_problem": "કોઈ વાંધો નહીં. ફરી કહો, તમે કોણ છો?", "welcome": "સ્વાગત છે, {name}!", "created": "થઈ ગયું! તમારી પ્રોફાઇલ તૈયાર છે, {name}."},
    "pa": {"hello": "ਸਤ ਸ੍ਰੀ ਅਕਾਲ! ਕੀ ਤੁਸੀਂ ਵਿਦਿਆਰਥੀ ਹੋ, ਅਧਿਆਪਕ ਹੋ ਜਾਂ ਮਾਪੇ? ਅਤੇ ਤੁਹਾਡਾ ਨਾਮ ਕੀ ਹੈ?", "ask_role": "ਕੀ ਤੁਸੀਂ ਵਿਦਿਆਰਥੀ ਹੋ, ਅਧਿਆਪਕ ਹੋ ਜਾਂ ਮਾਪੇ?",
           "ask_name": "ਤੁਹਾਡਾ ਨਾਮ ਕੀ ਹੈ?", "confirm_existing": "ਕੀ ਤੁਸੀਂ {name}, {role} ਹੋ? ਹਾਂ ਜਾਂ ਨਾਂਹ ਕਹੋ।", "ask_child": "{name}, ਤੁਹਾਡੇ ਬੱਚੇ ਦਾ ਨਾਮ ਕੀ ਹੈ?",
           "child_not_found": "{child} ਨਾਮ ਦਾ ਕੋਈ ਵਿਦਿਆਰਥੀ ਨਹੀਂ ਮਿਲਿਆ। ਕਿਰਪਾ ਕਰਕੇ ਬੱਚੇ ਦਾ ਨਾਮ ਦੁਬਾਰਾ ਦੱਸੋ।",
           "confirm_new": "ਨਵੀਂ ਪ੍ਰੋਫਾਈਲ ਬਣਾਵਾਂ: {name}, {role}{extra}? ਹਾਂ ਜਾਂ ਨਾਂਹ ਕਹੋ।", "parent_of": ", {child} ਦੇ ਮਾਪੇ",
           "no_problem": "ਕੋਈ ਗੱਲ ਨਹੀਂ। ਦੁਬਾਰਾ ਦੱਸੋ, ਤੁਸੀਂ ਕੌਣ ਹੋ?", "welcome": "ਜੀ ਆਇਆਂ ਨੂੰ, {name}!", "created": "ਹੋ ਗਿਆ! ਤੁਹਾਡੀ ਪ੍ਰੋਫਾਈਲ ਤਿਆਰ ਹੈ, {name}।"},
    "or": {"hello": "ନମସ୍କାର! ଆପଣ ଛାତ୍ର, ଶିକ୍ଷକ ନା ଅଭିଭାବକ? ଆଉ ଆପଣଙ୍କ ନାମ କଣ?", "ask_role": "ଆପଣ ଛାତ୍ର, ଶିକ୍ଷକ ନା ଅଭିଭାବକ?",
           "ask_name": "ଆପଣଙ୍କ ନାମ କଣ?", "confirm_existing": "ଆପଣ {name}, {role} କି? ହଁ କିମ୍ବା ନା କୁହନ୍ତୁ।", "ask_child": "{name}, ଆପଣଙ୍କ ପିଲାର ନାମ କଣ?",
           "child_not_found": "{child} ନାମରେ କୌଣସି ଛାତ୍ର ମିଳିଲେ ନାହିଁ। ଦୟାକରି ପିଲାର ନାମ ପୁଣି କୁହନ୍ତୁ।",
           "confirm_new": "ନୂଆ ପ୍ରୋଫାଇଲ ତିଆରି କରିବି: {name}, {role}{extra}? ହଁ କିମ୍ବା ନା କୁହନ୍ତୁ।", "parent_of": ", {child}ଙ୍କ ଅଭିଭାବକ",
           "no_problem": "କିଛି ଅସୁବିଧା ନାହିଁ। ପୁଣି କୁହନ୍ତୁ, ଆପଣ କିଏ?", "welcome": "ସ୍ୱାଗତ, {name}!", "created": "ହୋଇଗଲା! ଆପଣଙ୍କ ପ୍ରୋଫାଇଲ ପ୍ରସ୍ତୁତ, {name}।"},
}
ROLE_NAMES = {"en": ("student", "teacher", "parent"), "hinglish": ("student", "teacher", "parent"), "hi": ("विद्यार्थी", "शिक्षक", "अभिभावक"),
              "mr": ("विद्यार्थी", "शिक्षक", "पालक"), "bn": ("ছাত্র", "শিক্ষক", "অভিভাবক"), "ta": ("மாணவர்", "ஆசிரியர்", "பெற்றோர்"),
              "te": ("విద్యార్థి", "ఉపాధ్యాయులు", "తల్లిదండ్రులు"), "kn": ("ವಿದ್ಯಾರ್ಥಿ", "ಶಿಕ್ಷಕ", "ಪೋಷಕ"), "ml": ("വിദ്യാർത്ഥി", "അധ്യാപകൻ", "രക്ഷിതാവ്"),
              "gu": ("વિદ્યાર્થી", "શિક્ષક", "વાલી"), "pa": ("ਵਿਦਿਆਰਥੀ", "ਅਧਿਆਪਕ", "ਮਾਪੇ"), "or": ("ଛାତ୍ର", "ଶିକ୍ଷକ", "ଅଭିଭାବକ")}

# words that reveal a role, in every language (added to the Hindi/English rules)
ROLE_WORDS = {
    "student": r"மாணவ|విద్యార్థ|ವಿದ್ಯಾರ್ಥಿ|വിദ്യാർത്ഥി|ছাত্র|ছাত্রী|શિદ્યાર્થી|વિદ્યાર્થી|ਵਿਦਿਆਰਥੀ|ଛାତ୍ର|विद्यार्थी|विद्यार्थिनी",
    "teacher": r"ஆசிரிய|ఉపాధ్యాయ|టీచర్|ಶಿಕ್ಷಕ|ಟೀಚರ್|അധ്യാപ|ടീച്ചർ|শিক্ষক|শিক্ষিকা|શિક્ષક|ਅਧਿਆਪਕ|ଶିକ୍ଷକ|शिक्षक|शिक्षिका",
    "parent": r"பெற்றோ|అమ్మ|నాన్న|తల్లిదండ్రు|ಪೋಷಕ|ಅಮ್ಮ|ಅಪ್ಪ|രക്ഷിതാ|അമ്മ|അച്ഛൻ|অভিভাবক|বাবা|વાલી|મમ્મી|પપ્પા|ਮਾਪੇ|ਪਿਤਾ|ଅଭିଭାବକ|ବାପା|पालक|அம்மா|அப்பா",
}
YES = r"ஆம்|ஆமா|சரி|అవును|సరే|ಹೌದು|ಸರಿ|അതെ|ശരി|হ্যাঁ|হাঁ|ঠিক আছে|હા|બરાબર|ਹਾਂ|ਠੀਕ|ହଁ|ଠିକ|होय|हो ना"
NO = r"இல்லை|வேண்டாம்|కాదు|వద్దు|లేదు|ಇಲ್ಲ|ಬೇಡ|അല്ല|വേണ്ട|(?<!\S)না(?!\S)|(?<!\S)ના(?!\S)|ਨਹੀਂ|ਨਾਂਹ|ନାହିଁ|(?<!\S)ନା(?!\S)|नाही|नको"
NAME_PATTERNS = [r"என் பெயர்\s+(\S+)", r"நான்\s+(\S+)", r"నా పేరు\s+(\S+)", r"నేను\s+(\S+)", r"ನನ್ನ ಹೆಸರು\s+(\S+)", r"ನಾನು\s+(\S+)",
                 r"എന്റെ പേര്\s+(\S+)", r"ഞാൻ\s+(\S+)", r"আমার নাম\s+(\S+)", r"আমি\s+(\S+)", r"મારું નામ\s+(\S+)", r"હું\s+(\S+)",
                 r"ਮੇਰਾ ਨਾਮ\s+(\S+)", r"ਮੈਂ\s+(\S+)", r"ମୋ ନାମ\s+(\S+)", r"ମୁଁ\s+(\S+)", r"माझं नाव\s+(\S+)", r"माझे नाव\s+(\S+)", r"मी\s+(\S+)\s+आहे"]
NOT_NAMES = set("மாணவர் ஆசிரியர் பெற்றோர் విద్యార్థి ఉపాధ్యాయుడిని ఉపాధ్యాయురాలిని ವಿದ್ಯಾರ್ಥಿ ಶಿಕ್ಷಕ വിദ്യാർത്ഥി അധ്യാപകൻ ছাত্র শিক্ষক "
                "વિદ્યાર્થી શિક્ષક ਵਿਦਿਆਰਥੀ ਅਧਿਆਪਕ ଛାତ୍ର ଶିକ୍ଷକ विद्यार्थी शिक्षक पालक".split())


def say(key: str, lang: str, **kw) -> str:
    table = P.get(lang) or P["en"]
    return table.get(key, P["en"][key]).format(**kw)


def role_name(role: str, lang: str) -> str:
    names = ROLE_NAMES.get(lang, ROLE_NAMES["en"])
    return names[("student", "teacher", "parent").index(role)]


def role_in(text: str) -> str | None:
    for r in ("parent", "teacher", "student"):
        if re.search(ROLE_WORDS[r], text):
            return r
    return None


def yes_no(text: str) -> str | None:
    if len(text.split()) > 5:
        return None
    if re.search(NO, text):
        return "no"
    if re.search(YES, text):
        return "yes"
    return None


def name_in(text: str) -> str | None:
    for pat in NAME_PATTERNS:
        m = re.search(pat, text)
        if m:
            n = m.group(1).strip(" ,.!?।")
            n = re.sub(r"(ஆகும்|அని|అని|ಆಗಿದೆ|ആണ്|છે|ਹੈ|ଅଟେ|आहे)$", "", n)
            if n and n not in NOT_NAMES and len(n) >= 2:
                return n
    return None
