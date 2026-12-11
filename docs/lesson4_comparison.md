# השוואה לשיעור 4: מלולאת while לגרף

**רן בן חמו, חן קדוש.** אבן דרך 2, רכיב 5.

‏`lesson4_loop/base_agent_loop.py` (לולאת `while`) מול `agents/agent_graph.py` (subgraph).

**מה השתנה:** כל ענף של ה־`while` הפך לצומת או לקשת מותנית עם מפת ניתוב, והרשימות של הצעדים מצטברות ב־reducers.

**מה נהיה פשוט יותר:** כל סטטוס מסתיים בצומת משלו, הגרף מצויר ישר מהקוד, ועצירה והמשך מגיעים מ־LangGraph (`interrupt` ו־checkpointer).

**מה נהיה קשה יותר:** `recursion_limit` צריך מרווח מעל `max_steps` (`2 * max_steps + 6`); גם הקלט ההתחלתי עובר דרך ה־reducer; צומת עם `interrupt` רץ שוב מהשורה הראשונה אחרי resume, ולכן אסור שיעשה משהו לפני השאלה; וה־subgraph מקומפל עם `checkpointer=False`, כדי שלא יירש את ה־checkpointer של הצוות.

**הגרף:** ה־Mermaid של ריצת הצוות בסעיף 1א, ושל לולאת הסוכן בסעיף 1ו, ב־[`ARCHITECTURE.md`](ARCHITECTURE.md). השקילות בין שתי הלולאות נבדקת ב־`tests/test_agent_graph.py`.
