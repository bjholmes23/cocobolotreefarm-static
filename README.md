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
| CNAME | `www` | `bjholmes23.github.io` | Automatic |

Repo: https://github.com/bjholmes23/cocobolotreefarm-static  
Pages is already enabled (GitHub Actions) with custom domain `cocobolotreefarm.com`. After DNS propagates, turn on **Enforce HTTPS** in Settings → Pages.

Until the A/CNAME records above exist at Namecheap, the custom domain will not resolve (there are currently **no** web DNS records — only MX for email).

## Success checks

- `https://cocobolotreefarm.com` and `www` load the static site
- Plants / About / Contact / Dean’s Corner work
- `@cocobolotreefarm.com` email still receives mail
