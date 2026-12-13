# Setting up Git for SMARTCARE (Windows)

**The code is already in the private repository `https://github.com/ashishsinghh25/SMARTCARE` (2026-12-13).** Sections 2 to 4 are only for setting it up on another computer. If `git --version` gives an error, do section 1 first. To upload a change, see "Change something later" in [deployment_guide.md](deployment_guide.md).

Git keeps a history of every change, so a bad edit can always be undone. Render and Vercel also take the code from GitHub.

## 1. Install Git for Windows

Open **PowerShell** (any folder) and run:

```powershell
winget install --id Git.Git -e --source winget --location "D:\DTI PROJECT\Git"
```

If `winget` is not available, download the installer from https://git-scm.com/download/win and keep the default options.

**Close PowerShell and open it again**, then check:

```powershell
git --version
```

## 2. Tell Git who you are (once per computer)

```powershell
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
git config --global init.defaultBranch main
git config --global core.autocrlf true
```

For the e-mail, GitHub can give you a private "noreply" address (GitHub → Settings → Emails). Use it if you do not want your real e-mail in the public history.

## 3. Create the repository and check what is ignored

```powershell
cd "D:\DTI PROJECT"
git init
git status --short
```

Before the first commit, make sure private files are **ignored**. Each of these commands must print a `.gitignore` line; if one prints nothing, stop and fix `.gitignore`:

```powershell
git check-ignore -v backend/storage/smartcare_hfr.db
git check-ignore -v backend/storage/dev_firestore.json
git check-ignore -v storage/smartcare_hfr.db
git check-ignore -v web/node_modules
```

Then look at the list of files Git *would* add and make sure no `.env`, `.db`, `dev_firestore.json`, `storage` or `vault` file appears:

```powershell
git add --dry-run . | Select-String -Pattern "\.env$|\.db$|dev_firestore|storage/|vault"
```

That command should print **nothing**.

## 4. First commit

```powershell
git add .
git status --short
git commit -m "SMARTCARE, first version"
```

## Rules for this project

* Never commit `.env` files, keys, databases, `backend/storage/`, backups or anything with patient data. `.gitignore` blocks the usual ones; still check `git status` before every commit.
* Commit after each working step, with a short message saying what changed.
* Uploading to GitHub and going online: see [deployment_guide.md](deployment_guide.md).
