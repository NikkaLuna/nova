# Nova release notes · Phase 6 (December 18, 2026)

Nova now covers every planned phase: dashboard, matching, Word documents, discovery, tracking, and reporting with release checks. It runs only on your computer. Nothing is published, and no paid service is turned on by this release.

## Upgrading from an earlier build
1. Stop Nova with **Ctrl+C** in its PowerShell window.
2. Run `Setup-Nova.ps1` once if you updated the project files.
3. Start Nova with `Start-Nova.ps1`. If your database is older than version 6, Nova makes a verified backup first (named `pre-migration-v<old version>`), then upgrades. A failed backup cancels the upgrade and leaves your data as it was.
4. Run `Test-Nova.ps1` to confirm the version, keys, backups and the privacy check.

## Checks only you can do (real computer, real accounts)
These can't be proven by the automated tests, which use temporary databases and synthetic records.
- [ ] **Clean install:** on a Windows computer (or new user account) without Nova, install Python 3.12 and Node.js 22, then run Setup, Start and Test. The automated tests cover a fresh database and upgrades from every earlier version, but not a fresh machine.
- [ ] **Upgrade of your real data:** after the first start, confirm a `pre-migration-v5` (or older) backup appears in **Settings → Backups**, and that your jobs, documents and applications are all there.
- [ ] **Restore rehearsal:** restore a recent backup into a *separate* test database (set `NOVA_DB_PATH` in a new PowerShell window first). Check a few jobs and downloaded documents.
- [ ] **Off-device copy:** run `Backup-Nova.ps1 -Action Copy` to a USB drive and keep it somewhere safe.
- [ ] **Word page checks:** generate one résumé with Word installed and confirm the page count.
- [ ] **Scheduled tasks (optional):** if you want automatic discovery and backups, run `Register-NovaTasks.ps1 -Action Register` and confirm both tasks run once.
- [ ] **Phase 4B.2:** keep using TheirStack on the free tier and review **Settings → Discovery → coverage report** after a few weeks.
- [ ] **Everyday use:** check discovery (Phase 4), application tracking, follow-ups, interview prep and Ask Nova (Phase 5), and Analytics (Phase 6) against your real search. Report anything wrong as a targeted fix request.

## Optional services (all off unless you turn them on)
| Service | What it adds | How to turn it on | Cost |
|---|---|---|---|
| TheirStack | Main job discovery (LinkedIn, Indeed, company sites) | `THEIRSTACK_API_KEY` user variable (README), then **Use TheirStack** in Settings | Free tier, 350 credits a month. The $19 plan only with your approval, raising the limits in Settings with no code change. |
| OpenAI tailoring | Reworded résumé and cover-letter lines | `OPENAI_API_KEY` in the window that starts Nova, then the Settings option | Within the $1/day and $30/month guard |
| OpenAI web search | Extra discovery leads | Settings → Discovery → optional web search | Up to 22¢ per run, within the same guard |
| Windows Task Scheduler | Discovery and 9:00 AM Central backups without opening Nova | `Register-NovaTasks.ps1 -Action Register` | None |

## Known limitations
- **Freshness.** TheirStack dates have no time or timezone, so many genuinely fresh postings from the previous day show as "Posting date unverified". Employer boards can only prove a posting is old.
- **TheirStack terms.** Free-plan data is licensed for evaluating their service. Ongoing use needs the paid plan or their confirmation.
- **Coverage.** Not covered yet: Dice and job-alert email (4B.3, deferred).
- **Ask Nova and interview prep.** Both are local and rule-based. Ask Nova understands a fixed set of questions, and prep does no company research.
- **Analytics.**
  - Job family comes from matching job titles to your target roles; anything else counts as "Other".
  - A posting's source is the first provider that found it; jobs you added yourself show as "Manual entry".
  - Time saved is an estimate from your own baselines.
  - Rates from fewer than 20 applications are early signals only.
- **Backups.** They stay on the same disk unless you copy them. Copies to another drive are a manual step by design.
- **Reminders.** Follow-ups appear only on the dashboard. There are no notifications, by design.

## Possible future enhancements (not scheduled)
- Opt-in OpenAI versions of Ask Nova and interview prep, under the existing budget guard and evidence checks.
- Phase 4B.3 job-alert email ingestion, if the 4B.2 measurement shows a coverage gap.
- A scheduled off-device backup copy to a folder you choose.
- Export of analytics tables to CSV.
- Suggesting "Résumé prepared" after an export (you would still confirm it).
- Optional page-two whitespace refinement for résumés (low priority).
