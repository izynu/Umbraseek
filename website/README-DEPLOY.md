# Website deployment

The site is static HTML with two assets under `assets/`. No build step.

## GitHub Pages

The workflow at `.github/workflows/pages.yml` uploads `website/` as the Pages
artifact. For it to run, Pages must be enabled once in repository settings:

1. Settings → Pages.
2. Source: **GitHub Actions**.
3. Push to `main`, or run the workflow manually.

Until that toggle is set, the Pages URL returns 404 even though the workflow
file exists.

## Custom domain

1. Add a `CNAME` file here containing the apex domain.
2. Point an `ALIAS`/`A` record at GitHub Pages addresses, or a `CNAME` at
   `izynu.github.io` for a subdomain.
3. Enable "Enforce HTTPS" once the certificate is issued.

## Alternate host

Because the site has no build step, any static host works. Upload the contents
of `website/` and serve `index.html` at the root.
