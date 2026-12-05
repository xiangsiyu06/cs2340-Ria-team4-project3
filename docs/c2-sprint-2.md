# C2 major switch

Open **Compare majors** in chat or from a degree progress result. Select a
current program and a target program from different majors, then enter completed
course codes once. Program choices include the catalog year and concentration.

Results reuse the C1 matcher for both programs. They show how the same courses
apply to the target, which courses were unused, the requirements still needed,
and links to the original catalog or PDF. The credit estimate covers the loaded
course-specific requirements. Semester estimates round up at 12 credits per
term. If credit data is incomplete, the estimate is unavailable for that program.
Use **Ask a follow-up** to take a summary into chat or **Print or save PDF** to
save the comparison using the browser’s print dialog.

The comparison itself needs no model key. A deployment needs the C1 migration
and reviewed planner requirements for at least two majors. Import each official
catalog source, run `python manage.py extract_requirements <source_id>` with the
team’s model configuration, and review the imported groups in Django admin. Chat
follow-ups use the existing RAG service and its provider settings.

## Five known inputs and expected results for US9

Use a clearly labeled fixture subset for exact arithmetic. The Mechanical
Engineering General sample lists MATH 1551 (2), MATH 1552 (4), CS 1371 (3), and
ME 3058 (3). The Industrial Engineering General sample lists MATH 1551 (2),
MATH 1552 (4), CS 1301 (3), ISYE 2027 (3), ISYE 3133 (3), and ISYE 4106 (4).
These are selected rows from the [ME catalog](https://catalog.gatech.edu/programs/mechanical-engineering-general-bs/)
and the [IE catalog](https://catalog.gatech.edu/programs/industrial-engineering-general-bs/).

| Question or test input | Expected fixture result |
| --- | --- |
| Switching from ME to IE, do `math1551, MATH 1552, ME-3058` count? | Both math courses count toward IE calculus. ME 3058 is unused. ME has 3 credits left and IE has 13, a change of +10 credits and +1 estimated semester. |
| What if I have also completed `CS 1301`? | Add CS 1301 to the previous input. It counts toward IE computing. ME still has 3 credits left and IE has 10, a change of +7 credits and zero estimated semesters. |
| What if I reverse the comparison with the first course list? | IE has 13 credits left and ME has 3, a change of −10 credits and −1 estimated semester. ME 3058 applies to the ME lab requirement. |
| What if I enter the same calculus course twice? | Submit `MATH 1551, math-1551, MATH 1552` from ME to IE. The result shows two entered courses. The math courses give 6 credits toward each program. |
| What if I enter `Calculus I` instead of a course code? | The form stays open with an inline message asking for a subject and number. It preserves the selections and shows no comparison. |
