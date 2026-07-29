# Namecheap DNS checklist for cocobolotreefarm.com

Do this in a browser after logging into Namecheap as the domain owner.

## Before you start

- Domain: `cocobolotreefarm.com`
- Registrar: Namecheap
- Nameservers already set to Namecheap BasicDNS (`dns1/dns2.registrar-servers.com`) — keep them
- Email works via Private Email — **do not delete or edit MX records**

## Steps

1. Open [Namecheap Domain List](https://ap.www.namecheap.com/domains/list/)
2. Click **Manage** next to `cocobolotreefarm.com`
3. Open **Advanced DNS**
4. Under **Host Records**, **Add** these (leave existing MX alone):

| Type  | Host | Value              | TTL       |
|-------|------|--------------------|-----------|
| A Record | `@` | `185.199.108.153` | Automatic |
| A Record | `@` | `185.199.109.153` | Automatic |
| A Record | `@` | `185.199.110.153` | Automatic |
| A Record | `@` | `185.199.111.153` | Automatic |
| CNAME Record | `www` | `bjholmes23.github.io.` | Automatic |

5. Save changes
6. Wait 5–60 minutes, then visit http://cocobolotreefarm.com
7. In GitHub → [Pages settings](https://github.com/bjholmes23/cocobolotreefarm-static/settings/pages) confirm the domain shows as verified, then enable **Enforce HTTPS**

## Verify email still works

MX should remain:

- `mx1.privateemail.com` (priority 10)
- `mx2.privateemail.com` (priority 10)

Send a test message to an `@cocobolotreefarm.com` address after changing DNS.
