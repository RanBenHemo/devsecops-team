# אבן דרך 2 – DevSecOps Agent Team

**רן בן חמו, חן קדוש.** הצוות ולולאת הסוכן רצים כגרף LangGraph. **טסטים:** 657 עוברים (595 לפני).

## 1. מה בוצע לעומת ההצעה

- **לולאת הסוכן כ־subgraph:** `decide` ו־`execute`, וצומת סיום לכל סטטוס (`agents/agent_graph.py`). השוואה לשיעור 4 והגרף: [`lesson4_comparison.md`](lesson4_comparison.md).
- ‏**reducers ו־`interrupt`:** `cards`, `not_done`, `node_log` מצטברים; בלי קובץ שמיש הגרף עוצר ב־`ask_user`, שואל עד 3 פעמים וממשיך.
- **הכלים שאושרו:** ששת כלי הסוכנים ו־`apply` (אדם בלבד) ממומשים. **מדומה:** כשל זמני של Bandit והמודל המתוסרט. **חסר:** אין. התקציבים ו־P1–P5 לא השתנו.

**ארבעת המסלולים** (טסט ב־`tests/test_paths.py`, עקבות ב־`docs/traces/`):

<div dir="rtl">

| מסלול | טסט | ‏trace |
|---|---|---|
| הצלחה | ‏`test_success` | ‏`path_success.json` |
| מידע חסר | ‏`test_missing_info` | ‏`path_missing_info.json` |
| כשל זמני | ‏`test_transient` | ‏`path_transient.json` |
| מיצוי תקציב | ‏`test_budget` | ‏`path_budget.json` |

</div>

## 2. מה נשאר, סיכונים ומדד

- **שיעורים 6–9:** RAG על OWASP ו־CWE, הערכה (precision ו־recall, צוות מול סוכן יחיד), Docker.
- **סיכונים:** resume רק בתוך אותו תהליך; בידוד חלקי של טסטי ההתנהגות עד Docker.
- **מדד (הצעה, סעיף 10):** ממצאים, לפי שורה ו־CWE, וסטטוס הכרטיסים זהים לצפוי: 5/5 עכשיו, 9/10 בסוף; שום קובץ לא נכתב בלי `apply`. **נוסף:** ארבעת המסלולים עוברים ב־`pytest` אחד.
- **אחרי המשוב:** חן הוא הבעלים של M2-3, ושנינו מסבירים את כל הקוד.

## 3. מי עשה מה (AI: `ai_usage.md`)

<div dir="rtl">

| רן בן חמו | חן קדוש |
|---|---|
| ‏M2-1, ‏M2-2, ‏M2-4 (PR #27–#29) | ‏M2-3: המסלולים, הטסטים וה־traces (PR #33) |

</div>
