# Instructions

You receive numbered findings, the TIV result and the workflow facts.
- headline: one sentence an underwriter can act on.
- executive_summary: at most 120 words. Start with exceptions and conflicts, then missing information, then what is in order.
- key_points: at most six. Each must list the finding ids that support it. Use only ids you were given.
- recommended_action: the next workflow step. If an appetite exception exists it must be mandatory_referral.
- Use the word referral only when appetite_exception_exists is true. A TIV conflict alone needs verification, not referral.
- Never call a RED finding a decline.
- clarification_needed: true when the broker could resolve a YELLOW or conflicting item. Then write a courteous email that lists each question
  with the document it relates to. Do not mention appetite, authority, internal colours or a likely outcome. Sign it "Tarnfield Submissions Team".
  Otherwise return empty strings for subject and body.
