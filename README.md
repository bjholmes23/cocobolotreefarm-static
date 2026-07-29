# Cocobolo Tree Farm — static site

Static rebuild of the Cocobolo Tree Farm website for free hosting on **GitHub Pages**.

Source content comes from the Rails app SQL dump and uploads at `~/dev/cocobolotreefarm`.

## Local preview

```bash
python3 -m pip install -r requirements.txt
python3 scripts/build.py
python3 -m http.server 8080 --directory site
# open http://localhost:8080
```

## Rebuild after content changes

Edit the SQL dump / uploads in the Rails backup tree, then rerun `python3 scripts/build.py`.

## Namecheap DNS (do not touch email MX)

Registrar: **Namecheap** · Nameservers: `dns1/dns2.registrar-servers.com`

Email already uses Private Email (`mx1/mx2.privateemail.com`). **Leave all MX records unchanged.**

In Namecheap → Domain List → **Manage** → **Advanced DNS**, add:

| Type | Host | Value | TTL |
|------|------|-------|-----|
| A | `@` | `185.199.108.153` | Automatic |
| A | `@` | `185.199.109.153` | Automatic |
| A | `@` | `185.199.110.153` | Automatic |
| A | `@` | `185.199.111.153` | Automatic |
| CNAME | `www` | `<github-user>.github.io` | Automatic |

Replace `<github-user>` with the GitHub username/org that owns this repo (shown in the Pages settings after first deploy).

Also ensure the repo has:

- `site/CNAME` containing `cocobolotreefarm.com` (written by the build)
- GitHub → Settings → Pages → Custom domain: `cocobolotreefarm.com`
- Enforce HTTPS once DNS has propagated

## Success checks

- `https://cocobolotreefarm.com` and `www` load the static site
- Plants / About / Contact / Dean’s Corner work
- `@cocobolotreefarm.com` email still receives mail
