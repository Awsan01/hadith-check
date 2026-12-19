# Open questions for scholarly review

Anything that needs a scholar's decision is recorded here. Until a qualified scholar
decides, the bot uses the **most conservative** behaviour listed for each question.
When a question is decided, record who decided, when, and the reasoning or reference.

| # | Question | Current (conservative) behaviour | Status |
|---|---|---|---|
| Q1 | Hadiths from Sahih al-Bukhari and Sahih Muslim have no per-hadith grade in the data. Should the bot show any grade label for them? | Show the collection name and number only. No grade label is shown or implied. | Open |
| Q2 | Grades in hadith-api are English transliterations (`Sahih`, `Hasan Sahih`, `Sahih Lighairihi`, `Daif`, `Mauquf Daif`, ...). May the interface show an Arabic/Turkish rendering of these terms (e.g. `Sahih` → صحيح / Sahih)? | Show the grade exactly as written in the source, next to the grader's name and the data source. No translation of grade terms. | Open |
| Q3 | Most Turkish and several English translations in hadith-api do not name their translator ("Unknown"). Is it acceptable to show them, credited to the source edition only? | Show the translation labelled as a published translation from the hadith-api edition (e.g. `tur-bukhari`), with "translator not stated in the source". | Open |
| Q4 | The bot links hadiths whose normalized Arabic matn is identical across collections (e.g. the same text in Bukhari and Muslim). Should a reply mention the other collections that contain the same text? | Do not merge or summarize. If shown, each collection is listed separately with its own number and its own grades. | Open |
| Q5 | The isnad/matn split is heuristic and used only for search. Should replies ever show the matn alone instead of the full text? | Always display the full original text (trimmed with "…" and a link when long); the split is never shown as a separate "matn". | Open |
| Q6 | When graders disagree (e.g. Al-Albani: Sahih; Zubair Ali Zai: Daif), is the display order significant? | Show every grading, in the order the source lists them, each with its grader. No summary verdict. | Open |
