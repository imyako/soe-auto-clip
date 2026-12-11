# SOE Skill: Performance Learning

Keep evidence classes separate:
1. Scan exposure: what was observed, not a positive or negative preference.
2. Creator review: Keep/Reject, the strongest signal about the creator's editorial taste.
3. Published outcome: creator-authorized analytics linked to a known SOE output and a mature comparable reporting window.
4. Operational QA: render failures, caption quality, audio checks, and metadata validation; not audience preference.

Record source features, style tags, duration bands, creator, format, trend evidence, and scan recurrence. Personalize ranking only from creator choices and sufficiently mature linked performance cohorts. Use smoothing and bounded adjustments; one vote or one successful post must not dominate. Make feedback idempotent and show evidence/sample sizes.

## Validate preference learning
- Use the local learning summary's `evaluation` to compare preference-only ranking against neutral (0.5). A score is the fraction of kept/rejected holdout pairs ranked in the right order, with ties counting half.
- Train on earlier explicit clip votes only and evaluate later ones. Report “collecting feedback” if either split lacks both choices or there are fewer than eight training and four evaluation votes. Raw votes, timestamps, and clip identifiers are not included in this report.
- The report is read-only. It neither changes weights nor verifies who reacted, creator approval, end-to-end editing quality, or performance on new streams. Seek a separate source-level test for those claims.
