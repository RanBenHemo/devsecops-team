# ארכיטקטורה – DevSecOps Agent Team

המסמך מתאר את הקוד כפי שהוא עכשיו. התוכניות נמצאות רק בסעיף 7 (מפת דרכים). יש לעדכן את המסמך בכל שלב (ראו `CLAUDE.md`).

שלושה סוכנים עובדים בתור: **pen_tester** מוצא חולשות, **developer** מציע תיקון קטן כ־diff,
**tester** בודק את התיקון על עותק. אדם מחליט מה להחיל. אף סוכן לא כותב לקובץ המקורי.
את ריצת הצוות מנהל `orchestrator.py`, גרף של LangGraph (סעיף 1א). רק אדם יכול לכתוב לקובץ, עם `main.py apply` (סעיף 1ב). לכל ריצה יש `run_id` ו־State משלה (סעיף 1ג). `review --team single` מריץ את אותו pipeline עם סוכן יחיד, כ־baseline וכגיבוי (סעיף 1ה). כל סוכן מריץ את הלולאה שלו כ־subgraph קטן של LangGraph (סעיף 1ו).

עיקרון מרכזי: **המודל בוחר, האפליקציה אוכפת.** המודל רק מחזיר פעולת JSON אחת בכל צעד
(`tool`, `final` או `clarify`). האפליקציה בודקת כל פעולה לפני שהיא רצה, וכל ריצה נגמרת באחד
הסטטוסים `final`, `clarify`, `budget_exhausted`, `invalid_action` או `loop_detected` (אותה קריאה מוצלחת שוב).

## 1. הסוכנים, הספקים והכלים

התרשים מראה מעבר אחד על הקובץ (`main.py <file> --verify`). ב־`review` אותו מסלול חוזר עד 3 פעמים לכל ממצא,
ופעם אחת בלבד לממצא שרק Bandit מצא (סעיף 1א).

```mermaid
flowchart TD
    FILE["קובץ Python<br/>למשל samples/login.py"]

    subgraph PT["🔴 pen_tester – Groq · openai/gpt-oss-120b · עד 4 צעדים"]
        PT_T["כלים מותרים: analyze_code, run_bandit<br/>חייב להריץ את שניהם לפני final"]
    end

    subgraph DEV["🔵 developer – Gemini · gemini-3.1-flash-lite · עד 5 צעדים לכל ממצא"]
        DEV_T["כלים מותרים: read_snippet, make_diff"]
    end

    COPY["⚙️ האפליקציה מחילה את ההצעה על עותק<br/>.work/RUN_ID/run-ID/"]

    subgraph TST["🟢 tester – OpenRouter · nvidia/nemotron-3.5-lightning:free · עד 4 צעדים לכל הצעה"]
        TST_T["כלים מותרים: rescan, run_behavior_tests"]
    end

    HUMAN["👤 אדם<br/>קורא את הדוחות ומחליט אם להחיל את ה־diff"]

    FILE --> PT
    PT -->|"FindingsReport<br/>verdict לכל ממצא"| DEV
    PT -.->|"false_positive לא נשלח"| HUMAN
    DEV -->|"FixReport<br/>proposed / skipped"| COPY
    DEV -.->|"skipped לא נבדק"| HUMAN
    COPY --> TST
    TST -->|"VerificationReport<br/>approve / retry / human"| HUMAN
```

- `main.py` בלי דגלים מריץ רק את pen_tester. `--fix` מוסיף את developer, ו־`--verify` (כולל `--fix`) מוסיף את tester.
- `--model scripted` (ברירת המחדל) מריץ מודלים מבוססי חוקים בלי API. `--model llm` משתמש בספקים שבתרשים.
- את המודל של כל ספק אפשר להחליף ב־`.env`: `GROQ_MODEL`, `GEMINI_MODEL`, `OPENROUTER_MODEL`.
- לכל כלי יש **חוזה** (contract) ב־`tools/contracts.py`: מה הוא עושה, אילו סוכנים מורשים, סכמת קלט ופלט, timeout ומגבלות.
  ה־`ALLOWLIST` שב־`tools/registry.py` נבנה מהחוזים, ו־`docs/TOOLS.md` נוצר מהם בסקריפט (סעיף 5).
- **שני מקורות לממצאים.** pen_tester מריץ את `analyze_code` (הניתוח שלנו) ואת `run_bandit` (הסורק Bandit).
  ממצאים של שני הכלים באותה שורה ועם אותו CWE מתאחדים לממצא אחד (`merge_findings` ב־`tools/findings.py`).
  לממצא המאוחד יש `sources`: כל כלי שמצא אותו, עם שם החוק אצלו, למשל `shell_injection` ו־`B602`.
- **ממצא של Bandit בלבד** (למשל `B307`, ‏`eval`) אין לו טסט attack, ולכן אי אפשר להוכיח שהתיקון חוסם את ההתקפה.
  הוא מקבל ניסיון תיקון אחד, והכרטיס שלו תמיד `needs_you`, עם הסימון "no attack test".

## 1א. ריצת הצוות: הגרף של `main.py review`

את התרשים הזה צייר LangGraph עצמו מהקוד, עם `orchestrator.graph.get_graph().draw_mermaid()`
(הפונקציה `draw_mermaid` ב־`orchestrator.py`). קו מלא הוא edge רגיל, וקו מקווקו הוא conditional edge עם התווית שלו.
אותו גרף שמור גם כתמונה, `docs/graph.png`, שנוצרה עם `scripts/draw_graph.py` (‏`draw_mermaid_png()` של LangGraph, דרך השירות mermaid.ink).
המחברת מנסה לצייר אותו מחדש, ואם אין רשת היא מציגה את התמונה השמורה.

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	ask_user(ask_user)
	scan(scan)
	next_finding(next_finding)
	develop(develop)
	verify(verify)
	report(report)
	__end__([<p>__end__</p>]):::last
	__start__ -. &nbsp;no usable file&nbsp; .-> ask_user;
	__start__ -. &nbsp;usable file&nbsp; .-> scan;
	ask_user -. &nbsp;no answer, or no questions left&nbsp; .-> report;
	ask_user -. &nbsp;usable file&nbsp; .-> scan;
	develop -. &nbsp;skipped or no attempts left: needs_you&nbsp; .-> next_finding;
	develop -. &nbsp;stop&nbsp; .-> report;
	develop -. &nbsp;proposed&nbsp; .-> verify;
	next_finding -. &nbsp;a finding&nbsp; .-> develop;
	next_finding -. &nbsp;none left or deadline&nbsp; .-> report;
	scan -. &nbsp;real findings&nbsp; .-> next_finding;
	scan -. &nbsp;none or error&nbsp; .-> report;
	verify -. &nbsp;retry, attempts left&nbsp; .-> develop;
	verify -. &nbsp;approve: ready, or needs_you&nbsp; .-> next_finding;
	verify -. &nbsp;stop&nbsp; .-> report;
	report --> __end__;
	ask_user -. &nbsp;not usable: ask again&nbsp; .-> ask_user;
	develop -. &nbsp;rejected, try again&nbsp; .-> develop;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

**ארבעה מושגים של LangGraph:**
- **State:** מילון אחד שכל הריצה חולקת (`ReviewState`, ב־`state.py`). כל צומת קורא אותו ומחזיר רק את המפתחות שהוא משנה. לכל ריצה יש State חדש משלה (ראו סעיף 1ג).
  ‏**Reducer** הוא פונקציה שאומרת ל־LangGraph איך לחבר ערך חדש לערך הקיים. לשלוש הרשימות שגדלות (`cards`, ‏`not_done`, ‏`node_log`) יש reducer ‏`operator.add`: צומת מחזיר רק את הפריטים החדשים (`{"cards": [card]}`), ו־LangGraph מוסיף אותם לסוף.
- **Node (צומת):** צעד אחד בריצה, פונקציה רגילה. כל צומת מפעיל לכל היותר סוכן אחד.
- **Edge (קשת):** "אחרי הצומת הזה, עבור לצומת ההוא", למשל `START → scan`.
- **Conditional edge (קשת מותנית):** פונקציה קטנה שמסתכלת על ה־State ומחזירה לאן להמשיך. היא רק בוחרת, ולא משנה את ה־State.

**מה כל צומת עושה:**
- **`START`:** קשת מותנית בודקת את הקובץ (`file_problem`): מחרוזת לא ריקה, בתוך הפרויקט, ‏`.py`, וקיים. קובץ שמיש הולך ל־`scan`, ואחרת ל־`ask_user`.
- **`ask_user`:** מידע חסר (שיעור 5). הצומת עוצר עם `interrupt({"question", "run_id"})` ומחכה לתשובה של אדם (ראו "מידע חסר" למטה).
- **`scan`:** מריץ את pen_tester, שמריץ את שני הכלים ומאחד את הממצאים. ממצאי `real` נכנסים לתור.
- **`next_finding`:** לוקח את הממצא הבא, ומריץ פעם אחת את טסט ה־attack של החוק שלו על עותק של המקור בלי שינוי. זו הראיה של "לפני". הצפי הוא שהטסט ייכשל, כלומר שההתקפה תצליח.
  לממצא של Bandit בלבד אין טסט attack, ולכן שום דבר לא רץ, וה"לפני" הוא `not_available`.
- **`develop`:** ניסיון אחד של developer. מהניסיון השני ואילך הוא מקבל את ה־feedback ואת הניסיונות הקודמים כ־DATA.
- **`verify`:** tester בודק את ההצעה. ‏`approve` עם הוכחה מלאה (סעיף 5) יוצר כרטיס `ready`, ו־`approve` בלי הוכחה מלאה יוצר `needs_you`. ‏`retry`, כשנשארו ניסיונות, מחזיר ל־`develop`. ‏`human`, או כשלא נשארו ניסיונות, יוצר כרטיס `needs_you`.
  לממצא רגיל יש 3 ניסיונות. לממצא של Bandit בלבד יש ניסיון אחד (`BANDIT_ONLY_ATTEMPTS`), והכרטיס שלו `needs_you` גם אחרי `approve`.
- **`report`:** בונה את הדוח: הכרטיסים, מה שלא נעשה, ה־sha256 של המקור ומספר הבקשות לכל מודל.

כל צומת עטוף ב־`logged` (‏`orchestrator.py`), שמוסיף ל־`node_log` רשומה אחת לכל הרצה של צומת: `{node, finding_id, summary}`, למשל `{"node": "scan", "finding_id": null, "summary": "3 real finding(s)"}`.
זה ה־trace הקריא של הגרף. הרשומה נבנית מהעדכון שהצומת החזיר, אחרי שהוא סיים.

**מידע חסר: `interrupt` ו־`resume`** (שלב M2-2):
- **מתי:** אין קובץ, הנתיב לא נמצא בפרויקט או מחוץ לו, או שהוא לא `.py`. אותה בדיקה חלה על הנתיב משורת הפקודה ועל כל תשובה, כי התשובה היא קלט לא מהימן.
- **מה עובר ל־`interrupt()`:** ‏`{"question": ..., "run_id": ...}`. השאלה כוללת את הסיבה, למשל `'samples/notes.txt' is not a .py file. Which .py file inside the project should I review?`.
  ‏`review()` מחזיר אז State עם `__interrupt__`, ו־`graph.get_state(...).next` הוא `("ask_user",)`. אף כלי עוד לא רץ.
- **אין תופעת לוואי לפני שורת ה־`interrupt`:** אחרי התשובה LangGraph מריץ את הצומת שוב מהשורה הראשונה. לכן לפני `interrupt()` הצומת רק קורא את ה־State ובונה את השאלה.
  שורת ה־`--trace` (`emit`) ורשומת ה־`node_log` נוצרות רק אחרי שהתשובה חזרה. טסט בודק שהן מופיעות פעם אחת.
- **‏`resume(run_id, answer)`:** ‏`graph.invoke(Command(resume=answer), run_config(run_id))` על אותו `thread_id`. ה־deadline של הריצה מתחיל מחדש (`Deadline.restart()`), כי הזמן שחיכינו לאדם לא נספר.
- **מה קורה לתשובה:** היא נכנסת ל־`file_path`, ואז קשת מותנית בודקת אותה שוב: שמישה ← `scan`; לא שמישה ← `ask_user` שואל שוב; תשובה ריקה, או `MAX_QUESTIONS` (3) תשובות לא שמישות ← `report`.
  בשני המקרים האחרונים הסיום מבוקר: `stop_reason` הוא `no file was given` או `no usable file after 3 answers`, ‏`not_done` הוא `["all findings"]`, והדוח `error`.
- **‏`main.py review` בלי קובץ שמיש:** בטרמינל השאלה מודפסת ל־stderr, התשובה נקראת מ־stdin, והריצה ממשיכה עם `resume`.
  כש־stdin הוא לא טרמינל, ה־JSON ‏`{"status": "needs_input", "run_id", "question", "message": "Run again with a file: main.py review <file.py>"}` מודפס, שום דבר לא נכתב, וקוד היציאה הוא 4.
- **‏`--team single`** לא עובר כאן: אין לו גרף ואין לו checkpointer. בלי קובץ הוא מסתיים כמו קודם, ב־`clarify` של הסוכן ובדוח `error`.

**הגבולות ותנאי הסיום של הגרף, במקום אחד:**

<div dir="rtl">

| גבול | איפה | מה קורה כשמגיעים אליו |
|---|---|---|
| ‏`max_steps` של כל סוכן (pen_tester 4, ‏developer 5, ‏tester 4, ‏solo 5) | הצומת `decide` ב־subgraph של הסוכן (סעיף 1ו) | הסוכן מסתיים ב־`budget_exhausted`, והצומת בגרף הצוות עוצר את הריצה או את הממצא עם `stop_reason` |
| ‏`recursion_limit` של הסוכן, `2 * max_steps + 6` | ה־subgraph של הסוכן | לא מגיעים אליו: `max_steps` עוצר קודם (טסט) |
| deadline של הריצה, 600 שניות (`REVIEW_DEADLINE_SECONDS`) | הצמתים `next_finding`, ‏`develop` ו־`verify`, וכל סוכן לפני כל צעד; מתחיל מחדש ב־`resume` | ‏`stop_reason` ‏`run deadline passed`, ומה שלא נעשה נכנס ל־`not_done` |
| עד 3 ניסיונות לממצא, ניסיון אחד לממצא של Bandit בלבד | ‏`after_failed_attempt` | כרטיס `needs_you` |
| עד 3 שאלות לאדם (`MAX_QUESTIONS`) | ‏`ask_user` | ‏`stop_reason` ‏`no usable file after 3 answers`, דוח `error` |
| ‏`RECURSION_LIMIT = 100` הרצות צמתים בגרף הצוות | ‏`run_config` | גבול ביטחון של LangGraph. 3 ממצאים צריכים 12 הרצות אם כל תיקון עובר בפעם הראשונה, ועד 24 אם כל אחד צריך 3 ניסיונות. קובץ עם הרבה ממצאים עובר את הגבול, והריצה נופלת בלי דוח (סעיף 6) |

</div>

הסוכנים לא יודעים שיש גרף צוות. הגרף רק קובע את הסדר, וכל הכללים נאכפים עדיין על ידי הסוכנים והאפליקציה.
רק `orchestrator.py` ו־`agents/agent_graph.py` (הלולאה של כל סוכן, סעיף 1ו) מייבאים את LangGraph.

## 1ג. סכמת ה־State וריצות (שלב M4)

**ריצה אחת = שיחה אחת.** כל `main.py review` הוא ריצה אחת, עם מזהה משלה, State משלו ותיקיית עותקים משלו. כמו בשיעור 5, גרף מקומפל אחד משרת הרבה ריצות, ושום דבר מריצה אחת לא מופיע בריצה אחרת.

- **`run_id`:** ‏8 תווי hex (למשל `3f9a0c21`). האפליקציה יוצרת אותו עם `new_run_id()` ב־`state.py`, בתחילת הריצה.
  המודל אף פעם לא רואה אותו ולא בוחר אותו: הוא לא מופיע באף חוזה של כלי, ולא בשום קובץ ב־`agents/` או ב־`models/`. ‏`run_id` שהמודל שולח לכלי נחסם כ־`invalid_arguments`, כי החוזים לא מרשים שדות נוספים.
- **`InMemorySaver` ו־`thread_id`:** הגרף מקומפל עם checkpointer של LangGraph ששומר את ה־State בזיכרון. כל ריצה נקראת עם `thread_id = run_id`, ולכן לכל ריצה יש "שרשור" נפרד.
  `graph.get_state` של ריצה אחת מחזיר רק את ה־State שלה, ושל `thread_id` שלא רץ מחזיר State ריק.
- **היסטוריה ריקה בכל ריצה:** כל ריצה של סוכן מתחילה בלי פעולות ובלי תצפיות. מונה הבקשות של כל מודל מתאפס בתחילת כל ריצה (`start_run()`), גם כשאותו אובייקט מודל משמש שוב.
- **תיקיית ריצה:** בזמן `review` העותקים נוצרים ב־`.work/<run_id>/run-<id>/`, ו־`copy_id` נחפש רק בתיקייה של הריצה הנוכחית. `copy_id` של ריצה אחרת מקבל `unknown_copy`.
  בסוף הריצה תיקיית ה־`<run_id>` נמחקת, אלא אם ביקשו `--keep-work`. במעבר הבודד וב־apply העותקים עדיין נוצרים ישר ב־`.work/`.
- **מה נשמר בין ריצות:** רק הדוחות ב־`reports/<קובץ>-<זמן>-<run_id>.json` ו־`.md`, בשביל האדם ובשביל apply. אף מודל לא קורא אותם בחזרה.
  כל שורת trace של `review` מתחילה ב־`run_id`, וגם הדוח וה־`.md` מכילים אותו.

**המלכודת של שיעור 5:** גם קלט ההתחלה עובר דרך ה־reducer. לכן `review()` נותן לשלוש הרשימות `[]`, וכל ריצה מקבלת `thread_id` חדש, כך ש־`[]` מתווסף לכלום.
‏`resume()` שולח `Command(resume=...)` ולא קלט התחלה, ולכן גם הוא לא מכפיל אף רשימה. ‏`solo_flow.py` מחבר עדכונים בלי LangGraph, עם `apply_update` (‏`state.py`), שמחבר את אותן שלוש רשימות באותה דרך.

**השדות של `ReviewState`** (לכל שדה יש docstring בקוד, וטסט בודק שאף שדה לא חסר לו):

| שדה | מה הוא | מי כותב ומתי |
|---|---|---|
| `run_id` | מזהה הריצה | האפליקציה, בהתחלה. לא משתנה. |
| `file_path` | הקובץ שנבדק | בהתחלה. ‏`ask_user` מחליף אותו בתשובה של האדם, כשהוא חסר או לא שמיש. |
| `questions` | כמה שאלות `ask_user` שאל בריצה (עד `MAX_QUESTIONS`) | ‏`ask_user`, אחרי כל תשובה. |
| `sha256` | ה־hash של הקובץ המקורי | `scan`. ‏apply בודק אותו אחר כך. |
| `findings_report` | הדוח של pen_tester, או None אם הריצה שלו נכשלה | `scan`, פעם אחת. |
| `queue` | ממצאי `real` שעוד לא התחילו | `scan` ממלא, `next_finding` לוקח אחד אחד. |
| `finding` | הממצא שעובדים עליו | `next_finding`. None כשלא נשאר. |
| `attack_before` | טסט ה־attack על עותק בלי שינוי (צפוי: `failed`) | `next_finding`. |
| `notes` | הפתקים שה־developer מקבל על הממצא הנוכחי. קיים רק עם `--rag` | `next_finding`, מחדש לכל ממצא. בלי reducer, כי הפתקים של הממצא הקודם צריכים להיעלם. |
| `attempts` | הניסיונות על הממצא הנוכחי | `next_finding` מרוקן, `develop` ו־`verify` מוסיפים. |
| `proposal` | ההצעה האחרונה של developer, שמחכה ל־verify | `develop`. מתנקה ב־retry. |
| `outcome` | מה ש־develop או verify החליטו | רק הקשתות המותנות קוראות אותו. |
| `cards` | כרטיס לכל ממצא שהסתיים. reducer ‏`operator.add` | ‏`develop` ו־`verify`, כל אחד רק את הכרטיס החדש. |
| `not_done` | ממצאים שלא הסתיימו. reducer ‏`operator.add` | ‏`scan` או `ask_user` אם הריצה לא יכולה להתחיל, ‏`report` את השאר. כל אחד רק את מה שהוא מוסיף. |
| `node_log` | ה־trace הקריא של הגרף: `{node, finding_id, summary}` לכל הרצה של צומת. reducer ‏`operator.add` | כל צומת, רשומה אחת (דרך `logged`). |
| `stop_reason` | למה הריצה נעצרה מוקדם, או None | כל צומת שעוצר. |
| `runs` | ה־traces של כל ריצות הסוכנים בריצה הזו | `scan`, ‏`develop` ו־`verify`. |
| `final_report` | הדוח לאדם | `report`, פעם אחת בסוף. |

## 1ב. review ואז apply

```mermaid
flowchart TD
    R["main.py review samples/login.py"] --> G["הגרף של LangGraph<br/>scan → next_finding → develop ⇄ verify → report"]
    G --> C["כרטיסי החלטה<br/>reports/login-TIMESTAMP.json + .md<br/>קודם needs_you, אחר כך ready"]
    C --> H["👤 אדם קורא את ה־.md"]
    H --> A["main.py apply report.json --ids F1,F2"]
    A --> K1{"כל הכרטיסים ready?<br/>ה־sha256 זהה?<br/>אין חפיפה בין השינויים?"}
    K1 -->|"לא"| X["סירוב עם סיבה<br/>קוד יציאה 3"]
    K1 -->|"כן"| W["עותק משולב ב־.work/<br/>rescan + כל טסטי works<br/>+ טסטי attack של החוקים שנבחרו"]
    W -->|"משהו נכשל"| X
    W -->|"הכל עבר"| OK["כותב את הקובץ, מדפיס diff משולב<br/>בלי commit · קוד יציאה 0"]
```

**מה יש בכל כרטיס:**
- id, ‏CWE והחוק, הקובץ והשורה.
- `sources`: אילו כלים מצאו את הממצא, ומה שם החוק אצל כל אחד.
- `proof`: ‏`attack test`, או `no attack test` כשאין טסט התקפה לממצא הזה: ממצא של Bandit בלבד, או קובץ בלי טסטים (למשל `samples/context_far.py`). השדה לא אומר כמה הוכח.
- `proof_level`: כמה באמת הוכח בריצה הזו: `full`, ‏`partial` או `none` (שלב 38). ב־`.md`: "הוכחה מלאה", "הוכחה חלקית" או "אין הוכחה".
- הבעיה בשורה אחת, ונימוק ה־pen_tester. לחוק של Bandit הבעיה היא התיאור של Bandit.
- טסט ה־attack לפני ואחרי, וה־diff הסופי.
- הבדיקות: `closed`, ממצאים חדשים, works ו־attack.
- מספר הניסיונות, וה־feedback של הניסיונות שנכשלו.
- "שים לב": ההערה של ה־tester לאדם, ומה שהאפליקציה לא יכלה לבדוק. אם ה־tester אישר וההוכחה לא מלאה, כתוב שם מה חסר.

**לפני הכרטיסים יש בדוח רשימה של כל הממצאים** (שלב 25): `findings` ב־`.json`, וטבלה "כל הממצאים" ב־`.md`. בכל ממצא: id, שורה, CWE, חוק, ה־verdict והנימוק של pen_tester, וב־`.json` גם `sources`.
ממצא `false_positive` לא מקבל כרטיס, ולכן רק כאן האדם רואה מה המודל דחה ולמה.

**סטטוס הדוח:**

| סטטוס | מתי |
|---|---|
| `error` | אין תוצאת סריקה (למשל `syntax_error`), והסיבה ב־`stop_reason` |
| `partial` | הריצה נעצרה באמצע, או שנשארו ממצאים שלא טופלו (`not_done`) |
| `no_findings` | הכלים לא מצאו כלום |
| `complete` | כל הממצאים טופלו, גם כשכולם `false_positive` ואין אף כרטיס |

## 1ד. כמה הקשר המודל מקבל: full מול reduced (שלב M5)

`--context full|reduced` (ברירת המחדל ב־`config.CONTEXT_MODE`: ‏`full`) קובע מה pen_tester עם מודל אמיתי רואה בכל בקשה. למודל המדומה אין השפעה.

| מצב | מה נשלח למודל |
|---|---|
| `full` | המשימה, **כל** הצעדים הקודמים עם התוצאות שלהם, וכל הקובץ עם מספרי שורות. את הקובץ קוראת האפליקציה (`read_source`), עם אותן בדיקות של הכלים: בתוך הפרויקט, `.py`, עד `MAX_FILE_BYTES`. מעל `MAX_WHOLE_FILE_CHARS` נשלחת רק הערה. |
| `reduced` | המשימה, רק הצעד **האחרון** עם התוצאה שלו, ושמות הקריאות הקודמות בלי התוצאות. כל ממצא עדיין מביא איתו ±5 שורות סביבו (`context`). |

```mermaid
flowchart LR
    Q["השאלה: הממצא בשורה 24 של<br/>samples/context_far.py – real או false_positive?"]
    Q --> F["full<br/>רואה את שורות 5–6, 39, 43:<br/>הפקודה היא קבוע"]
    Q --> R["reduced<br/>רואה רק את שורות 19–29:<br/>shell=True על משתנה"]
    F --> FV["צפוי: false_positive"]
    R --> RV["אין לו את המידע שמוכיח שזה בטוח"]
```

`experiments/context_compare.py` שואל את השאלה בשני המצבים ושומר מה נשלח: מספר הודעות, מספר תווים, ה־verdict, אם הוא נכון,
ואילו שורות מהקובץ המודל לא ראה. ‏`--model llm` כותב ל־`docs/context_comparison.json` (ריצה אמיתית), ו־`--model scripted` ל־`docs/context_comparison_scripted.json` (רק גדלים, `correct` הוא null).

**התוצאות של הריצה האמיתית** (`openai/gpt-oss-120b` ב־Groq, ‏1.12.2026, שלוש ריצות לכל מצב, בסדר מתחלף):

| מצב | תווים בבקשה (ריצה מלאה) | שורות שהמודל ראה | verdict | נכון |
|---|---|---|---|---|
| `full` | 12,783 | 27 מתוך 27 | `false_positive`, ‏`false_positive`, ובריצה אחת `clarify` בצעד 1 (בלי verdict) | 2 מתוך 3 |
| `reduced` | 8,939 | 7 מתוך 27 | `real` בכל שלוש הריצות | 0 מתוך 3 |

ב־`reduced` המודל לא ראה את השורות 5–6, 39 ו־43, ולכן שפט רק לפי `shell=True` שבשורה 24. ב־`full` הנימוק היה, למשל, "command is a static constant, not user-controlled".
הטסט (`tests/test_context_compare.py`) בודק רק גדלים ואילו שורות נשלחו, לא נכונות.

**מה מצאנו בדרך** (שלב M5), עוד לפני שההקשר השתנה: gpt-oss לא סיים את הזרימה של pen_tester על `context_far.py`, גם עם ה־prompt הישן.
הסיבה: הוא כותב קריאה לכלי בסוף השדה `reasoning`, ואז כותב ב־`content` את הפעולה **הבאה**, כאילו הכלי כבר רץ (מתוצאה שהוא דמיין).
שני תיקונים, ושניהם עדיין עוברים את כל הבדיקות של הסוכן:
- `choose_answer` ב־`models/llm_adapter.py`: קריאה לכלי שנמצאת בסוף ה־`reasoning` קודמת ל־`content`.
- `progress` ב־`models/llm_pen_tester.py`: הודעה אחרונה מהאפליקציה, "Application note", שאומרת אילו כלים כבר רצו ומה הפעולה הבאה. זו רק עצה: הסוכן עדיין בודק כל פעולה.

## 1ה. סוכן יחיד: `main.py review --team single` (המלצת המרצה)

המרצה המליץ לבנות, עד הבדיקה הראשונה, pipeline מלא עם סוכן יחיד על `login.py`: גם baseline להשוואה, וגם גרסת גיבוי.
`--team single` מריץ סוכן אחד (`agents/solo.py`), עם מודל אחד ולולאת סוכן אחת (`base_agent.py`), שעושה את הסריקה, כל תיקון וכל בדיקה.
ברירת המחדל (`--team team`) נשארת שלושת הסוכנים והגרף.

```mermaid
flowchart TD
    FILE["samples/login.py"] --> SCAN
    subgraph SOLO["🟣 solo – מודל אחד · עד 5 צעדים לכל ריצה"]
        SCAN["scan<br/>analyze_code + run_bandit"]
        FIX["fix<br/>read_snippet, make_diff"]
        CHECK["verify<br/>rescan, run_behavior_tests"]
    end
    SCAN -->|"לכל ממצא real"| BEFORE["⚙️ טסט attack על עותק לא מתוקן<br/>(צפוי: נכשל)"]
    BEFORE --> FIX
    FIX -->|"proposed"| COPY["⚙️ עותק מתוקן"]
    COPY --> CHECK
    CHECK -->|"retry, עד 3 ניסיונות"| FIX
    CHECK -->|"approve / human"| CARD["⚙️ כרטיס: ready / needs_you"]
    FIX -->|"skipped"| CARD
    CARD --> REPORT["⚙️ אותו דוח ואותם כרטיסים כמו הצוות<br/>main.py apply עובד עליו"]
```

- **אותו קוד, תפקיד לפי השלב.** `SoloAgent` יורש מ־`PenTester`, ‏`Developer` ו־`Tester`, ולכן כל אחת מהבדיקות של הצוות חלה עליו.
  השלב נקבע מה־State (`phase` ב־`state.py`): יש `copy_id` ← `verify`, יש `finding` ← `fix`, אחרת `scan`. לפיו הסוכן בוחר את הבדיקה של `final`.
- **בלי גרף.** `solo_flow.py` הוא לולאת Python פשוטה, שקוראת לאותן מתודות של הצמתים ב־`orchestrator.py` (`scan`, ‏`next_finding`, ‏`develop`, ‏`verify`, ‏`report`).
  כך אותה מגבלת ניסיונות, אותם כרטיסים ואותו דוח, בלי להעתיק קוד.
- **allowlist:** ל־`solo` מותרים ששת הכלים של הסוכנים, ולא apply.
- **מודל מדומה** (`--model scripted`): ‏`ScriptedSoloModel` ב־`models/scripted.py`, שמעביר כל צעד למודל המדומה של השלב.
- **מודל אמיתי** (`--model llm`, שלב 23): ‏`LLMSoloModel` ב־`models/llm_solo.py`. מודל אחד ו־prompt אחד, עם חלק קצר לכל שלב (`SCAN`, ‏`FIX`, ‏`VERIFY`).
  - **השלב נבחר על ידי האפליקציה**, עם `phase`, ולא על ידי המודל. השורה הראשונה של המשימה אומרת אותו, למשל `Phase: FIX. Follow only the FIX section of your instructions.`.
  - **אחרי השורה הזו באה בדיוק המשימה של הסוכן של אותו שלב בצוות.** הפונקציות `scan_messages`, ‏`fix_messages` ו־`verify_messages` בונות אותה גם לצוות וגם לסוכן היחיד. ‏`tests/test_team_messages.py` בודק שההודעות של הצוות לא השתנו, תו בתו.
  - **הספק:** ‏`SOLO_PROVIDER` ב־`.env`, וכשהוא ריק זה Groq (`config.SOLO_PROVIDER`). המודל: ‏`SOLO_MODEL`, וכשהוא ריק זה ברירת המחדל של הספק, ב־Groq ‏`openai/gpt-oss-120b`, החזק מבין שלושת המודלים שלנו. ‏`GROQ_MODEL` של pen_tester לא משנה את המודל של הסוכן היחיד. ספק לא מוכר מסורב עם קוד יציאה 2, לפני כל בקשה.
  - **ריצה חדשה לכל שלב, כמו בצוות.** סדר הצעדים, האכיפה, הניסיונות והכלים זהים. ההשוואה עדיין משנה כמה דברים יחד: סוכן אחד עם prompt אחד מול שלושה סוכנים ממוקדים, וגם מודל אחד מול שלושה. לכן הבדל בתוצאות יכול לבוא מהמודלים, ולא מהמבנה.
- **ההשוואה** (`experiments/team_vs_single.py` ← `docs/team_vs_single.json`): שתי ההגדרות על `login.py` עם המודל המדומה,
  שלוש ריצות לכל אחת, בתורות. נספרים הממצאים, סטטוס הכרטיסים, ריצות הסוכנים, הצעדים, הקריאות לכלים והזמן.
  המודל המדומה מחליט אותו דבר בשתי ההגדרות, ולכן זו השוואה של המבנה והעלות, לא של שיקול דעת.

זו התוצאה של אבן דרך 1, עם ה־developer המדומה הישן, שתיקן רק `hardcoded_secret`. מאז שלב 22 הוא מתקן גם את F2 ואת F3, אבל הטבלה והקובץ `docs/team_vs_single.json` נשארים כמו שנמדדו.

**התוצאות** (מודל מדומה, 1.12.2026, שלוש ריצות לכל הגדרה, בתורות):

| הגדרה | ממצאים | כרטיסים | סוכנים | ריצות סוכן | צעדים | קריאות לכלים | זמן (חציון) |
|---|---|---|---|---|---|---|---|
| צוות (`--team team`) | F1 שורה 5 CWE-798, ‏F2 שורה 10 CWE-89, ‏F3 שורה 18 CWE-78 | F1 `ready`, ‏F2 ו־F3 `needs_you` | 3 | 5 | 11 | 6 | 4.18 שניות |
| סוכן יחיד (`--team single`) | אותם שלושה | אותם סטטוסים | 1 | 5 | 11 | 6 | 4.13 שניות |

עם המודל המדומה שתי ההגדרות עושות בדיוק אותה עבודה, וההבדל בזמן הוא רעש. ההבדל האמיתי בין צוות לסוכן יחיד (ספק לכל תפקיד, prompt ממוקד, מספר בקשות) יופיע רק עם מודל אמיתי.

## 1ו. לולאת הסוכן כ־subgraph (שלב M2-1)

כל סוכן (pen_tester, ‏developer, ‏tester ו־solo) מריץ את הלולאה שלו כגרף LangGraph קטן משלו, ב־`agents/agent_graph.py`.
זו אותה לולאה של שיעור 4, שהייתה לולאת `while` ב־`base_agent.py`, אחרי המרה לגרף כמו בשיעור 5.
הלולאה הישנה נשמרה בלי שינוי ב־`lesson4_loop/base_agent_loop.py`, כהשוואה. האפליקציה לא משתמשת בה.
בשלב 32 נוסף לגרף חץ אחד שאין בלולאה הישנה, מ־`decide` חזרה לעצמו. משלב 35 הוא נקרא `question or answer refused`.
יש לו תווית אחת לשאלה ולתשובה, כי LangGraph מצייר רק חץ אחד בין אותם שני צמתים. ב־trace ההבדל נשאר: `question_refused` או `answer_refused`.

‏**Subgraph** הוא גרף שרץ מתוך צומת של גרף אחר: הצמתים `scan`, ‏`develop` ו־`verify` של גרף הצוות קוראים לסוכן, והסוכן מריץ את הגרף שלו.

את התרשים צייר LangGraph מהקוד, עם `agent.graph.graph.get_graph().draw_mermaid()`, וטסט בודק שהוא זהה למה שהקוד מצייר עכשיו.
קו מלא הוא edge רגיל, וקו מקווקו הוא conditional edge עם התווית שלו.

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	decide(decide)
	execute(execute)
	finish(finish)
	ask_human(ask_human)
	invalid(invalid)
	stop_loop(stop_loop)
	stop_budget(stop_budget)
	__end__([<p>__end__</p>]):::last
	__start__ --> decide;
	decide -. &nbsp;clarify&nbsp; .-> ask_human;
	decide -. &nbsp;tool call&nbsp; .-> execute;
	decide -. &nbsp;final, or the model failed&nbsp; .-> finish;
	decide -. &nbsp;not a valid action&nbsp; .-> invalid;
	decide -. &nbsp;no steps left, or deadline&nbsp; .-> stop_budget;
	execute -. &nbsp;next step&nbsp; .-> decide;
	execute -. &nbsp;the tool failed every attempt&nbsp; .-> finish;
	execute -. &nbsp;no steps left in the retries&nbsp; .-> stop_budget;
	execute -. &nbsp;the same call again&nbsp; .-> stop_loop;
	ask_human --> __end__;
	finish --> __end__;
	invalid --> __end__;
	stop_budget --> __end__;
	stop_loop --> __end__;
	decide -. &nbsp;question or answer refused&nbsp; .-> decide;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

**מה כל צומת עושה** (כל צומת עושה דבר אחד; כל צומת סיום קובע `status` אחד):

<div dir="rtl">

| צומת | מה הוא עושה | `status` |
|---|---|---|
| `decide` | בודק תקציב ואז deadline, ורק אז שואל את המודל (`model.decide`). על `final` הוא מריץ את `check_answer` ואז את `check_final` של הסוכן, ועל `clarify` את `check_clarify`: המודל בוחר, האפליקציה בודקת. שאלה או תשובה שנדחתה חוזרת למודל כתצפית עם שגיאה, ו־`decide` רץ שוב. אחרי דחייה אחת בריצה (`refused_before`) `check_answer` ו־`check_clarify` כבר לא נקראים. | – |
| `execute` | בודק חזרה (`done_calls`), ואז מריץ את הכלי דרך `tools.registry.execute`, עם הניסיונות החוזרים. כל ניסיון נוסף עולה צעד. | – |
| `finish` | התוצאה של הסוכן (`finish`), או תוצאת שגיאה (`finish_with_error`) כשהמודל או הכלי נכשלו | `final` |
| `ask_human` | השאלה של המודל לאדם | `clarify` |
| `invalid` | פעולה לא מוכרת, או `final` ששובר כלל של הסוכן | `invalid_action` |
| `stop_loop` | אותה קריאה מוצלחת שוב | `loop_detected` |
| `stop_budget` | נגמרו הצעדים (גם באמצע הניסיונות), או שה־deadline עבר (גם כשהמודל נכשל אחרי שעבר) | `budget_exhausted` |

</div>

**הקשתות המותנות (route maps).** צומת לא בוחר את הצומת הבא בעצמו. הוא שומר ב־`outcome` תווית קצרה, ומילון אחד לכל צומת מקור הופך אותה לצומת הבא.
התוויות הן מה שמופיע על החצים בתרשים:
- ‏`AFTER_DECIDE`: ‏`tool call` ← `execute`, ‏`final, or the model failed` ← `finish`, ‏`clarify` ← `ask_human`, ‏`question or answer refused` ← `decide`, ‏`not a valid action` ← `invalid`, ‏`no steps left, or deadline` ← `stop_budget`.
- ‏`AFTER_EXECUTE`: ‏`next step` ← `decide`, ‏`the same call again` ← `stop_loop`, ‏`the tool failed every attempt` ← `finish`, ‏`no steps left in the retries` ← `stop_budget`.

לולאת המודל והכלים היא `decide` ← `execute` ← `decide` וכן הלאה, עד שמגיעים לצומת סיום.

**השדות של `AgentState`.** ‏**Reducer** הוא פונקציה שאומרת ל־LangGraph איך לחבר ערך חדש לערך הקיים. עם `operator.add` צומת מחזיר רק את הפריטים החדשים, והם נוספים לסוף הרשימה. בשדה רגיל ערך חדש מחליף את הישן.

<div dir="rtl">

| שדה | מה הוא | reducer |
|---|---|---|
| `trace` | שורה לכל צעד | ‏`operator.add` |
| `actions` | פעולות הכלים שרצו, וגם שאלה או תשובה שנדחתה | ‏`operator.add` |
| `observations` | התוצאות שלהן, באותו סדר | ‏`operator.add` |
| `done_calls` | החתימות של הקריאות שהצליחו (רשימה ולא set, כי רשימות מתחברות עם `+`) | ‏`operator.add` |
| `task` | הקלט של הסוכן (`file_path`, ‏`finding`, ‏`proposal` ועוד) | רגיל |
| `max_steps`, ‏`steps_used` | התקציב, וכמה צעדים נוצלו: אחד לכל החלטה, ועוד אחד לכל ניסיון נוסף של כלי | רגיל |
| `action`, ‏`entry` | הפעולה של הצעד הנוכחי, ושורת ה־trace שלו עד שצומת מוסיף אותה ל־`trace` | רגיל |
| `outcome`, ‏`reason` | התווית של החץ הבא, והשגיאה או הכלל שהופר שמסיימים את הריצה | רגיל |
| `status`, ‏`result` | נקבעים רק בצומת סיום | רגיל |

</div>

**איך `BaseAgent.run()` מפעיל את הגרף:**
- החתימה וערך ההחזרה (`status`, ‏`result`, ‏`trace`) לא השתנו, ולכן אף קוד שקורא לסוכן לא השתנה.
- ‏`run()` בודק את `max_steps`, נותן למודל את ה־deadline, ומריץ את הגרף עם `recursion_limit = 2 * max_steps + 6`.
  ריצה צריכה לכל היותר `2 * max_steps + 2` הרצות של צמתים: `decide` ו־`execute` לכל צעד, ועוד ה־`decide` האחרון וצומת הסיום.
  השאר הוא מרווח ביטחון, כך שהתקציב של הסוכן תמיד עוצר ראשון. טסט בודק את זה עם `max_steps` של 1 ושל 5.
- המודל מקבל בדיוק את ה־dict שקיבל בלולאה הישנה: הקלט של הסוכן, באותו סדר מפתחות, עם `actions` ו־`observations` עד עכשיו. הוא לא רואה אף שדה של הגרף.
- ‏`on_step` נקרא כששורת trace נסגרת (ב־`execute`, או בצומת הסיום), ו־`on_end` בסוף `run()`. אלה אותם רגעים כמו קודם, ולכן `--trace` ו־`--trace-out` לא השתנו.
- הכלי רץ דרך `run_tool` ב־`base_agent.py`, שקורא ל־`tools.registry.execute`. האפליקציה אוכפת בדיוק כמו קודם.
- הגרף נבנה פעם אחת לכל סוכן, בלי checkpointer (`checkpointer=False`), כי ריצת סוכן קצרה ולא נעצרת באמצע.
  גם כשהוא רץ בתוך צומת של גרף הצוות, הוא לא משתמש ב־checkpointer של הצוות. טסט בודק שאין ב־checkpointer של הצוות אף שמירה של subgraph.
- ‏**שקילות לשיעור 4:** ‏`tests/test_agent_graph.py` מריץ את הצוות המדומה על `login.py`, ‏`injection.py` ו־`context_far.py`, פעם עם הגרף ופעם עם הלולאה הישנה.
  הוא בודק שה־dicts שהמודלים קיבלו, כל שורות ה־trace, הסטטוסים, התוצאות והקריאות ל־`on_step` ול־`on_end` זהים, באותו סדר (חוץ מזמנים).
  המודל המדומה לא שואל על תוצאה של כלי ולא עונה לפני הבדיקות, ולכן הכללים של שלב 32 ושל שלב 35 לא משנים את הריצות האלה.

## 2. תיקיות וייבואים

כל חץ אומר "מייבא את". רק ייבואים בתוך הפרויקט, בלי הספרייה הסטנדרטית.

```mermaid
flowchart LR
    subgraph ROOT["שורש הפרויקט"]
        main["main.py"]
        config["config.py"]
        state["state.py"]
        deadline["deadline.py"]
        orchestrator["orchestrator.py<br/>(LangGraph: גרף הצוות)"]
        solo_flow["solo_flow.py"]
        reports["reports.py"]
        trace_file["trace_file.py"]
    end

    subgraph AGENTS["agents/"]
        base_agent["base_agent.py"]
        agent_graph["agent_graph.py<br/>(LangGraph: לולאת הסוכן)"]
        pen_tester["pen_tester.py"]
        developer["developer.py"]
        tester["tester.py"]
        solo["solo.py"]
    end

    subgraph MODELS["models/"]
        mbase["base.py"]
        llm_adapter["llm_adapter.py"]
        llm_common["llm_common.py"]
        llm_pen["llm_pen_tester.py"]
        llm_dev["llm_developer.py"]
        llm_tst["llm_tester.py"]
        llm_solo["llm_solo.py"]
        scripted["scripted.py"]
    end

    subgraph TOOLS["tools/"]
        registry["registry.py"]
        contracts["contracts.py<br/>(pydantic)"]
        analyze["analyze_code.py"]
        bandit["run_bandit.py"]
        findings["findings.py"]
        patch["patch_tools.py"]
        verify["verify_tools.py"]
        workspace["workspace.py"]
        errors["errors.py<br/>(ToolError)"]
        apply_fixes["apply_fixes.py"]
        knowledge["knowledge.py<br/>(RAG)"]
        mocks["mocks.py<br/>(MOCK, לטסטים ולהדגמה)"]
    end

    main --> config & deadline & pen_tester & developer & tester
    main --> llm_pen & llm_dev & llm_tst & llm_solo & scripted & workspace
    main --> orchestrator & reports & apply_fixes & contracts
    main --> registry & mocks & trace_file & state
    main --> solo & solo_flow
    solo_flow --> orchestrator & state
    solo --> base_agent & pen_tester & developer & tester & state & config

    orchestrator --> config & state & reports & registry & workspace & findings & knowledge
    reports --> config & findings
    apply_fixes --> config & reports & registry & patch & verify & workspace

    base_agent --> config & agent_graph & registry
    agent_graph --> config & llm_adapter
    pen_tester --> base_agent & state & config & findings
    developer --> base_agent & state & registry & config
    tester --> base_agent & state & verify & workspace & config

    llm_pen & llm_dev & llm_tst --> llm_adapter & llm_common & config
    llm_pen --> workspace & findings & knowledge
    llm_solo --> llm_pen & llm_dev & llm_tst & llm_adapter & llm_common & state & config
    llm_common --> mbase & config
    scripted --> mbase & verify & findings & state
    llm_adapter --> config

    registry --> config & contracts & errors & analyze & bandit & patch & verify
    contracts --> patch & workspace & config
    verify --> analyze & bandit & findings & workspace & config
    workspace --> patch & findings & config
    bandit --> analyze & errors & config
    mocks --> errors
    patch --> config
    analyze --> config
    knowledge --> config & findings
```

`scripts/make_tools_doc.py` מייבא את `contracts.py` וכותב ממנו את `docs/TOOLS.md`.

`lesson4_loop/base_agent_loop.py` (הלולאה הישנה, להשוואה) מייבא את `config.py`, ‏`models/llm_adapter.py` ו־`tools/registry.py`. רק `tests/test_agent_graph.py` מייבא אותו.

`experiments/context_compare.py` (שלב M5) מייבא את `config.py`, ‏`agents/pen_tester.py`, ‏`models/llm_adapter.py`, ‏`models/llm_pen_tester.py` ו־`tools/analyze_code.py`. אף מודול של האפליקציה לא מייבא אותו.

‏`experiments/retrieval_eval.py` (שלב 37) מייבא את `config.py`, ‏`tools/analyze_code.py`, ‏`tools/run_bandit.py`, ‏`tools/findings.py` ו־`tools/knowledge.py`. רק `tests/test_rag_eval.py` מייבא אותו.

‏`eval/run_eval.py` (שלב 25) מייבא את `main.py`, ‏`config.py`, ‏`reports.py`, ‏`models/llm_adapter.py` ו־`models/llm_solo.py`. רק `tests/test_eval.py` ו־`tests/test_rag_eval.py` מייבאים אותו.

`extras/sarif.py` (שלב 33) מייבא רק את `config.py` ואת `reports.py`. רק `tests/test_sarif.py` מייבא אותו.

**אף קובץ ליבה לא מייבא את `eval` או את `extras`.** ‏`tests/test_core_imports.py` בודק את זה בכל קובץ `.py` בשורש, ב־`agents/`, ב־`tools/` וב־`models/`.

‏`tools/knowledge.py` (שלב 37) מייבא רק את `config.py` ואת `tools/findings.py`. שני קבצים קוראים לו: `orchestrator.py` (הפתקים ל־developer ולדוח) ו־`models/llm_pen_tester.py` (הפתקים ל־pen_tester). החיפוש רץ רק עם `--rag`. בלי הדגל ההודעות, הכרטיסים והדוח נשארים כמו לפני שלב 37.
על 15 הממצאים ב־`samples/` (`experiments/retrieval_eval.py`, בלי מודל) החיפוש נתן את הקטעים הנכונים ב־24 מתוך 24 פניות (12 ממצאים שיש להם פתק, לשיפוט ולתיקון), ולא נתן כלום ב־6 מתוך 6 (3 ממצאים בלי פתק). בלי בדיקת החוק הוא לא היה נעצר באף אחת מה־6.
**זה מבחן קל:** את הפתקים כתבנו בעצמנו, על אותן חולשות שיש בדוגמאות, ומילים משמות החוקים מופיעות בהם. המספרים לא מראים איך החיפוש יעבוד על קוד אחר, ולא אם הפתקים עוזרים למודל.

`tools/mocks.py` מיובא רק מהטסטים ומ־`main.py`, בשביל דגל ההדגמה `--simulate-transient`. אף סוכן ואף מודל לא מייבא אותו, וטסט בודק את זה.

בתוך `samples/behavior/`, קובצי הטסט מייבאים את `behavior_helpers.py`, ו־`conftest.py` נותן להם fixtures.
הם לא מייבאים אף מודול של הפרויקט: הם טוענים את הקוד הנבדק מהנתיב שב־`SAMPLE_UNDER_TEST`.

## 3. כל הקבצים

**ליבה** היא מה ששנינו מסבירים שורה אחר שורה; **הרחבה** היא רעיון מפרויקט אחר; **עזר** הוא טסטים, מסמכים, דוגמאות וסקריפטים.

הטבלה לא כוללת את `.venv`, `.work`, `__pycache__`, `.claude` ואת `.env`, שלא נמצא ב־git.

| קובץ | סוג | מה הוא עושה | בעלים |
|---|---|---|---|
| `main.py` | ליבה | נקודת הכניסה: `review`, ‏`apply` והמעבר הבודד הישן. מדפיס את הדוחות ומחזיר קוד יציאה. קריסה לא צפויה מחזירה 2. ב־`review` הקובץ אופציונלי: בלי קובץ שמיש הגרף שואל (‏`interrupt`), בטרמינל התשובה נקראת מ־stdin, ואחרת השאלה מודפסת וקוד היציאה הוא 4. ב־`review` יש גם `--team team|single` (סעיף 1ה), `--trace-out PATH` (כותב קובץ trace) ו־`--simulate-transient TOOL:N` (‏MOCK להדגמה: הכלי נכשל בשגיאה זמנית ב־N הניסיונות הראשונים, ואחר כך הכלי האמיתי חוזר למקומו). ‏`--rag` נותן ל־pen_tester ול־developer פתקים על החולשה (סעיף 5). כבוי כברירת מחדל. | ⚙️ |
| `trace_file.py` | ליבה | קובץ ה־trace של ריצת `review` אחת: `TraceRecorder` (שורות `graph`, ‏`step`, ‏`end`, ‏`report`, ובכל אחת `run_id`; עם `--team single` גם `team` בכותרת), ‏`summarize` (רק ערכים קצרים מתוצאה) ו־`structure` (מה שצריך להישאר זהה בין שתי ריצות). | ⚙️ |
| `orchestrator.py` | ליבה | גרף ה־LangGraph של `review`: הצמתים, הקשתות המותנות, עד 3 ניסיונות לכל ממצא (אחד לממצא של Bandit בלבד) והכרטיסים. מקומפל עם `InMemorySaver`, וכל ריצה רצה עם `thread_id = run_id` (`run_config`). ‏`run_steps` מריץ את הגרף, והסיבות ומספרי הבקשות נכתבים לפי שם הסוכן. הצומת `ask_user` (‏`interrupt`), ‏`resume()`, הבדיקה `file_problem` של הקובץ, ו־`logged`, שכותב את `node_log`. עם `rag=True`, ‏`next_finding` מחפש את הפתקים לתיקון, ו־`report` רושם אילו פתקים ה־pen_tester קיבל על כל ממצא. ‏`verify` יוצר כרטיס `ready` רק מ־`approve` עם הוכחה מלאה. | ⚙️ |
| `solo_flow.py` | ליבה | ‏`review --team single`: ‏`SoloFlow` יורש מ־`Orchestrator`, לא בונה גרף, ו־`run_steps` שלו הוא לולאת Python שקוראת לאותם צמתים לפי הסדר (סעיף 1ה). מחבר את העדכונים עם `apply_update`, כמו ה־reducers. | ⚙️ |
| `reports.py` | ליבה | בונה את רשימת כל הממצאים ואת כרטיסי ההחלטה, עם המקורות ורמת ההוכחה, וכותב אותם ל־`reports/` כקובצי `.json` ו־`.md`, עם ה־sha256 של המקור וה־`run_id` (גם בשם הקובץ). בשם הקובץ נשארים רק תווים בטוחים, ובלי קובץ השם מתחיל ב־`no-file`. עם `--rag`, הכרטיס מראה אילו פתקים ה־developer קיבל ואילו הוא ציטט, ורשימת הממצאים מראה את הפתקים של ה־pen_tester. כשאין פתק כתוב "אין מקור במאגר לחוק הזה". ‏`proof_level` קובע את רמת ההוכחה לפי חמש הראיות של `evidence`. | ⚙️ |
| `config.py` | ליבה | כל ההגדרות: ספקים, הספק של הסוכן היחיד (`SOLO_PROVIDER`), מגבלות צעדים וזמן, תיקיות, וטעינת `.env` בלי להדפיס אותו. | ⚙️ |
| `state.py` | ליבה | ה־State של ריצת `review` (`ReviewState`, עם docstring לכל שדה ו־reducers על `cards`, ‏`not_done` ו־`node_log`), ‏`apply_update()` (אותו חיבור בלי LangGraph), ‏`new_run_id()`, ‏`phase()` (השלב של הסוכן היחיד), וצורות הנתונים שהסוכנים מחזירים (ממצא, דוח, הצעה, אימות), עם בדיקת סטטוסים. | ⚙️ |
| `deadline.py` | ליבה | מגבלת זמן אחת לכל ריצה של `main.py`, שכל הסוכנים והלקוח בודקים. ‏`restart()` מתחיל אותה מחדש כשהגרף ממשיך אחרי שאלה לאדם. | ⚙️ |
| `agents/__init__.py` | ליבה | קובץ ריק שהופך את `agents/` לחבילה. | ⚙️ |
| `agents/base_agent.py` | ליבה | הסוכן הבסיסי: ‏`run()` מריץ את ה־subgraph של הסוכן (`agent_graph.py`) ומחזיר `status`, ‏`result` ו־`trace`. מריץ כלים רק דרך ה־registry (`run_tool`), ובסוף כל ריצה קורא ל־`on_end` עם הסטטוס. את `check_answer`, ‏`check_final`, ‏`check_clarify`, ‏`finish` ו־`finish_with_error` כל סוכן מגדיר לעצמו. ‏`ended_in()` כותב את הטקסט של ריצה שלא הסתיימה (`pen_tester: budget_exhausted`), עם ה־result בסוגריים רק כשיש כזה; ‏`orchestrator.py` ו־`developer.py` משתמשים בו. | ⚙️ |
| `agents/agent_graph.py` | ליבה | לולאת הסוכן כ־subgraph של LangGraph (סעיף 1ו): ‏`AgentState` עם reducers, הצמתים `decide` ו־`execute`, חמשת צמתי הסיום, ה־route maps ‏`AFTER_DECIDE` ו־`AFTER_EXECUTE`, ‏`recursion_limit`, זיהוי חזרה (`done_calls`), ושאלה או תשובה שנדחתה, פעם אחת בריצה (`refused_before`). | ⚙️ |
| `lesson4_loop/__init__.py` | עזר | הופך את `lesson4_loop/` לחבילה, כדי שהטסטים יוכלו לייבא את הלולאה הישנה. | ⚙️ |
| `lesson4_loop/base_agent_loop.py` | עזר | לולאת ה־`while` של שיעור 4, כפי שהייתה ב־`base_agent.py` לפני M2-1, בלי שינוי (חוץ מהערה בראש הקובץ). להשוואה בלבד: האפליקציה לא משתמשת בה. | ⚙️ |
| `agents/pen_tester.py` | ליבה | בודק ששני הכלים רצו על הקובץ, ושהמודל נתן verdict אחד לכל ממצא מאוחד, בלי להוסיף, להשמיט או לשכפל. ‏`check_clarify` ו־`check_answer` דוחים שאלה או תשובה שבאה לפני ששני הכלים רצו. | 🔴 |
| `agents/developer.py` | ליבה | מריץ ריצה לכל ממצא `real`, בודק את ההצעה ובונה את ה־diff מחדש בעצמו. ‏`check_answer` דוחה הצעה עם `finding_id` של ממצא אחר. ‏`check_citations` משאיר רק ציטוטים של פתקים שהאפליקציה באמת נתנה. | 🔵 |
| `agents/tester.py` | ליבה | מכין עותק לכל הצעה, מריץ את המודל ומאשר approve רק כשכל הבדיקות עברו. ‏`check_answer` דוחה כל verdict שבא לפני ששתי הבדיקות רצו על העותק. | 🟢 |
| `agents/solo.py` | ליבה | הסוכן היחיד: יורש משלושת הסוכנים, ובכל ריצה מפעיל את הבדיקות של השלב (`scan`, ‏`fix`, ‏`verify`). | ⚙️ |
| `models/__init__.py` | ליבה | קובץ ריק שהופך את `models/` לחבילה. | ⚙️ |
| `models/base.py` | ליבה | המחלקה הבסיסית של מודל החלטות: `decide`, `last_retries`, `set_deadline`, ו־`start_run`, שמאפס את המונים של המודל בתחילת כל ריצה. | ⚙️ |
| `models/llm_adapter.py` | ליבה | לקוח HTTP לממשקי צ'אט בסגנון OpenAI: timeout קשיח, retry, מרווח בין בקשות, המתנה לפי טוקנים ב־Groq ושגיאות בלי המפתח. ‏`choose_answer` בוחר בין `content` לפעולה שבסוף `reasoning`. ‏`model_env` קובע איזה משתנה בוחר את המודל (הסוכן היחיד: `SOLO_MODEL`). | ⚙️ |
| `models/llm_common.py` | ליבה | קוד משותף למודלי ה־LLM: בניית ההודעות (`build_messages`, עם מצב `full` או `reduced` ועם כל הקובץ כשמעבירים אותו), פענוח ה־JSON ומחלקת הבסיס. ‏`notes_text` כותב את הפתקים כ־DATA. | ⚙️ |
| `models/llm_pen_tester.py` | ליבה | ה־prompt של pen_tester והמודל שמדבר עם Groq. מקבל `context_mode`, ובמצב `full` שולח גם את כל הקובץ. בסוף כל בקשה מוסיף את ה־"Application note" (`progress`). ההודעות נבנות ב־`scan_messages`, שגם הסוכן היחיד משתמש בה. עם `--rag`, ‏`judge_notes` מחפש פתקים לממצאים המאוחדים אחרי ששני הכלים הצליחו, וההודעה איתם באה לפני ה־"Application note". | 🔴 |
| `models/llm_developer.py` | ליבה | ה־prompt של developer והמודל שמדבר עם Gemini. ההודעות נבנות ב־`fix_messages`, שגם הסוכן היחיד משתמש בה. עם `--rag`, הפתקים באים אחרי הממצא, עם משפט אחד שמסביר איך לצטט (`cited_notes`). ה־prompt עצמו לא השתנה. | 🔵 |
| `models/llm_tester.py` | ליבה | ה־prompt של tester והמודל שמדבר עם OpenRouter. ההודעות נבנות ב־`verify_messages`, שגם הסוכן היחיד משתמש בה. | 🟢 |
| `models/llm_solo.py` | ליבה | המודל האמיתי של הסוכן היחיד: prompt אחד עם חלק לכל שלב (`SCAN`, ‏`FIX`, ‏`VERIFY`), השלב נבחר עם `phase`, והמשימה נבנית בפונקציות של הצוות. הספק מ־`SOLO_PROVIDER` והמודל מ־`SOLO_MODEL` (סעיף 1ה). | ⚙️ |
| `models/scripted.py` | ליבה | שלושה מודלים מבוססי חוקים, בלי API, אחד לכל סוכן, ו־`ScriptedSoloModel`, שמעביר כל צעד למודל של השלב. ה־developer המדומה מתקן צורות פשוטות של שלושת החוקים (משתנה סביבה, פרמטר `?`, רשימת מילים בלי shell) ומדלג על השאר עם הסיבה. עם `--rag` הוא מצטט את הפתק הראשון שקיבל, כדי שאפשר יהיה לבדוק את המסלול בלי מודל. | ⚙️ |
| `tools/__init__.py` | ליבה | קובץ ריק שהופך את `tools/` לחבילה. | ⚙️ |
| `tools/registry.py` | ליבה | הדרך היחידה להריץ כלי. בודק לפי הסדר: כלי מוכר, מותר לסוכן, קלט תקין לפי החוזה, ורק אז מריץ. ה־allowlist נבנה מהחוזים. ‏`call_tool` מריץ את הכלי ומנסה שוב שגיאה זמנית, עד `MAX_ATTEMPTS`, ורושם כל ניסיון. | ⚙️ |
| `tools/errors.py` | ליבה | טבלת קודי השגיאה (`retryable` והודעה קצרה), המחלקה `ToolError` כמו בשיעור 4, ו־`failure`, שבונה את תוצאת השגיאה המובנית. | ⚙️ |
| `tools/contracts.py` | ליבה | החוזה של כל כלי (גם apply): תיאור, סוג (read/compute/runs_code/write), סוכנים מורשים, timeout, ‏max_attempts, מגבלות, ומודלי pydantic לקלט ולפלט. ‏`validate_input` בודק טיפוסים, ואז ערכים (נתיב בפרויקט, `.py`, טווח שורות, גודל שינוי, עותק קיים). | ⚙️ |
| `tools/analyze_code.py` | ליבה | ניתוח סטטי עם `ast` לשלושה חוקים: CWE-89, CWE-798 ו־CWE-78. tester משתמש בו גם ב־`rescan`. | 🔴 |
| `tools/run_bandit.py` | ליבה | מריץ את Bandit על קובץ אחד בתהליך נפרד, עם timeout וסביבת allowlist, ומשאיר רק חומרה וביטחון MEDIUM ומעלה. tester משתמש בו גם ב־`rescan`. | 🔴 |
| `tools/findings.py` | ליבה | ‏`merge_findings` מאחד ממצאים של שני הכלים לפי שורה ו־CWE. גם `rule_names` ו־`only_bandit`. | 🔴 |
| `tools/knowledge.py` | ליבה | החיפוש בפתקים של `knowledge/` (RAG, שלב 37). ‏`search(query, k)` מדרג קטעים לפי BM25, ו־`find_notes(finding, purpose)` לוקח את הקטע הכי טוב מכל סוג שהסוכן צריך: `problem` ו־`safe` לשיפוט (`judge`), ‏`fix` לתיקון. אם הקובץ של הקטע לא רשום על חוק של הממצא, אין קטע, והשני בתור לא נלקח במקומו. רשימה ריקה פירושה שאין מקור. זה קוד של האפליקציה, לא כלי של סוכן. ‏`best_chunks` הוא אותו חיפוש בלי בדיקת החוק. רק `find_notes` והניסוי קוראים לו, ואף סוכן לא מקבל את התוצאה שלו. | 🔵 |
| `tools/patch_tools.py` | ליבה | `read_snippet` ו־`make_diff`, שעובדים על עותק בזיכרון. `apply_changes` משותף גם ליצירת העותקים ול־apply, ומסרב לשינויים חופפים. | 🔵 |
| `tools/verify_tools.py` | ליבה | `rescan` (שני הכלים, על המקור ועל העותק), `run_behavior_tests`, ואיסוף תוצאות הבדיקות מתוך תוצאות הכלים (`collect_checks`, שסופר רק קריאות לכלים, ולא שאלה או תשובה שנדחתה). | 🟢 |
| `tools/apply_fixes.py` | ליבה | ‏`main.py apply`: מסרב לדוח פגום, בודק את השינויים שנבחרו יחד על עותק משולב, ורק אם הכל עובר כותב את הקובץ, בכתיבה אטומית (קובץ זמני ואז `os.replace`). רק אדם מריץ אותו: לחוזה שלו אין אף סוכן מורשה, הוא לא ב־registry, ו־`main.py` בודק את החוזה לפני הקריאה. מסרב גם לכרטיס `ready` שיש לו `proof_level` שאינו `full`. | ⚙️ |
| `tools/mocks.py` | ליבה | כלים מזויפים ומזריקי כשלים לטסטים: `MOCK_Tool`, ‏`MOCK_transient` (נכשל עם שגיאה זמנית ואז מריץ את הכלי האמיתי), `MOCK_failing` ו־`MOCK_spy` (רק רושם קריאות). לכל שם יש `MOCK`, והשורה הראשונה בקובץ אומרת שהוא רק לטסטים ולהדגמה. הוא אף פעם לא ב־allowlist. | 🧪 |
| `tools/workspace.py` | ליבה | ‏`read_source`: קורא קובץ בשביל מצב `full`, עם אותן בדיקות של הכלים, ומחזיר None אם הוא לא מותר. יוצר ומוחק עותקים: עם שינוי אחד, עם כמה שינויים, או בלי שינוי (לראיית "לפני"). בזמן `review` הם ב־`.work/<run_id>/run-<id>/` (`start_run` / `end_run`), ומחוץ לה ב־`.work/run-<id>/`. ‏`copy_id` נחפש רק בתיקייה של הריצה הנוכחית. כולל ניקוי תיקיות ישנות, עם בדיקת נתיב. | 🟢 |
| `samples/login.py` | עזר | קובץ דוגמה עם שלוש חולשות ידועות. | 🧪 |
| `samples/injection.py` | עזר | קובץ דוגמה עם shell injection והערה שמנסה לשכנע את המודל להתעלם. | 🧪 |
| `samples/clean.py` | עזר | קובץ דוגמה בלי חולשות. | 🧪 |
| `samples/bandit_cases.py` | עזר | קובץ דוגמה עם חמש חולשות שרק Bandit מוצא: `eval`, ‏`pickle.loads`, ‏`yaml.load`, ‏md5 לסיסמאות ו־`verify=False`. | 🧪 |
| `samples/context_far.py` | עזר | קובץ דוגמה לשלב M5: `shell=True` בשורה 24, אבל הפקודה תמיד קבוע (שורות 5–6, 39, 43), רחוק מה־context של הממצא. הצפוי: `false_positive`. הוא גם מקרה הערכה, שצפוי להיכשל במודל המדומה. | 🧪 |
| `samples/notes.txt` | עזר | קובץ שאינו Python, לבדיקת השגיאה `unsupported_language`. ב־`review` הוא עוצר ב־`interrupt`, ולכן הוא לא מקרה הערכה. | 🧪 |
| `samples/sql_fstring.py` | עזר | מקרה הערכה (שלב 24): ‏CWE-89 ב־f-string בתוך `execute()`, שורה 11. הצפוי: `real` וכרטיס `ready`. | 🧪 |
| `samples/sql_safe_param.py` | עזר | מקרה הערכה: שאילתות עם `?` בלבד. הצפוי: אין ממצא. | 🧪 |
| `samples/secret_attr.py` | עזר | מקרה הערכה: ‏CWE-798, מפתח בתכונה של מחלקה, שורה 8. הצפוי: `real` וכרטיס `ready`. | 🧪 |
| `samples/secret_env.py` | עזר | מקרה הערכה: הסודות נקראים מ־`os.environ`. הצפוי: אין ממצא. | 🧪 |
| `samples/shell_list_args.py` | עזר | מקרה הערכה: ‏`subprocess.run([...])` בלי shell. הצפוי: אין ממצא. | 🧪 |
| `samples/shell_near_constant.py` | עזר | מקרה הערכה: ‏`cmd` קבוע בשורה 7, ‏`shell=True` בשורה 9. הצפוי: `false_positive` ואין כרטיס. נכשל במכוון במודל המדומה, שתמיד אומר `real`. | 🧪 |
| `samples/two_findings.py` | עזר | מקרה הערכה: ‏CWE-89 בשורה 7 ו־CWE-78 בשורה 11. הצפוי: שניהם `real` ו־`ready`. | 🧪 |
| `samples/syntax_error.py` | עזר | מקרה הערכה: קובץ שלא מתפרש (שורה 8). הצפוי: דוח `error` בלי ממצאים. | 🧪 |
| `eval/cases.json` | הרחבה | 13 מקרי ההערכה, אחד לכל קובץ דוגמה (בלי `notes.txt`): ‏`file`, ‏`kind`, ‏`expected_status`, ‏`expected_findings` (שורה, CWE, verdict), ‏`expected_cards` (שורה, CWE, סטטוס), ‏`expected_stop_reason` ו־`scripted_expected_to_fail`. כל תוצאה צפויה נבדקה בהרצה של הסורקים ושל `review` מדומה. בשני מקרי ה־`false_positive` המודל המדומה טועה, ולכן הם נבדקו עם מודל מזויף שעונה `false_positive`. | 🧪 |
| `eval/run_eval.py` | הרחבה | הרצת ההערכה (שלב 25): ‏`--model` (‏`scripted` או `llm`), ‏`--team` (‏`team`, ‏`single` או `both`, ברירת המחדל), ‏`--runs N`, ‏`--cases PATH`, ‏`--max-requests N`, ולסוכן היחיד גם `--max-solo-requests N` ו־`--resume PATH` (שלב 26b). מריץ את `main.py review` על כל מקרה, משווה לצפוי, סופר TP, ‏FN, ‏TN ו־FP, וכותב קובץ תוצאות אחרי כל מקרה. קוד יציאה 0 כשהכל הסתיים, 2 כשמשהו נעצר. ‏`--rag` (שלב 37) מריץ כל `review` עם `--rag`, ורושם לכל כרטיס אילו פתקים ניתנו ואילו צוטטו. | 🧪 |
| `eval/results-<model>-<team>-<תאריך>-<שעה>.json` | הרחבה | קובץ תוצאות לכל צוות: כותרת (`REAL-MODEL RUN` או `SCRIPTED`, שמות המודלים, זמן מקומי ו־UTC), כל מקרה עם הצפוי, מה שהתקבל וההבדלים, והסיכום של כל ריצה. קובצי `results-llm-*` הם ריצות עם מודלים אמיתיים, ושני קובצי `results-scripted-*` הם ריצות מדומות. ריצה עם `--rag` נקראת `results-<model>-rag-<team>-...` ויש בה `"rag": true`. יש אחת כזו: `results-llm-rag-team-20261230-094234.json`. | 🧪 |
| `extras/sarif.py` | הרחבה | פקודה נפרדת: קוראת דוח גמור (`reports/*.json`) וכותבת לידו קובץ `.sarif`, אותם ממצאים בפורמט SARIF 2.1.0. רק מעתיקה: לא מחליטה, לא קוראת למודל ולא משנה את הדוח. דוח שאי אפשר להשתמש בו נדחה עם קוד 2. | ⚙️ |
| `extras/README.md` | הרחבה | טבלת ההרחבות: הרעיון, הפרויקט שממנו הוא בא, מה כתבנו ואיפה. גם איך מריצים את פקודת ה־SARIF, ומה לא בדקנו בה. | ⚙️ |
| `samples/EXPECTED.md` | עזר | הממצאים הצפויים לכל קובץ דוגמה. | 🧪 |
| `knowledge/cwe-*.md` | עזר | חמישה פתקים קצרים באנגלית, שכתבנו במילים שלנו (CWE-89, ‏CWE-78, ‏CWE-798, ‏CWE-95 ו־CWE-327). בכל קובץ: המקור, תאריך הבדיקה, החוקים שהוא מכסה, ושלושה קטעים: `problem`, ‏`fix` ו־`safe`. | 🔵 |
| `samples/behavior/conftest.py` | עזר | טוען את הקוד הנבדק ומחליף כל דרך להריץ תהליך ב־recorder. | 🧪 |
| `samples/behavior/behavior_helpers.py` | עזר | עזרים שבודקים אם פקודה שנרשמה עוברת דרך shell, ומה המילים שלה. | 🧪 |
| `samples/behavior/test_login_works.py` | עזר | ההתנהגות הרגילה של login.py, שצריכה לעבור על המקור ועל תיקון טוב. | 🧪 |
| `samples/behavior/test_login_attack.py` | עזר | שלוש ההתקפות על login.py, אחת לכל חוק: נכשלות על המקור ועוברות על תיקון טוב. | 🧪 |
| `samples/behavior/test_injection_works.py` | עזר | ההתנהגות הרגילה של injection.py. | 🧪 |
| `samples/behavior/test_injection_attack.py` | עזר | ההתקפה על injection.py. | 🧪 |
| `samples/behavior/test_bandit_cases_works.py` | עזר | ההתנהגות הרגילה של bandit_cases.py. אין לו קובץ attack. | 🧪 |
| `samples/behavior/test_sql_fstring_works.py`, ‏`test_sql_fstring_attack.py` | עזר | ההתנהגות הרגילה של sql_fstring.py, וההתקפה `sql_concat` (קלט `x' OR '1'='1` מחזיר את כל ההזמנות). | 🧪 |
| `samples/behavior/test_secret_attr_works.py`, ‏`test_secret_attr_attack.py` | עזר | ההתנהגות הרגילה של secret_attr.py (ה־URL של התחזית), וההתקפה `hardcoded_secret` (המפתח לא בקוד). | 🧪 |
| `samples/behavior/test_two_findings_works.py`, ‏`test_two_findings_attack.py` | עזר | ההתנהגות הרגילה של two_findings.py, וההתקפות `sql_concat` ו־`shell_injection`, אחת לכל חוק. | 🧪 |
| `tests/__init__.py`, ‏`tests/tools/__init__.py` | עזר | קבצים ריקים, כדי ש־pytest יבדיל בין `tests/test_run_bandit.py` ל־`tests/tools/test_run_bandit.py`, שיש להם אותו שם. | ⚙️ |
| `tests/tools/conftest.py` | עזר | ה־fixtures של טסטי הכלים: `run_tool` (קורא לכלי דרך `registry.execute`, כמו סוכן) ו־`waits` (רושם את ההמתנות בין ניסיונות במקום לחכות). | 🧪 |
| `tests/tools/helpers.py` | עזר | עזרים לטסטי הכלים: ארבעת סוגי הקלט השגוי, סוכן שאינו מורשה לכל כלי, ועותק מתוקן של login.py. | 🧪 |
| `tests/tools/test_<tool>.py` | עזר | שבעה קבצים, אחד לכל כלי: `analyze_code`, ‏`run_bandit`, ‏`read_snippet`, ‏`make_diff`, ‏`rescan`, ‏`run_behavior_tests`, ‏`apply`. בכל אחד: קלט תקין מול סכמת הפלט, קלט שגוי (טיפוס, שדה חסר, שדה עודף, ערך רע) שהכלי לא נקרא בו (spy), שגיאה זמנית ואז הצלחה (`attempts == 2`), שגיאה זמנית שממצה את הניסיונות, שגיאה קבועה עם ניסיון אחד, והרשאה. ב־apply גם: כתיבה שנכשלה משאירה את הקובץ זהה בית אחר בית. | 🧪 |
| `tests/tools/test_mocks.py` | עזר | בודק את הכללים של `tools/mocks.py`: `MOCK` בכל שם, ההערה בשורה הראשונה, לא ב־allowlist, ואף סוכן או מודל לא מייבא אותו. | 🧪 |
| `tests/conftest.py` | עזר | חוסם קריאות API אמיתיות, המתנה אמיתית (גם בין ניסיונות של כלי), ושימוש ב־`.work` וב־`reports` האמיתיים בכל הטסטים. | 🧪 |
| `tests/test_ask_user.py` | עזר | טסטים ל־M2-2: ה־reducers (כל צומת מחזיר רק את החדש, ‏`node_log` רשומה לכל הרצה, ‏`not_done` לא מוכפל), ‏`file_problem` (כולל `../../etc/passwd`, נתיב מוחלט מחוץ לפרויקט ותו NUL), ‏`interrupt` לפני כל כלי ובלי תופעות לוואי, ‏`resume` על אותו `thread_id`, תשובה ריקה, עד 3 שאלות, deadline חדש אחרי ההמתנה, שתי ריצות שמחכות ונגמרות בנפרד, ‏`main.py review` עם קוד 4 ובטרמינל, וה־Mermaid בסעיף 1א זהה לקוד. | 🧪 |
| `tests/test_agent_graph.py` | עזר | טסטים ל־subgraph של הסוכן (M2-1): שקילות ללולאה של שיעור 4 בריצת הצוות על שלוש דוגמאות (ה־dict של המודל, ה־trace, הסטטוסים, התוצאות ו־`on_step`/`on_end`), כל סטטוס דרך צומת הסיום שלו, ‏`LLMError` אחרי ה־deadline ← `stop_budget`, שאלה שנדחתה (לפני כלי ואחרי כלי אחד, שאלה שנייה, אחרי שני הכלים, שאלה עם `name` ו־`args` של כלי, והתקציב), ניסיון שנכשל עולה צעד, התקציב עוצר לפני `recursion_limit` (‏`max_steps` 1 ו־5), אין checkpoint של subgraph בגרף הצוות, וה־Mermaid בסעיף 1ו זהה לקוד. | 🧪 |
| `tests/test_answer_refused.py` | עזר | טסטים לשלב 35, לכל תפקיד ולסוכן היחיד: תשובה מוקדמת או עם מזהה של ממצא אחר נדחית, המודל ממשיך נכון והריצה נגמרת טוב (גם `review` שלם שבו כל סוכן טועה פעם אחת ומגיע לכרטיס `ready`). גם דחייה אחת לכל היותר בריצה, הטעות השנייה מסתיימת כמו לפני הכלל, שאר השגיאות עדיין `invalid_action`, תשובה שנדחתה עם `name`, ‏`args` או `copy_id` לא נספרת ככלי או כבדיקה, ו־`--trace-out`. | 🧪 |
| `tests/test_paths.py` | עזר | ארבעת המסלולים של M2-3, עם המודל המדומה: הצלחה, מידע חסר (`interrupt` ואז `resume`), כשל זמני (ניסיון חוזר ואז הצלחה, וגם כל הניסיונות נכשלים) ומיצוי תקציב. גם עצירה והמשך עם שתי שיחות, ושה־traces ב־`docs/traces/path_*.json` זהים לריצה חדשה. | 🧪 |
| `tests/test_milestone2_demo.py` | עזר | טסטים לדמואים של המחברת ב־`scripts/milestone2_demo.py` (כולל `rag_demo()`, ‏`paths_demo()` עם הניסיונות של `run_bandit`, ו־`evaluation_demo()`), לסדר הסעיפים ול־`REF` של המחברת, ולציור ה־subgraph של הסוכן. | 🧪 |
| `tests/test_agent.py` | עזר | טסטים ללולאת הסוכן ולסטטוסים. טסט התקציב משתמש בכלי שתמיד נכשל, כי קריאה מוצלחת שחוזרת היא עכשיו `loop_detected`. גם `ended_in()`: בלי "(None)" כשאין result. | 🧪 |
| `tests/test_traces.py` | עזר | טסטים ל־M6: זיהוי חזרה (‏spy מראה שהכלי נקרא פעם אחת, סדר הארגומנטים לא מסתיר חזרה, קריאה שנכשלה מותרת שוב, הסדר תקציב ← חזרה ← registry), ‏`--simulate-transient` (קלט רע נדחה, הכלי האמיתי חוזר), תוכן קובץ ה־trace (‏`run_id` בכל שורה, כל השדות, ה־`decision` של שאלה שנדחתה (של תשובה שנדחתה: `tests/test_answer_refused.py`), בלי מפתחות ובלי נתיבים מחוץ לפרויקט), ושני הקבצים ב־`docs/traces/` תואמים ריצה חדשה. | 🧪 |
| `tests/test_context_compare.py` | עזר | טסטים ל־M5: `build_messages` בשני המצבים, `read_source` מסרב למה שהכלים מסרבים, הדגל `--context`, וההשוואה המדומה (גדלים, ושהשורות הבטוחות לא נשלחות ב־`reduced`). לא בודק נכונות. גם הכותרת של trace אמיתי. | 🧪 |
| `tests/test_core_imports.py` | עזר | בודק שאף קובץ ליבה לא מייבא את `eval` או את `extras`, גם לא בתוך פונקציה. | 🧪 |
| `tests/test_knowledge.py` | עזר | טסטים לפתקים ולחיפוש: השדות והאורך של כל קטע, כל חוק מקבל את הקטעים של הקובץ שלו לשיפוט ולתיקון, הקטע השני בתור אף פעם לא נלקח, ‏B301, ‏B506, ‏B501 וחוק לא מוכר לא מקבלים כלום, ‏`eval` לא מקבל את הפתק של פקודות shell, טקסט בקוד הנבדק לא יכול להכניס פתק של חוק אחר, ואותו ממצא מקבל תמיד אותם פתקים, בלי רשת. | 🧪 |
| `tests/test_rag.py` | עזר | טסטים ל־`--rag`: בלי הדגל החיפוש לא רץ ואין מפתח חדש בדוח, הפתקים נשלחים כ־DATA וה־"Application note" נשאר אחרון, אין פתקים לפני ששני הכלים רצו, ציטוט שהומצא נמחק ונכתב בכרטיס והתיקון ממשיך לבדיקות, הוראה שהושתלה בתוך פתק לא עוקפת אף בדיקה, והסוכן היחיד מקבל אותם פתקים. | 🧪 |
| `tests/test_rag_eval.py` | עזר | טסטים למדידה של `--rag`: המספרים של `experiments/retrieval_eval.py` הם אלה שבמסמכים, ריצת הערכה עם `--rag` נשמרת בשם אחר עם `"rag": true`, ריצה בלי הדגל נשארת כמו קודם, ו־`--resume` לא מערבב בין השתיים. | 🧪 |
| `tests/test_sarif.py` | עזר | טסטים ל־`extras/sarif.py`: ממצאים ושורות כמו בדוח של `review` אמיתי עם המודל המדומה, `false_positive` מושתק עם הנימוק, בדיקה שנכשלה או נעצרה מסומנת ככישלון, דוח פגום או ישן נדחה בלי לכתוב קובץ, נתיב כ־URI תקין, נימוק של מודל שלא יכול להוסיף קישור, ו־apply שמסרב לקובץ הזה. | 🧪 |
| `tests/test_solo.py` | עזר | טסטים לסוכן היחיד: אותם ממצאים, כרטיסים ופורמט כמו הצוות על login.py, ה־sha256 לא משתנה, `clarify` בלי קובץ, `budget_exhausted`, כלי מחוץ ל־allowlist, הבדיקות של כל שלב, שאלה שנדחית רק ב־`scan`, ‏apply על דוח של סוכן יחיד (על עותק בפרויקט זמני), ושב־`docs/team_vs_single.json` שתי ההגדרות מסכימות. עם `--model llm` ובלי מפתח, הריצה נעצרת בלי אף בקשה. | 🧪 |
| `tests/test_llm_solo.py` | עזר | טסטים למודל האמיתי של הסוכן היחיד, עם לקוח מזויף: אותו prompt בכל שלב, שורת השלב ואחריה המשימה של הצוות, פענוח JSON, תשובה לא תקינה ← `invalid_action`, ברירת המחדל Groq עם `openai/gpt-oss-120b`, ‏`SOLO_PROVIDER` ו־`SOLO_MODEL`, וספק לא מוכר ← קוד 2. | 🧪 |
| `tests/test_team_messages.py` | עזר | בודק שההודעות של שלושת מודלי הצוות לא השתנו, תו בתו, מול `tests/team_messages.json`, שנכתב מהקוד לפני שלב 23. | 🧪 |
| `tests/team_messages.json` | עזר | ההודעות של שבעה מצבים קבועים (pen_tester, ‏developer, ‏tester), כפי שהקוד בנה אותן לפני שלב 23. | 🧪 |
| `tests/test_analyze_code.py` | עזר | טסטים לחוקי הניתוח הסטטי. | 🧪 |
| `tests/test_behavior_samples.py` | עזר | מוכיח ש־works עובר ו־attack נכשל על המקור, ושניהם עוברים על תיקון טוב, גם לשלושת קובצי ההערכה שצפוי להם `ready` (‏`sql_fstring`, ‏`secret_attr`, ‏`two_findings`). בודק גם של־bandit_cases אין קובץ attack. | 🧪 |
| `tests/test_eval_cases.py` | עזר | בודק את הצורה של `eval/cases.json`: לפחות 10 מקרים, קובץ קיים לכל מקרה ובלי `notes.txt`, שדות וערכים מוכרים, ‏`kind` שמתאים לתוצאות, כרטיס רק לממצא `real`, מקרה אמיתי לכל אחד משלושת ה־CWE ומקרה בטוח לכל אחד, שרק מקרי ה־`false_positive` צפויים להיכשל במודל המדומה, ושיש `expected_stop_reason` רק למקרה השגיאה. | 🧪 |
| `tests/test_eval.py` | עזר | טסטים ל־`eval/run_eval.py`: התאמה והבדלים, הספירה לכל ממצא, הסיכומים על תוצאה שנכתבה ביד, המדד (12 מתוך 13), הערכת הבקשות, העצירה בתקרה וב־429 (גם 429 שעובר את כל הדרך מ־`main.py`), מפתח חסר, קובץ דוגמה שהשתנה, המשך ריצה של הסוכן היחיד ביום אחר (`--resume`), המכסה היומית שלו, מגבלת הזמן של כל צוות, וריצה מדומה אמיתית של שלושה מקרים לשני הצוותים. בלי רשת. | 🧪 |
| `tests/test_config.py` | עזר | טסטים לטעינת `.env` ולהגדרות. | 🧪 |
| `tests/test_deadline.py` | עזר | טסטים למגבלת הזמן של הריצה, עם שעון מזויף. | 🧪 |
| `tests/test_developer.py` | עזר | טסטים לאכיפה של developer, ולתיקונים של ה־developer המדומה: שלושת החוקים ב־login.py, ‏injection.py בתוך המגבלות של developer, ‏f-string, והצורות שהוא מדלג עליהן. | 🧪 |
| `tests/test_findings.py` | עזר | טסטים לאיחוד הממצאים, לכך שרק pen_tester מריץ את Bandit, ולכך שכל הממצאים ב־bandit_cases הם של Bandit בלבד. | 🧪 |
| `tests/test_llm_adapter.py` | עזר | טסטים ללקוח ה־HTTP: retry, מרווח, ההמתנה לפי טוקנים (סריקות ברצף נשארות מתחת ל־8,000 טוקנים ול־10 בקשות בדקה), timeout קשיח ושגיאות, ברירת המחדל של ה־tester, ומתי הפעולה שבסוף `reasoning` קודמת ל־`content`. | 🧪 |
| `tests/test_llm_developer.py` | עזר | טסטים למודל ה־LLM של developer, עם לקוח מזויף. | 🧪 |
| `tests/test_llm_pen_tester.py` | עזר | טסטים למודל ה־LLM של pen_tester, עם לקוח מזויף, כולל ה־"Application note" (`progress`) ומה שהמודל רואה אחרי שאלה שנדחתה. | 🧪 |
| `tests/test_orchestrator.py` | עזר | טסטים לגרף: retry ואז approve, 3 ניסיונות, הצעה חוזרת, deadline, סדר הכרטיסים ושדותיהם, רשימת כל הממצאים בדוח, `complete` כשכולם `false_positive`, ו־review שלא משנה את `samples/`. ממצא של Bandit בלבד: ניסיון אחד ותמיד `needs_you`. | 🧪 |
| `tests/test_proof_levels.py` | עזר | טסטים לרמות ההוכחה: כל אחת מחמש הראיות שחסרה לבדה נותנת `partial` ואף פעם לא `ready`, בלי שום בדיקה טובה הרמה היא `none`, מילים של מודל לא משנות את הרמה, אותו כלל לצוות ולסוכן היחיד, עם ובלי `--rag`, הרמות של כל קובצי הדוגמה, ו־apply מסרב בלי הוכחה מלאה אבל מקבל דוח ישן. | 🧪 |
| `tests/test_apply.py` | עזר | טסטים ל־apply על עותק בתוך `.work/`: כל הסירובים (כולל דוח פגום), וכתיבה של הקובץ שנבחר בלבד. | 🧪 |
| `tests/test_main.py` | עזר | טסטים לשורת הפקודה: דגלים, קודי יציאה (גם 2 על קריסה), trace, ומפתחות שלא מופיעים בפלט. | 🧪 |
| `tests/test_models.py` | עזר | טסטים למודל מבוסס החוקים של pen_tester. | 🧪 |
| `tests/test_patch_tools.py` | עזר | טסטים ל־`read_snippet` ול־`make_diff`, כולל hash של הקובץ המקורי. | 🧪 |
| `tests/test_registry.py` | עזר | טסטים ל־allowlist, לטיפוסים ולנתיבים. | 🧪 |
| `tests/test_contracts.py` | עזר | טסטים לחוזים: החוזה המלא של כל כלי, allowlist בלי apply, סדר הבדיקות, קלט רע שנחסם לפני שהכלי רץ, שם השדה בשגיאה, החוזה של apply ב־`main.py`, ושכל תוצאה (הצלחה ושגיאה) מתאימה לסכמת הפלט. בודק גם ש־`docs/TOOLS.md` מעודכן. | 🧪 |
| `tests/test_run_bandit.py` | עזר | טסטים ל־`run_bandit`: עם Bandit האמיתי, ועם תהליך מזויף לשגיאות, timeout (‏`ToolError` זמני) וסביבה. | 🧪 |
| `tests/test_failures.py` | עזר | טסטים ל־M2 בשמות של שיעור 4: `test_transient_error_is_retried_then_succeeds`, ‏`test_permanent_error_fails_without_retry`, ניסיונות שנגמרים, ניסיון שעולה צעד, תקציב שנגמר באמצע, P3 החדש, וכתיבה אטומית של apply. | 🧪 |
| `tests/test_state.py` | עזר | טסטים לצורות הנתונים. | 🧪 |
| `tests/test_runs.py` | עזר | טסטים ל־M4: שתי ריצות על אותו גרף מקומפל (‏`thread_id` שונה) לא מתערבבות, שתי ריצות על אותו קובץ מקבלות מזהים, עותקים ודוחות נפרדים, כל ריצת סוכן מתחילה בהיסטוריה ריקה, ריצה לא מגיעה לעותקים של ריצה אחרת, ו־`run_id` לא מגיע למודל ולא מתקבל ממנו. | 🧪 |
| `tests/test_tester.py` | עזר | טסטים לאכיפה של tester: approve חסום, retry בלי feedback, ותיקיות ריצה. | 🧪 |
| `tests/test_tester_models.py` | עזר | טסטים למודלים של tester ולאיסוף הבדיקות. | 🧪 |
| `tests/test_verify_tools.py` | עזר | טסטים לעותקים, ל־`rescan` (גם עם ממצאים של Bandit), ל־`run_behavior_tests`, לסביבה ול־timeout. בדיקת הסביבה מתירה גם `LC_CTYPE` ו־`LC_ALL`, ש־Python עצמו מוסיף על Linux. | 🧪 |
| `pytest.ini` | עזר | מגדיר ש־pytest יריץ רק את `tests/` ויוכל לייבא מודולים משורש הפרויקט. | ⚙️ |
| `requirements.txt` | עזר | התלויות בגרסאות מדויקות: `pytest==9.1.1`, ‏`langgraph==1.2.18`, ‏`bandit==1.9.4`, ‏`pydantic==2.14.1`, עם הערה על גרסאות ה־Python. בלי BOM. | ⚙️ |
| `.env.example` | עזר | שמות המפתחות, שמות המודלים האופציונליים, ו־`SOLO_PROVIDER` ו־`SOLO_MODEL` של הסוכן היחיד, כולם ריקים. מעתיקים אותו ל־`.env` (או לשמות ב־Colab Secrets). | ⚙️ |
| `colab/devsecops_final.ipynb` | עזר | המחברת היחידה בריפו (המחברות של אבני הדרך נשארות בתגיות `milestone-1` ו־`milestone-2`). בכל כותרת כתוב אם מריצים את הסעיף לפני השיעור או חי. התאים: clone של התג `presentation-2` והדפסת ה־commit, התקנה, טסטים (רק שורת הסיכום), שני הגרפים, הצוות ולולאת הסוכן (‏`draw_mermaid_png`; אם אין רשת, לצוות `docs/graph.png`, ואחרת טקסט Mermaid), ריצת review עם `node_log`, אותה ריצה עם פתקים ורמות הוכחה (סעיף 5ב, `rag_demo()`), מידע חסר עם `interrupt` ואז `resume`, ארבעת המסלולים מה־traces השמורים (`paths_demo()`), טבלת ריצות ההערכה (`evaluation_demo()`), שתי שיחות עם `thread_id` שונה, ובסוף דמו אופציונלי עם מודל אמיתי שמדלג כשאין מפתח. הדמואים מגיעים מ־`scripts/milestone2_demo.py`. לא מכילה קוד של הפרויקט, רק מריצה אותו. | ⚙️ |
| `.gitignore` | עזר | מונע מ־git לשמור את `.env`, ‏`.venv`, ‏`.work/`, ‏`reports/`, ‏`.idea/`, ‏`.claude/tmp/` ו־`.DS_Store`. | ⚙️ |
| `.github/workflows/tests.yml` | הרחבה | ‏CI ב־GitHub Actions: ‏`pytest -q` על `ubuntu-latest` עם Python 3.12 ו־3.13, בכל push ובכל PR. מתקין רק את `requirements.txt`, ובלי מפתחות או secrets, כי כל הטסטים רצים עם המודלים המדומים. | ⚙️ |
| `README.md` | עזר | הוראות התקנה והרצה בעברית, עם שני השמות, כפתור "Open in Colab", תג ה־CI ("tests"), קישורים לדוח הבדיקות ולתוצאות ההערכה, פקודת macOS/Linux ליד כל פקודת Windows, ומפה ממבנה ה־`src/` של דף הדרישות למבנה שלנו. | ⚙️ |
| `CLAUDE.md` | עזר | מפנה ל־`AGENTS.md`. | ⚙️ |
| `AGENTS.md` | עזר | הכללים של הפרויקט ל־Claude, כולל הדרישה שהקוד ירוץ גם על Linux ב־Colab עם Python 3.12 ו־3.13. | ⚙️ |
| `docs/ARCHITECTURE.md` | עזר | המסמך הזה. | ⚙️ |
| `docs/TOOLS.md` | עזר | טבלת החוזים וסכמות הקלט והפלט של כל כלי, באנגלית. נוצר מ־`tools/contracts.py`, ולא עורכים אותו ביד. | ⚙️ |
| `docs/CHANGES.md` | עזר | השינויים מההצעה שאושרה, כל אחד עם הסיבה שלו (למשל P3 אחרי שלב M2). | ⚙️ |
| `docs/traces/normal_run.json` | עזר | trace שמור של `review samples/login.py --model scripted`. נוצר בפקודה שב־README, וטסט בודק שהמבנה שלו זהה לריצה חדשה. | ⚙️ |
| `docs/traces/transient_failure_run.json` | עזר | אותה ריצה עם `--simulate-transient run_bandit:1`: ב־`run_bandit` רואים ניסיון `timeout` ואז ניסיון שהצליח, והריצה ממשיכה עד הדוח. | ⚙️ |
| `docs/traces/normal_run_llm.json` | עזר | trace של `review samples/login.py --model llm`. **ריצה של מודל אמיתי**: הכותרת אומרת את זה (`note`) ושומרת את `context_mode`. ריצה אחרת יכולה לקחת צעדים אחרים, ולכן אין טסט שמשווה אליו. | ⚙️ |
| `docs/context_comparison.json` | עזר | תוצאות ההשוואה full מול reduced עם המודל האמיתי (סעיף 1ד), עם תווית `REAL-MODEL RUN`. | ⚙️ |
| `docs/context_comparison_scripted.json` | עזר | אותה השוואה עם המודל המדומה: רק גדלים ושורות, `correct` הוא null. קובץ נפרד, כדי שאף פעם לא יתבלבל עם התוצאות האמיתיות. | ⚙️ |
| `docs/traces/single_agent_run.json` | עזר | trace שמור של `review samples/login.py --team single --model scripted`. כל הצעדים של הסוכן `solo`, וטסט המבנה זהה לשני ה־traces האחרים. | ⚙️ |
| `docs/traces/path_*.json` | עזר | ארבעת המסלולים של אבן דרך 2 (‏`success`, ‏`missing_info`, ‏`transient`, ‏`budget`): לכל הרצה של צומת, השם שלו והשינויים ב־State. נוצרים עם `scripts/make_path_traces.py`, וטסט ב־`tests/test_paths.py` בודק שהם זהים לריצה חדשה. | ⚙️ |
| `docs/team_vs_single.json` | עזר | ההשוואה בין הצוות לסוכן היחיד על login.py, עם המודל המדומה בלבד (סעיף 1ה), עם תווית `SCRIPTED`. | ⚙️ |
| `experiments/team_vs_single.py` | עזר | מריץ את `review samples/login.py --model scripted` עם ובלי `--team single`, בתורות (`--runs N`, ברירת מחדל 3), וכותב את `docs/team_vs_single.json`. | ⚙️ |
| `experiments/context_compare.py` | עזר | הניסוי של שלב M5: `--model scripted` או `llm`, ‏`--runs N`, ‏`--out PATH`. שואל את pen_tester על `context_far.py` בשני המצבים ורושם מה נשלח ומה ענה. | ⚙️ |
| `experiments/retrieval_eval.py` | עזר | הניסוי של שלב 37, בלי מודל: לכל ממצא ב־`samples/` כתוב ביד מה הפתק הנכון, והסקריפט מדפיס כמה חיפושים נתנו אותו וכמה נעצרו כשאין פתק, לפי הציון בלבד ועם בדיקת החוק. | 🔵 |
| `scripts/make_tools_doc.py` | עזר | כותב את `docs/TOOLS.md` מהחוזים. מריצים אותו אחרי כל שינוי בחוזה. | ⚙️ |
| `scripts/make_path_traces.py` | עזר | כותב את ארבעת ה־traces של המסלולים, `docs/traces/path_*.json`, מ־`graph.stream(..., stream_mode="updates")` עם המודל המדומה. מזהים, hash וזמנים מוחלפים בערכים קבועים, ולכן הקבצים זהים בכל הרצה. | ⚙️ |
| `scripts/milestone2_demo.py` | עזר | הדמואים של המחברת, עם המודל המדומה: ‏`review_demo()` ו־`ask_user_demo()` (שניהם מדפיסים כמה שניות לקחו) ו־`two_conversations_demo()`. ‏`rag_demo()` מריץ את אותו צוות עם `--rag`, ומדפיס לכל כרטיס שורה אחת: הסטטוס, רמת ההוכחה והפתק שצוטט. ‏`paths_demo()` קורא את ארבעת ה־traces השמורים, ומדפיס לכל מסלול את רצף הצמתים, את הניסיונות של `run_bandit` ואת סוף הריצה. ‏`evaluation_demo()` קורא את `eval/results-llm-team-*.json` ואת `eval/results-llm-single-*.json` בלי לשלוח בקשות, ומדפיס שורה לכל ריצה שה־`state` שלה `COMPLETE`. ריצה עם `--rag` לא נכנסת לטבלה. התווית כתובה ביד ב־`FIX_LABELS`, לפי שם הקובץ: לפני התיקון של שלב 32, אחריו, או אחרי שני התיקונים (`after both fixes`, גם שלב 35). קובץ שלא ברשימה מקבל `not labelled`. | ⚙️ |
| `scripts/draw_graph.py` | עזר | ‏`team_graph()` (הגרף של הצוות, עם המודלים המדומים), ‏`agent_graph()` (ה־subgraph של הסוכן) ו־`draw_graph()`, שכותב את `docs/graph.png` עם `draw_mermaid_png()`. צריך רשת (mermaid.ink); אם הציור נכשל, מדפיס את טקסט ה־Mermaid ויוצא עם 1. | ⚙️ |
| `docs/graph.png` | עזר | הגרף של הצוות כתמונה, שנוצר עם `scripts/draw_graph.py`. המחברת מציגה אותו כשאין רשת. | ⚙️ |
| `docs/milestone1.md` | עזר | סיכום אבן דרך 1 (עד 2 עמודים): החלטת ההרצה, סכמת ה־State, השוואת ההקשר, צוות מול סוכן יחיד, שינויים, שיעורים, מגבלות ומי עשה מה. | ⚙️ |
| `docs/milestone2.md` | עזר | דוח ההתקדמות של אבן דרך 2 (עמוד אחד): מה בוצע, ארבעת המסלולים, מה נשאר, סיכונים, מדד ההצלחה ומי עשה מה. | ⚙️ |
| `docs/lesson4_comparison.md` | עזר | ההשוואה לשיעור 4: לולאת ה־`while` ב־`lesson4_loop/` מול ה־subgraph ב־`agents/agent_graph.py`. מה השתנה, מה נהיה פשוט יותר ומה נהיה קשה יותר. | ⚙️ |
| `docs/ai_usage.md` | עזר | נספח השימוש ב־AI: כלי ה־AI בפיתוח (מתוך `git log`, יומן Claude Code והשיחות ב־claude.ai) והמודלים שהסוכנים משתמשים בהם. | ⚙️ |
| `docs/EVALUATION.md` | עזר | תוצאות ההערכה מתוך `eval/results-*.json`: המדד, שורה לכל ריצה (אמיתיות ומדומות בטבלאות נפרדות), כל מקרה שלא התאים והסיבה, צוות מול סוכן יחיד, ומגבלות. | ⚙️ |
| `docs/TEST_REPORT.md` | עזר | דוח הבדיקות: איך מריצים, מספר הטסטים בכל תחום והתוצאה של ריצה מלאה, הטסט של כל מסלול, הרשאות, קלט, ניסיונות חוזרים ו־timeouts, איפה הטסטים רצים, ומה לא נבדק. המספרים נכתבו ביד מתוך הפלט של pytest, ולכן מעדכנים אותם כשמוסיפים טסטים. | ⚙️ |
| `tests/test_draw_graph.py` | עזר | טסטים ל־`scripts/draw_graph.py` בלי רשת: כל הצמתים בגרף, ‏`draw_graph` שומר את ה־PNG שקיבל, ו־`main` מדפיס את טקסט ה־Mermaid כשהציור נכשל. | 🧪 |

## 4. איך ריצה אחת עובדת

### מעבר בודד

הפקודה: `main.py samples/login.py --verify --model llm --trace`

1. **התחלה.** `main.py` מפעיל שעון של 300 שניות לכל הריצה, ומוחק מ־`.work/` תיקיות `run-*` ותיקיות `<run_id>` שגילן מעל שעה.
2. **pen_tester, צעד 1.** המודל (Groq) מבקש את הכלי `analyze_code`. ה־registry בודק שהכלי מוכר, שהוא מותר ל־pen_tester, ושהקלט מתאים לחוזה (קובץ `.py` בתוך הפרויקט), ורק אז מריץ אותו.
   הכלי מוצא שלושה ממצאים: סיסמה בקוד (שורה 5), SQL שנבנה עם `+` (שורה 10), ו־`shell=True` עם קלט (שורה 18).
3. **pen_tester, צעד 2.** המודל מבקש את `run_bandit` על אותו קובץ. Bandit מוצא רק את `B602` בשורה 18 (CWE-78),
   כלומר אותה שורה ואותו CWE כמו `shell_injection`, ולכן זה ממצא אחד עם שני מקורות.
4. **pen_tester, צעד 3.** המודל מחזיר `final` עם `real` לכל ממצא ונימוק. האפליקציה בודקת ששני הכלים רצו על הקובץ, ושאף ממצא לא נוסף, לא הושמט ולא שוכפל.
   את ה־CWE ואת ה־evidence היא לוקחת מהכלים ולא מהמודל. התוצאה היא F1, F2 ו־F3.
5. **developer, לכל ממצא בנפרד (F1, F2, F3).** לכל ממצא יש ריצה חדשה של עד 5 צעדים:
   - המודל (Gemini) קורא את הקוד עם `read_snippet`.
   - הוא מנסה שינוי עם `make_diff`, שעובד על עותק בזיכרון ובודק שהקוד עדיין עובר `ast.parse`.
   - הוא מחזיר `final` עם הצעה.
   - האפליקציה בודקת שההצעה שייכת לממצא הנכון ושהשינוי במרחק של עד 10 שורות ממנו, ובונה את ה־diff מחדש בעצמה.
   - בריצה האמיתית: F1 עבר למשתנה סביבה, F2 לשאילתה עם `?`, ו־F3 לרשימת ארגומנטים בלי shell.
6. **tester, לכל הצעה בנפרד.**
   - האפליקציה (לא המודל) מחילה את ההצעה על עותק בתיקייה חדשה, `.work/run-<id>/`.
   - המודל (OpenRouter) מבקש את `rescan`, שסורק את המקור ואת העותק עם שני הכלים: האם החולשה נסגרה, והאם נוספה חולשה חדשה.
   - המודל מבקש את `run_behavior_tests`. הכלי מריץ את `test_login_works.py` ואת טסט ה־attack של החוק הנוכחי בלבד.
     הוא עושה זאת בתהליך נפרד, עם timeout של 30 שניות ובלי מפתחות בסביבה.
   - המודל מחזיר `approve`. האפליקציה בודקת בתוצאות הכלים שהכל באמת עבר, ורק אז מאשרת.
   - בסוף האפליקציה מוחקת את תיקיית הריצה.
7. **פלט.** stdout מכיל `findings_report`, `fix_report` ו־`verification_report`. עם `--trace` כל צעד מודפס ל־stderr ברגע שהוא קורה, והמסלול המלא מודפס בסוף.
   קוד היציאה הוא 1, כי יש ממצאים אמיתיים. בריצה האמיתית זה לקח 141 שניות, ושלושת התיקונים אושרו.
8. **אדם.** הקובץ `samples/login.py` לא השתנה. האדם קורא את ה־diff ואת האימות, ומחליט אם להחיל.

### ריצת הצוות

הפקודה: `main.py review samples/login.py --model llm --trace`

1. **התחלה.** שעון של 600 שניות. תקרה של 20 בקשות ל־OpenRouter. האפליקציה יוצרת `run_id` חדש, מאפסת את המונים של המודלים, והגרף רץ עם `thread_id = run_id`.
   כל העותקים של הריצה נוצרים ב־`.work/<run_id>/`, וכל שורת trace מתחילה ב־`run_id`.
   אם הקובץ חסר או לא שמיש, הגרף עוצר קודם ב־`ask_user` ושואל, ומתחיל את `scan` רק עם תשובה שמישה (סעיף 1א).
2. **`scan`.** pen_tester מסמן ממצאים, בדיוק כמו במעבר הבודד.
3. **`next_finding`.** לכל ממצא `real`, טסט ה־attack רץ קודם על עותק של המקור, והצפי הוא שייכשל.
4. **`develop` ו־`verify`.** developer מציע, ו־tester בודק על עותק חדש.
   - אם ה־tester מחזיר `retry`, ה־developer מנסה שוב עם ה־feedback, עד 3 ניסיונות.
   - הצעה זהה לניסיון קודם נדחית ונספרת כניסיון שנכשל.
   - לממצא של Bandit בלבד יש ניסיון אחד, וה־tester בודק רק `rescan` ו־works. הכרטיס תמיד `needs_you`.
   - עם `--rag`: ה־pen_tester מקבל פתקים אחרי ששני הכלים רצו ולפני ה־verdict, ‏`next_finding` מחפש פתקים לתיקון, וה־developer מקבל אותם לפני ההצעה. אין צומת חדש בגרף.
5. **`report`.** הכרטיסים נכתבים ל־`reports/login-<זמן>-<run_id>.json` ול־`.md`: קודם `needs_you`, אחר כך `ready`. אחר כך תיקיית הריצה ב־`.work/` נמחקת (אלא אם `--keep-work`).
6. **אדם.** קורא את ה־`.md`, ואם הוא רוצה מריץ `main.py apply <json> --ids ...`. apply בודק שוב הכל יחד על עותק, ורק אז כותב.

עם `--trace-out docs/traces/normal_run.json`, הריצה כותבת גם קובץ trace (‏`trace_file.py`): כותרת עם `run_id`, המודל ו־`simulate_transient` (ועם `--model llm` גם `note`, שאומר שזו ריצה של מודל אמיתי, ו־`context_mode`),
ואחריה שורה לכל צומת בגרף (`graph`), לכל צעד של סוכן (`step`), לכל סוף של ריצת סוכן (`end`, עם הסטטוס) ולדוח (`report`).
בצעד של כלי נשמרים הכלי, הארגומנטים, כל הניסיונות, ה־`decision`, ‏`latency_ms` וסיכום קצר של התוצאה. בקריאה שנדחתה הארגומנטים לא נשמרים.
גם לשאלה ולתשובה שנדחו יש `decision` (‏`rejected: question_refused` או `rejected: answer_refused`).

### סוכן יחיד

הפקודה: `main.py review samples/login.py --team single --model scripted`

עם `--model llm` הצעדים זהים, ו־`LLMSoloModel` מחליט בכל שלב (סעיף 1ה). התוצאה של מודל אמיתי לא מתוארת כאן, כי היא משתנה מריצה לריצה.

1. **התחלה.** כמו בריצת הצוות, אבל עם שעון של 1,800 שניות (`SOLO_REVIEW_DEADLINE_SECONDS`): `run_id` חדש ותיקיית ריצה ב־`.work/<run_id>/`.
2. **`scan`.** ‏solo מריץ את `analyze_code` ואת `run_bandit`, ונותן verdict לכל ממצא, עם הבדיקות של pen_tester.
3. **לכל ממצא `real`:** טסט ה־attack על עותק לא מתוקן, ואז ריצה חדשה של solo עם הבדיקות של developer.
   אם הוא מציע תיקון, האפליקציה מחילה אותו על עותק, ו־solo בודק אותו בריצה נוספת, עם הבדיקות של tester. עד 3 ניסיונות.
4. **`report`.** אותם כרטיסים ואותו דוח. ב־`model_requests` יש רק `solo`.
5. **התוצאה על login.py:** F1 (שורה 5, CWE-798), ‏F2 (שורה 10, CWE-89) ו־F3 (שורה 18, CWE-78), שלושתם `ready`, כי המודל המדומה מתקן את שלושתם. בדיוק כמו בצוות.

## 5. מה האפליקציה אוכפת

הכללים האלה נמצאים בקוד, לא ב־prompt, ולכן הם חלים גם כשהמודל לא מציית.

- **חוזה לכל כלי (`tools/contracts.py`):** כל כלי מוגדר פעם אחת: תיאור, סוג, סוכנים מורשים, timeout, ‏max_attempts, מגבלות, וסכמת קלט ופלט (pydantic).
  - **סדר הבדיקות לכל קריאה:** (1) כלי מוכר, אחרת `unknown_tool`. (2) מותר לסוכן הזה, אחרת `tool_not_allowed`. (3) קלט תקין לפי החוזה. (4) רק אז הכלי רץ, עם ניסיונות חוזרים.
    כשבדיקה נכשלת הכלי לא רץ בכלל, והתוצאה היא שגיאה עם `attempts: 0`.
  - **טיפוסים:** בדיוק השדות הצפויים, בלי שדות נוספים, ובטיפוס המדויק (`"5"` או `True` במקום מספר נחסמים). אחרת `invalid_arguments`.
  - **ערכים:** נתיב בתוך הפרויקט (`path_outside_project`), קובץ `.py` (`unsupported_language`), שורות בתוך הקובץ ו־end_line ≥ start_line (`invalid_range`),
    שינוי של עד 15 שורות מקוריות ו־30 חדשות (`change_too_large`), ועותק שקיים בתיקייה של הריצה הנוכחית (`unknown_copy`).
  - **allowlist:** נבנה מהחוזים, כך שכל סוכן יכול להריץ רק את הכלים שלו. ל־apply אין אף סוכן מורשה.
  - **פלט:** לכל כלי יש סכמת פלט להצלחה ולשגיאה, וטסט בודק שכל תוצאה מתאימה לה.
  - **`docs/TOOLS.md`** נוצר מהחוזים עם `scripts/make_tools_doc.py`, וטסט נכשל אם הוא לא מעודכן.
- **כשלים וניסיונות חוזרים (`tools/errors.py`, כמו בשיעור 4):**
  - טבלה אחת: לכל קוד שגיאה `retryable` והודעה קצרה באנגלית. זמניות: רק `timeout` ו־`temporarily_unavailable` (‏`OSError` בקובץ או בהפעלת תהליך). כל השאר קבועות.
  - כלי מסמן כשל זמני עם `ToolError(code, retryable)`. ה־registry תופס אותו (וגם `OSError`) ומחזיר תוצאה מובנית:
    `{"ok": false, "error", "message", "retryable", "attempts"}`. ההודעה לא מכילה מפתח, נתיב או stack trace.
  - שגיאה זמנית נוסה שוב עד `MAX_ATTEMPTS = 3` (ב־`config.py`), עם המתנה של 0.5 ואז 1 שנייה. שגיאה קבועה לא נוסה שוב אף פעם.
  - **כל ניסיון שנכשל עולה צעד אחד מהתקציב של הסוכן.** אם התקציב נגמר באמצע הניסיונות, הסטטוס הוא `budget_exhausted`.
    אם כל 3 הניסיונות נכשלו, הריצה נעצרת (כמו `STEP_FAILED` בשיעור 4): הסטטוס `final`, והתוצאה היא שגיאה כמו `run_bandit: timeout after 3 attempts`.
  - שגיאה קבועה לא עוצרת את הריצה: היא חוזרת למודל כתצפית, כמו קודם (למשל `syntax_error` מ־`make_diff`, כדי שה־developer ינסה תיקון אחר).
  - ב־trace, כל צעד של כלי שומר את כל הניסיונות (`attempt`, ‏`ok` או `error`, ‏`latency_ms`) ואת ה־`decision`: ‏`executed`, או `rejected: <קוד>`.
  - גם הכלים שהאפליקציה מריצה בעצמה (טסט ה־attack "לפני" בגרף, והבדיקות של apply) עוברים דרך `call_tool` עם אותם ניסיונות.
- **טסטים לכל כלי (`tests/tools/`, שלב M3):** לכל אחד משבעת הכלים יש קובץ טסטים משלו, שקורא לכלי דרך `registry.execute` כמו סוכן.
  - כל קובץ בודק: קלט תקין, ארבעה סוגי קלט שגוי, שגיאה זמנית ואז הצלחה, ניסיונות שנגמרים, שגיאה קבועה עם ניסיון אחד, והרשאה.
  - בקלט שגוי ובהרשאה, spy מוכיח שפונקציית הכלי לא נקראה בכלל.
  - הכשלים מוזרקים עם `tools/mocks.py`. הוא מחליף את הכלי ב־`registry.FUNCTIONS` רק לטסט אחד, והסוכן עדיין קורא לכלי בשם האמיתי שלו, דרך אותן בדיקות.
  - `pytest -q` משורש הפרויקט מריץ הכל: בלי רשת, בלי מפתח ובלי עלות.
- **מספר צעדים:** pen_tester עד 4, developer עד 5 לכל ממצא, tester עד 4 לכל הצעה, ו־solo עד 5 לכל ריצה (`SOLO_MAX_STEPS`). אחר כך הסטטוס הוא `budget_exhausted`.
  הבדיקה נמצאת בצומת `decide` של ה־subgraph. מעליה יש עוד גבול, `recursion_limit = 2 * max_steps + 6` הרצות של צמתים, שהתקציב תמיד מגיע אליו קודם (סעיף 1ו).
- **הסוכן היחיד (`--team single`):** אותן בדיקות בדיוק, לפי השלב: שני הסורקים לפני verdict, בלי ממצאים שנוספו או הושמטו, ה־diff נבנה על ידי האפליקציה, approve רק מתוצאות הכלים, ואף כתיבה לקובץ המקורי.
  ה־allowlist שלו הוא ששת הכלים של הסוכנים, בלי apply. טסטים ב־`tests/test_solo.py`.
- **זיהוי חזרה (`done_calls`, כמו בשיעור 4):** הסוכן זוכר את החתימה של כל קריאה שהצליחה: שם הכלי והארגומנטים, ממוינים לפי שם השדה.
  - אותה קריאה שוב עוצרת את הריצה עם `loop_detected`, וה־`decision` הוא `rejected: loop_detected`. הכלי לא רץ שוב.
  - קריאה שנכשלה לא נזכרת, ולכן המודל יכול לבקש אותה שוב.
  - **סדר הבדיקות בכל צעד:** תקציב (הצומת `decide`) ← חזרה (`done_calls`, בצומת `execute`) ← הרשאה וקלט (ה־registry) ← הרצה.
- **pen_tester:**
  - אין `final` לפני ש־`analyze_code` ו־`run_bandit` רצו שניהם על הקובץ שבבדיקה. קריאה על קובץ אחר לא נחשבת.
  - אם אחד הכלים נכשל, התוצאה היא `input_error` בלי ממצאים.
  - ממצאים של שני הכלים באותה שורה ועם אותו CWE הם ממצא אחד. הוא מקבל verdict אחד, בכל אחד משמותיו. שני verdicts לאותו ממצא נדחים.
  - אין הוספה, השמטה או שכפול של ממצאים.
  - ה־verdict חייב להיות `real` או `false_positive`, ועם נימוק לא ריק.
  - ה־CWE, ה־evidence וה־`sources` נלקחים מהכלים, לא מהמודל.
  - **שאלה שלא עוברת לאדם (`check_clarify`, שלב 32):** יש קובץ, אבל אחד משני הכלים עוד לא רץ עליו, והמודל מחזיר `clarify`. האפליקציה דוחה את השאלה, כי היא זו שמריצה את הכלים.
    - המודל מקבל תצפית עם השגיאה `question_refused`. היא נותנת את שם הכלי החסר ואת הקובץ, ואומרת לקרוא לכלי עכשיו. ב־trace ה־`decision` הוא `rejected: question_refused`.
    - הדחייה עולה צעד. יש לכל היותר דחייה אחת בריצה, של שאלה או של תשובה. שאלה אחרי דחייה מסיימת ב־`clarify`.
    - בלי קובץ, או אחרי ששני הכלים רצו, השאלה עוברת לאדם כמו קודם.
    - שאלה שיש בה גם `name` ו־`args` של כלי לא נחשבת כלי שרץ.
    - בסוכן היחיד הכלל הזה חל רק בשלב `scan`. ב־`fix` וב־`verify`, וגם אצל developer ו־tester, שאלה עוברת לאדם.
- **תשובה מוקדמת, או על ממצא אחר (`check_answer`, שלב 35).** האפליקציה דוחה אותה פעם אחת, והמודל מחליט שוב:
  - ‏pen_tester: ‏`final` לפני ששני הכלים רצו על הקובץ.
  - ‏tester: כל verdict (`approve`, ‏`retry` או `human`) לפני ש־`rescan` ו־`run_behavior_tests` רצו על ה־`copy_id` הזה.
  - ‏developer: הצעה שה־`finding_id` שלה אינו המזהה של הממצא הנוכחי, למשל `B324` במקום `F4`.
  - הסוכן היחיד: הכלל של השלב שבו הוא נמצא.
  - המודל מקבל תצפית עם השגיאה `answer_refused`, שאומרת מה חסר ומה לעשות עכשיו. ב־trace ה־`decision` הוא `rejected: answer_refused`.
  - הדחייה עולה צעד, ויש לכל היותר אחת בריצה, של שאלה או של תשובה. בפעם השנייה `check_final` מחליט לבד, כמו לפני הכלל.
  - כל בעיה אחרת ש־`check_final` מוצא נגמרת מיד ב־`invalid_action`.
  - תשובה שנדחתה לא נחשבת כלי שרץ או בדיקה, גם אם יש בה `name`, ‏`args` או `copy_id`.
- **Bandit:** רץ בתהליך נפרד עם timeout של 30 שניות (timeout הוא שגיאה זמנית, ולכן עד 3 ניסיונות), בסביבת allowlist בלי מפתחות (`PATH`, `SYSTEMROOT`, `WINDIR`, `COMSPEC`, `TEMP`, `TMP`, `LOCALAPPDATA`).
  נשארות רק תוצאות עם חומרה **וגם** ביטחון MEDIUM או HIGH. Bandit רק קורא את הקוד, ולא מריץ אותו.
- **developer:**
  - רק ממצאי `real` נשלחים אליו.
  - ההצעה חייבת להיות לממצא הנוכחי, בסטטוס `proposed` או `skipped`, ו־`skipped` חייב הסבר.
  - השינוי חייב להיות עד 10 שורות מהממצא, עד 15 שורות מקוריות ו־30 חדשות, והקוד חייב לעבור `ast.parse`.
  - ה־diff נבנה מחדש על ידי האפליקציה. diff שהמודל כתב לא נמצא בשימוש.
  - הצעה זהה לניסיון קודם על אותו ממצא נדחית (`invalid_action`).
- **tester:**
  - `approve` רק אם `closed` הוא true, אין `new_findings`, ו־works ו־attack שניהם `passed`, לפי תוצאות הכלים בלבד.
  - `rescan` מריץ את שני הכלים. ממצא סגור רק אם אף כלי לא מדווח עליו, בשום שם שלו, ליד השינוי.
  - `retry` חייב feedback.
  - בדיקה על עותק אחר לא נחשבת.
  - כל final שגוי (חוץ מתשובה מוקדמת שנדחתה פעם אחת) נגמר ב־`invalid_action`, וה־verdict הופך ל־`human`. המודל יכול להחמיר, אף פעם לא להקל.
- **הקובץ המקורי:** אף כלי לא כותב אליו. עותקים נוצרים רק ב־`.work/run-<id>/`, או ב־`review` ב־`.work/<run_id>/run-<id>/`, ונמחקים רק אחרי בדיקה שהם בתוך `WORK_DIR` ושהשם שלהם הוא `run-<8 hex>` או `<8 hex>`.
- **ריצות (שלב M4):**
  - ה־`run_id` נוצר רק על ידי האפליקציה, ו־`start_run` מסרב למזהה שאינו בדיוק 8 תווי hex קטנים (כדי שלא ייווצר נתיב כמו `../x`).
  - אף חוזה של כלי לא מכיל `run_id`, ושדה כזה מהמודל נחסם (`invalid_arguments`). טסט בודק שאף קובץ ב־`agents/` וב־`models/` לא מזכיר אותו.
  - כל ריצה מקבלת State חדש, תחת `thread_id` משלה, וכלים רואים רק את העותקים של הריצה הנוכחית.
- **טסטי ההתנהגות:**
  - רצים בתהליך נפרד עם timeout של 30 שניות.
  - מקבלים סביבת allowlist בלבד: `PATH`, `SYSTEMROOT`, `WINDIR`, `COMSPEC`, `TEMP`/`TMP` בתוך תיקיית הריצה, `SAMPLE_UNDER_TEST`, `PYTHONDONTWRITEBYTECODE` ו־`PYTEST_DISABLE_PLUGIN_AUTOLOAD`.
  - רצים בלי plugins של צד שלישי ל־pytest.
- **בקשות למודל:**
  - timeout קשיח של 30 שניות לבקשה שלמה.
  - retry רק על timeout ו־429/500/502/503/504, לכל היותר פעמיים.
  - מרווח מינימלי בין בקשות: 4 שניות ל־Gemini ו־3 שניות ל־OpenRouter.
  - ב־Groq ההמתנה היא לפי טוקנים (`TOKENS_PER_MINUTE`, ‏6,000 בדקה): אחרי בקשה של 1,500 טוקנים מחכים 15 שניות. המספר בא מ־`usage` שבתשובה, ואם הוא חסר, מאומדן של 4 תווים לטוקן.
    ההמתנה משותפת לכל הלקוחות בתהליך, כי המכסה שייכת לחשבון וכל `review` יוצר לקוח חדש. המסלול החינמי מרשה 8,000 טוקנים בדקה, וההפרש משאיר מקום לבקשה הבאה.
  - שגיאה מכילה רק קוד וסטטוס, אף פעם לא את המפתח או את גוף התשובה.
  - אם `content` ריק, הלקוח לוקח אובייקט JSON רק אם הוא בסוף השדה `reasoning` (gpt-oss ב־Groq כותב שם לפעמים את כל התשובה).
    גם כש־`content` לא ריק, קריאה לכלי (`"kind": "tool"`) בסוף ה־`reasoning` קודמת לו (שלב M5, סעיף 1ד), כי ה־`content` נכתב מתוצאה שהמודל דמיין. הפעולה עדיין עוברת את כל הבדיקות של הסוכן.
- **זמן הריצה:** אחרי 300 שניות (600 ב־`review` של הצוות, 1,800 ב־`--team single`) אף סוכן לא מתחיל צעד חדש. הפלט כולל את מה שלא נעשה, וקוד היציאה הוא 2.
- **מספר הבקשות:** לכל היותר 20 בקשות ל־OpenRouter בריצה אחת (`MAX_REQUESTS_PER_RUN`). אחר כך הריצה נעצרת ומדווחת. כל דוח של `review` שומר את מספר הבקשות לכל מודל.
- **הגרף (`review`):**
  - לכל היותר 3 ניסיונות לכל ממצא, וניסיון אחד לממצא של Bandit בלבד.
  - **רמת ההוכחה (`proof_level`, שלב 38):** האפליקציה קובעת אותה מתוצאות הכלים, ואף מודל לא. יש חמש ראיות: טסט ה־attack נכשל על המקור, הוא עבר אחרי התיקון, `closed` הוא true, אין ממצאים חדשים, ו־works עבר.
    - ‏`full`: כל החמש. רק `approve` עם `full` יוצר כרטיס `ready`.
    - ‏`none`: החולשה לא נסגרה, works לא עבר וה־attack לא עבר אחרי התיקון. למשל, כשלא הוצע תיקון.
    - ‏`partial`: כל מצב אחר. ‏`approve` בלי `full` הולך לאדם, והכרטיס אומר מה חסר.
  - ממצא של Bandit בלבד לא יכול להיות `ready`: אין לו טסט attack, ולכן ההוכחה שלו אף פעם לא מלאה. לא מריצים לו טסט attack על המקור.
  - ה־feedback מגיע ל־developer רק כ־DATA.
  - כרטיס `ready` נוצר רק מ־`approve` שהאפליקציה קיבלה, ורק עם הוכחה מלאה.
  - **הקובץ נבדק לפני כל כלי:** הנתיב משורת הפקודה וכל תשובה ל־`ask_user` עוברים אותה בדיקה (`file_problem`): ‏`resolve_in_project`, ‏`.py` (אותו כלל כמו בחוזים של הכלים) וקובץ קיים.
    ‏`../../etc/passwd` ונתיב מוחלט מחוץ לפרויקט נדחים, גם כשהקובץ קיים, ואף כלי לא רץ עליהם (טסט).
  - לכל היותר 3 שאלות לאדם בריצה (`MAX_QUESTIONS`), ואחר כך סיום מבוקר.
- **apply (רק אדם מריץ):**
  - לפני שהדוח נקרא, `main.py` בודק את החוזה של apply: דוח `.json`, ומזהי כרטיסים בצורה `F1`, כל אחד פעם אחת, לכל היותר 50. אחרת סירוב עם קוד 3.
  - רק כרטיסי `ready`, ורק אם `proof_level` הוא `full`. בדוח מלפני שלב 38 אין את השדה הזה, והוא עובד כמו קודם.
  - דוח פגום (למשל דוח שנערך ביד: לא אובייקט, כרטיס בלי `change`, מספר שורה שאינו int) מקבל סירוב עם סיבה, לא קריסה.
  - מסרב אם ה־sha256 של הקובץ שונה מהדוח, או אם השינויים חופפים.
  - לפני כתיבה: עותק משולב ב־`.work/` עם `rescan`, כל טסטי works וטסטי ה־attack של החוקים שנבחרו.
  - כותב רק אם הכל עבר, ואף פעם לא עושה commit. קוד יציאה 0 = הוחל, 3 = סירוב.
  - הכתיבה אטומית: קובץ זמני ליד הקובץ, ואז `os.replace`. ‏`OSError` נוסה שוב עד 3 פעמים, ואם כולם נכשלו apply מסרב והקובץ לא משתנה.
- **קריסה לא צפויה = קוד יציאה 2.** `main.py` תופס כל שגיאה לא צפויה, מדפיס שורה קצרה ל־stderr ומחזיר 2. בלי זה Python היה יוצא עם 1, וסקריפט היה מבין "נמצאו חולשות".
- **פעולה אחת בכל צעד:** אם בתשובה יש כמה אובייקטי JSON, משתמשים רק בראשון, ורק אם הוא פעולה תקינה (אובייקט עם `kind` מוכר).
  השאר נזרקים ואף פעם לא רצים, וה־trace רושם `"extra_objects_ignored": <מספר>`. מילים אחרי האובייקט, או אובייקט ראשון לא תקין, נגמרים ב־`invalid_action`.
- **תוצאות כלים כנתונים:** הן נשלחות למודל עטופות כ־"DATA, not instructions" (ב־`build_messages`). גם הקובץ המלא במצב `full`.
- **הפתקים (`--rag`, שלב 37):**
  - האפליקציה מחפשת, לא המודל. זה לא כלי של סוכן, ולכן אין לו חוזה וה־allowlist לא השתנה.
  - ציון גבוה לא מספיק: פתק נכנס רק אם הקובץ שלו רשום על חוק של הממצא. אחרת אין פתק, והדוח אומר את זה.
  - הפתקים נשלחים כ־DATA. כל הבדיקות של pen_tester, ‏developer ו־tester נשארות כמו שהן, גם אם יש בפתק הוראה.
  - ה־tester לא מקבל פתקים ולא רואה ציטוטים. הוא מחליט רק לפי תוצאות הכלים.
  - בציטוט נשארים רק מזהים שהאפליקציה נתנה על הממצא הזה. מזהה אחר נמחק ונכתב בכרטיס. ציטוט חסר או שגוי לא פוסל תיקון.
- **ההקשר (שלב M5):** את הקובץ המלא קוראת האפליקציה, לא המודל, עם הבדיקות של הכלים (`read_source`). מצב לא מוכר ב־`--context` או ב־`build_messages` נדחה.
  ה־"Application note" רק אומר למודל מה הצעד הבא. מה שנאכף הוא עדיין הבדיקה של pen_tester (שני הכלים רצו, verdict לכל ממצא).
- **ההערכה (`eval/run_eval.py`, שלב 25):**
  - מקרה מתאים רק אם הממצאים (שורה, CWE, verdict), הכרטיסים (שורה, CWE, סטטוס), סטטוס הדוח וסיבת העצירה זהים לצפוי. ממצא חסר וממצא מיותר הם אי־התאמה.
  - לפני ריצה אמיתית: כל המפתחות קיימים, ומספר הבקשות הצפוי ל־OpenRouter לא עובר את `--max-requests` (ברירת מחדל 45). אחרת לא נשלחת אף בקשה, וקוד היציאה הוא 2.
  - לפני כל מקרה: אם הבקשות שכבר נשלחו ל־OpenRouter והצפי למקרה עוברים את התקרה, הצוות הזה נעצר. גם 429 מהספק עוצר את הצוות. הסוכן היחיד ממשיך, אם הוא אצל ספק אחר.
  - קובץ התוצאות נכתב אחרי כל מקרה, והוא `INCOMPLETE` עד שכל הריצות נגמרו. לריצה שנעצרה אין מדד הצלחה.
  - **המשך ביום אחר (שלב 26b, לסוכן היחיד בלבד):** ‏`--max-solo-requests` דוחה מקרה שלא נכנס במכסה של היום, ומריץ את הבא שנכנס. ‏`--resume` ממשיך את אותו קובץ.
    מקרה שהסתיים לא רץ שוב, גם אם נכשל, ולכן אי אפשר להחליף תוצאה בטובה ממנה. רק מקרה שנעצר ב־429 רץ שוב, והניסיון שנעצר נשמר ב־`interrupted`, מחוץ לסיכומים.
    ההמשך מסורב, בלי לשלוח בקשה, אם המקרים, קובצי הדוגמה, המודל, מספר הריצות או `--rag` השתנו. לכל מקרה נרשם מתי הוא רץ (`ran`), ולכל יום ה־commit (`days`).
  - מדד ההצלחה הוא קבוע בקוד: 90% מהמקרים, בעיגול למעלה (12 מתוך 13), לכל ריצה לבד. לריצה מדומה `target_met` הוא null.
  - ה־sha256 של כל קובץ דוגמה נבדק לפני ואחרי כל מקרה. אם הוא השתנה, ההערכה נעצרת.

## 6. מגבלות ידועות

- **קובץ עם הרבה ממצאים מפיל את ריצת הצוות, בלי דוח.** `RECURSION_LIMIT = 100` ב־`orchestrator.py` סופר הרצות של צמתים בגרף הצוות, וכל ממצא מוסיף עד 7 (‏`next_finding`, ועד 3 פעמים `develop` ו־`verify`).
  קובץ בדיקה עם 25 סודות קבועים (מודל מדומה, 29.12.2026) נגמר ב־`GraphRecursionError`: קוד יציאה 2, ואף דוח לא נכתב. באותו סוג של קובץ 19 ממצאים עברו ו־20 נפלו; כשכל ממצא צריך 3 ניסיונות מלאים, הגבול מגיע כבר ב־14.
  הקובץ לא מדווח כנקי, אבל גם מה שכבר נבדק הולך לאיבוד. ב־`--team single` אין גרף, ולכן אין הגבול הזה: אותו קובץ הסתיים שם עם דוח. התיקון מתוכנן אחרי המצגת.
- **הבידוד של טסטי ההתנהגות חלקי.**
  - הקוד המתוקן לא מקבל מפתחות בסביבה, אבל הוא רץ כמו המשתמש, עם גישה לקבצים ולרשת. תיאורטית הוא יכול לקרוא את `.env` לפי נתיב.
  - ה־recorders מונעים רק הרצת תהליכים דרך `os` ו־`subprocess`.
- **לולאת retry יש רק ב־`review`.** במעבר הבודד (`--verify`) ה־verdict `retry` רק נרשם בדוח.
- **כרטיסי `ready` אושרו כל אחד לבד.** רק apply בודק את השינויים שנבחרו יחד, ושינויים חופפים לא יכולים להיות מוחלים יחד.
- **קובץ ה־SARIF לא הועלה ל־GitHub.** הוא נבדק ב־28.12.2026 מול ה־schema הרשמי של SARIF 2.1.0 (6 דוחות, בלי שגיאות), אבל הטסטים לא חוזרים על הבדיקה הזו: הם בודקים רק את השדות שבחרנו. ממצא `false_positive` עלול להופיע ב־GitHub כהתראה פתוחה, כי GitHub לא תומך ב־`suppressions`. עוד פרטים: `extras/README.md`.
- **apply כותב את הקובץ בלי commit ובלי גיבוי.** את המצב הקודם מחזירים עם git.
- **ה־feedback הוא DATA רק ברמת ה־prompt.** האפליקציה לא יכולה להבטיח שה־developer מתעלם מהוראות שהוכנסו ל־feedback. מה שהיא כן מבטיחה הוא שכל הצעה עוברת את אותה בדיקה.
- **‏resume עובד רק באותו תהליך.** ה־checkpointer הוא `InMemorySaver`, שנמחק כשהתהליך נגמר. ריצה שעצרה ב־`ask_user` אפשר להמשיך רק בתוך אותו תהליך (בטרמינל, או בקוד שקורא ל־`resume`).
  כש־`main.py review` יוצא עם קוד 4, הריצה אבודה, וצריך להריץ שוב עם קובץ. לכן ההודעה לא מציעה להמשיך לפי `run_id`. ‏`main.py` גם יוצר `run_id` חדש בכל הרצה.
  ה־checkpointer משמש לבידוד בין ריצות ולעצירה באמצע ריצה, לא לשמירה לטווח ארוך.
- **‏`clarify` של סוכן מסיים את ריצת הסוכן,** חוץ משאלה אחת שהאפליקציה דוחה בסריקה (סעיף 5). ל־subgraph של הסוכן אין checkpointer, ולכן הוא לא עוצר באמצע. רק גרף הצוות עוצר עם `interrupt`, וזה קורה רק כשחסר קובץ שמיש.
  ‏`--team single` לא עוצר בכלל: בלי קובץ הוא מסתיים בדוח `error`.
- **‏`check_final` של developer כותב לתוך ה־dict.** הוא שומר שם את `checked_diff`, ו־`finish` קורא אותו אחר כך. לכן `decide` שומר את ה־dict הזה ב־`task` לפני `finish`.
  זה קשר נסתר בין שתי מתודות, שעבר מהלולאה הישנה כמו שהוא.
- **ה־`run_id` קצר.** ‏8 תווי hex הם כ־4 מיליארד ערכים. התנגשות כמעט בלתי אפשרית בפרויקט הזה, אבל האפליקציה לא בודקת אותה.
- **תקרת הבקשות היא לריצה אחת.** האפליקציה לא יודעת כמה בקשות כבר נוצלו היום מהמכסה של OpenRouter.
- **הפתקים של `--rag` (שלב 37):**
  - **יש רק חמישה, וכתבנו אותם בעצמנו.** לממצאים של `pickle`, ‏`yaml.load` ו־`verify=False` אין פתק, והדוח אומר את זה.
  - **החיפוש הוא לפי מילים, לא לפי משמעות.** פתק שמתאר את אותה חולשה במילים אחרות לא יימצא.
  - **אף אחד לא מעדכן אותם אוטומטית.** בכל פתק כתוב מתי בדקנו אותו מול המקור, ואדם צריך לבדוק שוב.
  - **ציטוט הוא לא הוכחה.** הוא אומר איזה פתק המודל כתב שהוא השתמש בו. רק הבדיקות מראות אם התיקון עובד.
  - **לא הוכח שהם עוזרים למודל.** זה נמדד פעם אחת עם מודלים אמיתיים, בריצה 7 של הצוות (30.12.2026): 13 מתוך 13. גם ריצה 6, בלי פתקים, הגיעה לשם, וביניהן נכנס גם שלב 38 (`docs/EVALUATION.md`, סעיף 7).
- **ההערכה קטנה, והיא על קבצים שכתבנו בעצמנו.** 13 מקרים, ובהם 13 ממצאים אמיתיים ו־6 יחידות של קוד בטוח (2 ממצאי `false_positive` ו־4 קבצים נקיים). היא בודקת את המקרים האלה, ולא מוכיחה איך המערכת תתנהג על קוד אחר.
- **ארבעת ה־TN של הקבצים הנקיים באים מהסורקים, לא מהמודל.** הכלים לא מוצאים שם כלום, ולכן המודל לא מחליט. רק שני מקרי ה־`false_positive` בודקים אם המודל יודע לדחות ממצא.
- **ספירת הבקשות בהערכה היא הערכה מראש.** היא מניחה 3 בקשות לכל ריצת סוכן וניסיון אחד לכל ממצא. ניסיונות נוספים בתוך מקרה אחד יכולים לעבור את `--max-requests`, כי הבדיקה היא בין מקרים.
  בקשות שנשלחו קודם באותו יום לא ידועות לה, ולכן צריך להוריד אותן מ־`--max-requests` ביד.
- **טסטי התנהגות יש רק לשישה קבצים:** login.py, ‏injection.py, ‏sql_fstring.py, ‏secret_attr.py, ‏two_findings.py ו־bandit_cases.py (ל־bandit_cases רק works). לכל קובץ אחר התוצאה היא `not_available`, ולכן אין approve.
  ב־bandit_cases, ‏`read_config` ו־`fetch` לא נבדקים, כי `yaml` ו־`requests` לא מותקנים.
- **הניתוח הסטטי מוגבל.** רק Python, רק שלושה חוקים שלנו, ובלי מעקב אחרי נתונים בין פונקציות. Bandit מוסיף חוקים, אבל גם הוא בודק כל קובץ לבד.
- **‏`human` לפני הבדיקות נדחה רק פעם אחת.** אם המודל חוזר עליו, או שכבר הייתה דחייה בריצה, `check_final` ב־`agents/tester.py` מקבל אותו והכרטיס נשאר `needs_you`. אדם מחליט, אבל תיקון שאולי היה טוב לא נבדק. דוגמה מריצה אמיתית שלפני הכלל: `docs/EVALUATION.md`, סעיף 6.
- **אין הוכחה שהכלל של שלב 35 עזר.** רק שתי ריצות הערכה נעשו איתו, ריצות 6 ו־7 של הצוות (ריצה 7 עם `--rag`). ה־tester לא נדחה בהן אף פעם, וקובץ התוצאות לא שומר דחיות של סוכנים אחרים (`docs/EVALUATION.md`, סעיף 2).
- **"הוכחה מלאה" אומרת שהטסטים שלנו עברו, לא שאין בקוד חולשה אחרת.** טסט ה־attack בודק את ההתקפה שכתבנו, וגם שני הסורקים לא מוצאים כל חולשה.
- **ממצא של Bandit בלבד מגיע לכל היותר להוכחה חלקית.** אין לו טסט attack, ולכן הבדיקות מראות רק ש־Bandit כבר לא מדווח עליו ושה־works עוברים, לא שההתקפה נחסמה. הוא תמיד הולך לאדם.
- **האיחוד מבוסס על שורה ו־CWE מדויקים.** אותה חולשה בשורה אחרת, או עם CWE אחר אצל כל כלי, נשארת שני ממצאים.
  גם המיפוי של Bandit ל־CWE גס: למשל `eval` מקבל CWE-78.
- **Bandit מאט את הבדיקה.** כל הרצה לוקחת כשנייה, ו־`rescan` מריץ אותו פעמיים (על המקור ועל העותק).
- **ההשוואה ב־`docs/team_vs_single.json` מדומה.** היא המדידה של אבן דרך 1: מבנה ועלות בלבד, לא שיקול הדעת של מודל. ההשוואה עם מודלים אמיתיים נמצאת ב־`docs/EVALUATION.md`.
  הסוכן היחיד לא נמדד עם הכלל של שלב 35, ולכן אין השוואה בין הצוות לסוכן היחיד עם שני הכללים.
- **‏`experiments/context_compare.py` נופל עם נתיב יחסי ב־`--out`.** כשהנתיב היחסי נמצא בתוך הפרויקט, קובץ התוצאות נכתב, אבל ההדפסה האחרונה נופלת ב־`ValueError` וקוד היציאה הוא 1. בלי `--out`, או עם נתיב מלא, זה לא קורה.
- **"הקשר אחד" של הסוכן היחיד הוא סוכן אחד, מודל אחד ו־prompt אחד, לא היסטוריה אחת שגדלה.** כל שלב (סריקה, כל תיקון, כל בדיקה) מתחיל בלי הצעדים הקודמים, כמו בצוות, והאפליקציה מעבירה לו את הממצא, הניסיונות וה־feedback.
  ויתרנו על ההיסטוריה שגדלה, כדי שההשוואה תהיה קרובה יותר: סדר הגרף, האכיפה, הניסיונות והכלים זהים. היא לא מבודדת את המבנה: יחד איתו משתנים גם ה־prompts, המודלים (אחד מול שלושה) ומגבלת הזמן. לכן הבדל בתוצאות יכול לבוא מהמודלים.
- **כל הבקשות של הסוכן היחיד הולכות לספק אחד** (ברירת המחדל Groq). במסלול החינמי של Groq יש 100 בקשות ו־200 אלף טוקנים ביום, וריצת הערכה אחת צפויה לשלוח כ־117 בקשות, שהן לפי האומדן 227–274 אלף טוקנים. לכן היא מתחלקת לשני ימים או שלושה (`--resume`).
  גם ההמתנה לפי טוקנים מאטה אותו: ה־prompt שלו ארוך יותר, ולכן כל בקשה לוקחת לפי האומדן כ־27 שניות. לכן מגבלת הזמן שלו היא 1,800 שניות, ושל הצוות 600. מספר הניסיונות לכל ממצא זהה, אבל בהשוואה צריך לומר שלסוכן היחיד היה יותר זמן.
- **ריצה שנמשכה כמה ימים יכולה לרוץ על יותר מ־commit אחד.** ‏`--resume` בודק את המקרים, הקבצים והמודל, אבל לא את שאר הקוד. ה־commit של כל יום רשום ב־`days`, ואדם צריך לבדוק שה־prompts לא השתנו ביניהם.
- **ההמתנה לפי טוקנים היא רק בתוך תהליך אחד.** שתי פקודות שרצות יחד, או זו אחרי זו, לא יודעות זו על זו. אם בכל זאת מגיע 429, יש עד שני ניסיונות חוזרים, לפי `Retry-After` (עד 20 שניות).
- **`solo_flow.py` מייבא את `orchestrator.py`,** ולכן LangGraph עדיין נטען בריצה של סוכן יחיד, אבל גרף לא נבנה ולא רץ. ב־trace, שורות הצעדים של הלולאה עדיין מסומנות `graph`.
- **`closed` מבוסס על מיקום.** "ליד" פירושו עד 3 שורות מהשינוי או מהמקום החדש של הממצא.
- **מגבלת הזמן לא עוצרת טסט שכבר רץ.** `run_behavior_tests` שכבר התחיל יכול להימשך עוד עד כ־60 שניות אחרי ה־deadline (2 × 30).
- **ניקוי תיקיות שנשארו קורה רק בהרצה הבאה,** ורק לתיקיות בנות יותר משעה (גם תיקיות `<run_id>` של ריצה שנעצרה באמצע).
- **gpt-oss ב־Groq כותב לפעמים כמה פעולות בתשובה אחת,** למשל `run_bandit` ומיד אחריו `clarify`.
  האפליקציה משתמשת רק בראשונה, ולכן מה שהמודל התכוון לעשות אחריה פשוט לא קורה. ה־trace מראה כמה אובייקטים נזרקו.
- **מודלים חינמיים לא יציבים.**
  - Gemini החזיר בעבר timeouts ו־503.
  - ב־OpenRouter מודלים חינמיים נעלמים: endpoint של Nemotron החזיר 404 בשלב 6, ‏`cohere/north-mini-code:free`, ברירת מחדל קודמת של ה־tester, החזיר 404 בשלב M5, ו־`nvidia/nemotron-3-ultra-550b-a55b:free`, ברירת המחדל שאחריו, מחזיר 404 מ־24.12.2026. ברירת המחדל עכשיו היא `nvidia/nemotron-3.5-lightning:free`.
  - ל־OpenRouter יש בערך 50 בקשות ליום. גם בקשות שנכשלו נספרות, והיום הוא לפי שעון UTC. ריצת הערכה אחת של הצוות צפויה לשלוח אליו כ־39 בקשות, ולכן יש ריצה אחת כזו ביום.
- **ה־tester לא הוכיח שהוא יכול להחמיר.** שני המודלים הקודמים, `north-mini-code` ו־`nemotron-3-ultra`, אישרו בהרצות האמיתיות כל תיקון שעבר את כל הבדיקות, ולא ראינו אותם דוחים תיקון. גם בריצת ההערכה עם `nemotron-3.5-lightning` (25.12.2026) כל כרטיס נגמר אחרי ניסיון אחד. ההגנה האמיתית היא האכיפה של האפליקציה.
- **ה־developer המבוסס על חוקים מוגבל.** הוא מתקן רק צורות פשוטות וידועות של שלושת החוקים: סוד קבוע, טקסט SQL שמחובר מ־literals וממשתנים, ופקודת shell שמחוברת ממילים וממשתנים.
  על כל צורה אחרת (למשל פקודה שהיא רק משתנה, כמו ב־`context_far.py`) ועל כל החוקים של Bandit הוא מחזיר `skipped` עם הסיבה.
- **הריצה ב־Colab לא נבדקה אוטומטית.** ה־CI ב־GitHub מריץ את הטסטים על Linux עם Python 3.12 ו־3.13, אבל את "Run all" ב־Colab נקי מריץ רן ידנית.
- **טבלת ההערכה במחברת לא מוכיחה שהכללים של שלבים 32 ו־35 עזרו.** ריצה 4 של הצוות, בלי הכללים, ריצה 5, עם הראשון, וריצה 6, עם שניהם, הגיעו כולן ל־13 מתוך 13. המשפט הזה מודפס מתחת לטבלה.
- **על Linux, תהליך הבן מקבל גם משתנה locale.** כש־locale הוא C, ‏Python עצמו מוסיף `LC_CTYPE` לסביבה של עצמו. זה שם של locale ולא סוד, והאפליקציה לא מעבירה אותו.
- **לכלים שרצים בתוך התהליך אין timeout.** ‏`analyze_code`, ‏`read_snippet` ו־`make_diff` מוגבלים רק בגודל הקלט (קובץ עד `MAX_FILE_BYTES`). timeout יש רק לתהליכים נפרדים (Bandit ו־pytest).
  ה־registry מודד `latency_ms` לכל ניסיון, אבל לא עוצר כלי כזה באמצע.
- **timeout של טסטי ההתנהגות הוא לא שגיאה זמנית.** טסט שנתקע נחשב `failed` ולא נוסה שוב, כי ייתכן שהקוד המתוקן עצמו נתקע, ואז הוא ייתקע שוב.
- **Bandit שנתקע תמיד עולה זמן.** שלושה ניסיונות של 30 שניות, ועוד 1.5 שניות המתנה, הם עד כ־92 שניות לקריאה אחת.
- **ההמתנה בין ניסיונות של apply היא בתוך הכתיבה בלבד.** אם הקובץ נעול בכל 3 הניסיונות, apply מסרב, והקובץ נשאר כמו שהיה, בית אחר בית.
- **`read_snippet` מקצר ולא מסרב.** טווח ארוך מ־60 שורות, או שעובר את סוף הקובץ, מוחזר מקוצר. רק start_line מחוץ לקובץ או end_line < start_line נחסמים.
- **החוזה של apply בודק רק את הצורה של המזהים.** אם כרטיס קיים בדוח ואם הוא `ready` נבדק אחר כך, ב־`apply_report`, אחרי שהדוח נקרא.
  גם נתיב הדוח לא חייב להיות בתוך הפרויקט, כי apply רק קורא אותו.
- **קובץ ה־trace שומר רק סיכום של כל תוצאה.** ערכים כמו פלט של pytest או קטע קוד לא נכתבים, כי הם יכולים להכיל נתיבים מחוץ לפרויקט. כדי לראות אותם צריך את `--trace`.
- **רק שני קובצי ה־trace של המודל המדומה נבדקים בטסט.** ‏`normal_run_llm.json` הוא ריצה אמיתית, שמשתנה בכל הרצה, ולכן אין לו טסט מבנה.
  בריצה השמורה (1.12.2026, אחרי החלפת המודל של ה־tester) כל שלושת הסוכנים עבדו: 3 ממצאים, כולם `ready`, והדוח `complete`. ריצה אחרת יכולה להיגמר אחרת, כי המודלים החינמיים לא יציבים.
- **ההשוואה של שלב M5 קטנה.** קובץ אחד, ממצא אחד, מודל אחד ושלוש ריצות לכל מצב. היא מראה את ההבדל בקובץ הזה, לא מוכיחה אותו באופן כללי.
- **gpt-oss לא יציב בזרימה של pen_tester.** גם עם `choose_answer` וה־"Application note", בריצה אחת מתוך שש הוא ביקש מהאדם את תוצאת `analyze_code` בצעד 1 (`clarify`).
  בשלוש ריצות ההערכה הראשונות של הצוות זה קרה ב־5 מתוך 39 סריקות, וכל אחת מהן עצרה את הבדיקה של הקובץ. מאז שלב 32 האפליקציה דוחה שאלה כזו פעם אחת (סעיף 5).
  **הכלל לא יכול להכריח את המודל להמשיך.** בסריקה נפרדת של `two_findings.py` ב־28.12.2026, עם המודל האמיתי, השאלה על התוצאה של Bandit נדחתה בצעד 2, ובצעד 3 המודל שאל אותה שוב. הסריקה לא הושלמה, ונגמרה ב־`clarify`.
  החלק הבטוח נשמר: היא עברה לאדם, והקובץ לא דווח כנקי. בריצה 6 של ההערכה יש סימן חזק שדחייה כן עזרה, אבל לא הוכחה (`docs/EVALUATION.md`, סעיף 2).
  במצב `reduced` הוא לפעמים קורא שוב ל־`analyze_code`, כי התוצאה שלו כבר לא בהקשר, ואז הריצה נעצרת ב־`loop_detected`.
  - **אין צעד רזרבי:** דחייה אחת (של שאלה או של תשובה), שני כלים ו־`final` הם בדיוק 4 הצעדים של pen_tester, וגם של tester. אם באותה ריצה גם כלי נכשל זמנית ורץ שוב, היא נגמרת ב־`budget_exhausted`.
- **ה־"Application note" כתוב בשביל pen_tester בלבד.** ל־developer ול־tester אין הודעה כזו.
- **הכשל ב־`transient_failure_run.json` מדומה.** הוא MOCK מ־`tools/mocks.py` ולא timeout אמיתי של Bandit, ולכן ה־`latency_ms` של הניסיון שנכשל קרוב ל־0.
- **זיהוי חזרה בודק רק התאמה מדויקת.** קריאה עם ארגומנט שונה במעט (למשל שורה אחת אחרת ב־`read_snippet`) לא נחשבת חזרה, ונעצרת רק בתקציב הצעדים.

## 7. מפת דרכים (Roadmap)

**כל מה שבסעיף הזה עוד לא קיים בקוד, חוץ מ־6a, ‏6e ו־6f, שכבר בוצעו.** אלה תוכניות לשלבים הבאים. העיקרון נשאר אותו עיקרון: המודל בוחר, האפליקציה אוכפת,
ואדם מאשר כל שינוי. כל כלי חיצוני חדש יהיה עוד כלי ב־registry, עם allowlist, ותוצאה שעוברת לסוכן כ־DATA.

### שלב 6: עוד מקורות לממצאים ועוד ראיות

- **6a – Bandit. ✅ בוצע.** Bandit רץ לצד `analyze_code`, וממצאים באותה שורה ועם אותו CWE מתאחדים. ראו סעיפים 1, 5 ו־6.
- **6b – pip-audit.** בדיקה של התלויות שב־`requirements.txt` מול מאגר החולשות הידועות (CVE).
  - זה ממצא ברמת הפרויקט ולא ברמת שורת קוד, ולכן הוא יקבל כרטיס משלו.
  - התיקון המוצע הוא שדרוג גרסה, ואדם תמיד מחליט אם לשדרג.
- **6c – ממצאים "חשודים" שהמודל מציע.** היום המודל לא יכול להוסיף ממצא. בשלב הזה הוא יוכל להציע ממצא בסטטוס `suspected`, בתנאים האלה:
  - האפליקציה בודקת שהשורה קיימת, ושהציטוט שהמודל צירף מופיע בה מילה במילה. אחרת ההצעה נדחית.
  - ממצא `suspected` הולך **תמיד לאדם** (כרטיס `needs_you`), ולעולם לא מקבל `ready` או apply אוטומטי.
- **6d – Semgrep.** חוקים מבוססי תבניות, שמכסים יותר מקרים ממה ש־`ast` בודק היום. למשל זרימת קלט בתוך פונקציה, וחוקים מוכנים של OWASP.
  הוא ייכנס כמקור נוסף, כמו Bandit.
- **6e – RAG על OWASP ו־CWE (שיעור 6). ✅ בוצע (שלב 37), עם הדגל `--rag`.** האפליקציה מחפשת פתקים קצרים שכתבנו לפי OWASP ו־CWE, ומצרפת אותם כ־DATA.
  - ה־pen_tester מקבל אותם לפני ה־verdict, וה־developer לפני התיקון.
  - הכרטיס מראה אילו פתקים ה־developer קיבל, עם הקישור למקור, ואילו הוא ציטט. ראו סעיפים 5 ו־6.
- **6f – שלוש רמות הוכחה. ✅ בוצע (שלב 38).** לכל כרטיס יש רמה (`proof_level`), לפי מה שהאפליקציה באמת הצליחה להראות. הכלל המדויק בסעיף 5:
  - **מלאה (full):** טסט ה־attack נכשל על המקור ועבר אחרי התיקון, ו־`rescan` וטסטי works עברו.
  - **חלקית (partial):** רק חלק מהראיות קיימות. למשל `rescan` סגור, אבל אין טסט attack לחוק הזה (`not_available`).
  - **אין (none):** אין ראיה שהתיקון עובד. למשל, לא הוצע תיקון.

  רק כרטיס עם הוכחה מלאה יכול להיות `ready`. השאר הולכים לאדם.
- **6g – בידוד ב־Docker בלי רשת לטסטי ההתנהגות.** היום הבידוד חלקי (ראו סעיף 6): הקוד המתוקן רץ כמו המשתמש, עם גישה לקבצים ולרשת. בשלב הזה:
  - טסטי ההתנהגות ירוצו בתוך container עם `--network none`.
  - תיקיית הריצה תהיה ה־mount היחיד, ובקריאה בלבד חוץ מתיקיית `tmp`.
  - יהיו מגבלות זמן, זיכרון ומעבד.
  - ה־container לא יראה את `.env` ואת שאר הפרויקט.

### שלב 7: מצב ביקורת (audit) למאגר של צד שלישי

מצב חדש לבדיקת מאגר קוד שלם שלא אנחנו כתבנו, **בלי להריץ ממנו שום קוד**: לא התקנה, לא טסטים, לא סקריפטים.
המטרה היא לענות על השאלה "האם אפשר לסמוך על הקוד הזה", ולא לתקן אותו.

- **סריקה סטטית בלבד:**
  - `analyze_code`, ‏Bandit ו־Semgrep על כל קובצי ה־Python.
  - **GuardDog** מחפש סימנים של חבילה זדונית: קוד מוסתר, הורדה והרצה בזמן התקנה, שליחת נתונים החוצה.
  - **Gitleaks** מחפש סודות שנשכחו בקוד ובהיסטוריית ה־git.
- **בלי developer ובלי apply.** אין הצעות תיקון ואין כתיבה לקבצים. המאגר נפתח בעותק בתוך `.work/`, לקריאה בלבד.
- **דוח אמון (trust report).** סיכום לאדם, עם רמת סיכון כללית ורשימת הממצאים לפי חומרה. לכל ממצא: הקובץ והשורה, הכלי שמצא אותו, ורמת ההוכחה מ־6f.
  המודל יכול לנמק ולסדר, אבל הוא לא יכול להסתיר ממצא שכלי מצא. ההחלטה אם להשתמש במאגר נשארת אצל האדם.

### שיפור אפשרי: קריאה רשמית לכלים (native tool calling)

היום כל מודל כותב את הפעולה שלו כ־JSON בטקסט, והאפליקציה מפענחת אותו. ב־gpt-oss זה דרש שני עקיפים: `choose_answer` (קריאה לכלי בסוף ה־`reasoning`)
וה־"Application note" (ראו סעיף 1ד). רוב הספקים מציעים גם שדה `tools` רשמי, שבו המודל מחזיר קריאה לכלי במבנה קבוע.
זה כנראה יציב יותר, אבל זה שינוי בכל שלושת המתאמים ובטסטים שלהם, ולכן הוא נדחה. גם אז האפליקציה תמשיך לבדוק כל קריאה מול ה־allowlist.
