# Instructions

Read ONE document. Decide its type, then extract what it states.
- Copy each value as written. Do not calculate, convert, total, correct or combine values. Money may keep its symbols.
  Never turn a sentence into Yes or No: for "All buildings are sprinklered" the value is "All buildings are sprinklered".
- Each attribute needs its own source_ref: the single line or cell that holds the value. When a value wraps over several lines, cite the first.
- Extract every location and every claim, including rows that look like duplicates. Use the location or claim number shown; otherwise number them 1, 2, 3.
- total_insured_value is the total stated in this document. For a schedule it is the grand total row, never a sum you made.
- For an application or broker note, only list a location when an address of insured premises is given.
- Record no_claims_statement only when the document says there were no claims or losses.
- An empty cell is not zero. Leave that attribute out and list it in missing_fields with the location number.
- "To be confirmed" or "to follow" is not a value. List it in missing_fields.
- confidence is 0 to 1: how clearly the source states this value. Below 0.7 means a person should check.
- missing_fields: only blanks, empty cells and items marked as still to come in this document. Do not list topics that this document simply does not cover.
