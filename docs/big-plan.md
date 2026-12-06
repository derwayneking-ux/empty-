# The big plan: the Caribbean's own assistant

Atlas does not try to be smarter than the big cloud assistants. It builds where they cannot follow: an assistant owned
by the person, working on a bad connection, understanding how people in the Caribbean talk, and knowing local life.
This page tracks Atlas against that plan, honestly: done means working and tested.

## The four pillars, and where Atlas is

| Pillar | Where Atlas is now | Next |
|---|---|---|
| 1. Understands Caribbean speech | Speech input uses the browser's recogniser (online, trained mostly on US and UK English); it now waits for a real pause instead of cutting you off; push to talk (Ctrl+Space); a spoken yes or no answers a waiting permission. Offline speech-to-text with the recogniser built into Windows (checked in CI: every word heard, no internet). | A consented recording set of Trini and wider Caribbean English, then a fine-tuned offline Whisper model. Needs people and consent forms, not code first. |
| 2. Owns nothing of yours, works offline | Runs on your computer; your data stays in its own folder; a free local brain (Ollama) with offline Windows voices; backup brains when one is down; a backup a day; export to move computers; Stop everything. An offline knowledge library (whole encyclopedia articles kept on the computer); lookups reused for 10 minutes and a copy kept for when the internet is down; memory by meaning with a local embedding model; private notes that never leave for an online brain; audiobooks made with the offline Windows voices; instant commands that need no AI. | Offline speech recognition for Caribbean English (Whisper on the computer). |
| 3. Knows local life | TT, Jamaican, EC, Bajan, Guyanese, Bahamian, Belize and Cayman dollars by name; holidays for T&T and the islands; weather for any Caribbean place, with backup sources; spending in TTD by default; CXC and CAPE study cards; business research templates (competitors, SWOT, market, pricing, suppliers, customers) for small businesses. | Local services and forms, carnival-season planning, local business directories. |
| 4. A creative studio around your own stories | Documents, slides and research reports; workflows and triggers; a story bible for each of your worlds with a timeline and a continuity checker; an honest critic; writing in your own measured style; social media drafts that fit each platform; launch kits; covers and thumbnails made on the computer; audiobooks with one file per chapter and scripts read by a cast of voices; meeting and lecture notes from captions; an ebook builder (EPUB with chapters, contents and a cover); a writing room. | Collaboration with an editor or co-writer. |

## The rules Atlas keeps from the plan

- Trust before autonomy: every sensitive action asks; the activity log records everything; Stop everything halts it all.
- Free and local first: no paid service without your OK; every outside source in Atlas is free, keyless and checked
  live (see the API survey).
- Do not race the giants on general intelligence or on the number of integrations.

## Phases

- Months 0 to 3, prove it works: run Atlas daily on your laptop; the offline brain, the panic button (Stop everything)
  and the memory screen are done; start the consented speech recordings.
- Months 3 to 12, make it local and noticed: fine-tune speech on Caribbean English and publish the accuracy gain;
  local-life skills and a CXC/CAPE study helper; a free student version.
- Years 1 to 3, the business: small-business tiers (bookings, invoices, replies), regional hosting, licences for
  schools and government, and your creative work alongside.
