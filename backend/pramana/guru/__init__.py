"""Guru, the voice-first Socratic maths teacher of Pramāṇa Bodhi, built on the Pramana engine.

Modules
-------
curriculum      Class 7-9 maths concept graph (fractions, percentages, linear equations)
spoken          Reads numbers and fractions out of spoken English, Hindi and Hinglish
problems        Generates problems with exact answers computed by code (fractions.Fraction)
misconceptions  Library of named misconceptions, each with a deterministic signature
diagnosis       Evidence-accumulating diagnosis: slip vs. speech error vs. persistent misconception
contexts        Local contexts (cricket, market, farm, kitchen, cycle) for the same concept
memory          Persistent learner memory: misconception profile, revisits across lessons
session         The Socratic lesson state machine (teach, ask, probe, remediate, re-check)
grounding       Evidence lane: textbook passages with verified quotes vs. illustrative examples
teacher         Teacher Intelligence Studio: class analytics and spoken questions about the class
"""
