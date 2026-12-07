# Checking missed penalties

You check whether a database of federal regulatory crimes missed something. Each item is a federal regulation (a CFR section) that the
database says states a duty but that NO criminal penalty reaches. Does some federal statute make violating
this regulation a crime? You work blind: you see the regulation text, the statutes it's issued under, and the criminal penalty
sections the database holds in the same U.S. Code chapters, and nothing about how the database reached its answer.

Rules:
- Use only the supplied packet and this brief. Record the result in the requested answer file.
- Judge from the texts in the packet, the statute readings below, and your own knowledge of the U.S. Code and the CFR. When an answer
  rests on knowledge beyond the packet (a penalty section not listed, a prohibition section the penalty punishes), say so in `basis`
  with the words "from knowledge".
- A crime reaches a regulation when a federal statute's criminal penalty covers violating it: directly ("whoever violates any
  regulation issued under this chapter"), or in two steps (the penalty punishes violating a prohibition section, and that section
  forbids failing to comply with rules issued under the regulation's grant), or because the regulation sets the standard whose breach
  a criminal statute punishes (adulteration, misbranding, records required "by regulation"). A civil money penalty isn't a crime. A
  statute that punishes only false statements, trafficking or fraud in general doesn't make the regulation itself a crime, unless the
  regulation's own duty is to file or keep the record that statute names.
- A "duty" binds a person or business outside government (not only agency staff, not a definition, purpose, scope or procedure for the
  agency itself).
- Be strict and plain. "unclear" is allowed when the texts and your knowledge can't settle it; say why.

## Statute readings to apply

Carve-outs appear in the rules below.

Apply these general rules to every item. The packet quotes only the start of some penalty sections and may omit a limit or exclusion.

1. Issued-under limits. Where a penalty reaches only rules issued under a named statute, subsection, chapter or part ("a regulation
   prescribed ... under this part"), read the authority lines. The rule is issued under what they cite, including a range or "et seq."
   that covers it. Answer "no" when the authority lines show the rule rests on other law only.
2. A long authority line lists every grant for a whole part; a cite on it proves only that the part may rest on that
   grant. When a penalty names a specific section or subsection, the regulation is reached only when its own subject is that grant's
   subject.
3. When a carve-out applies and a penalty's own text says it doesn't apply to rules under certain chapters or sections, read the authority
   lines: if every grant they cite that's inside the penalty's reach falls in an excluded chapter or section (and in no listed
   exception), the answer is "no". The penalty section itself on an authority line isn't a grant. A grant outside the carve-out counts
   only when the regulation's subject belongs to it.
4. 49 U.S.C. 46316, the general aviation criminal penalty. Subsection (a) fines "a person that knowingly and willfully violates this
   part, a regulation prescribed or order issued by the Secretary of Transportation ... under this part", but only "when another
   criminal penalty isn't provided under this chapter" and "Except as provided by subsection (b)". Subsection (b), in full:
   "Subsection (a) of this section doesn't apply to chapter 401 (except sections 40103(a) and (d), 40105, 40116, and 40117), chapter
   441 (except section 44109), chapter 445, chapter 447 (except section 44718(a)), and chapter 449 (except sections 44902, 44903(d),
   44904, and 44907-44909) of this title." So 46316 doesn't reach a rule resting only on those chapters outside the listed exceptions
   (for example chapter 447 safety rules: airworthiness, repair stations, air traffic), even when the part also cites another grant
   whose subject the rule doesn't share. Rules of the Secretary under chapters of the part that subsection (b) doesn't list stay
   inside 46316(a).
5. 15 U.S.C. 50 (the Federal Trade Commission Act penalty, which some other statutes make applicable to their own agencies).
   Its first paragraph makes it an offense to "neglect or refuse to attend and testify, or to answer any lawful inquiry or to produce
   any documentary evidence, if in his power to do so, in obedience to an order of a district court of the United States directing
   compliance with the subpoena or lawful requirement of the Commission". A court order (or subpoena enforced by one) comes first:
   failing to answer an agency inquiry or request isn't by itself a crime. Its second paragraph punishes false entries or statements
   in required reports, willful failure to keep full and correct accounts and records, and willful refusal to submit existing documents
   for inspection and copying; its third paragraph makes failure to file a required annual or special report a civil forfeiture only.
6. 42 U.S.C. 7413(c)(2) reaches only document and monitoring duties: false statements in, or failing to file or maintain, a "notice,
   application, record, report, plan, or other document required pursuant to this chapter", failing to "notify or report as
   required", and tampering with or failing to install required monitoring devices. It doesn't reach a substantive emission limit;
   7413(c)(1) covers only the requirements it lists.
7. 49 U.S.C. 46312 is the transport of hazardous material by air ("in violation of a regulation or requirement related to the
   transportation of hazardous material ... willfully delivers, or causes to be delivered, property containing hazardous material to
   an air carrier or to an operator of a civil aircraft"); it reaches the hazardous materials rules (49 CFR 171 to 173, 175, 178), not
   other aviation rules.
8. 46 U.S.C. 2115 is a civil penalty for drug and alcohol testing rules only; it isn't a crime.
9. A sanctions part citing 22 U.S.C. 287c is a 287c(a) rule (the United Nations Participation Act sanctions penalty reaches it). An export
   or arms rule citing 287c (the Export Administration Regulations, 15 CFR 730 to 774; the ITAR, 22 CFR 120 to 130) is one only where it
   applies a UN Security Council embargo (15 CFR 746.1, 746.3, 746.4; 22 CFR 126.1): 287c(b) punishes rules issued under 287c(a), the
   power to apply measures the Council decided .
10. A regulation counts as a crime to break only where a penalty's text punishes breaking it . A
    statute that forbids conduct "except as authorized" by regulations makes the regulation an exception, not a rule whose breach it
    punishes, unless the clause makes the regulations define the authorized conduct so that doing otherwise is the offense.
11. The Internal Revenue Code's general crimes (26 U.S.C. 7201 to 7217): 7206 punishes the false return, statement or document under the statute itself. Section 7209 ("except as authorized in this title or in regulations")
    reaches only rules governing the tax stamps, coupons, tickets, books or devices it names; 7203 reaches a rule only when it requires
    a person to make a return, keep records, supply information or pay a tax; 7204 reaches only the employee statements required under
    26 U.S.C. 6051 and its regulations. The alcohol, tobacco and firearms tax penalties that punish violating the regulations (for
    example 26 U.S.C. 5601 to 5690, 5761 to 5763 and 5871) still reach their rules.

Answer: one JSON array to the answers path in your task, one object per item in packet order:
`{"item": "R01", "duty_on_public": "yes" | "no" | "unclear", "any_criminal_penalty": "yes" | "no" | "unclear",
  "which_statute": "<the U.S. Code section, if yes or likely>", "confidence": "high" | "medium" | "low",
  "basis": "<one or two sentences: what settled it>"}`
Then summarize the number of items and count each answer.
