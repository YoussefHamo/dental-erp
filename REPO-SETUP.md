# Repo setup

This folder is the starting content of the private repo `dental-erp`. It holds the engineering pack (README, docs, skills) and a mirror of the Notion product spec (docs/spec). No application code yet.

## Create the repo and upload (first time)

1. On GitHub, click New repository. Name: `dental-erp`. Visibility: **Private**. Do not add a README, .gitignore or license (the folder already has them).
2. Pick one:
   - Web upload: on the empty repo page choose "uploading an existing file", drag in the CONTENTS of this folder (not the folder itself, and include the hidden `.gitignore`), then commit.
   - Git push, from inside this folder:
     ```
     git init -b main
     git add .
     git commit -m "Add engineering pack and product spec mirror"
     git remote add origin https://github.com/<your-username>/dental-erp.git
     git push -u origin main
     ```
3. Check Settings > General shows the repo as Private.

## Keeping the spec in sync

Notion is the source of truth. `docs/spec/` is a generated mirror. When the spec changes in Notion, regenerate the files in `docs/spec/` and commit them. Do not edit them by hand.

## When write access is available later

When the connected GitHub account can create repos and push, the build agent will push to this repo directly, work on branches, and open pull requests for review. Until then, keep this folder as the single copy to upload.
