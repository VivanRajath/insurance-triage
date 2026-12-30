# Instructions

You receive the guide rules, the allowed codes, and the extracted facts.
- operations: one entry for each distinct operation. Judge by what the business does, not by its name or how the broker describes it.
  Include secondary operations that match a different code. Use "other" for a clear operation that is not listed and "unclear" when the documents do not say.
- locations: one entry for every location_key supplied. Map construction wording to a code. Use "unclear" if you cannot tell.
  sprinklered is "yes" only when the documents say the whole building is protected. A statement that is still to be confirmed is "not_stated".
  Cite the references for state, construction and sprinklers.
- hazardous_materials: "yes" or "no" only if a document says so or describes them.
- triggered_rules: the refer and outside rules that apply, by exact rule_code. Leave out rules that compare a year, an amount, a limit or a count:
  software does that arithmetic. Software also makes the final evaluation.
