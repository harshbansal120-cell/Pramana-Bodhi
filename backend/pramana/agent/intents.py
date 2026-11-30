"""Meaning-based intent matching for when no AI model is available (or it fails).

Instead of one fixed phrase per action, each action has many example phrasings (English, Hinglish, Hindi). An utterance is
compared with all of them by character n-gram similarity (TF-IDF cosine), so rephrasings, word order, spelling variants
and mixed scripts still land on the right action: "meri padhai kaisi chal rahi hai", "am I getting any better",
"मेरी प्रगति बताओ" all reach `progress`. With an AI model configured, the model understands by meaning and this is not used.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache

EXAMPLES: dict[str, dict[str, list[str]]] = {
    "student": {
        "progress": ["how am i doing", "kitna seekh liya maine", "meri padhai kaisi chal rahi hai", "am i getting better", "how good am i at maths now",
                     "मेरी प्रगति बताओ", "what is my score so far", "kya main improve kar raha hoon", "how far have i reached", "मैं कैसा कर रहा हूँ"],
        "explain": ["i still don't get it", "explain it again please", "samajh nahi aaya phir se samjhao", "can you teach me this properly",
                    "picture se samjhao", "show me with a diagram", "isko aasaan tarike se samjhao", "मुझे समझ नहीं आया फिर से समझाओ",
                    "make me understand this concept", "teach it in a different way", "i am confused about this topic", "kuch samajh nahi aa raha",
                    "explain like i am in class 5", "draw it for me", "dikha ke samjhao", "can you show me a picture of it", "show it visually"],
        "simpler": ["too hard", "make it easier", "thoda aasaan sawaal do", "this is difficult give me an easy one", "आसान सवाल दो", "easy question please"],
        "hint": ["give me a clue", "help me a little", "ek hint do", "koi tip do", "i am stuck give me a small hint", "मदद करो", "thodi madad karo"],
        "repeat": ["say that again", "what did you say", "phir se bolo", "i didn't hear you", "repeat the question", "दोबारा बोलो", "sorry come again",
                   "sawaal phir se sunao", "once more please"],
        "why": ["why does this work", "why do we do that", "iska reason kya hai", "kyun aisa hota hai", "what is the logic behind it", "ऐसा क्यों होता है"],
        "stop": ["i want to stop", "that is enough for today", "bas aaj ke liye", "let us end here", "मुझे अब बंद करना है", "bye guru", "khatam karte hain"],
        "show_solution": ["show me the answer", "just tell me the solution", "jawab batao", "how do you solve it", "solve it for me", "हल बताओ"],
        "dont_know": ["i have no idea", "pata nahi", "i don't know this", "mujhe nahi aata", "मुझे नहीं पता", "no clue"],
        "speech_practice": ["i want to improve my pronunciation", "help me speak english better", "bolne ki practice karni hai", "check how i speak",
                            "मेरा उच्चारण ठीक करो", "reading practice karwao"],
        "study_today": ["what should i study today", "aaj kya padhun", "what is my plan for today", "what should i work on now", "आज मुझे क्या पढ़ना चाहिए",
                        "aaj ka plan batao", "aaj kya padhna hai", "mujhe kya padhna chahiye", "next kya padhun"],
        "my_homework": ["do i have any homework", "what is due this week", "mera homework kya hai", "any pending assignments", "होमवर्क बाकी है क्या"],
        "my_journey": ["what have i learned so far", "show my learning journey", "what is my next goal", "which mistakes have i fixed", "maine kya kya seekha"],
        "mixed_practice": ["give me mixed questions", "revision karwao", "let me revise everything", "mix questions from all topics", "sab topics ka revision", "i should revise all my topics", "revise karna hai"],
        "catch_up": ["i was absent yesterday what did i miss", "main chhutti pe tha kya chhoota", "help me catch up", "मैं स्कूल नहीं गया था क्या छूटा"],
        "recovery_path": ["where should i start", "my basics are weak", "kahan se shuru karun", "what should i learn first", "neev mazboot karni hai"],
        "teach_back": ["let me explain it to you", "can i explain it in my own words", "main samjhaun aapko", "मैं समझाऊँ"],
        "chitchat": ["hello", "how are you", "i am scared of exams", "thank you guru", "exam se dar lag raha hai", "good morning", "namaste"],
        "thinking_profile": ["how do i think", "where do i make mistakes", "main kaise sochta hoon", "meri galtiyan kahan hoti hain",
                             "मैं कैसे सोचता हूँ", "what kind of mistakes do i make", "what are my weak points in thinking"],
        "start_assessment": ["i want to take a mock exam", "give me a quiz", "mock test dena hai", "mujhe test dena hai", "start a diagnostic test",
                             "मुझे टेस्ट देना है", "let me take a practice exam", "exam ki practice karni hai"],
        "reading_help": ["i cannot read", "mujhe padhna nahi aata", "please read it out to me", "padh kar sunao", "मैं पढ़ नहीं सकता",
                         "reading is hard for me", "padhne mein dikkat hoti hai"],
    },
    "teacher": {
        "class_question": ["which topics is my class weak in", "where are students struggling", "kaunse concept mein bachche kamzor hain",
                           "how is the class doing in fractions", "what misconceptions do you see", "which concept is hardest for them",
                           "क्लास किस टॉपिक में कमज़ोर है", "what are the common mistakes"],
        "interventions_report": ["which students need extra help", "who is falling behind", "kis bachche ko madad chahiye", "any students at risk",
                                 "कौन से बच्चे पीछे हैं", "kaun se bachche peeche hain", "peeche reh gaye bachche", "which children are lagging behind",
                                 "kisko extra help chahiye", "who needs attention", "kamzor bachche kaun hain", "who is struggling the most"],
        "weekly_report": ["summarise this week", "give me the weekly summary", "is hafte class ne kya kiya", "this week's report"],
        "class_recommendations": ["what should i teach tomorrow", "what do you suggest i do next", "kal kya padhaun", "any teaching advice",
                                  "what should i reteach", "मुझे आगे क्या पढ़ाना चाहिए"],
        "lesson_plan": ["plan tomorrow's lesson", "make a lesson plan for percentages", "help me plan a class on fractions", "lesson plan banao",
                        "पाठ योजना बनाओ"],
        "parent_updates": ["send updates to parents", "draft messages for parents", "parents ko progress batao", "write progress reports for parents"],
        "outcomes_report": ["are my students really learning", "is the app working", "show learning outcomes", "kya bachche sach mein seekh rahe hain"],
        "pair_students": ["make pairs for group work", "group the students", "jodiyan banao", "pair strong and weak students"],
        "read_messages": ["any messages from parents", "read my messages", "koi message aaya", "did any parent write"],
        "load_demo": ["load the demo class", "show me with sample students", "demo class dikhao"],
        "add_content": ["i want to add content", "upload notes for my class", "content add karna hai", "pdf upload karni hai",
                        "मुझे content add करना है", "add a video lesson", "study material daalna hai", "add textbook chapter"],
        "mark_attendance": ["take attendance", "haziri lagao", "everyone is present today", "mark the attendance for today"],
        "help": ["what can you do", "how do i use this", "aap kya kya kar sakte ho", "help me use this app"],
        "chitchat": ["good morning", "thank you", "how are you", "hello"],
    },
    "parent": {
        "child_question": ["how is my son doing", "beta padhai mein kaisa hai", "how is she doing in maths", "is my child improving",
                           "बच्चे की पढ़ाई कैसी चल रही है", "how does my child think", "what is he weak in", "uski samajh kaisi hai",
                           "mere bete ke baare mein batao", "how does she understand things", "is he good at fractions",
                           "मेरा बेटा कैसा पढ़ रहा है", "मेरी बेटी की पढ़ाई", "बच्चा कैसा कर रहा है"],
        "weekly_summary": ["what did my child learn this week", "is hafte kya seekha", "this week's update", "इस हफ्ते क्या सीखा"],
        "home_activities": ["how can i help at home", "ghar par kya karaun", "what should we practise at home", "घर पर कैसे मदद करूँ"],
        "school_update": ["has he done his homework", "is she attending school", "any exams coming", "how much did he study", "homework kiya kya"],
        "check_replies": ["did the teacher reply", "teacher ka jawab aaya kya", "any message from the teacher"],
        "help": ["what can you do", "how does this work", "aap kya kar sakte ho"],
        "chitchat": ["hello", "thank you", "namaste", "good evening"],
        "why_struggling": ["why is he struggling in maths", "use maths mein mushkil kyun ho rahi hai", "why are her marks low",
                           "what exactly is his problem", "usko samajh kyun nahi aata", "वह गणित में कमज़ोर क्यों है"],
        "attendance_report": ["is my child going to school regularly", "kya woh roz school jaata hai", "how many days was he absent",
                              "attendance kaisi hai", "kitne din chhutti li", "क्या वह रोज़ स्कूल जाता है"],
        "absence_info": ["what happened when he was absent", "jab woh absent tha tab kya padhaya", "what did she miss while away",
                         "chhutti ke din kya chhoot gaya"],
        "homework_status": ["what homework does my child have today", "aaj ka homework kya hai", "has she completed her homework",
                            "kaunsa homework baaki hai", "आज का होमवर्क क्या है"],
        "compare_tests": ["compare his last two tests", "pichhle do test ki tulna karo", "are her marks going up", "test mein sudhaar hua kya"],
        "achievements": ["what did he do well", "usne kya achha kiya", "any achievements this month", "show me what she has mastered",
                         "kis cheez mein shabaashi milni chahiye"],
        "weekly_briefing": ["give me the weekly briefing", "is hafte ki report sunao", "what happened this week", "weekly report please",
                            "इस हफ्ते की रिपोर्ट सुनाओ"],
        "talk_to_teacher": ["i want to talk to his maths teacher", "teacher se baat karni hai", "i want to meet the teacher",
                            "teacher se milna hai", "request a parent teacher meeting", "टीचर से मिलना है"],
        "child_journey": ["what is my child learning", "woh kya seekh raha hai", "which chapters does she understand",
                          "kaunse chapter mein kamzor hai", "show his learning journey"],
        "child_thinking": ["how does my child think", "what is his learning style", "mera bachcha kaise sochta hai", "is she intelligent",
                           "uska dimaag kaisa hai", "what type of learner is he"],
        "parent_overview": ["how is my child doing right now", "overall kaisa chal raha hai", "give me a quick summary of my son",
                            "sab kuch batao bachche ke baare mein"],
    },
}


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\wऀ-෿ ]", " ", (t or "").lower())).strip()


def _grams(t: str) -> Counter:
    t = f" {_norm(t)} "
    c = Counter(t[i:i + n] for n in (3, 4) for i in range(len(t) - n + 1))
    c.update(f"w:{w}" for w in t.split())               # whole words count too
    return c


@lru_cache(maxsize=None)
def _index(role: str):
    docs = [(a, _grams(e)) for a, exs in EXAMPLES.get(role, {}).items() for e in exs]
    df = Counter(g for _, d in docs for g in d)
    n = len(docs)
    idf = {g: math.log((1 + n) / (1 + k)) + 1 for g, k in df.items()}
    vecs = []
    for a, d in docs:
        v = {g: c * idf[g] for g, c in d.items()}
        vecs.append((a, v, math.sqrt(sum(x * x for x in v.values()))))
    return vecs, idf


def match(role: str, text: str, threshold: float = 0.42) -> tuple[str, float] | None:
    """Best action for this utterance by meaning, or None if nothing is close enough (or two actions tie)."""
    vecs, idf = _index(role)
    if not vecs or not _norm(text):
        return None
    q = {g: c * idf.get(g, 1.0) for g, c in _grams(text).items()}
    qn = math.sqrt(sum(x * x for x in q.values())) or 1.0
    best: dict[str, float] = {}
    for a, v, vn in vecs:
        sim = sum(q[g] * v[g] for g in q if g in v) / (qn * (vn or 1.0))
        best[a] = max(best.get(a, 0.0), sim)
    ranked = sorted(best.items(), key=lambda x: -x[1])
    (a1, s1), (a2, s2) = ranked[0], (ranked[1] if len(ranked) > 1 else ("", 0.0))
    if s1 >= threshold and s1 - s2 >= 0.04:
        return a1, round(s1, 3)
    return None
