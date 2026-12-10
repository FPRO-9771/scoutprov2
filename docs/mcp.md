# ScoutPro in Claude and ChatGPT (MCP)

Mentors, students and parents can add ScoutPro to Claude or ChatGPT as a connector and ask
about, or add to, the scouting data. The connector address is `https://scout.fpro.team/mcp`.

The instructions to send people are the `/connect` page (`templates/connect.html`), which needs
no sign-in. Its Claude button opens Claude's "Add custom connector" box with the name and address
filled in; ChatGPT has no such link, so its button opens the plugins page and the address is there
to copy. OpenAI offers custom MCP servers on Business, Enterprise and Edu accounts, on the web only.

The steps on that page were taken from Anthropic's and OpenAI's help pages on 2026-12-08 and
will go out of date as their apps change:

- Claude: <https://claude.com/docs/connectors/building/directory-vs-custom> (the link that fills
  in the form) and <https://support.claude.com/en/articles/11175166> (plans and menu names)
- ChatGPT: <https://developers.openai.com/api/docs/guides/custom-mcp-server> (steps) and
  <https://developers.openai.com/plugins/build/auth> (what its sign-in needs from us)

## Who can connect

A user whose `email` column holds their Google account's address, in lower case. `/connect`
tells people to send a lead mentor their ScoutPro name and that address.

A lead mentor adds it by asking their own AI ("let Jason connect, his address is ..."), which
uses `set_user_email`; `list_users` shows who has a name and who can connect. Lead mentors are
the addresses in the `LEAD_MENTOR_EMAILS` setting, comma-separated. Only their AI is offered
these two tools, and nobody can change their own address, so a lead mentor can't lock
themselves out.

The first lead mentor's own address has to be set in the database by hand
(`docs/deploy.md` has where it is kept), as does any address when no lead mentor is connected:

```sql
UPDATE users SET email = 'someone@example.com' WHERE username = 'Someone';
```

Clearing the email ends that person's access at once. What they save from Claude is saved
under their scout name.

## What Claude can do

| Tool | Does |
|---|---|
| `list_events` | Events, with the ids the other tools take |
| `get_event` | An event's teams and matches, and how much is scouted |
| `get_scouting_fields` | The questions on the pit and match forms |
| `get_team` | One team: rank here and at its other events this season, pit report, stats, every match report |
| `get_event_stats` | Stats side by side for every team, or the `team_numbers` given, and what puts a team in the event's top quarter |
| `get_pit_reports` | Pit reports as one table: every team at an event, or the `team_numbers` given |
| `get_event_rankings` | Every team's rank; `with_history` adds each team's other events this season |
| `get_field_strength` | Every team's season from official results: rank, record, averages and OPR at each event played |
| `get_next_match` | A team's next unplayed match: when, which alliance, partners, opponents |
| `get_match` | Match prep: both alliances with each team's rank, pit report and stats, and alliance totals |
| `get_scouting_priorities` | Teams still to play with or against, those short of 2 scouted matches first, and when they can be watched; then the rest of the event still short of 2 |
| `save_pit_report` | Changes the given answers on a team's shared pit report |
| `save_match_report` | Creates or updates the mentor's own report on a robot in a match |
| `list_users` | Lead mentors only: every ScoutPro name, and the address of those who can connect |
| `set_user_email` | Lead mentors only: gives a ScoutPro name the Google address that lets them connect; `""` takes it away |

"Our team" is the home team of the event's league unless `team_number` says otherwise: Claude has
no session to take it from. The schedule tools bring the event's matches up to date first, as the
home page does. Rank, other events and match times come from the league's data provider through
its cache, so the first question about an event waits on the provider and later ones don't.
Videos are left out.

Answers are compact JSON and leave out anything empty (no problems, no notes, not unreliable).
The answers that cover every team (`get_event_stats`, `get_pit_reports`, `get_event_rankings`, `get_field_strength`) are tables:
`columns` once, then one list of values per team in `rows`.

`get_field_strength` is `StrengthService` (`web/services/strength_service.py`) put into a table. The
service is not Claude's alone: it returns plain rows for pages to use as well. Record and averages
come from the league's own rankings; OPR comes from whichever source has it (FTCScout for FTC,
none yet for FRC).

Saved answers go through the same field definitions as the forms (`web/mcp/answers.py`).
A new tool is one decorated function in `web/mcp/tools.py`.

## How signing in works

ScoutPro is its own small OAuth server (`web/routes/oauth.py`, `web/services/oauth_service.py`)
and asks Google who the person is:

1. Claude calls `/mcp`, gets a 401, and reads `/.well-known/oauth-protected-resource` and
   `/.well-known/oauth-authorization-server`.
2. Claude registers itself at `/oauth/register` and opens `/oauth/authorize`.
3. ScoutPro sends the mentor to Google, and Google sends them back to `/oauth/google/callback`.
4. If their email belongs to a user, Claude gets a code and swaps it at `/oauth/token` for
   an access token (1 hour) and a refresh token (30 days).

Nothing is stored: client ids, codes and tokens are values signed with `SECRET_KEY`, so
changing `SECRET_KEY` signs everyone out. Only `claude.ai`, `claude.com`, `chatgpt.com` and
programs on the mentor's own computer (Claude Code) can be sent a code. The code goes back with
`iss` (RFC 9207), which ChatGPT needs to use its one fixed redirect address. Signing in from
ChatGPT is built from OpenAI's documentation and has not been tried with a real ChatGPT account.

## Setting up

In the Google Cloud console (project `fpro-web`): an OAuth consent screen, then an OAuth
client of type "Web application" with these redirect addresses:

- `https://scout.fpro.team/oauth/google/callback`
- `http://localhost:5001/oauth/google/callback` (macOS keeps port 5000 for AirPlay, so run dev
  with `flask run --debug --port 5001`)

Its id and secret go in `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` (`.env` in dev,
environment variables on the service). Without them the rest of the site is unaffected.
