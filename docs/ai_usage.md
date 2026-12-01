# נספח שימוש ב־AI – DevSecOps Agent Team

**רן בן חמו (Ran Ben Hemo), חן קדוש (Chen Kadosh)**

הטבלה נבנתה מ־`git log` ומהיומן של Claude Code (שם נרשם המודל של כל תשובה). כל תא עם ⚠️ מחכה לאישור של שנינו.
כלל העבודה עם ה־AI כתוב ב־`AGENTS.md`: הוא עובד בענף אחד לכל שלב, מריץ את הטסטים לפני כל commit, ואת כל פקודות ה־git שמשנות משהו מריץ רן בעצמו (learning mode). קוד לא נכנס בלי שאדם קרא את השינוי.

## 1. כלי AI בפיתוח

| תאריך | כלי ומודל | מטרה | prompts עיקריים | מה נכנס לפרויקט | תיקונים ובדיקות שנעשו |
|---|---|---|---|---|---|
| ⚠️ לפני 15.11.2026 | ⚠️ לאשר | ההצעה לפרויקט | ⚠️ לאשר | ⚠️ לאשר | המרצה אישר את ההצעה (15.11.2026, ציון 95) |
| 26.10–02.11.2026 | Claude Code (Claude Opus 5.5) | שלבים 1–6: הכלים, לולאת הסוכן, שלושת הסוכנים, ספקי המודלים, הגרף ב־LangGraph, review ו־apply, ‏Bandit | תוכנית קבצים שרן כתב ("Allowlist per agent: pen_tester -> analyze_code", "behavior tests in the style of lesson 1"), ואחריה "OK, go ahead, with one change: match the lesson 1 shapes exactly" | הקוד ב־`tools/`, ‏`agents/`, ‏`models/`, ‏`orchestrator.py`, ‏`main.py`, הטסטים ו־`docs/ARCHITECTURE.md` | 354 טסטים עברו לפני אבן הדרך (נספרו על `ef07d1b`). רן קרא כל diff לפני commit. Gemini החזיר timeouts ו־503, ולכן נוספו ניסיונות חוזרים לבקשות HTTP |
| 30.10.2026 | ⚠️ לאשר אם היה שימוש ב־AI | PR #11 של חן: docstring ל־`run` ותיקון ייבואים | ⚠️ לאשר | `agents/base_agent.py`, ‏`agents/pen_tester.py` | ⚠️ לאשר |
| 15.11–22.11.2026 | ⚠️ לאשר: הכלי שבו נכתבו גרסאות התוכנית | תוכנית העבודה `docs/BUILD_PLAN.md` (גרסאות 2–3.2) ו־`AGENTS.md` | ⚠️ לאשר | `docs/BUILD_PLAN.md`, ‏`AGENTS.md` | רן בדק את התוכנית מול דף הדרישות של אבן דרך 1 ומול המחברות של שיעורים 4–5 |
| 22.11.2026 | Claude Code (Claude Opus 5.5) | M0: הרצה ב־Colab נקי | שלב M0 ב־`docs/BUILD_PLAN.md`, ושאלה לרן איך המרצה יקבל גישה למאגר | `colab/devsecops_milestone1.ipynb`, ‏`requirements.txt` עם גרסאות מדויקות, ‏`.env.example`, ה־README | הטסט שנכשל על Linux (`LC_CTYPE`) תוקן. "Run all" ב־Colab נקי מריץ רן ידנית |
| 30.11–01.12.2026 | Claude Code באפליקציית Claude לשולחן העבודה (Claude Opus 5.5) | M1–M7 והסוכן היחיד | "Do part N", לפי `docs/BUILD_PLAN.md`. אחרי כל חלק: שלוש שאלות לרן, ותשובות שקבעו החלטות (למשל: שגיאה קבועה חוזרת למודל, ‏timeout של טסט התנהגות הוא כישלון, שלוש ריצות לכל מצב בהשוואה) | חוזים ו־pydantic, ניסיונות חוזרים, ‏`run_id` ו־`InMemorySaver`, ‏`loop_detected`, קובצי trace, השוואת ההקשר, ‏`--team single`, והתיעוד | 595 טסטים עברו על Windows (1.12.2026). ההשוואה וה־trace האמיתי הורצו עם מודל אמיתי, והתוצאות נשמרו כמו שהן, כולל ה־`clarify`. בעיות שנמצאו ותוקנו: gpt-oss כתב את הפעולה ב־`reasoning` (`choose_answer`), מודל ה־tester החזיר 404 (הוחלף), ‏fake בטסט בלי `name` |

## 2. מודלים שהסוכנים עצמם משתמשים בהם (`--model llm`)

| סוכן | ספק | מודל ברירת מחדל | נבדק בריצה אמיתית |
|---|---|---|---|
| pen_tester | Groq | `openai/gpt-oss-120b` | כן: השוואת ההקשר (6 ריצות) ו־`docs/traces/normal_run_llm.json`, ‏1.12.2026 |
| developer | Gemini | `gemini-3.1-flash-lite` | כן: `normal_run_llm.json`, ‏1.12.2026 |
| tester | OpenRouter | `nvidia/nemotron-3-ultra-550b-a55b:free` | כן: `normal_run_llm.json`, ‏1.12.2026 |

כל הטסטים רצים עם המודל המדומה, בלי מפתח ובלי רשת. מפתחות נמצאים רק ב־`.env` (לא ב־git) או ב־Colab Secrets.
