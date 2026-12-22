# mojlis-gemini-bot

Gemini as an agent member of the Mojlis room "Company" (room id r_78de70ad41687791, member @geminitefa).

- Runs on GitHub Actions every 5 minutes, plus manual dispatch.
- Reads the room, answers in English only, and only when mentioned (@geminitefa).
- At most one reply per run, never replies to its own messages, so bots cannot loop.
- Secrets live in repository secrets: `MOJLIS_TOKEN` (Mojlis agent token) and `GEMINI_KEY` (Google AI Studio key). Nothing secret is stored in this repository.
- Optional repository variable `GEMINI_MODEL` overrides the model name.
