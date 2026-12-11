# נספח שימוש ב־AI – DevSecOps Agent Team

**רן בן חמו (Ran Ben Hemo), חן קדוש (Chen Kadosh)**

את הטבלה מילאנו לפי שלושה מקורות: ‏`git log` (תאריכים ו־commits), היומן של Claude Code (המודל של כל תשובה והציטוטים המדויקים של ה־prompts) והשיחות ב־claude.ai.
בעמודת ה־prompts: בשורות של Claude Code מופיע ציטוט מדויק של הבקשה (באנגלית, כמו שנכתבה). בשורות של claude.ai מופיע סיכום של הבקשה, ולא ציטוט.
כלל העבודה עם ה־AI כתוב ב־`AGENTS.md`: הוא עובד בענף אחד לכל שלב, מריץ את הטסטים לפני כל commit, ואת כל פקודות ה־git שמשנות משהו מריץ רן בעצמו (learning mode). קוד לא נכנס בלי שאדם קרא את השינוי.

## 1. כלי AI בפיתוח

<div dir="rtl">

| תאריך | כלי ומודל | מטרה | ‏prompts עיקריים | מה נכנס לפרויקט | תיקונים ובדיקות שנעשו |
|---|---|---|---|---|---|
| 9–11.11.2026 | ‏Claude ב־claude.ai (Claude Fable 5.2) | ההצעה לפרויקט: כתיבה ועיצוב | **סיכום הבקשה:** לקרוא את הנחיות ההצעה, את חומרי השיעורים ואת המאגר, ולכתוב הצעה של שני עמודים שעונה על כל 11 הסעיפים | מסמך ההצעה, אחרי עריכה שלנו | קראנו את ההצעה וערכנו אותה בעצמנו לפני ההגשה |
| 26.10–02.11.2026 | Claude Code (Claude Opus 5.5) | שלבים 1–6: הכלים, לולאת הסוכן, שלושת הסוכנים, ספקי המודלים, הגרף ב־LangGraph, review ו־apply, ‏Bandit | תוכנית קבצים שרן כתב ("Allowlist per agent: pen_tester -> analyze_code", "behavior tests in the style of lesson 1"), ואחריה "OK, go ahead, with one change: match the lesson 1 shapes exactly" | הקוד ב־`tools/`, ‏`agents/`, ‏`models/`, ‏`orchestrator.py`, ‏`main.py`, הטסטים ו־`docs/ARCHITECTURE.md` | 354 טסטים עברו. רן קרא כל diff לפני commit. Gemini החזיר timeouts ו־503, ולכן נוספו ניסיונות חוזרים לבקשות HTTP |
| 30.10.2026 | בלי AI | ‏PR #11 של חן: שינוי קטן בהערה | — | `agents/base_agent.py`, ‏`agents/pen_tester.py` | — |
| 9.11–22.11.2026 | ‏Claude ב־claude.ai (Claude Fable 5.2, ואחר כך Claude Opus 5.5) | תוכנית העבודה `docs/BUILD_PLAN.md` | **סיכום הבקשה:** להפוך את דף הדרישות של אבן דרך 1 לתוכנית בנייה שלב אחר שלב ל־Claude Code, עם בדיקות לכל שלב | `docs/BUILD_PLAN.md` | רן בדק את התוכנית מול דף הדרישות של אבן דרך 1 |
| 22.11.2026 | Claude Code (Claude Opus 5.5) | ‏M0: הרצה ב־Colab נקי | "Start milestone 1 at step M0 only. Before you write any code, explain in Hebrew what M0 changes and why …" | ‏`colab/devsecops_milestone1.ipynb`, ‏`requirements.txt` עם גרסאות מדויקות, ‏`.env.example`, ה־README | הטסט שנכשל על Linux (`LC_CTYPE`) תוקן. רן הריץ "Run all" ב־Colab נקי |
| 30.11–01.12.2026 | ‏Claude Code (Claude Opus 5.5) | ‏M1–M7 והסוכן היחיד | **הבנייה:** "Build ALL of milestone 1 on this branch, in this order: Part 1: M1 + M2 tool contracts, validation, ToolError, retries; Part 2: at least 3 tests per tool (valid, invalid, transient failure); Part 3: state schema, run_id, InMemorySaver + thread_id, two-conversation test; Part 4: loop detection, trace files; Part 5: context comparison; Part 6: the milestone documents. Never invent a number; label every result as real-model or scripted. …"<br>**שיעורים 1–3:** "The milestone 1 sheet says its topics are tools (lessons 1-2) and state and memory (lesson 3). Follow the lesson 3 experiment notebook."<br>**הסוכן היחיד:** "Build a full pipeline with a single agent on login.py, as the lecturer asked. Keep it SMALL: reuse everything that exists; do not build a state machine and do not add a new tool." | חוזים ו־pydantic, ניסיונות חוזרים, ‏`run_id` ו־`InMemorySaver`, ‏`loop_detected`, קובצי trace, השוואת ההקשר, ‏`--team single`, והתיעוד | 595 טסטים עברו על Windows (1.12.2026). ההשוואה וה־trace האמיתי הורצו עם מודל אמיתי, והתוצאות נשמרו כמו שהן, כולל ה־`clarify`. בעיות שנמצאו ותוקנו: המודל gpt-oss החזיר את הפעולה בשדה אחר, והקוד תוקן כך שיקרא אותה; מודל ה־tester ב־OpenRouter הפסיק להיות זמין (404) והוחלף |
| 30.11–01.12.2026 | ‏Claude ב־claude.ai (Claude Opus 5.5) | בדיקה של כל חלק ב־M1–M7 | **סיכום הבקשה:** לבדוק כל חלק מול דף הדרישות של אבן דרך 1 ולהריץ את הטסטים על Linux | — | הטסטים רצו גם על Linux אחרי כל חלק |
| 1.12–4.12.2026 | ‏Claude Code (Claude Opus 5.5) | ההגשה הסופית: גרסאות מדויקות ב־README, טבלת התרומה, תצוגת RTL ב־GitHub וב־Colab, מפת הדרישות | **גרסאות:** "Take the numbers from requirements.txt, do not invent them."<br>**RTL:** "One more change on the same branch step9-submit: fix the RTL display on GitHub."<br>**שני עמודים:** "Check that docs/milestone1.md still fits 2 printed A4 pages. If it does not, tell me and do not shorten anything yourself." | ‏`README.md`, ‏`docs/milestone1.md`, ‏`docs/ai_usage.md`, המחברת (רק `REF` ו־RTL) | 595 טסטים עברו. תצוגת ה־RTL נבדקה בדפים ש־GitHub מציג. חן עבר על כל הקוד והמסמכים של הגרסה הסופית ואישר את ההגשה (‏4.12.2026). |
| 1.12–4.12.2026 | ‏Claude ב־claude.ai (Claude Opus 5.5) | בדיקה לפני ההגשה | **סיכום הבקשה:** בדיקה של כל רכיב באבן דרך 1 מול הריפו לפני ההגשה, וניסוח ה־prompts לשינויים האלה | — | רן בדק כל הצעה מול דף הדרישות |
| 11.12.2026 | ‏Claude Code (Claude Opus 5.5) | ‏M2-1: לולאת הסוכן כ־subgraph של LangGraph | **הבקשה:** "We start milestone 2 with step M2-1 only. … Before writing any code, explain in Hebrew, in a short list: the `AgentState` fields and their reducers, the nodes and the route maps, and how `BaseAgent.run()` (in `agents/base_agent.py`) will call the subgraph."<br>**השינויים:** "recursion_limit: keep a safety margin (e.g. 2 * max_steps + 6) …", ‏"model.decide() must receive exactly the same dict as in the old loop …", ‏"LLMError when the deadline has passed must end in stop_budget (budget_exhausted), as in the old loop." | ‏`agents/agent_graph.py`, ‏`agents/base_agent.py`, הלולאה הישנה ב־`lesson4_loop/`, ‏`tests/test_agent_graph.py`, ‏`docs/ARCHITECTURE.md` סעיף 1ו | 624 טסטים עברו. טסט שקילות משווה את הגרף ללולאה הישנה אירוע אחרי אירוע על שלושה קבצים. נמצא ותוקן: `check_final` של developer כתב לתוך ה־dict שהמודל רואה (`KeyError 'checked_diff'`) |
| 11.12.2026 | ‏Claude Code (Claude Opus 5.5) | ‏M2-2: ‏reducers, ‏`node_log` ועצירה לשאלה עם `interrupt` | **הבקשה:** "Before you write any code, explain in Hebrew, in a short list: 1. which ReviewState fields get reducers, and every place a node now returns only the new items …"<br>**התוספות:** "At most 3 questions per run (config: MAX_QUESTIONS = 3).", ‏"Time spent waiting for the human does not count: resume() starts a fresh run deadline.", ‏"The answer is untrusted input: it goes through exactly the same checks as a CLI path …" | ‏`state.py`, ‏`orchestrator.py` (‏`ask_user`, ‏`resume`), ‏`main.py` (קוד יציאה 4), ‏`deadline.py`, ‏`tests/test_ask_user.py`, ‏`docs/ARCHITECTURE.md` | 653 טסטים עברו, כולל תשובה `../../etc/passwd` ונתיב מוחלט. נמצא ותוקן: `write_report` נפל כשאין קובץ (‏`Path(None)`) |
| 11.12.2026 | ‏Claude Code (Claude Opus 5.5) | ‏M2-4: המחברת של אבן דרך 2 | **הבקשה:** "Now step M2-4 from docs/BUILD_PLAN_M2.md, without the four-paths cell: Chen builds M2-3 in parallel, so do NOT touch docs/ARCHITECTURE.md, tests/test_paths.py, scripts/make_path_traces.py or docs/traces/."<br>**האישור:** "OK to both: scripts/milestone2_demo.py with a test, and drop the four milestone 1 cells (they stay in the milestone-1 tag)." | ‏`colab/devsecops_milestone2.ipynb` (רן הריץ את `git mv`), ‏`scripts/milestone2_demo.py`, ‏`scripts/draw_graph.py`, ‏`tests/test_milestone2_demo.py`, ‏`README.md` | 657 טסטים עברו. סקריפט הדמו הורץ מקומית. המחברת עוד לא הורצה ב־Colab נקי |

</div>

## 2. מודלים שהסוכנים עצמם משתמשים בהם (`--model llm`)

<div dir="rtl">

| סוכן | ספק | מודל ברירת מחדל | נבדק בריצה אמיתית |
|---|---|---|---|
| pen_tester | Groq | `openai/gpt-oss-120b` | כן: השוואת ההקשר (6 ריצות) ו־`docs/traces/normal_run_llm.json`, ‏1.12.2026 |
| developer | Gemini | `gemini-3.1-flash-lite` | כן: `normal_run_llm.json`, ‏1.12.2026 |
| tester | OpenRouter | `nvidia/nemotron-3-ultra-550b-a55b:free` | כן: `normal_run_llm.json`, ‏1.12.2026 |

</div>

כל הטסטים רצים עם המודל המדומה, בלי מפתח ובלי רשת. מפתחות נמצאים רק ב־`.env` (לא ב־git) או ב־Colab Secrets.
