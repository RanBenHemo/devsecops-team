# הרחבות

כאן, ב־`eval/` וב־`.github/workflows/tests.yml` נמצאות ההרחבות של הפרויקט. **הרחבה** היא חלק שהרעיון שלו בא מפרויקט אחר.
הליבה (הסוכנים, הכלים, המודלים והגרף) עובדת בלי ההרחבות, ואף קובץ שלה לא מייבא את `eval` או את `extras`. הטסט `tests/test_core_imports.py` בודק את זה.

**מהפרויקטים האלה לקחנו רעיונות בלבד. הקוד לא הועתק מהם: הוא נכתב לפרויקט הזה עם Claude Code.**

| הרעיון | מאיפה | מה כתבנו | איפה זה |
|---|---|---|---|
| לכל מקרה יש תוצאה צפויה שנקבעה מראש, והציון הוא TPR פחות FPR | ‏[OWASP Benchmark](https://owasp.org/www-project-benchmark/) | ‏13 מקרים עם הממצאים והכרטיסים הצפויים, ותוכנית שמריצה את `review` על כולם ומשווה | ‏`eval/cases.json`, ‏`eval/run_eval.py` |
| דוגמאות קוד קטנות עם חולשה ידועה, לפי CWE | ‏[SecurityEval](https://github.com/s2e-lab/SecurityEval) | קובצי Python קטנים משלנו, ול־CWE של כל חולשה יש שורה בתוצאה הצפויה. ברוב הקבצים שיש בהם חולשה יש אחת; ב־`login.py`, ‏`two_findings.py` ו־`bandit_cases.py` יש יותר | ‏`samples/`, ‏`eval/cases.json` |
| פורמט אחד לממצאים של כלי אבטחה | ‏[תקן SARIF 2.1.0 של OASIS](https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/sarif-v2.1.0-errata01-os-complete.html) | פקודה שקוראת דוח גמור וכותבת אותו כ־SARIF | ‏`extras/sarif.py`, ‏`tests/test_sarif.py` |
| הרצת הטסטים בכל push, על כמה גרסאות Python | ‏[GitHub Actions](https://docs.github.com/en/actions/tutorials/build-and-test-code/python) | הרצה על Linux עם Python 3.12 ו־3.13, בלי מפתחות | ‏`.github/workflows/tests.yml` |

## דוח SARIF

‏**SARIF** הוא פורמט JSON סטנדרטי לממצאים של כלי אבטחה, כדי שכלים אחרים יוכלו לקרוא אותם.

קודם מריצים `review`, ואז את הפקודה על קובץ ה־`.json` שהוא כתב ב־`reports/`:

```
.venv\Scripts\python.exe extras/sarif.py reports/<name>.json
```

ב־macOS, ב־Linux וב־Colab כותבים `python` במקום `.venv\Scripts\python.exe`.

הפקודה כותבת קובץ `.sarif` עם אותו שם, ליד הדוח. אם כבר יש שם קובץ כזה, היא כותבת אותו מחדש. הדוח עצמו לא משתנה, ושום מודל לא נקרא.

- לכל ממצא יש תוצאה אחת, עם השורה, ה־CWE, הנימוק וסטטוס הכרטיס.
- ממצא `false_positive` נשאר בקובץ, אבל מסומן כמושתק (`suppressions`) עם הנימוק של המודל. לא כתוב שאדם אישר את זה.
- בדיקה שנכשלה או נעצרה באמצע מסומנת `executionSuccessful: false`, כדי שלא תיראה כמו קובץ נקי.
- קוד היציאה הוא 0 כשהקובץ נכתב, ו־2 כשאי אפשר להשתמש בדוח. דוח מגרסה ישנה, בלי רשימת ממצאים, נדחה.

### מה בדקנו

הפלט נבדק ב־28.12.2026 מול ה־schema הרשמי של SARIF 2.1.0: 6 דוחות, בלי שגיאות. הטסטים לא חוזרים על הבדיקה הזו. הם בודקים את השדות שבחרנו, שדה אחרי שדה.

### מה לא בדקנו

- **הקובץ לא הועלה ל־GitHub.**
- **ממצא `false_positive` עלול להופיע ב־GitHub כהתראה פתוחה,** כי GitHub [לא תומך ב־`suppressions`](https://github.com/github/codeql-action/issues/1230).
- אין בקובץ `partialFingerprints`, השדה ש־GitHub משתמש בו כדי לזהות את אותה התראה בין העלאות. לפי [התיעוד של GitHub](https://docs.github.com/en/code-security/code-scanning/integrating-with-code-scanning/sarif-support-for-code-scanning), בהעלאה דרך ה־API בלי השדה הזה יכולות להופיע התראות כפולות.
- לכל הממצאים אותה רמה (`warning`), כי הצוות לא מדרג חומרה.
