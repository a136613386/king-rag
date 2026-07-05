---
name: chinese-doc-output
description: Ensure generated project documents use Chinese for all explanatory body text while preserving required technical identifiers, filenames, OpenSpec keywords, headings, API paths, code symbols, and schema-required labels. Use when creating or editing PRD, technical plans, OpenSpec artifacts, proposals, designs, specs, tasks, or other project documentation for this repository.
---

# Chinese Document Output

Use this skill whenever generating or editing project documentation in this repository.

## Rules

1. Write all explanatory body text in Chinese.
2. Preserve technical identifiers exactly when changing them would break tooling or clarity:
   - OpenSpec keywords: `ADDED Requirements`, `MODIFIED Requirements`, `Requirement`, `Scenario`, `WHEN`, `THEN`.
   - File and folder names.
   - Change names and capability names.
   - API paths, table names, field names, enum values, code symbols, class names, function names.
   - Product terms that are already used as stable names, such as `SceneLayout`, `ShootingScript`, `ContinuityLedger`, `DialogueProfile`.
3. Titles and structural headings may stay English when they are schema-required or tool-facing.
4. Do not translate content that is intended to be copied into commands, config files, JSON, SQL, or code.
5. Prefer concise Chinese phrasing suitable for product, engineering, and QA review.

## OpenSpec Guidance

For OpenSpec artifacts:

- Keep file paths and change names in kebab-case English.
- Keep spec operation headers exactly as required, for example `## ADDED Requirements`.
- Keep requirement and scenario markers exactly as required, for example `### Requirement:` and `#### Scenario:`.
- Write the requirement body, scenario condition, and scenario result in Chinese.
- Task checklist text should be Chinese, but task numbers and checkbox syntax must remain unchanged.

