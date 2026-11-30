# Push this project to GitHub

1. Install Git for Windows from https://git-scm.com and reopen PowerShell. Check with `git --version`.
2. Tell Git who you are (once):
   ```
   git config --global user.name "Your Name"
   git config --global user.email "your-github-email@example.com"
   ```
3. On github.com click **New repository**. Name it `mediahub-aws`. Leave **Add a README**, `.gitignore` and license **unchecked** (the project already has them). Choose Public or Private, then **Create repository**.
4. In PowerShell go to the project folder and run:
   ```
   cd C:\mediahub-aws
   git init -b main
   git add .
   git status
   ```
   Read the file list. It must not include `.aws-sam`, `samconfig.toml`, `.env`, or any `*.csv` with keys.
5. Commit and push (replace `YOUR-USERNAME`):
   ```
   git commit -m "MediaHub: scalable media processing platform on AWS"
   git remote add origin https://github.com/YOUR-USERNAME/mediahub-aws.git
   git push -u origin main
   ```
   A browser window asks you to sign in to GitHub the first time.
6. Open the repository **Actions** tab. The CI workflow should turn green after about a minute.
7. Add screenshots to `docs/screenshots/`, then:
   ```
   git add docs/screenshots
   git commit -m "Add evidence screenshots"
   git push
   ```
