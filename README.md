# Nova · Phase 6

Nova is a local Windows dashboard for reviewing career opportunities. It runs in your browser and stores decisions on your computer. New installations start with an empty job dashboard. Sample postings are available in isolated automated tests.

If an earlier Nova is running, stop that PowerShell session (Ctrl+C) before starting this build. Nova upgrades the same SQLite database and makes a verified, timestamped backup of it first. Your jobs, decisions, inventory and evaluations carry over. Run Setup once after updating, because Phase 3 adds the python-docx package. Phase 4 upgrades the database to version 4 the same way, after its own verified backup. Phase 5 upgrades it to version 6, also after a verified backup. Phase 6 adds no database changes. RELEASE_NOTES.md lists the checks to do on your own computer, the optional paid services and the known limitations.

## Launch on Windows

1. Install Python 3.12 and Node.js 22 if needed. Open PowerShell in the Nova project folder.
2. Run setup once. Setup downloads dependencies into the project and builds the dashboard.

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Setup-Nova.ps1
   ```

3. Start Nova.

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Start-Nova.ps1
   ```

   Visit [http://127.0.0.1:8765](http://127.0.0.1:8765) if the browser tab does not open. Leave the PowerShell window running while you use Nova. Press **Ctrl+C** in that window to stop. Use the same start command next time.

The execution-policy option applies only to the PowerShell process running the script. Setup needs an internet connection for dependencies. Day-to-day use stays offline.

## Review and match jobs

Import your experience in **Professional Experience → Personal inventory**. Open a posting from **Opportunities** or **Saved** to review screening details, evidence, and decision history. Nova reuses an evaluation while its inputs match.

**Add job** accepts a posting URL, pasted description, or both. A URL-only entry stays incomplete until you use **Edit posting** to analyze the URL or paste the text and fill in known terms. Leave uncertain fields blank or set them to **Unknown**. Original links open in a new tab.

## Analyze a job posting URL

Open **Add job**, paste the public posting URL, and click **Analyze job**. Review the compatibility preview, edit any extracted fields and click **Add to Opportunities**. Click **Update compatibility** to recalculate after edits. If the posting already exists, open it in Opportunities and use **Edit posting → Analyze job** to update that record. Nova uses your local inventory to score the posting and marks unreviewed evidence as provisional. Portfolio evidence is labeled separately and does not establish professional tenure or ownership.

URL analysis needs internet access. Nova tries the public job APIs for Greenhouse, Lever and Ashby. Other public pages can work through JobPosting metadata or readable HTML when the site permits retrieval. If Nova cannot retrieve a posting, open **Enter manually** and paste the description. Unknown pay, eligibility and other missing facts stay unknown. Nova can recognize repeat URLs, including supported board aliases and common tracking parameters. Separate listings with different identifiers can still require manual comparison.

The default analysis path makes no OpenAI requests. An optional extraction fallback can recover some explicit requirements from public posting text. It sends only bounded public posting excerpts and uses Nova’s shared budget guard. To opt in, install `requirements-extraction.txt` in Nova’s virtual environment, supply `OPENAI_API_KEY` in the local launch environment, and set `NOVA_ENABLE_OPENAI_EXTRACTION=1` before starting Nova. Review the pinned model’s current rates before opting in. Private inventory and scoring stay local. The paid fallback has mock test coverage.

## Track applications and prepare for interviews (Phase 5)
- **Start tracking.** Open a job and use **Track application**: choose a status and date, then **Start tracking**. Choose **Applied** only after you've submitted; Saved and Résumé prepared never count as applied.
- **Timeline.** In **Applications**, add each new status. Skipping stages is fine, and interviews can have future dates. **Correct** fixes a date or note, and **Remove** crosses out a mistake but keeps it on record. You can also store contacts, salary discussions and notes.
- **Submitted documents.** When you mark Applied, Nova keeps the exported résumé and cover letter that exist then. Later edits never change them, and **Download submitted file** gets them back.
- **Follow-ups.** Nova adds one follow-up 7 days after Applied, and closes it when the employer responds. Add your own any time. Due follow-ups appear on Home with **Done**, **Snooze 3 days** and **Dismiss**.
- **Interviews.** This page lists interview dates from your timelines. **Prepare** builds a free, local prep sheet: likely questions, STAR prompts from your own inventory facts (never invented results), gaps to prepare for, practice problems, questions to ask and negotiation notes. Company research isn't included; the sheet says so.
- **Ask Nova** (on Home) answers questions such as "Which job should I look at first?", "Compare the top two", "Show me the gaps" or "How are my applications going?" from your saved records, and links the records it used. It can't change anything and makes no paid calls.

## Prepare for a saved job interview

1. Open **Saved** and select **Interview Prep** on a job.
2. Click **Generate Interview Preparation**. Open the sections to rehearse questions, review evidence and make a study plan. Use **Regenerate section** to refresh one section.
3. Mark questions practiced or mastered, flag topics for study, and save notes. Under **Mock Interview**, choose a mode and submit an answer before opening the suggested answer. Your progress stays on this computer.
4. Edit **Salary Negotiation → Edit salary preferences** if your goals change, then regenerate that section. The employer's advertised range stays separate from your targets.

Local preparation and self-review are included. If Nova has an OpenAI key and the optional SDK, you can select **Use OpenAI for technical coaching and mock feedback** before generating or submitting. This uses the shared budget. It sends bounded posting and verified experience excerpts, and sends your response only for AI feedback you request. Private notes and evidence marked local-only stay on your computer.

## Find new jobs automatically (Phase 4)

Nova looks for remote US jobs posted in the last 48 hours. It checks them with the employer where it can, removes duplicates, then screens and scores them. It never applies, signs in, emails or sends your profile anywhere.

**One-time setup** (Settings → Discovery):
1. **Your search.** Check the target roles (one per line) and click **Confirm search preferences**. Nova already uses your screening rules: remote in the US, open to Texas, $110k minimum, and permanent or contract-to-hire.
2. **TheirStack** (main source; covers LinkedIn, Indeed and company career sites). Copy your API key from the TheirStack **API Keys** page. In Windows Start, search for **Edit environment variables for your account**. Under **User variables**, choose **New** (or **Edit** if the entry already exists), name it `THEIRSTACK_API_KEY`, paste the key into **Variable value**, and click **OK**. Nova reads this saved user setting for both manual and scheduled discovery, including from an already-open VS Code terminal. Enter it once per Windows user and update it only when rotating the key. Keep the key out of source files and terminal history.
   Tick **Use TheirStack** and save. The free plan gives 350 jobs (credits) a month. By default Nova checks once a day at 8:30 AM, plus whenever you click Run now, and takes at most 10 jobs per check. You can change the schedule, the monthly limit and the jobs per check. Nova never buys credits. On a paid plan, raise the two limits; nothing else changes.
3. That's all. Nova adds employer job boards it learns about by itself, and checks them for free every couple of hours. **Advanced** lets you add a board by hand. Optional OpenAI web search costs at most $0.22 per run from the separate $1 daily OpenAI budget.

**Choose the roles Nova looks for** in Settings → Discovery. Target roles get most of the credits and secondary roles get about one in five. **Fine-tune search and ranking** holds the required terms, titles to skip, and the work to rank higher or lower. Changes rescore saved jobs right away.

Click **Run now** on Home to start. It checks Outlook job alerts first (when connected), then TheirStack and employer boards, and shows one summary with expandable details per source. **Check job alerts now** in Settings still checks only Outlook. **Today's shortlist** shows only discovered jobs Nova can prove were posted in the last 48 hours. Others stay in Opportunities under **Posting date unverified**, because some sources only give a date without a time, or no date at all. Postings known to be older are skipped. Settings → Discovery shows coverage, freshness and credit use for the last 30 days. Links Nova couldn't verify are listed under **Links to check yourself**.

**Schedule and unsaved job cleanup.** In **Settings → Discovery**, choose Disabled, Once weekly, Once daily, or Twice daily, and set the Central-time days and times. The default is Saturday at 8:30 AM Central. Settings displays the next planned run. **Run now** works independently. Weekly discovery can miss jobs because the existing 48-hour posting window still applies.

Unsaved discoveries leave the active list when the original posting is provably older than 48 hours or the time-in-Nova limit expires, whichever happens first. The time-in-Nova limit defaults to three days. Choose 1, 3, 7, 14, 30 days, or no time-in-Nova limit. Cleanup runs at startup, every 15 minutes while Nova is open, and after discovery. Manual jobs, saved jobs, notes, documents, interview preparation and application history are protected. Archived history supports analytics and duplicate prevention. Legacy jobs with uncertain intake origin stay in the list.

**Run automatic discovery with Windows (optional).** Nova doesn't need to be open. Start Nova once, then use the command below. If Nova's Windows tasks were already registered, run this once to update their wake-up interval. Adjust the actual schedule later from Settings. The verified backup runs at 9:00 AM Central.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Register-NovaTasks.ps1 -Action Register
```

Type `REGISTER` to confirm. Windows checks for a due discovery slot every five minutes while you're signed in. A local check outside a due slot uses no provider credits. After downtime Nova can catch up on the latest eligible slot once. `-Action Status` shows the tasks and recent log lines. `-Action Unregister` removes them.

The **Ask Nova** preview shows where chat fits. Chat and application tracking belong to later phases.

### Personal inventory format

Test backup and restore before entering private data. Under **Personal inventory → Import inventory**, choose the Nova master inventory Markdown file or a local JSON inventory with `schema_version: "2.1"` and a `facts` array. Markdown import reads the numbered records, preserves their original text, IDs, project sections, source references, review states and scopes, and keeps held or excluded entries out of matching. Supporting sections such as the source index and usage rules stay in the original document.

JSON facts need an `id`, `text` and `source_evidence`. Optional fields include `skills`, `kind`, `project_id`, `measurement_scope`, `start_date`, `end_date`, `ongoing`, and `approval_state`. Dates use `YYYY-MM-DD`. Identical reimports preserve local review decisions.

Nova automatically matches existing manually entered postings after import, then matches new or updated postings as you save them. Unreviewed entries can inform provisional matches and rejected entries are skipped. Approvals are optional for matching. Sample facts support sample jobs and personal facts support manually entered jobs.

## Generate a résumé or cover letter (Phase 3)

Nova writes a tailored version of your own Word résumé from your master inventory. It never changes your original file and never invents experience.

1. Find or add a job and look at its compatibility score.
2. Click **Save job**, then **Generate résumé** (or **Generate cover letter**).
3. Nova drafts the document, checks every line against your inventory, highlights the posting's keywords your experience supports, fits it to exactly two pages in Microsoft Word (one page for a cover letter), and saves it with the job. This usually takes under a minute.
4. Review the preview and click **Download DOCX**. The file is a normal, editable Word document.

Cover letters are full letters: an opening tied to the role, your most relevant examples in connected paragraphs, a closing and your name. If a document ever can't be saved as a Word file, the screen shows the reason and a **Try again** button, and the Documents list shows **Finish and download** for anything not yet saved.

On the preview, **Edit** lets you change any wording. Use **↑ Up** and **↓ Down** beside a bullet to reorder it within its section, and the preview below the editor updates at once. Nova keeps a section you have reordered exactly as you arranged it. If the résumé no longer fits two pages, Nova tells you rather than removing or moving your bullets. Nova rechecks your changes and updates the Word file when you save. **Regenerate** starts again from your inventory. **Evidence and checks** shows where each line came from, the keyword report and the page check.

**First time only.** The first Generate click shows a short setup:
- Choose your Word résumé template.
- Glance at the profile Nova already found (name, contact, roles, skills, credentials).
- Leave **Use my master inventory as a trusted source** ticked.
- Click **Confirm and generate**.

You don't approve facts or bullets one by one. Nova only asks again if it finds a genuinely new profile detail, essential information is missing, or an edited line makes a claim your inventory doesn't support. Rejected and withheld inventory entries are never used. Your previous Word file stays downloadable while you sort out a question.

**Settings → Résumés and cover letters** holds:
- the OpenAI switch
- the inventory trust switch
- **Edit résumé profile**, to change any detail at any time
- **Manage template**

**Optional OpenAI tailoring.** By default all drafting runs on your computer. To let OpenAI choose the strongest accomplishments, tighten their wording and write your cover letters:
1. Install `requirements-extraction.txt` into Nova's virtual environment.
2. Set `OPENAI_API_KEY` in the PowerShell window before starting Nova.
3. Tick **Use OpenAI to tailor wording** in Settings.

How it behaves:
- Nova sends only the job posting and the inventory entries being considered, never your name, contact details or whole résumé.
- Each request counts toward the shared $1 per day and $30 per month limits.
- Any line that adds a number, technology or claim your inventory doesn't support is discarded.
- If OpenAI is unavailable or the budget is used up, Nova drafts locally and says so.
- Review the pinned model's current price before opting in.

Templates and generated files are stored in `%LOCALAPPDATA%\Nova\phase1-demo-documents` and are included in every backup.

### Professional positioning

Open **Settings → Professional positioning** to enable job-specific emphasis and edit your general salary targets. If you have a Nova positioning JSON file, choose **Import and save positioning JSON** once. The file can include role-specific salary targets and `engagement_order`, an optional newest-first list of confirmed client names or distinctive name fragments. Nova uses the profile for matching and new résumés and cover letters. Use **Regenerate** on existing drafts. Your evidence remains in **Professional Experience**, and discovery title preferences remain in **Settings → Discovery**.

## See how your search is going (Phase 6)
Open **Analytics** to see your real records only; sample jobs are excluded. Filter by dates, job family, source and score band.
- **Applications.** Each submitted application counts once, on its submission date, and drafts never count. Every rate shows its counts and pending cases, for example "1 of 2 (50%) · 1 pending". This covers screening or interview rate, any human response, rejections, and days to first human response. With fewer than 20 applications, Nova reminds you these are early signals.
- **Postings.** The posted-salary distribution, with postings that show no pay counted separately.
- **Effort and cost.** Estimated time saved uses your own minutes per task, which you can edit; it's an estimate, not a measurement. OpenAI spending and TheirStack credits are shown separately.

## Back up and restore

Nova keeps backups on this computer in a `backups` folder beside its database (`%LOCALAPPDATA%\Nova\backups` by default). Each backup includes the database plus your stored templates and exported documents. Each backup is a new folder named with the date and time, so a backup never replaces an earlier one. Nova checks every backup when it makes it: file checksums, database integrity, schema version and record counts. Nova also makes a backup automatically before it upgrades your database. These copies are on the same disk, so also copy backups to another drive from time to time (see **Copy a backup to another drive** below).

**Make a backup.** Open **Settings → Backups** and click **Back up now**, or run this in PowerShell from the project folder:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Backup-Nova.ps1 -Action Create
```

**See and check backups.** Use `-Action List` to see names, dates and record counts. Use `-Action Verify -Name <backup name>` (or **Verify** in Settings) to recheck one.

**Copy a backup to another drive.** A disk failure would take same-disk backups with it. Plug in a USB drive (or choose a synced cloud folder) and run, for example:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Backup-Nova.ps1 -Action Copy -Name <backup name> -Destination E:\NovaBackups
```

Nova checks the backup, copies it, then checks the copy again at the destination. It never overwrites an existing folder, and it removes a copy that fails its check. The backup contains your career data and documents, so keep the drive or folder private.

**Restore a backup.** Restoring replaces your current Nova data, so it only runs while Nova is stopped and only after you confirm.

1. Stop Nova with **Ctrl+C** in its PowerShell window.
2. Run the following, using a name from `-Action List`:

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Backup-Nova.ps1 -Action Restore -Name <backup name>
   ```

3. Type `RESTORE` when asked. Nova checks the backup, saves a backup of your current data first (marked "Before a restore"), then restores. If anything fails, your current data stays as it was.
4. Start Nova again. If the backup came from an older version, Nova upgrades it on start after taking another backup.

If Nova runs on a different port, add `-Port <number>` so the script can confirm Nova is stopped. The scheduled backup runs daily at 9:00 AM Central, with or without the dashboard open, while you are signed in to Windows. A backup missed while the PC was off is made once at your next sign-in. To turn on only the backup task, run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Register-NovaTasks.ps1 -Action Register -BackupOnly`, and check it with `-Action Status`. It keeps the last 30 daily, 4 weekly and 12 monthly scheduled copies and removes older *scheduled* ones only after a new backup verifies. Nova never deletes manual, before-upgrade or before-restore backups. An older `phase1-demo.sqlite3.v1.bak` file from the Phase 2 upgrade may also exist. Nova leaves it alone.

### Second copy in the Nova OneDrive

Nova can also copy each verified scheduled backup to the OneDrive of the dedicated Nova Microsoft account (nova.career.alerts@outlook.com). That copy survives a disk failure.
- **It doesn't touch your own OneDrive.** Windows' OneDrive app syncs only one personal account, and yours is already connected, so Nova doesn't use the OneDrive app. It uploads directly to Microsoft's servers through Microsoft Graph, the same free connection it uses for the alert mailbox.
- **It can reach only one folder.** It uses only Nova's own app folder, `Apps/<your app registration name>/Nova Backups`. That permission (`Files.ReadWrite.AppFolder`) can't see or change anything else in that OneDrive. The mailbox permission stays read-only and separate.
- **No subscription needed.** The free 5 GB plan is plenty: one copy is about 1–2 MB.

**Set it up once.**

1. Set up the Outlook job-alert mailbox first (below). OneDrive uses the same app registration. Optionally, in the Entra admin center, add **Files.ReadWrite.AppFolder** under the app's **API permissions → Microsoft Graph → Delegated permissions**. Microsoft otherwise asks for it when you connect.
2. Start Nova and open **Settings → Backups → Second copy in the Nova OneDrive**. Click **Connect OneDrive** and sign in as the Nova account in the Microsoft window. Allow access to Nova's app folder. The sign-in is stored encrypted for your Windows user, in its own file (`phase1-demo-onedrive.dpapi`) beside the database. It is never in a backup.
3. Tick **Copy each verified scheduled backup to OneDrive**. Keep the folder name **Nova Backups** or choose another, then click **Save**. Nova checks the free OneDrive storage first and stays off if there isn't room for 46 copies.
4. Click **Copy to OneDrive now**. The panel then shows the destination (a link to the folder on OneDrive), the last successful copy, free storage, and any error.

**What happens automatically.**
- The `Nova Backup` task makes the 9:00 AM local backup as before. Once that backup has verified, the task copies it.
- Each copy is a zip containing only the files the backup's manifest lists. Nova uploads it, then downloads it back from OneDrive and compares its SHA-256. A copy only counts once OneDrive's servers return exactly the same bytes.
- Unverified or damaged backups are never copied, and an existing OneDrive file is never overwritten.
- The task repeats hourly. If OneDrive or the internet was unavailable, the waiting copy goes up at the next run. A copy deleted from OneDrive by hand is copied again.
- OneDrive keeps the newest scheduled copy of each of the last 30 days, 4 weeks and 12 months. Nova deletes only its own expired *scheduled* zips in that folder.
- Failures appear in Settings and the runner log. They never affect the local backup, and Nova never deletes anything to make room.
- Turn copying off in the same panel. **Disconnect OneDrive** deletes the stored sign-in.

To copy from PowerShell instead, run `.\.venv\Scripts\python.exe -m backend.runner onedrive-sync`.

**Recover from the OneDrive copy** (for example on a new PC or after a disk failure):

1. Install Nova and start it once, then stop it. Set up the Outlook app registration and **Connect OneDrive** as above, or download the zip by hand from OneDrive on the web (sign in as the Nova account, open **Apps → Nova → Nova Backups**).
2. Download and verify a copy into Nova's backups folder, using a name shown in OneDrive:

   ```powershell
   .\.venv\Scripts\python.exe -m backend.runner onedrive-fetch <backup name> --to "$env:LOCALAPPDATA\Nova\backups"
   ```

   If you downloaded the zip by hand, extract it into `%LOCALAPPDATA%\Nova\backups`, so that the folder `<backup name>` sits directly inside, and check it with `Backup-Nova.ps1 -Action Verify -Name <backup name>`.
3. Restore it with **Restore a backup** above (`Backup-Nova.ps1 -Action Restore -Name <backup name>`). To only test a copy, fetch it into any other empty folder instead. Nova refuses to unpack into the live data folder itself.

## Diagnose or run tests

### Connect the dedicated Outlook job-alert mailbox

Keep employer correspondence in a separate mailbox. Forward job alerts inline if needed. Nova reads the dedicated **Inbox** with delegated **Mail.Read** and never changes messages.

1. If needed, install the optional Microsoft packages in Nova's existing virtual environment. Run this from the project folder and restart Nova normally.

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r .\requirements-outlook.txt
   ```

2. In the [Microsoft Entra admin center](https://entra.microsoft.com/), go to **App registrations → New registration**. Name the app **Nova**. Choose an account type that includes personal Microsoft accounts. Copy the **Application (client) ID** from **Overview**. Nova is a public client and needs no client secret.
3. Under **Authentication → Add a platform → Mobile and desktop applications**, register **http://localhost**. Under **API permissions → Add a permission → Microsoft Graph → Delegated permissions**, add **Mail.Read**. Remove the default **User.Read** if this app will only serve Nova. [Microsoft desktop app registration](https://learn.microsoft.com/en-us/azure/active-directory/develop/scenario-desktop-app-registration)
4. In Nova **Settings → Outlook job alerts**, enter the dedicated Outlook address and the Application (client) ID. Save settings, click **Connect Outlook**, sign in to the dedicated mailbox in the Microsoft browser window, and grant read-only mail access. Click **Test connection**. To exercise the saved session from a new process, run:

   ```powershell
   .\.venv\Scripts\python.exe -m backend.runner outlook-test
   ```

5. Click **Check job alerts now** for one mailbox-only check. It starts with the previous 48 hours of mail by default. Later checks resume from the saved checkpoint, even after downtime. A posting date that is absent from the alert remains unverified.
6. To check automatically, enable automatic Outlook discovery in Settings and register only its task while signed in to the same Windows user:

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Register-NovaTasks.ps1 -Action Register -OutlookOnly
   ```

   The default is daily at 8:30 AM Central. The Windows task can run with the dashboard closed while this Windows user is signed in. Run the script with `-Action Status -OutlookOnly` to inspect it. **Disconnect Outlook** removes the local token cache. If Microsoft revokes the session, reconnect in Settings. Backups preserve settings and ingestion history. Sign in again after restoring on another Windows account.

Parsing handles explicit public job links with recognizable inline HTML or text context. Opaque tracking links, attached messages and unsupported formats stay in Outlook for manual review.

To see the local service status, build status, database path, latest backup, scheduled tasks, key status and the last discovery run, run this from a second PowerShell window. It also runs a read-only **privacy check**. The check looks for API keys or private files (databases, résumés, logs) in what Git tracks, in Nova's log and in your backups. It names the files involved, never the secret itself. You can run it alone with `.\.venv\Scripts\python.exe -m backend.privacy`.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Test-Nova.ps1
```

If port 8765 is occupied, pass `-Port 8766` to both scripts and open `http://127.0.0.1:8766`. Use `-NoBrowser` on the start script to open the URL yourself.

By default your data is in `%LOCALAPPDATA%\Nova\phase1-demo.sqlite3`, outside the project folder. To use a separate test database, set `NOVA_DB_PATH` for the PowerShell session before launching. Use synthetic records until backup and restore have been tested for your installation.

From the project folder, run the backend, frontend and browser checks with the following commands. The browser suite uses an installed Microsoft Edge and an isolated database, and turns Word page checks off so its results don't depend on Word.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Setup-Nova.ps1 -WithTests
.\.venv\Scripts\python.exe -m pytest -q
Push-Location frontend
npm.cmd test
npm.cmd run test:browser
Pop-Location
```

The setup script includes the production build. See [STATUS.md](STATUS.md) for recorded verification and limitations.
