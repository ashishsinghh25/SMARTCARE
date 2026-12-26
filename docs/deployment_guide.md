# Put SMARTCARE online for free

This guide brings SMARTCARE to a public address. You need about 45 minutes and four free accounts. No step needs a credit card. If a page asks for one, stop: something else was selected.

| Part | Service | What it does |
|---|---|---|
| Source code | GitHub | Keeps the code. The other services take it from there. |
| Database | Neon (PostgreSQL) | Keeps accounts, bookings and so on |
| Server | Render | Runs the `backend` folder |
| Website | Vercel | Shows the `web` folder |

**What goes online, and what does not.** The online database starts empty and gets only the demo data. The accounts and records on your computer stay on your computer. The file `.gitignore` keeps databases, uploaded files and `.env` out of GitHub.

## Step 1: GitHub (done on 2026-12-13)

The code is in the private repository `https://github.com/ashishsinghh25/SMARTCARE`. Continue with step 2. The list below is only for setting it up again on another computer.

1. Create an account on `https://github.com`.
2. Install GitHub Desktop. Open PowerShell in any folder and run:

   ```powershell
   winget install --id GitHub.GitHubDesktop -e --source winget
   ```

3. Open GitHub Desktop and sign in.
4. Choose **File > Add local repository** and select `D:\DTI PROJECT`. GitHub Desktop says that this is not a repository yet. Choose **create a repository**, keep the name, and confirm. Do not let it add a new `.gitignore`.
5. Look at the list of files on the left side. It must **not** contain a file ending in `.db`, a folder `storage`, or a file named `.env`. If it does, stop.
6. Choose **Commit**, then **Publish repository**. Keep **Keep this code private** switched on.

## Step 2: Neon (database, done on 2026-12-13)

The Neon project `SMARTCARE` exists (region Singapore, free plan) and is linked to this folder. Its address, with the password, is in the file `.env.local`. This file stays on this computer: Git ignores it, and SMARTCARE itself does not read it, so `python run.py` keeps using your local database.

When Render asks for the address, put it on the clipboard without showing it:

```powershell
cd "D:\DTI PROJECT"
((Get-Content .env.local | Select-String '^DATABASE_URL_UNPOOLED=').Line -split '=',2)[1].Trim('"') | Set-Clipboard
```

Then click into the field in Render and press **Ctrl+V**. Never rename `.env.local` to `.env`: your local app would then use the online database.

Continue with step 3. The list below is only for setting up another database.

1. Create an account on `https://neon.com`. Signing in with GitHub is the easiest way.
2. Create a project. Region: **Singapore**. The server will be in the same place, which makes the app faster.
3. Choose **Connect**. Switch **Connection pooling** off. Copy the connection string. It starts with `postgresql://` and contains a password.

Treat this text like a password. Do not send it to anybody and do not put it into a file of the project.

## Step 3: Render (server, done on 2026-12-13)

The server runs as the free service `smartcare-api` (region Singapore) at `https://smartcare-api-8yo3.onrender.com`. It updates by itself after every `git push`. Continue with step 4. The list below is only for setting it up again.

Still to do once: open the service in Render, then **Environment**, and save a copy of `VAULT_ENCRYPTION_KEY` in a safe place. Without it, nobody can open stored health files again.


1. Create an account on `https://render.com` with your GitHub account.
2. Choose **New > Blueprint** and select your repository. Render reads the file `render.yaml`.
3. Render asks for two values:
   - `DATABASE_URL`: the address from step 2 (use the clipboard command)
   - `CORS_ORIGINS`: for now `http://localhost:5173`. Step 5 changes it.
4. Confirm, and wait until the service is **Live**. The first time takes several minutes.
5. Copy the address of the service, for example `https://smartcare-api-ab12.onrender.com`.
6. Open this address with `/api/health/ready` at the end. It must show `"status": "ready"`.

Render creates three secret keys by itself.

## Step 4: Vercel (website, done on 2026-12-13)

The website is published at `https://smartcare-tan.vercel.app`. It updates by itself after every `git push`. Continue with step 5. The list below is only for setting it up again.

Vercel also shows longer addresses for the same website. They ask visitors for a Vercel sign-in, so share only the address above.


1. Create an account on `https://vercel.com` with your GitHub account. Choose the **Hobby** plan.
2. Choose **Add New > Project** and import your repository.
3. **Root Directory**: choose **Edit** and select `web`.
4. **Environment Variables**: add one.
   - Name: `VITE_API_BASE_URL`
   - Value: the address from step 3, for example `https://smartcare-api-ab12.onrender.com`
5. Choose **Deploy**. Afterwards copy the address of your website, for example `https://your-name.vercel.app`.

## Step 5: Connect the two

1. In Render, open your service, then **Environment**.
2. Change `CORS_ORIGINS` to the address of your website: `https://smartcare-tan.vercel.app` (no `/` at the end).
3. Save. Render starts the server again.

Without this step the website says "Unable to connect to SMARTCARE server", because the server accepts only the websites in this list.

## Step 6: Real hospitals (done on 2026-12-13) and your administrator

Both commands run on your computer and write into the online database. Open PowerShell:

```powershell
cd "D:\DTI PROJECT\backend"
$env:DATABASE_URL = Read-Host "Paste the Neon connection string"
python scripts\import_healthcare_directory.py
```

The last command only shows what it would do. If it lists 218 facilities, write them:

```powershell
python scripts\import_healthcare_directory.py --apply
```

Create your private administrator. The password needs at least 12 characters and is not shown while you type:

```powershell
python scripts\create_super_admin.py --email you@your-domain.example --name "Your Name"
```

**Close this PowerShell window afterwards.** Otherwise the next `python run.py` in it would use the online database.

## Step 7: Final checklist

Open your website and check each line.

| Check | Expected |
|---|---|
| The start page opens on the computer and on a phone | No error message |
| Open a page, for example `/hospitals`, and reload it | The page comes back, no "404" |
| Find a hospital in Bengaluru | The list shows real places, not marked as verified, and demo hospitals marked as demo |
| Sign in as `demo.patient@example.org` | The dashboard opens |
| Book the demo doctor with Online video, and open the room in two browsers | Both see each other, or the room offers messages and a phone number |
| Book a demo ambulance and follow it | It drives on roads, and the position is marked DEMO |
| Sign in as your administrator, and open **System status** | Database is LIVE. File storage, e-mail and the video relay are NOT CONFIGURED. |
| Try to upload a health record | A clear message says that file storage is not set up |
| Open the page `/dashboard/admin` as a patient | You are sent back to your own dashboard |

## Change something later

Change the files on your computer, and test them. Then open PowerShell and upload them:

```powershell
cd "D:\DTI PROJECT"
git status --short
git add .
git commit -m "Say here what you changed"
git push
```

Read the list that `git status --short` shows before you continue. Render and Vercel notice the upload and update by themselves.

To take the app offline, choose **Suspend** in the settings of the Render service. The website then shows that it cannot reach the server.

## Before a presentation

- Open the website **five minutes earlier**. The free server sleeps after 15 minutes without visitors and needs about one minute to wake up. The website tells visitors to wait.
- If a whole class wants to register, set `REGISTRATIONS_PER_HOUR` to `100` in Render. Normally only 10 new accounts per hour are possible from one Wi-Fi. Signing in is not affected.
- Tell everybody: use invented names, and no real health information. The demo accounts are shared, so everybody sees what others type there.

## Limits of the free plans

| Service | Limit | What happens |
|---|---|---|
| Render | Sleeps after 15 minutes without visitors | The first visitor waits about one minute |
| Render | 750 hours per month for all free services | Enough for one service. When used up, it stops until the next month. |
| Render | No permanent disk | Uploading health records stays off until online storage is set up (below) |
| Neon | 1 GB of data and 100 compute hours per project and month | The database pauses after 5 quiet minutes. When the hours are used up, it stops until the next month. |
| Vercel | 100 updates per day, one at a time | Enough for this project |

Sources, read in December 2026: [Render: Deploy for Free](https://render.com/docs/free), [Neon: limits of the free plan](https://neon.com/faqs/free-plan-limits-and-quotas), [Vercel: limits](https://vercel.com/docs/limits). The companies can change these limits at any time.

Nobody can promise that a free website always works. Never use it for real emergencies: call 112.

## Optional: store uploaded files online

Without this step everything works except uploading files: health records, lab reports and photos of prescriptions.

1. Create a **private** bucket at any S3-compatible service, for example Supabase Storage.
2. In Render, under **Environment**, add `STORAGE_BACKEND` with the value `s3`, and `S3_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` from that service.
3. Save, upload a test file, and open it again.

This part was tested only with a stand-in, not with a real storage service.

## Optional: AI answers in the health assistant (switched on 2026-12-20)

1. At aistudio.google.com make a free API key (Get API key, Create API key).
2. In Render, under **Environment**, add `AI_PROVIDER` = `gemini` and `GEMINI_API_KEY` = the key. Save, rebuild and deploy.
3. Ask the assistant a question. **System status** shows the AI assistant as LIVE, with the model's name, after a real answer.

If Google retires the model name, the server picks the best Flash model of the key by itself. On the free plan Google may
keep the questions, so the chat tells people not to type personal details. The answer appears word by word while
Gemini writes it. When a model is busy or at its daily limit, the server asks one other model of the key; when all
are busy, SMARTCARE's own short texts answer. The server uses Google's fastest model (gemini-3.5-flash-lite) unless
`GEMINI_MODEL` names another, and answers a question it was asked in the last 6 hours from its memory.

## Optional: "Continue with Google" for patients

Free. Takes about 10 minutes, in your own Google account.

1. Open console.cloud.google.com and make a project (for example "SMARTCARE").
2. **APIs and services > OAuth consent screen** (or **Google Auth Platform > Branding**): app name SMARTCARE, your
   e-mail as support and developer contact, user type **External**. Then **Publish app** (Audience), so that
   everybody can sign in, not only test users. Only name, e-mail and profile picture are asked for, so Google
   does not need to check the app first.
3. **Credentials > Create credentials > OAuth client ID**: type **Web application**. Under **Authorized JavaScript
   origins** add `https://smartcare-tan.vercel.app` (and `http://localhost:5173` for your own computer).
   No redirect address is needed.
4. Copy the **Client ID** (it ends in `.apps.googleusercontent.com`; it is not a secret).
5. In Render, under **Environment**, add `GOOGLE_CLIENT_ID` = the client ID. Save, rebuild and deploy.

The button then appears on the sign-in page and, for patients, on the new account page. Doctors, staff and
administrators always sign in with their password. **System status** shows "Continue with Google".

## Optional: send "Forgot password" e-mails

"Forgot password" works without this step: a Super Admin opens **Users and roles**, clicks **Reset link** next to the
person, and gives them the link personally. It works once, for 30 minutes.

To let people get the link by e-mail themselves:

1. Make a free account at Brevo (brevo.com, 300 e-mails a day) and confirm a sender e-mail address there.
   Render's free plan blocks normal e-mail sending (SMTP), so SMARTCARE uses Brevo's web API instead.
2. In Brevo, make an API key (SMTP & API, API keys).
3. In Render, under **Environment**, add `BREVO_API_KEY` (the key), `MAIL_FROM_EMAIL` (the confirmed sender)
   and `PUBLIC_WEB_URL` with the value `https://smartcare-tan.vercel.app`. Save.
4. Ask for a link for your own account on the website and check that the e-mail arrives (also look in spam).
   **System status** shows "E-mail" as LIVE only after an e-mail was really accepted.

Without your own domain, e-mails sent from a Gmail address can land in spam. This part was tested only with a
stand-in for Brevo, not with a real Brevo account.

## If something does not work

| What you see | Reason and solution |
|---|---|
| Render: "Refusing to start SMARTCARE in production" | A value is missing or unsafe. The lines below it in the log name it. |
| Render: the build fails at `pip install` | Send me the last 20 lines of the log. |
| `/api/health/ready` shows `"database": false` | `DATABASE_URL` is wrong. Copy it from Neon again. |
| Website: "Unable to connect to SMARTCARE server" | `CORS_ORIGINS` in Render is not exactly the address of the website, or `VITE_API_BASE_URL` in Vercel is wrong. After changing a value in Vercel, choose **Redeploy**. |
| Website: "The server is waking up" for more than two minutes | Look at the log in Render. |
| Video does not connect | The network needs a relay server (TURN). See "Online video visits" in `README.md`. |
