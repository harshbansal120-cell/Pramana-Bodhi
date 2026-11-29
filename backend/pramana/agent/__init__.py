"""The voice agent: one conversational interface for students, teachers and parents.

users   the three roles (students live in `students`; teachers and parents in `users`, with guardianships)
tools   what each role may hear about, as number-exact snapshots, and deterministic fallback answers
brain   utterance -> structured plan (LLM, or rules fallback) -> verified action -> spoken reply
routes  /api/agent/*
"""
