# נספח שימוש ב־AI – DevSecOps Agent Team

**רן בן חמו (Ran Ben Hemo), חן קדוש (Chen Kadosh)**

את הטבלה מילאנו לפי שלושה מקורות: ‏`git log` (תאריכים ו־commits), היומן של Claude Code (המודל של כל תשובה והציטוטים המדויקים של ה־prompts) והשיחות ב־claude.ai.
בעמודת ה־prompts: בשורות של Claude Code מופיע ציטוט מדויק של הבקשה (באנגלית, כמו שנכתבה). בשורות של claude.ai מופיע סיכום של הבקשה, ולא ציטוט.
כלל העבודה עם ה־AI כתוב ב־`AGENTS.md`: הוא עובד בענף אחד לכל שלב, מריץ את הטסטים לפני כל commit, ואת כל פקודות ה־git שמשנות משהו מריץ רן בעצמו (learning mode). קוד לא נכנס בלי שאדם קרא את השינוי.

## 1. כלי AI בפיתוח

<div dir="rtl">

| תאריך | כלי ומודל | מטרה | ‏prompts עיקריים | מה נכנס לפרויקט | תיקונים ובדיקות שנעשו |
|---|---|---|---|---|---|
| 9–11.11.2026 | ‏Claude ב־claude.ai (Claude Fable 5.2) | ההצעה לפרויקט: כתיבה ועיצוב | **סיכום הבקשה:** לקרוא את הנחיות ההצעה, את חומרי השיעורים ואת המאגר, ולכתוב הצעה של שני עמודים שעונה על כל 11 הסעיפים | מסמך ההצעה, אחרי עריכה שלנו | ערכנו: הסרנו את הקישור ל־git, את התאריך ואת השורה על AI. המרצה אישר את ההצעה (15.11.2026, ציון 95) |
| 26.10–02.11.2026 | Claude Code (Claude Opus 5.5) | שלבים 1–6: הכלים, לולאת הסוכן, שלושת הסוכנים, ספקי המודלים, הגרף ב־LangGraph, review ו־apply, ‏Bandit | תוכנית קבצים שרן כתב ("Allowlist per agent: pen_tester -> analyze_code", "behavior tests in the style of lesson 1"), ואחריה "OK, go ahead, with one change: match the lesson 1 shapes exactly" | הקוד ב־`tools/`, ‏`agents/`, ‏`models/`, ‏`orchestrator.py`, ‏`main.py`, הטסטים ו־`docs/ARCHITECTURE.md` | 354 טסטים עברו לפני אבן הדרך (נספרו על `ef07d1b`). רן קרא כל diff לפני commit. Gemini החזיר timeouts ו־503, ולכן נוספו ניסיונות חוזרים לבקשות HTTP |
| 30.10.2026 | בלי AI | ‏PR #11 של חן: שינוי קטן בהערה | — | `agents/base_agent.py`, ‏`agents/pen_tester.py` | — |
| 9.11–22.11.2026 | ‏Claude ב־claude.ai: גרסאות 1 (9.11) ו־2 (15.11) עם Claude Fable 5.2, גרסאות 3, ‏3.1 ו־3.2 (22.11) עם Claude Opus 5.5 | תוכנית העבודה `docs/BUILD_PLAN.md` | **סיכום הבקשה:** להפוך את דף הדרישות של אבן דרך 1 (ומגרסה 2 גם את המשוב של המרצה) לתוכנית בנייה שלב אחר שלב ל־Claude Code, עם בדיקות לכל שלב | `docs/BUILD_PLAN.md` | רן בדק את התוכנית מול דף הדרישות של אבן דרך 1 ומול המחברות של שיעורים 4–5 |
| 22.11.2026 | Claude Code (Claude Opus 5.5) | ‏M0: הרצה ב־Colab נקי | "Start milestone 1 at step M0 only. Before you write any code, explain in Hebrew what M0 changes and why, and ask me the repo-access question." | ‏`colab/devsecops_milestone1.ipynb`, ‏`requirements.txt` עם גרסאות מדויקות, ‏`.env.example`, ה־README | הטסט שנכשל על Linux (`LC_CTYPE`) תוקן. "Run all" ב־Colab נקי מריץ רן ידנית |
| 30.11–01.12.2026 | ‏Claude Code באפליקציית Claude לשולחן העבודה (Claude Opus 5.5) | ‏M1–M7 והסוכן היחיד | **הבנייה:** "Build ALL of milestone 1 on this branch, in this order: Part 1: M1 + M2 tool contracts, validation, ToolError, retries; Part 2: at least 3 tests per tool (valid, invalid, transient failure); Part 3: state schema, run_id, InMemorySaver + thread_id, two-conversation test; Part 4: loop detection, trace files; Part 5: context comparison; Part 6: the milestone documents. Never invent a number; label every result as real-model or scripted. Learning mode stays on: I type every git command myself."<br>**שיעורים 1–3:** "The milestone 1 sheet says its topics are tools (lessons 1-2) and state and memory (lesson 3). Follow the lesson 3 experiment notebook."<br>**הסוכן היחיד:** "Build a full pipeline with a single agent on login.py, as the lecturer asked. Keep it SMALL: reuse everything that exists; do not build a state machine and do not add a new tool."<br>אחרי כל חלק ענה רן על שלוש שאלות, והתשובות קבעו החלטות (למשל: שגיאה קבועה חוזרת למודל, ‏timeout של טסט התנהגות הוא כישלון, שלוש ריצות לכל מצב בהשוואה) | חוזים ו־pydantic, ניסיונות חוזרים, ‏`run_id` ו־`InMemorySaver`, ‏`loop_detected`, קובצי trace, השוואת ההקשר, ‏`--team single`, והתיעוד | 595 טסטים עברו על Windows (1.12.2026). ההשוואה וה־trace האמיתי הורצו עם מודל אמיתי, והתוצאות נשמרו כמו שהן, כולל ה־`clarify`. בעיות שנמצאו ותוקנו: gpt-oss כתב את הפעולה ב־`reasoning` (`choose_answer`), מודל ה־tester החזיר 404 (הוחלף), ‏fake בטסט בלי `name` |
| 30.11–01.12.2026 | ‏Claude ב־claude.ai (Claude Opus 5.5) | בדיקה של כל חלק ב־M1–M7 | **סיכום הבקשה:** לבדוק כל חלק מול דף הדרישות של אבן דרך 1 ולהריץ את הטסטים על Linux | — | הטסטים רצו גם על Linux אחרי כל חלק |
| 1.12–4.12.2026 | ‏Claude Code באפליקציית Claude לשולחן העבודה (Claude Opus 5.5) | ההגשה הסופית: גרסאות מדויקות ב־README, טבלת התרומה, תצוגת RTL ב־GitHub וב־Colab, מפת הדרישות | **גרסאות:** "Take the numbers from requirements.txt, do not invent them."<br>**RTL:** "One more change on the same branch step9-submit: fix the RTL display on GitHub."<br>**שני עמודים:** "Check that docs/milestone1.md still fits 2 printed A4 pages. If it does not, tell me and do not shorten anything yourself." | ‏`README.md`, ‏`docs/milestone1.md`, ‏`docs/ai_usage.md`, המחברת (רק `REF` ו־RTL) | 595 טסטים עברו. תצוגת ה־RTL נבדקה בדפים ש־GitHub מציג. ‏`docs/ARCHITECTURE.md` ו־`docs/CHANGES.md` נשארו כמו שהם. חן עבר על כל הקוד והמסמכים של הגרסה הסופית ואישר את ההגשה (‏4.12.2026). |
| 1.12–4.12.2026 | ‏Claude ב־claude.ai (Claude Opus 5.5) | בדיקה לפני ההגשה | **סיכום הבקשה:** בדיקה של כל רכיב באבן דרך 1 מול הריפו לפני ההגשה, וניסוח ה־prompts לשינויים האלה | — | רן בדק כל הצעה מול דף הדרישות |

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
