# Shipping the client — step by step

Follow this top to bottom. Reference docs are in `README.md`; this file is the
"do it now" list.

---

## First: how to run these commands

Every command goes in a **Command Prompt** window opened at
`B:\open-toontown-develop`.

Fastest way to get one:

1. Open File Explorer and go to `B:\open-toontown-develop`
2. Click the **address bar** at the top (where the folder path is shown)
3. Type `cmd` and press Enter

A black window opens. Check the prompt reads `B:\open-toontown-develop>` — if it
says anything else, the commands won't find their files.

The `.bat` files below also work by double-clicking them in File Explorer; they
pause at the end so you can read the output.

---

## Already done — skip these

| Thing | State |
|---|---|
| Signing key | Created (`dist\signing_key.txt`) — **back this file up** |
| Access keys | Issued; each one is good for a single account signup in-game. `manage_keys.bat` lists them. |
| Staged client | 15,145 files, 948 MB, server code stripped |
| PyInstaller | Installed |
| GitHub login | Logged in as `metalgalacticunicorn`, `gist` scope present |
| **Step 1** fuckingfast account | Done, id saved, Eastern US region set |
| **Step 2** upload probe | Passed — owned upload, resolve works |
| **Step 3** publish 1.0.0 | **Done** — all 4 payloads uploaded and verified alive |

**Remaining: Steps 4, 5, 6.**

Do **not** run `publish_update.bat init` again — it would create a new signing
key and every launcher already handed out would stop accepting updates. Do not
re-run Step 3 either; 1.0.0 is published, and the next release is 1.0.1.

---

## Step 1 — Make a fuckingfast account (the only website step)

Go to https://fuckingfast.net and sign up. They will give you an **account ID**.

**Copy it somewhere safe immediately.** Their own help page says they cannot
recover a lost account ID.

Then save it so the tools use it automatically. In your Command Prompt:

```
echo YOUR_ACCOUNT_ID_HERE > dist\ff_account_id.txt
```

Replace `YOUR_ACCOUNT_ID_HERE` with the real ID.

**Why this matters:** an anonymous test upload came back with a **4-day** expiry.
Uploading under an account is far better — see "Keeping payloads alive" below for
the real retention rules (their /help and /pricing pages disagree; /pricing is
the accurate one).

---

## Step 2 — Test the upload with a junk file

```
probe_upload.bat
```

Takes about 5 seconds and uploads a ~50-byte text file.

**Good output looks like:**

```
Uploading under account 33Z...D6 (owned upload, longer expiry)
page_url  : https://fuckingfast.net/xxxxxxxx   <- this is what goes in the manifest
file_id   : xxxxxxxx
host sha  : 02ca5ab6...
expiry    : (not reported)
resolved  : https://ts.fuckingfast.net/d/xxxxxxxx?v=...
```

**Check three things:**

1. The first line names your account. If it says "uploading ANONYMOUSLY",
   Step 1 didn't take — check `dist\ff_account_id.txt` holds your ID.
2. `expiry` says **`(not reported)`**. That is the *good* outcome, and it is not
   what you would guess: files uploaded into an account carry no expiry field at
   all, whereas anonymous ones come back stamped about 4 days out. If you see a
   date here, the file did not land in your account.
3. The raw `body` contains **`"parentId":"..."`**. That is the proof of
   ownership — no `parentId` means it went to the anonymous pool.

Run this through `probe_upload.bat`, not `python -m tools.client_dist.ffhost`
directly. Both read the saved account id now, but the wrapper also prints which
account it's using so you can see at a glance that it took.

**Why the account matters mechanically:** the service has two upload endpoints.
`PUT /{name}` stores a file anonymously *even if you send an auth token*, and
`PUT /{parentId}/{name}` puts it in your account. Sending the token to the wrong
one silently produced anonymous 4-day uploads with an empty account. The tools
now look up your root directory and use the second form automatically.

A missing expiry field is better than a 4-day one, but it is not a *promise* of
permanence — they may simply not expose the date for owned files. Keep running
`verify` on the schedule below rather than assuming payloads live forever.

### Pick a closer storage location (do this before Step 3)

Uploads default to **Eastern Europe**, which is a long way from you and your
players. Payloads are uploaded once and downloaded by everyone, so this is felt
on every install. Your account offers:

| id | region |
|---|---|
| `12brteedoy0f` | Eastern US |
| `95542dt0et21` | Western US |
| `m8sx6tb1ngx0` | Western Europe |
| `3eb9t1559lkv` | Central Europe |
| `5urmb0o0baxx` | Eastern Europe (current default) |
| `g65gmc5rfv2c` | Asia-Pacific |

Save your choice once and every command picks it up:

```
echo 12brteedoy0f > dist\ff_location_id.txt
```

Then re-run `probe_upload.bat` and check the `locationId` in the raw body
changed. Moving this later means re-uploading everything, so set it now.

If `resolved` says `FAILED`, stop — the site changed its download flow. Send the
output over and it's a small fix to `tools/client_dist/fflink.py`.

---

## Step 3 — Upload the real client

```
publish_update.bat publish --version 1.0.0 --game-server 26.96.33.168:7198 --changelog "First release"
```

This re-stages the client (about 25 seconds), packs it into four pieces, and
uploads roughly **535 MB**:

| piece | size |
|---|---|
| `core` — the game code | 3.3 MB |
| `resources` — phase files, models | 462 MB |
| `runtime` — Panda3D | 70 MB |
| index — file list | 2.4 MB |

How long depends entirely on your upload speed — anywhere from 20 minutes to a
few hours. Leave the window alone until it prints a box saying `Published 1.0.0`.

If your connection drops partway, just run the exact same command again.

---

## Step 4 — Put the manifest on GitHub

```
publish_update.bat pointer --gist
```

Prints:

```
Manifest URL (put this in the launcher config):
  https://gist.githubusercontent.com/metalgalacticunicorn/SOMEID/raw/manifest.json
```

**Copy that whole URL.** You need it in Step 5, and it never changes again —
every future update reuses the same gist.

This file is only a few KB of version numbers, hashes and links. No game data
goes to GitHub.

---

## Step 5 — Build the launcher

```
build_launcher.bat --manifest-url PASTE_THE_URL_FROM_STEP_4
```

Takes about a minute. Produces:

```
dist\launcher\ToontownLauncher.exe
```

**You must do this step** — the exe currently sitting in that folder was a test
build with a placeholder URL and is missing the download code. Don't hand out
the old one.

---

## Step 6 — Give it to a player

Send them:

1. The file `dist\launcher\ToontownLauncher.exe`
2. One access key, from `manage_keys.bat` → *Generate new keys*

They also need **Radmin VPN installed and joined to your network** — that's the
only way `26.96.33.168` is reachable. Same as your existing brother-client setup.

What they do:

1. Put the exe in its own empty folder (it creates a `client` folder next to
   itself and downloads about 950 MB into it)
2. Run it, wait for the download — first run only
3. Press **PLAY**
4. In the game, click **Create Account**: pick a name and password, paste the
   access key, Submit
5. From then on it is just name and password — the key is spent and never
   needed again

### What the key and the machine lock do for you

One key makes **one** account, and the account remembers which key made it, so
revoking that key locks that person out — that is your ban button:

```
manage_keys.bat            (menu: generate, list, revoke)
```

The new account is also pinned to the computer that made it, so it cannot be
handed to somebody else. Two normal things break that — a new PC and a Windows
reinstall — and both are fixed with:

```
python tools\manage_accounts.py list
python tools\manage_accounts.py pin theirname --hwid <id>
```

The id is in the UberDOG console line that refused them, or they can run
`ShowMachineId.bat` in their game folder and send it to you.

To make an account for someone by hand, without spending a key:

```
python tools\manage_accounts.py create theirname --level NO_ACCESS
```

---

## Shipping updates after this

Two commands, and **no new exe**:

```
publish_update.bat publish --version 1.0.1 --game-server 26.96.33.168:7198 --changelog "what you changed"
```

```
publish_update.bat pointer --gist
```

Bump the version number each time (1.0.1, 1.0.2, …) — it refuses to reuse the
current one. Only changed files upload: for a code-only change that's about 3 MB
and a few seconds, because the unchanged `resources` and `runtime` pieces are
reused as-is.

Players get it on their next launch. Allow a few minutes for GitHub's cache.

### If an update changes the DC file

Bump `server-version` in **both** `etc\Configrc.prc` and
`astron\config\astrond.yml` so they match. Astron then refuses stale clients
outright instead of letting them connect and misbehave.

---

## Keeping payloads alive

Free files start on **8 days**, gain 2 days per download (60-day ceiling), and
become **permanent at 30+ downloads in 60 days**. Separately, a free account
includes roughly **500 MB of permanent storage** — uploads inside that allowance
never expire at all.

For the 1.0.0 release that worked out well: `core` (3.3 MB) and `resources`
(462 MB) are permanent, and only `runtime` (69 MB) and the `index` (2.4 MB) carry
an expiry. See exactly where you stand any time:

```
publish_update.bat verify
```

```
publish_update.bat keepalive --times 0
```

The second one lists which payloads expire and how much transfer a refresh would
cost, without downloading anything.

**To make the expiring ones permanent**, download them 30 times:

```
publish_update.bat keepalive --times 30
```

That only touches payloads that actually expire — about 2.1 GB of self-download
for the current release, not 16 GB. Crucially it **keeps the existing URLs**, so
you do not need to touch the gist afterwards.

If something has already died, `republish` re-uploads it and re-signs:

```
publish_update.bat republish
```

That mints *new* links, so follow it with `publish_update.bat pointer --gist`.
Prefer `keepalive` while files are still alive; keep `republish` for recovery.

### Output is logged now

Every `publish`, `republish`, `verify` and `keepalive` run also writes to
`logs\client_dist\<command>.log`. If the console closes during a long upload —
which it did once — the record is still there.

---

## Managing access

```
publish_update.bat keys
```

```
publish_update.bat keygen --label "Friend's name"
```

```
publish_update.bat revoke "Friend's name"
```

Issuing or revoking takes effect on the next `publish` or `republish` — that's
what rewrites the key list inside the signed manifest.

---

## If something breaks

| Symptom | Cause and fix |
|---|---|
| `'python' is not recognized` | You're not using the `.bat` wrappers, or not in `B:\open-toontown-develop`. Reopen cmd via the address-bar trick. |
| Probe says "uploading ANONYMOUSLY" | `dist\ff_account_id.txt` is missing or empty. Redo Step 1. |
| Probe `resolved : FAILED` | The site changed its download flow. Needs a small fix in `fflink.py`. |
| `gh: command not found` at Step 4 | GitHub CLI not on PATH. Reopen cmd, or reinstall GitHub CLI. |
| Player: "could not reach the update server" | Gist URL unreachable, or you skipped Step 4/5. |
| Player: "that access key is not recognised" | Typo, or the key was never issued. Check `manage_keys.bat list`. Keys are live the moment you mint them — nothing to publish. |
| Player: "already been used to make an account" | One key, one account. Mint them another. |
| Player: "only be used on the computer it was created on" | They changed PC or reinstalled Windows. `manage_accounts.py pin <name> --hwid <id from the UberDOG log>`. |
| Player: "this account has been suspended" | Their signup key is revoked. That is what revoking does. |
| You: "bad password" and you know it isn't | Was the old key binding. Fixed — the server now sends the real reason and the login screen shows it. |
| Player's download fails repeatedly | Payload probably expired. Run `verify`, then `republish`. |

To check the whole system is healthy at any time:

```
ppython tools\test_client_updater.py
```

57 checks, no network needed.
