# Deployment guide

## 1. Put the code on GitHub

1. Install [Git for Windows](https://git-scm.com/download/win) (skip if `git --version` works).
2. One-time setup: `git config --global user.name "Your Name"` and `git config --global user.email "you@example.com"`.
3. On github.com click **New repository**. Name it `auto-code-reviewer`, choose **Public**, and leave "Add a README", ".gitignore" and "license" **unticked**.
4. In the project folder (the one containing `backend`, `frontend` and `Dockerfile`):
   ```
   git init -b main
   git add .
   git ls-files
   ```
5. Read the `git ls-files` list. It must **not** contain `.venv`, `node_modules`, `.env`, `data/` or any `.db` file. `.env.example` is fine. If something is wrong, stop and fix `.gitignore` before committing.
6. Commit and push (use your own username in the URL):
   ```
   git commit -m "Auto Code Reviewer"
   git remote add origin https://github.com/YOUR-USERNAME/auto-code-reviewer.git
   git push -u origin main
   ```
   A browser window may open to sign in. "LF will be replaced by CRLF" warnings are harmless.
7. Open the **Actions** tab. The CI run should turn green.

## 2. Deploy on Render

1. Sign up at render.com with your GitHub account.
2. **New → Blueprint**, select your repository. Render reads `render.yaml`.
3. When asked for `DEMO_PASSWORD`, type a password for visitors. Leave `ANTHROPIC_API_KEY` empty unless you want the AI summary.
4. Click **Apply**. The first build takes several minutes; watch the **Logs** tab.
5. Open the URL Render shows, enter the password, and upload a ZIP.
6. Put the URL in the README's **Live demo** line, then `git add`, `git commit`, `git push`. Render redeploys automatically.

Free-tier behavior to know about: the service sleeps after about 15 minutes idle and takes about a minute to wake, and saved reviews are lost on restart. Check Render's current pricing page for limits.

## 3. Secrets checklist

- Real keys and passwords live only in Render's environment settings and your local `.env`, never in code or the README.
- Do not put the demo password in your resume PDF or the repo.
- If a secret is ever committed, deleting the file is not enough, because it stays in git history. Revoke or rotate the key immediately.
