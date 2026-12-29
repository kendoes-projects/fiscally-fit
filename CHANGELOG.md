# Changelog

## Unreleased

- **Growth & returns** (Investments page): money put in vs. what it's worth and how much is growth, for this month, this
  year, 1/3/5/10 years, everything or your own dates; by kind of investment (stocks, bonds, crypto, cash…, with mixed
  accounts split by percentage) and by kind of account; a money-weighted return % and per-year %; year by year; and a
  way to type in or import past years from old statements.
- **Use my own amount** (House spreadsheet): lock any one cell to the amount it shows, so bank syncs and imports
  for that bill and month stop changing it. The charges stay listed in the cell as "Not counted"; locked cells show a
  padlock, and House totals, shares and "still owes" follow the typed amount. Untick to count the bank charges again.
- **House numbers agree everywhere.** The dashboard, Settle up & bills (including the year table and averages), budgets,
  your share in Personal budgets, cash flow, statement and forecast now count the same charges as the Spreadsheet: by the
  month each bill is for, leaving out bank charges in cells set to "Use my own amount".
- **New purchases show up right away on House**: pending charges count as soon as the bank reports them, open pages refresh
  every minute and when you come back to them, and Plaid is checked every 3 hours instead of once a day.
- **Holdings** from Plaid's investments product and SimpleFIN: Growth & returns now splits each account by what the
  brokerage says it holds (anything it doesn't describe shows as Unknown) and lists the top holdings with their gains.
- **Saving rate** on Retirement: the share of income going into investments, against a goal (15% unless you change it).
- **Horizon** and **Citrus** themes, and a quieter glass look in every theme (lighter blur, no coloured glows).
- Fixes: a charge moved to House could come back on the Personal side (and count twice) after a CSV re-import, a bank
  sync, a switch to Plaid, Erase imported history or Start fresh; replaying an old sign-in cookie could reset the
  5-try PIN limit.
- Fixes: a bill whose payee the bank spells differently from month to month (rent, for one) is one monthly bill again, so
  the cash forecast expects it, and split charges aren't counted twice there (or in set-asides, the car page and card borrowing); a charge moved between Personal and House while
  pending now posts, changes or disappears along with the original; the month picked for a pending charge survives posting;
  Duplicates no longer flags cells set to "Use my own amount"; cash flow matches the dashboard when a category nets a refund;
  typing quickly in the spreadsheet no longer loses digits, rows stay put while you edit, and Escape cancels; net worth's last point equals the total; goal dates no longer show a month early.
- Looks: spreadsheet dots and padlocks stay under the bill names when scrolling, and it opens on this month; wide tables and
  cash flow scroll on phones instead of stretching the page; hidden accounts left out of the account cards; one date style;
  a note in the menu when a bank needs you to sign in again.
- Settings search, a welcome tour, CSV budget plans (with a template, or start by hand), Undo in Review.
- Fixes: dates on Windows, backups no longer report success when the dump failed, `BIND` setting.

## 1.0.0: first public release

Everything listed in the README, plus the groundwork for running it as an open-source project:

- Routes split into one module per feature; shared helpers in one place.
- Database migrations with Alembic; installs from before migrations are brought up to date automatically.
- One scheduler module with a run log (Settings → Background jobs, admin only).
- A pytest suite on made-up demo data, run on SQLite and PostgreSQL; ruff and mypy.
- Demo mode and a first-run checklist; no personal defaults.
- Front-end pages load on demand; large pages split into parts.
- Docker Compose setup with PostgreSQL and nightly backups; Unraid templates; images on GitHub Container Registry.
