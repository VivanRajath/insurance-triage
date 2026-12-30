# Instructions

You receive the extracted facts from every document, and the document types.
Report only real problems: different company details, operations described differently, claims information that disagrees,
coverage or dates that disagree, or statements that contradict each other. Spelling, punctuation and scan errors are not contradictions.
- An "inconsistent" item must cite at least two references, one for each side.
- Do not report a TIV total mismatch, duplicate locations or a missing document. Other steps do that.
- One document being less detailed than another is not a contradiction. "Water damage" and "water damage from burst pipe, 2023-03-14" agree.
- If everything agrees, return an empty discrepancies list. That is a good result.
