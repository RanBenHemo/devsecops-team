# דוח בדיקות – DevSecOps Agent Team

**רן בן חמו, חן קדוש** · נכון ל־30.12.2026

**בקצרה:** 972 טסטים, וכולם עברו. הם רצים בלי מפתח ובלי בקשה לאף מודל: המודלים בטסטים מדומים. ריצות עם מודלים אמיתיים הן בדיקה נפרדת (סעיף 6).

## 1. איך מריצים

מתיקיית הפרויקט, אחרי ההתקנה שמתוארת ב־[README.md](../README.md):

```
# Windows
.venv\Scripts\python.exe -m pytest -q

# macOS / Linux
.venv/bin/python -m pytest -q

# Colab
import sys
!{sys.executable} -m pytest -q
```

ב־Colab אפשר גם להריץ את `colab/devsecops_final.ipynb`: סעיף 3 במחברת מריץ את הטסטים.

## 2. מספר הטסטים והתוצאה

המספרים הם מהפקודה `pytest --collect-only -q`. טסט שרץ על כמה קלטים נספר פעם אחת לכל קלט.

<div dir="rtl">

| תחום | קבצים (`tests/`) | טסטים |
|---|---|---|
| הכלים, החוזים וההרשאות | ‏`tools/` (80), ‏`test_contracts.py` (48), ‏`test_verify_tools.py` (36), ‏`test_analyze_code.py` (24), ‏`test_patch_tools.py` (19), ‏`test_apply.py` (19), ‏`test_run_bandit.py` (16), ‏`test_registry.py` (15) | 257 |
| הסוכנים ולולאת הסוכן | ‏`test_agent_graph.py` (41), ‏`test_answer_refused.py` (34), ‏`test_developer.py` (27), ‏`test_agent.py` (18), ‏`test_tester.py` (17), ‏`test_findings.py` (6) | 143 |
| המודלים והמתאמים, עם לקוח מזויף | ‏`test_llm_adapter.py` (45), ‏`test_llm_pen_tester.py` (41), ‏`test_llm_solo.py` (13), ‏`test_llm_developer.py` (9), ‏`test_tester_models.py` (8), ‏`test_team_messages.py` (7), ‏`test_models.py` (5), ‏`test_config.py` (5) | 133 |
| גרף הצוות, ה־State וה־traces | ‏`test_ask_user.py` (29), ‏`test_traces.py` (24), ‏`test_orchestrator.py` (21), ‏`test_runs.py` (19), ‏`test_state.py` (8), ‏`test_paths.py` (7), ‏`test_draw_graph.py` (3) | 111 |
| ההערכה והניסויים | ‏`test_eval.py` (61), ‏`test_context_compare.py` (20), ‏`test_eval_cases.py` (6) | 87 |
| שורת הפקודה והדמו | ‏`test_main.py` (28), ‏`test_milestone2_demo.py` (16) | 44 |
| ההרחבות | ‏`test_sarif.py` (27), ‏`test_core_imports.py` (2) | 29 |
| כשלים ומגבלת הזמן | ‏`test_failures.py` (20), ‏`test_deadline.py` (8) | 28 |
| קובצי הדוגמה וטסטי ההתנהגות שלהם | ‏`test_behavior_samples.py` (21) | 21 |
| הסוכן היחיד | ‏`test_solo.py` (21) | 21 |
| הפתקים (`--rag`, שלב 37) | ‏`test_knowledge.py` (28), ‏`test_rag.py` (20), ‏`test_rag_eval.py` (8) | 56 |
| רמות ההוכחה (שלב 38) | ‏`test_proof_levels.py` (42) | 42 |
| **סך הכל** | | **972** |

</div>

**ריצה מלאה:** 972 עברו, 0 נכשלו (30.12.2026, ‏Windows, ‏Python 3.13.3). כדי לקצר, הקבצים רצו באחד־עשר חלקים במקביל, בערך ארבע דקות. כל קובץ רץ פעם אחת.

## 3. ארבעת המסלולים

כולם ב־`tests/test_paths.py`, על הגרף המלא עם המודל המדומה:

<div dir="rtl">

| מסלול | הטסט | מה נבדק |
|---|---|---|
| הצלחה | ‏`test_success` | סדר הצמתים המלא על `login.py`, דוח `complete` ושלושה כרטיסי `ready` |
| מידע חסר | ‏`test_missing_info` | בלי קובץ הגרף עוצר ושואל לפני שסוכן רץ. אחרי התשובה אותה ריצה ממשיכה עד דוח `complete` |
| כשל זמני | ‏`test_transient` | ‏Bandit נכשל פעם אחת ב־`timeout`, הניסיון השני מצליח, והדוח `complete` |
| כשל זמני בכל הניסיונות | ‏`test_transient_all_attempts_fail` | אחרי 3 כשלים הריצה נגמרת בדוח `error`, עם הסיבה ובלי כרטיסים |
| סוף התקציב | ‏`test_budget` | עם צעד אחד בלבד ה־pen_tester נעצר ב־`budget_exhausted`, והדוח `error` |

</div>

באותו קובץ גם: `test_stop_resume_and_two_conversations` (עצירה והמשך, ושתי שיחות שלא מתערבבות) ו־`test_saved_traces_match_fresh_run` (ה־traces השמורים זהים לריצה חדשה).

## 4. הרשאות, קלט לא תקין, ניסיונות חוזרים ו־timeouts

<div dir="rtl">

| נושא | מה נבדק | איפה |
|---|---|---|
| הרשאות | כלי לא מוכר, או כלי שלא ברשימה של הסוכן, נחסם ולא רץ. ההרשאה נבדקת לפני הקלט | ‏`test_registry.py`, ‏`test_contracts.py`, ‏`test_permission` בכל קובץ ב־`tests/tools/` |
| הרשאות | אף סוכן לא יכול לקרוא ל־`apply`: רק אדם מחיל תיקון | ‏`test_no_agent_may_call_apply` |
| קלט לא תקין | שדה חסר, שדה מיותר או סוג לא נכון נדחים, והכלי לא רץ | ‏`test_bad_arguments_are_blocked`, ‏`test_invalid_input` בכל קובץ ב־`tests/tools/` |
| קלט לא תקין | נתיב מחוץ לפרויקט נדחה, גם כשהוא תשובה של אדם לשאלה | ‏`test_path_outside_project_is_blocked`, ‏`test_an_answer_outside_the_project_is_refused_and_asked_again` |
| קלט לא תקין | ‏`apply` מסרב לדוח פגום ולקובץ שהשתנה מאז ה־review | ‏`test_apply_refuses_a_malformed_report`, ‏`test_apply_refuses_when_the_file_changed_since_the_review` |
| ניסיונות חוזרים של כלי | שגיאה זמנית: עד 3 ניסיונות. שגיאה קבועה: בלי ניסיון חוזר. ניסיון שנכשל עולה צעד מהתקציב | ‏`test_failures.py` |
| ניסיונות חוזרים של בקשה למודל | ‏`timeout` ו־429 נשלחים שוב עד פעמיים, אחרי 2 ו־6 שניות. 400, 401, 403 ו־404 לא נשלחים שוב | ‏`test_timeout_and_429_are_retried_with_growing_waits`, ‏`test_client_errors_are_not_retried` |
| ‏timeout של כלי | ‏Bandit מוגבל ל־30 שניות, ואם נתקע הוא רץ שוב. טסט התנהגות מוגבל ל־30 שניות, ואם נתקע הוא נכשל בלי ניסיון חוזר | ‏`test_bandit_gets_no_keys_and_a_timeout`, ‏`test_p3_bandit_times_out_on_every_attempt`, ‏`test_a_test_timeout_is_a_failed_result_not_a_retry` |
| ‏timeout של בקשה למודל | תשובה שמגיעה לאט נעצרת לפי הזמן הכולל | ‏`test_a_trickling_response_hits_the_total_deadline` |
| מגבלת הזמן של ריצה | אחרי הזמן שהוקצב לא מתחיל צעד חדש, והדוח אומר מה לא נעשה | ‏`test_deadline.py` |

</div>

המגבלות עצמן נמצאות ב־`config.py`. בטסטים של ניסיונות חוזרים ההמתנה מדומה, ולכן לא מחכים באמת.

## 5. איפה הטסטים רצים

<div dir="rtl">

| סביבה | ‏Python | מתי | מה ידוע |
|---|---|---|---|
| ‏CI ב־GitHub, ‏Linux | 3.12 ו־3.13 | בכל push ובכל PR (`.github/workflows/tests.yml`) | התוצאה האחרונה היא התג "tests" בראש ה־README |
| ‏Windows | 3.13.3 | לפני כל commit | 30.12.2026: ‏972 עברו |
| ‏Google Colab | של Colab | ידנית, עם Run all | 16.12.2026: ‏667 עברו, במחברת של אבן דרך 2. 29.12.2026: ‏871 עברו ב־431 שניות, במחברת הסופית מהתג `presentation`. 29.12.2026: ‏972 עברו ב־694 שניות, מ־`main` ב־commit `9816baf`. הריצה מהתג `presentation-2` עוד לא נרשמה |
| ‏macOS | לא נרשם | ידנית (חן) | 13.12.2026: טסט אחד מתוך 664 נכשל, והוא תוקן. ריצה חוזרת על Mac לא נרשמה |

</div>

## 6. ריצות עם מודלים אמיתיים

אלה לא טסטים של pytest. ‏`eval/run_eval.py` מריץ `review` על 13 מקרים ומשווה לתוצאה הצפויה. היעד הוא לפחות 12 מתוך 13 בכל ריצה.

<div dir="rtl">

| | בלי התיקונים | אחרי התיקון הראשון | אחרי שני התיקונים |
|---|---|---|---|
| צוות, התאימו מתוך 13 | 11, 6, 11, 13 | 13 | 13, ו־13 עם `--rag` |
| סוכן יחיד, התאימו מתוך 13 | 11 | 12 | לא נמדד |

</div>

כל מספר הוא ריצה אחת. היעד הושג בריצות 4, 5, 6 ו־7 של הצוות ובריצה 2 של הסוכן היחיד, ולא בכל הריצות. ריצות מעטות כאלה לא מוכיחות שהתיקונים עזרו.
ריצה 7 (30.12.2026, ‏commit `9816baf`) היא היחידה עם `--rag`: ‏10 מתוך 13 כרטיסים קיבלו פתק, ובכולם ה־developer ציטט אותו.
הפירוט, הסיבות לכל מקרה שלא התאים והמגבלות: [EVALUATION.md](EVALUATION.md).

## 7. מה לא נבדק

- **שיקול הדעת של מודל אמיתי.** הטסטים בודקים את האפליקציה. מודל אמיתי נבדק רק בהערכה (סעיף 6), על 13 קבצים קצרים שכתבנו בעצמנו.
- **אם הפתקים של `--rag` עוזרים למודל (שלב 37).** הטסטים בודקים שהפתק הנכון מגיע ושציטוט שהומצא נמחק. עם מודל אמיתי יש ריצה אחת, והיא התאימה ב־13 מתוך 13 כמו הריצה שלפניה, בלי פתקים. לכן שיפור לא הוכח ([EVALUATION.md](EVALUATION.md), סעיף 7).
- **הסוכן היחיד עם התיקון השני (שלב 35), וגם עם `--rag`.** לכן אין השוואה בין הצוות לסוכן היחיד עם שני התיקונים או עם פתקים.
- **קובץ עם הרבה ממצאים.** אין טסט כזה, והריצה של הצוות נופלת: קובץ עם 25 סודות קבועים (מודל מדומה, 29.12.2026) עבר את `RECURSION_LIMIT = 100` ונגמר ב־`GraphRecursionError`, עם קוד יציאה 2 ובלי דוח. התיקון מתוכנן אחרי המצגת ([ARCHITECTURE.md](ARCHITECTURE.md), סעיף 6).
- **נתיב יחסי ב־`--out` של `experiments/context_compare.py`.** אין לו טסט, והוא נופל בהדפסה האחרונה, אחרי שהקובץ נכתב.
- **ההתקפה עצמה, בממצא שרק Bandit מצא.** אין לו טסט התקפה, ולכן הכרטיס שלו תמיד `needs_you`.
- **ההתנהגות של קוד אחר.** טסטי התנהגות יש רק לשישה קובצי דוגמה.
- **כלי שנתקע בתוך התהליך.** ל־`analyze_code`, ל־`read_snippet` ול־`make_diff` אין timeout, רק הגבלה על גודל הקובץ.
- **בידוד מלא של הקוד שנבדק.** הוא רץ בתהליך נפרד ובלי מפתחות בסביבה, אבל עם גישה לקבצים ולרשת.
- **קובץ ה־SARIF ב־GitHub.** הוא לא הועלה לשם. ההתאמה ל־schema הרשמי נבדקה ידנית ב־28.12.2026, והטסטים לא בודקים אותה.
- **ציור הגרף דרך הרשת.** בטסטים הציור מוחלף בזיוף.
- **המחברת כולה.** הטסטים בודקים את פונקציות הדמו שהיא מריצה, אבל את Run all ב־Colab מריצים ידנית.
