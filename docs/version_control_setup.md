# Setting up Git for SMARTCARE (Windows)

**The easiest way is GitHub Desktop. It brings its own Git, and [deployment_guide.md](deployment_guide.md), step 1, shows every click.** The commands below are for people who prefer PowerShell.

Git keeps a history of every change, so a bad edit can always be undone. It is also needed later to deploy to Render and Vercel through GitHub. Git is **not installed** on this computer yet.

## 1. Install Git for Windows

Open **PowerShell** (any folder) and run:

```powershell
winget install --id Git.Git -e --source winget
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
