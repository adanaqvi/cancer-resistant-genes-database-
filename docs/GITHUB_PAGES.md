# GitHub Pages deployment

## Repository content

GitHub Pages publishes the contents of `site/` through the workflow at `.github/workflows/pages.yml`. The JSON files are included in the deployment. Local SQLite files and API cache are not needed for the public site.

## Initial setup

1. Create a GitHub repository owned by the project owner.
2. Add the project files, including `.github/workflows/pages.yml` and the complete `site/` folder.
3. In the repository, open **Settings → Pages** and set **Build and deployment → Source** to **GitHub Actions**.
4. Push or merge a commit to the `main` branch.
5. Open the Pages deployment workflow and check that the deploy job succeeded. GitHub displays the published site URL under **Settings → Pages**.

The workflow has the `pages: write` and `id-token: write` permissions required to publish the Pages artifact. It deploys on commits to `main` and can also be started with **Run workflow**.

## Refreshing site data

On a machine with Python dependencies and API network access, refresh the database and export the static site data:

```bash
python gene_database.py sync-annotations
python gene_database.py collect-pubmed --days 45
python gene_database.py export-static
```

`export-static` updates `site/genes.json` and `site/metadata.json`. Commit and push those two files to `main`; the workflow publishes the new snapshot automatically. The public site is static and won't update until these files are redeployed.

## Repository visibility and sharing

The Pages URL is intended for readers to view the catalogue. Choose repository visibility based on who should access the source files and workbook. Public repositories make source files and history public as well as the site. Check source workbook redistribution rights before making the repository public. GitHub Pages availability for private repositories depends on the account/organization plan.

## Troubleshooting

- **No Pages URL yet:** confirm Pages source is **GitHub Actions** and inspect the workflow run.
- **404 for page:** verify `site/index.html` was uploaded by the workflow and allow the Pages deployment to finish.
- **404 for JSON or JavaScript:** keep the workflow's artifact path set to `site`; the page uses relative paths for both assets.
- **Old record count:** regenerate and commit `site/genes.json` and `site/metadata.json`.
- **API update fails on GitHub:** the Pages workflow only builds the site; it doesn't call annotation APIs or need NCBI credentials. Run API collection locally. Do not add `NCBI_API_KEY` to the static `site/` directory.
