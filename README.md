# DevSecOps Agent Team

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/RanBenHemo/devsecops-team/blob/main/colab/devsecops_final.ipynb)
[![tests](https://github.com/RanBenHemo/devsecops-team/actions/workflows/tests.yml/badge.svg)](https://github.com/RanBenHemo/devsecops-team/actions/workflows/tests.yml)

Three AI agents that check Python code for security issues:
- Pen tester: finds weaknesses
- Developer: proposes a fix
- Tester: verifies that the fix works

Project for the AI Agents course. Ran Ben Hemo, Chen Kadosh.

פרויקט בקורס סוכני AI. רן בן חמו, חן קדוש.

**בדיקות ותוצאות:** [docs/TEST_REPORT.md](docs/TEST_REPORT.md) (דוח הבדיקות: מה נבדק, איפה, ומה לא נבדק) ו־[docs/EVALUATION.md](docs/EVALUATION.md) (הריצות עם מודלים אמיתיים, והצוות מול סוכן יחיד).

מסמכי אבן דרך 1: `docs/milestone1.md` (הסיכום), `docs/ai_usage.md` (נספח שימוש ב־AI), `docs/TOOLS.md` (חוזי הכלים), `docs/CHANGES.md` (שינויים מההצעה), `docs/ARCHITECTURE.md` (הארכיטקטורה המלאה).

מסמכי אבן דרך 2: `docs/milestone2.md` (דוח ההתקדמות), `docs/lesson4_comparison.md` (ההשוואה לשיעור 4), `docs/ai_usage.md` (נספח שימוש ב־AI).

## איפה כל רכיב של אבן דרך 2

המחברת `colab/devsecops_milestone2.ipynb` והסעיפים שלה בעמודה "במחברת" נמצאים בתג `milestone-2`. בענף `main` היא הוחלפה במחברת `colab/devsecops_final.ipynb` (הכפתור Open in Colab למעלה).

<div dir="rtl">

| # | הרכיב בדף הדרישות | איפה הוא | במחברת |
|---|---|---|---|
| 1 | ריפו מעודכן: ‏README, ‏Colab, גרסאות, בלי סודות | ‏`README.md`, ‏`requirements.txt`, ‏`.env.example`, ‏`colab/devsecops_milestone2.ipynb` | סעיפים 1–3 |
| 2 | גרף LangGraph: ‏State עם reducers, צמתים, קשתות מותנות, לולאת מודל–כלים, תקציב, ציור | ‏`orchestrator.py`, ‏`state.py`, ‏`agents/agent_graph.py`, ‏`scripts/draw_graph.py`, ‏`docs/ARCHITECTURE.md` (סעיפים 1א ו־1ו) | סעיף 4 |
| 3 | ארבעה מסלולים, טסט לכל מסלול | ‏`tests/test_paths.py` | סעיפים 3 ו־8 |
| 4 | ‏traces ו־State שמור: עצירה והמשך, שתי שיחות | ‏`docs/traces/path_*.json`, ‏`scripts/make_path_traces.py`, ‏`scripts/milestone2_demo.py`, הטסט `test_stop_resume_and_two_conversations` ב־`tests/test_paths.py` | סעיפים 5–8 |
| 5 | השוואה לשיעור 4 | ‏`docs/lesson4_comparison.md`, ‏`lesson4_loop/` | — |
| 6 | דוח התקדמות | ‏`docs/milestone2.md` | — |
| 7 | נספח AI | ‏`docs/ai_usage.md` | — |

</div>

## איפה כל רכיב של אבן דרך 1

המחברת `colab/devsecops_milestone1.ipynb` והסעיפים שלה בעמודה "במחברת" נמצאים בתג `milestone-1`. בענף `main` היא הוחלפה במחברת `colab/devsecops_final.ipynb`.

<div dir="rtl">

| # | הרכיב בדף הדרישות | איפה הוא | במחברת |
|---|---|---|---|
| 1 | ‏README, ‏Colab, גרסאות, בלי סודות | `README.md`, ‏`colab/devsecops_milestone1.ipynb`, ‏`requirements.txt`, ‏`.env.example` | סעיפים 1–2 |
| 2 | חוזי כלים, אימות, הרשאות, שגיאות זמניות וקבועות, timeout וניסיונות | ‏`docs/TOOLS.md` (נוצר מ־`tools/contracts.py`), ‏`tools/registry.py`, ‏`tools/errors.py` | — |
| 3 | לפחות 3 טסטים לכל כלי, בפקודה אחת ובלי שירות | ‏`tests/tools/test_<tool>.py` (לפחות 10 לכל כלי), ‏`tools/mocks.py` | סעיף 3 |
| 4 | ‏State, שתי שיחות נפרדות, השוואת הקשר | ‏`state.py`, ‏`orchestrator.py`, הטסט `test_two_runs_on_one_compiled_graph_never_mix` ב־`tests/test_runs.py`, ‏`experiments/context_compare.py`, ‏`docs/context_comparison.json` | סעיפים 6–7 |
| 5 | לולאה, תנאי עצירה, traces | `agents/base_agent.py`, ‏`docs/traces/normal_run.json`, ‏`docs/traces/transient_failure_run.json`, ‏`tests/test_traces.py` | סעיפים 4–5 |
| 6 | סיכום של עד 2 עמודים | `docs/milestone1.md` | — |
| 7 | נספח AI | `docs/ai_usage.md` | — |
| + | סוכן יחיד (בקשת המרצה) | `agents/solo.py`, ‏`docs/team_vs_single.json` | סעיף 8 |

</div>

## מבנה הקבצים מול דף הדרישות

דף הדרישות מציע מבנה `src/`. אצלנו כל סוכן, כלי ומתאם מודל נמצא בקובץ משלו (כך כתוב ב־`AGENTS.md`), ולכן המבנה מפוצל יותר:

<div dir="rtl">

| בדף הדרישות | אצלנו | מה יש שם |
|---|---|---|
| `src/tools.py` | ‏`tools/`, ובעיקר `tools/contracts.py` | החוזים של כל הכלים (pydantic, ‏`extra="forbid"`) וה־allowlist לכל סוכן. ה־registry (‏`tools/registry.py`) בודק כל קריאה ומריץ אותה עם timeout וניסיונות חוזרים. הכלים עצמם בקבצים נפרדים |
| `src/state.py` | `state.py` | ‏`ReviewState`: ה־State של ריצת `review` אחת |
| `src/agent.py` | ‏`agents/base_agent.py`, ‏`agents/agent_graph.py` ו־`orchestrator.py` | ‏`agent_graph.py`: לולאת הסוכן (החלטה, בדיקה, הרצה, תצפית) כ־subgraph של LangGraph, וכל הסטטוסים. ‏`base_agent.py` מריץ אותה. ‏`orchestrator.py`: הגרף של LangGraph שמחבר את שלושת הסוכנים |

</div>

עוד: `agents/` (שלושת הסוכנים, וגם `solo.py` לסוכן היחיד), `models/` (המודל המדומה והמתאמים למודלים אמיתיים), ‏`knowledge/` (הפתקים של `--rag`), `main.py` (שורת הפקודה), `config.py` (כל המגבלות), `tests/`, ‏`scripts/` (הדמו, הגרף ויצירת המסמכים), ‏`experiments/` (ההשוואות), ‏`eval/` (ההערכה), ‏`extras/` (ההרחבות, ראו `extras/README.md`) ו־`colab/` (המחברת).

‏`lesson4_loop/`: לולאת ה־`while` של שיעור 4, כפי שהייתה לפני אבן דרך 2, נשמרה כאן להשוואה בלבד. האפליקציה לא משתמשת בה, והטסטים בודקים שה־subgraph נותן בדיוק אותן ריצות.

## הרצה ב־Google Colab

הכפתור "Open in Colab" למעלה פותח את המחברת `colab/devsecops_final.ipynb`. ב־Colab בוחרים Runtime → Run all.
המחברת מורידה את הריפו (התג `presentation-2`), מדפיסה את ה־commit שרץ, מתקינה את התלויות ומריצה את הטסטים, בלי מפתח.
אחר כך היא מציירת את גרף הצוות ואת ה־subgraph של הסוכן, ומריצה עם המודל המדומה את הדמואים של `scripts/milestone2_demo.py`:
ריצת review עם `node_log`, אותה ריצה עם פתקים ורמות הוכחה (`--rag`), מידע חסר (`interrupt` ואז `resume` על אותו `thread_id`), ארבעת המסלולים ושתי שיחות נפרדות.
היא מציגה גם טבלה של ריצות ההערכה עם מודלים אמיתיים, מהקבצים השמורים ב־`eval/`, בלי לשלוח בקשות. הריצה עם `--rag` לא בטבלה הזו, והיא מתוארת ב־[docs/EVALUATION.md](docs/EVALUATION.md), סעיף 7.
את הגרפים היא מציירת עם `draw_mermaid_png()` (צריך רשת), ואם זה לא עובד היא מציגה את `docs/graph.png` (לגרף הצוות) או את טקסט ה־Mermaid. כדי ליצור את התמונה מחדש:

```
# Windows
.venv\Scripts\python.exe scripts/draw_graph.py

# macOS / Linux
.venv/bin/python scripts/draw_graph.py
```

התא האחרון מריץ דמו עם מודל אמיתי, רק אם יש מפתחות ב־Colab Secrets (סמל המפתח בצד שמאל), עם השמות שב־`.env.example`.
אם אין מפתח, הוא מדפיס שהדמו דולג ולא נכשל. המחברת לא מדפיסה אף מפתח.

## התקנה והרצה

הקוד נבדק על Windows עם Python 3.13, על Linux עם Python 3.12 ו־3.13 (ה־CI ב־GitHub), וב־Google Colab.
בכל מקום למטה יש פקודה ל־Windows ופקודה ל־macOS/Linux (הפקודות זהות בשתי המערכות). ב־Colab אין צורך בסביבה וירטואלית: כותבים `!python` במקום `.venv/bin/python`.
חן הריץ את הטסטים גם על macOS (13.12.2026).

הגרסאות המדויקות (החבילות מתוך `requirements.txt`):

<div dir="rtl">

| רכיב | גרסה |
|---|---|
| Python | 3.12 / 3.13 |
| pytest | 9.1.1 |
| langgraph | 1.2.18 |
| bandit | 1.9.4 |
| pydantic | 2.14.1 |

</div>

יצירת סביבה וירטואלית והתקנת התלויות:

```
# Windows
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# macOS / Linux
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

הרצת סוכן ה־pen_tester על קובץ:

```
# Windows
.venv\Scripts\python.exe main.py samples/login.py
.venv\Scripts\python.exe main.py samples/login.py --trace

# macOS / Linux
.venv/bin/python main.py samples/login.py
.venv/bin/python main.py samples/login.py --trace
```

הדוח מודפס כ־JSON. עם `--trace` מודפס גם מסלול ההחלטות של הסוכן (ל־stderr).
קוד היציאה: 0 = אין ממצאים אמיתיים, 1 = יש לפחות ממצא אמיתי אחד (`real`),
2 = שגיאה, או שהריצה לא הסתיימה ב־final.

### הרצה עם מודל אמיתי (Groq)

ברירת המחדל היא `--model scripted`, מודל מבוסס חוקים שלא צריך מפתח.
כדי להשתמש במודל אמיתי, העתיקו את `.env.example` לקובץ בשם `.env` בתיקיית הפרויקט, ומלאו את המפתח:

```
GROQ_API_KEY=המפתח-שלכם
```

אפשר להוסיף גם `GROQ_MODEL=<model id>` כדי לבחור מודל אחר (ברירת המחדל: `openai/gpt-oss-120b`).
הקובץ `.env` מופיע ב־`.gitignore`, ולכן לא ייכנס ל־git. לעולם אל תכתבו את המפתח בקוד.
ב־Colab שמים את אותם שמות ב־Colab Secrets במקום ב־`.env`.

```
# Windows
.venv\Scripts\python.exe main.py samples/login.py --model llm
.venv\Scripts\python.exe main.py samples/login.py --model llm --trace

# macOS / Linux
.venv/bin/python main.py samples/login.py --model llm
.venv/bin/python main.py samples/login.py --model llm --trace
```

המודל נותן לכל ממצא `verdict` (`real` או `false_positive`) ונימוק קצר.
הסוכן בודק את התשובה: אם המודל משמיט ממצא, מוסיף ממצא חדש או מחזיר JSON לא תקין, הריצה נגמרת ב־`invalid_action`.
הטסטים לא קוראים ל־API האמיתי.

### שני כלי סריקה: analyze_code ו־Bandit

ה־pen_tester חייב להריץ שני כלים לפני שהוא נותן תשובה: `analyze_code` (הניתוח שלנו) ו־[Bandit](https://bandit.readthedocs.io).
ממצא של שני הכלים באותה שורה ועם אותו CWE הוא ממצא אחד, עם שני המקורות.
לממצא שרק Bandit מצא אין טסט התקפה, ולכן ב־`review` הוא מקבל ניסיון תיקון אחד, והכרטיס שלו תמיד "צריך אותך"
(`no attack test`). קובץ הדוגמה `samples/bandit_cases.py` מכיל חמישה ממצאים כאלה.

```
# Windows
.venv\Scripts\python.exe main.py samples/bandit_cases.py

# macOS / Linux
.venv/bin/python main.py samples/bandit_cases.py
```

### הצעת תיקונים (`--fix`)

עם `--fix`, אחרי ה־pen_tester רץ גם סוכן ה־developer. הוא מציע תיקון קטן (diff) לכל ממצא `real`.
ממצאי `false_positive` לא נשלחים אליו. הסוכן לא משנה את הקובץ המקורי. כל הצעה היא diff נפרד מול הקובץ המקורי, ואדם מחליט מה להחיל.

```
# Windows
.venv\Scripts\python.exe main.py samples/login.py --fix
.venv\Scripts\python.exe main.py samples/login.py --fix --model llm --trace

# macOS / Linux
.venv/bin/python main.py samples/login.py --fix
.venv/bin/python main.py samples/login.py --fix --model llm --trace
```

הפלט הוא `{"findings_report": ..., "fix_report": ...}`. קוד יציאה 2 גם אם ריצת ה־developer נכשלה.

עם `--model llm`, ה־developer משתמש ב־Gemini, ולכן צריך להוסיף ל־`.env` גם:

```
GEMINI_API_KEY=המפתח-שלכם
```

אפשר להוסיף `GEMINI_MODEL=<model id>` כדי לבחור מודל אחר (ברירת המחדל: `gemini-3.1-flash-lite`).

### בדיקת התיקונים (`--verify`)

עם `--verify` (שכולל גם את `--fix`), אחרי ה־developer רץ סוכן ה־tester על כל תיקון מוצע.
האפליקציה (לא המודל) מחילה את התיקון על עותק בתיקייה `.work/run-<id>/`, והקובץ המקורי לא נכתב לעולם.
ה־tester מריץ שתי בדיקות על העותק:
- ‏`rescan` – סורק שוב עם שני הכלים: האם החולשה נסגרה, והאם התיקון הוסיף חולשה חדשה.
- ‏`run_behavior_tests` – מריץ שני סוגי טסטים מ־`samples/behavior/`:
  - ‏`test_<name>_works.py` – ההתנהגות הרגילה. עובר על המקור ועל תיקון טוב.
  - ‏`test_<name>_attack.py` – ההתקפה עצמה. נכשל על המקור (מוכיח שיש חולשה) ועובר על תיקון טוב.
    כל טסט התקפה נושא בשמו את שם החוק, ורץ רק טסט ההתקפה של החוק שמתקנים.

הטסטים רצים בתהליך נפרד, עם timeout של 30 שניות ועם סביבה מצומצמת: רק `PATH`, `SYSTEMROOT`, `WINDIR`, `COMSPEC`,
`TEMP`/`TMP` (בתוך תיקיית הריצה), `SAMPLE_UNDER_TEST`, ‏`PYTHONDONTWRITEBYTECODE` ו־`PYTEST_DISABLE_PLUGIN_AUTOLOAD`. אין שם מפתחות או טוקנים.

המודל בוחר `verdict`: `approve`, `retry` (עם feedback ל־developer) או `human`.
האפליקציה מאשרת `approve` רק אם החולשה נסגרה, אין ממצאים חדשים ושני סוגי הטסטים עברו. אחרת הריצה נגמרת
ב־`invalid_action` וה־verdict הופך ל־`human`. המודל יכול להחמיר, אף פעם לא להקל.
בסוף הריצה האפליקציה מוחקת את תיקיית הריצה שלה. עם `--keep-work` התיקייה נשארת.

```
# Windows
.venv\Scripts\python.exe main.py samples/login.py --verify
.venv\Scripts\python.exe main.py samples/injection.py --verify --model llm --trace

# macOS / Linux
.venv/bin/python main.py samples/login.py --verify
.venv/bin/python main.py samples/injection.py --verify --model llm --trace
```

הפלט כולל גם `verification_report`. קוד יציאה 2 גם אם ריצת ה־tester נכשלה.
עם `--model llm`, ה־tester משתמש ב־OpenRouter, ולכן צריך להוסיף ל־`.env` גם:

```
OPENROUTER_API_KEY=המפתח-שלכם
```

אפשר להוסיף `OPENROUTER_MODEL=<model id>` כדי לבחור מודל אחר (ברירת המחדל: `nvidia/nemotron-3.5-lightning:free`). מודלים חינמיים ב־OpenRouter נעלמים מדי פעם, ואז מקבלים 404 וצריך לבחור מודל אחר.
בשכבה החינמית של OpenRouter יש בערך 50 בקשות ליום. גם בקשות שנכשלו נספרות, והיום הוא לפי שעון UTC.

### ריצת הצוות (`review`) והחלה (`apply`)

‏`review` מריץ את שלושת הסוכנים כגרף של LangGraph (`orchestrator.py`). לכל ממצא `real` יש עד 3 ניסיונות:
אם ה־tester מחזיר `retry`, ה־developer מקבל את ה־feedback ומנסה שוב.

```
# Windows
.venv\Scripts\python.exe main.py review samples/login.py
.venv\Scripts\python.exe main.py review samples/login.py --model llm --trace

# macOS / Linux
.venv/bin/python main.py review samples/login.py
.venv/bin/python main.py review samples/login.py --model llm --trace
```

בלי קובץ, או עם קובץ שאינו `.py` בתוך הפרויקט, הגרף עוצר ושואל (`interrupt`), עד 3 פעמים. בטרמינל מקלידים את הנתיב, והריצה ממשיכה.
כשהקלט לא מטרמינל, השאלה מודפסת וקוד היציאה הוא 4: מריצים שוב עם קובץ, כי אי אפשר להמשיך ריצה אחרי שהתהליך נגמר.

התוצאה היא כרטיסי החלטה ב־`reports/<file>-<זמן>-<run_id>.json` וב־`.md` (התיקייה לא נכנסת ל־git).
כרטיסי `needs_you` מופיעים קודם, ואחריהם כרטיסי `ready`. כל כרטיס כולל:
- רמת ההוכחה: מלאה, חלקית או אין. האפליקציה קובעת אותה לפי תוצאות הכלים, ורק כרטיס עם הוכחה מלאה יכול להיות `ready`.
- הבעיה, ותוצאת טסט ה־attack לפני ואחרי.
- ה־diff והבדיקות.
- הניסיונות שנכשלו, ומה כדאי לבדוק.

לפני הכרטיסים יש טבלה של כל הממצאים, עם ה־verdict והנימוק של pen_tester. ממצא `false_positive` לא מקבל כרטיס, ולכן הוא מופיע רק שם.

רק אדם מחיל תיקונים, ורק אחרי שקרא את הכרטיסים. שם הדוח כאן הוא דוגמה: כותבים את השם של הקובץ שנוצר אצלכם ב־`reports/`:

```
# Windows
.venv\Scripts\python.exe main.py apply reports/login-20261229-094706-9cfe553a.json --ids F1,F2

# macOS / Linux
.venv/bin/python main.py apply reports/login-20261229-094706-9cfe553a.json --ids F1,F2
```

‏apply מסרב (קוד יציאה 3, עם סיבה) במקרים האלה:
- כרטיס שאינו `ready`.
- כרטיס `ready` שרמת ההוכחה שלו (`proof_level`) אינה `full`. בדוחות ישנים אין את השדה הזה, והם עובדים כמו קודם.
- קובץ שהשתנה מאז ה־review.
- שינויים חופפים.
- עותק משולב שלא עובר את הבדיקות.

אם הכל עובר, הוא כותב את הקובץ, מדפיס את ה־diff ויוצא עם 0. הוא אף פעם לא עושה commit.

### סוכן יחיד (`--team single`)

אותו pipeline עם סוכן אחד, מודל אחד ולולאה אחת, בלי גרף: baseline להשוואה וגרסת גיבוי (המלצת המרצה).
אותן בדיקות, אותם כרטיסים ואותו דוח, ולכן `apply` עובד גם על הדוח שלו. ברירת המחדל נשארת הצוות.

```
# Windows
.venv\Scripts\python.exe main.py review samples/login.py --team single --model scripted

# macOS / Linux
.venv/bin/python main.py review samples/login.py --team single --model scripted
```

עם מודל אמיתי (`--model llm`), הסוכן היחיד משתמש במודל אחד וב־prompt אחד לכל השלבים (`models/llm_solo.py`).
ברירת המחדל היא Groq עם `openai/gpt-oss-120b`, ולכן צריך `GROQ_API_KEY`. אפשר להחליף ב־`.env` עם `SOLO_PROVIDER` (‏`groq`, ‏`gemini` או `openrouter`) ו־`SOLO_MODEL`:

```
# Windows
.venv\Scripts\python.exe main.py review samples/login.py --team single --model llm

# macOS / Linux
.venv/bin/python main.py review samples/login.py --team single --model llm
```

ההשוואה בין הצוות לסוכן היחיד על login.py (מודל מדומה, 3 ריצות לכל אחד) נכתבת ל־`docs/team_vs_single.json`:

```
# Windows
.venv\Scripts\python.exe experiments/team_vs_single.py

# macOS / Linux
.venv/bin/python experiments/team_vs_single.py
```

### פתקים על החולשה (`--rag`)

עם `--rag` האפליקציה מחפשת בתיקייה `knowledge/` פתק קצר על החולשה, ומצרפת אותו להודעה: ל־pen_tester לפני ה־verdict, ול־developer לפני התיקון. ברירת המחדל היא בלי פתקים.
הכרטיס מראה אילו פתקים ה־developer קיבל ואילו הוא ציטט. ציטוט לא אומר שהתיקון נכון: הבדיקות נשארות אותן בדיקות. כשאין פתק על החוק, הדוח אומר "אין מקור במאגר לחוק הזה".

```
# Windows
.venv\Scripts\python.exe main.py review samples/login.py --rag
.venv\Scripts\python.exe experiments/retrieval_eval.py

# macOS / Linux
.venv/bin/python main.py review samples/login.py --rag
.venv/bin/python experiments/retrieval_eval.py
```

‏`--rag` עובד גם עם `--team single` ועם `--model llm`. הפקודה השנייה בודקת, בלי מודל, אם החיפוש מוצא את הפתק הנכון לכל ממצא ב־`samples/`. עם מודלים אמיתיים יש ריצת הערכה אחת עם `--rag`, והיא לא מוכיחה שהפתקים עוזרים. המספרים: [docs/EVALUATION.md](docs/EVALUATION.md), סעיף 7.

### מגבלות זמן

- ‏`HTTP_TIMEOUT` (30 שניות) הוא גבול קשיח לבקשה שלמה למודל, גם אם השרת שולח בייטים לאט.
- ‏`RUN_DEADLINE_SECONDS` (300 שניות, ‏`REVIEW_DEADLINE_SECONDS` = 600 ל־`review`, ו־`SOLO_REVIEW_DEADLINE_SECONDS` = 1,800 ל־`--team single`) הוא גבול לכל הרצה של `main.py`.
- ‏`MAX_REQUESTS_PER_RUN`: לכל היותר 20 בקשות ל־OpenRouter בהרצה אחת. כשהוא עובר, אף סוכן לא מתחיל צעד חדש,
  הפלט כולל `run_deadline` עם רשימת מה שלא נעשה, וקוד היציאה הוא 2.
- עם `--trace` כל צעד מודפס ל־stderr ברגע שהוא קורה (שורות שמתחילות ב־`[trace] `), והמסלול המלא מודפס בסוף.
- בהתחלה האפליקציה מוחקת תיקיות `run-*` ב־`.work/` שנשארו מהרצה שנעצרה ושגילן מעל שעה.

### ניסיונות חוזרים (retry)

אם קריאה למודל נכשלת ב־timeout או בסטטוס זמני (429, 500, 502, 503, 504), האפליקציה מנסה שוב עד פעמיים:
אחרי 2 שניות ואחרי 6 שניות. אם השרת שולח `Retry-After` בשניות, היא מחכה לפיו (עד 20 שניות).
שגיאות כמו 400/401/403/404 לא חוזרות על עצמן. ל־Gemini יש גם מרווח של 4 שניות לפחות בין בקשות
(`MIN_REQUEST_INTERVAL` ב־`config.py`). ב־Groq ההמתנה היא לפי מספר הטוקנים (`TOKENS_PER_MINUTE`), כי המסלול החינמי מרשה 8,000 טוקנים בדקה. במסלול בתשלום אפשר להעלות את המספר. כל ניסיון חוזר נרשם ב־trace (מספר הניסיון והסטטוס בלבד).

## שחזור ה־traces (Reproduce the traces)

‏`--trace-out <path>` כותב את ה־trace של ריצת `review` לקובץ JSON: ה־`run_id`, סוג המודל, ושורה לכל צעד
(הפעולה, הכלי, הארגומנטים, כל ניסיון, ה־`decision`, ‏`latency_ms` וסיכום קצר של התוצאה), לכל סוף ריצה של סוכן
(הסטטוס) ולסוף הריצה (סטטוס הדוח). בכל שורה יש `run_id`. אין בקובץ מפתחות, ואין נתיבים מחוץ לפרויקט.

‏`--simulate-transient <tool>:<n>` הוא **MOCK לדמו בלבד**: הכלי נכשל בשגיאה זמנית (`timeout`) ב־`n` הניסיונות
הראשונים שלו, ואז הכלי האמיתי רץ (`tools/mocks.py`). הסוכנים לא יודעים על זה, והקריאה עוברת את כל הבדיקות הרגילות.

שלוש הפקודות שיצרו את הקבצים המדומים ב־`docs/traces/`:

```
# Windows
.venv\Scripts\python.exe main.py review samples/login.py --model scripted --trace-out docs/traces/normal_run.json
.venv\Scripts\python.exe main.py review samples/login.py --model scripted --simulate-transient run_bandit:1 --trace-out docs/traces/transient_failure_run.json
.venv\Scripts\python.exe main.py review samples/login.py --team single --model scripted --trace-out docs/traces/single_agent_run.json

# macOS / Linux
.venv/bin/python main.py review samples/login.py --model scripted --trace-out docs/traces/normal_run.json
.venv/bin/python main.py review samples/login.py --model scripted --simulate-transient run_bandit:1 --trace-out docs/traces/transient_failure_run.json
.venv/bin/python main.py review samples/login.py --team single --model scripted --trace-out docs/traces/single_agent_run.json
```

ב־`transient_failure_run.json` רואים שב־`run_bandit` ניסיון 1 נכשל ב־`timeout`, ניסיון 2 הצליח, והריצה ממשיכה עד הסוף.
הניסיון שנכשל עלה צעד, ולכן הצעד הבא של ה־pen_tester הוא 4 ולא 3. קוד היציאה הוא 1, כי יש ממצאים אמיתיים.

הזמנים, ה־`run_id` וה־`copy_id` משתנים בכל ריצה. הטסט `tests/test_traces.py` מריץ את שלוש הפקודות מחדש
ומשווה את המבנה (סטטוסים, כלים וניסיונות) לקבצים השמורים, כך שהם לא יכולים להתרחק מהקוד.

קובץ נוסף, `docs/traces/normal_run_llm.json`, הוא **ריצה של מודל אמיתי** (צריך מפתחות ב־`.env`). הכותרת שלו אומרת את זה,
ואין לו טסט, כי מודל אמיתי יכול לקחת צעדים אחרים בכל ריצה. בריצה השמורה כל שלושת הסוכנים עבדו, והדוח `complete`:

```
# Windows
.venv\Scripts\python.exe main.py review samples/login.py --model llm --trace-out docs/traces/normal_run_llm.json

# macOS / Linux
.venv/bin/python main.py review samples/login.py --model llm --trace-out docs/traces/normal_run_llm.json
```

## השוואת הקשר: full מול reduced

‏`--context full|reduced` קובע כמה הקשר pen_tester עם מודל אמיתי מקבל (ברירת מחדל: `full`):
- ‏`full`: כל הצעדים הקודמים וכל הקובץ;
- ‏`reduced`: רק הצעד האחרון, ו־±5 שורות סביב כל ממצא.

הניסוי שואל אם הממצא בשורה 24 של `samples/context_far.py` אמיתי. הוא שומר כמה הודעות ותווים נשלחו, את ה־verdict, אם הוא נכון,
ואילו שורות המודל לא ראה. ‏`--model llm` כותב ל־`docs/context_comparison.json`, ו־`--model scripted` (בלי מפתח, רק גדלים) ל־`docs/context_comparison_scripted.json`:

```
# Windows
.venv\Scripts\python.exe experiments/context_compare.py --model llm --runs 3
.venv\Scripts\python.exe experiments/context_compare.py --model scripted

# macOS / Linux
.venv/bin/python experiments/context_compare.py --model llm --runs 3
.venv/bin/python experiments/context_compare.py --model scripted
```

התוצאות של הריצה האמיתית מופיעות ב־`docs/ARCHITECTURE.md`, סעיף 1ד.

## הערכה (`eval/run_eval.py`)

מריץ את `review` על 13 המקרים של `eval/cases.json`, לצוות ולסוכן היחיד, ומשווה כל תוצאה לתוצאה הצפויה.
לכל צוות נכתב קובץ `eval/results-<model>-<team>-<תאריך>-<שעה>.json`, ובסוף מודפסת טבלה קצרה.
התוצאות של הריצות השמורות, ומה הן מראות: [docs/EVALUATION.md](docs/EVALUATION.md).

```
# Windows
.venv\Scripts\python.exe eval/run_eval.py --model scripted
.venv\Scripts\python.exe eval/run_eval.py --model llm --team team
.venv\Scripts\python.exe eval/run_eval.py --model llm --team single --max-solo-requests 55

# macOS / Linux
.venv/bin/python eval/run_eval.py --model scripted
.venv/bin/python eval/run_eval.py --model llm --team team
.venv/bin/python eval/run_eval.py --model llm --team single --max-solo-requests 55
```

- ‏`--model scripted` לא צריך מפתח ולא שולח בקשות. הוא בודק את ה־pipeline, לא את שיקול הדעת של מודל. שני מקרים (`context_far.py` ו־`shell_near_constant.py`) צפויים להיכשל בו.
- ‏`--model llm` שולח בקשות אמיתיות. ריצה אחת של הצוות צפויה לשלוח כ־39 בקשות ל־OpenRouter, ולכן מריצים את הצוות פעם אחת ביום (UTC). הסוכן היחיד עובד עם Groq, וריצה אחת שלו לא נכנסת ביום אחד במסלול החינמי.
- **עם מודל אמיתי מריצים את הצוות ואת הסוכן היחיד בשתי פקודות נפרדות, ולא יחד.** ‏`--team both` צפוי לשלוח כ־156 בקשות ל־Groq, והמכסה החינמית היא 100 ביום.
- **הסוכן היחיד על פני כמה ימים:** מריצים עם `--team single --max-solo-requests 55`, ובכל יום נוסף מוסיפים `--resume` ואת קובץ התוצאות. מקרים שהסתיימו לא רצים שוב, גם אם נכשלו:

  ```
  .venv\Scripts\python.exe eval/run_eval.py --model llm --team single --max-solo-requests 55
  .venv\Scripts\python.exe eval/run_eval.py --model llm --team single --max-solo-requests 55 --resume eval/results-llm-single-<תאריך>-<שעה>.json
  ```

- אם כבר שלחתם היום בקשות ל־OpenRouter, הורידו אותן מ־`--max-requests` (ברירת מחדל 45). כשהתקרה או המכסה נגמרות, הקובץ נשאר `INCOMPLETE` ואין לו מדד הצלחה.
- **מדד ההצלחה:** לפחות 90% מהמקרים (12 מתוך 13) בכל ריצה של מודל אמיתי, וכל ריצה לבד.
- ‏`--rag` מריץ את כל המקרים עם פתקים, וכותב קובץ בשם אחר (`results-<model>-rag-<team>-...`). אי אפשר להמשיך עם `--resume` ריצה שהתחילה בלי `--rag`, וגם לא להפך.

## הרצת הטסטים

פקודה אחת, בלי מפתח, בלי רשת ובלי עלות (המודלים בטסטים מדומים):

```
# Windows
.venv\Scripts\python.exe -m pytest -q

# macOS / Linux
.venv/bin/python -m pytest -q

# Colab (the same Python that %pip installed into)
import sys
!{sys.executable} -m pytest -q
```

ב־GitHub, ‏`.github/workflows/tests.yml` מריץ את אותה פקודה על Linux עם Python 3.12 ו־3.13, בכל push ובכל PR, בלי מפתחות (התג "tests" למעלה).
מה הטסטים בודקים ומה לא: [docs/TEST_REPORT.md](docs/TEST_REPORT.md).

הממצאים הצפויים לכל קובץ דוגמה מופיעים ב־`samples/EXPECTED.md`.
