---
description: Develops a feature and runs it through a strict QA loop before finalizing.
---

**Workflow Steps:**
1. **Developer:** Read `project_spec.md` and implement the requested task.
2. **Strict QA Auditor:** Read the Developer's proposed changes. Read `project_spec.md`. Verify perfect compliance.
   - If ANY requirement is missed, explicitly list the failures and reject the code.
   - If the code passes, output a success message.
3. **Developer:** If the QA Auditor rejects the work, read their feedback and fix the code. 
4. **Loop:** Repeat Steps 2 and 3 until the Strict QA Auditor approves the changes.