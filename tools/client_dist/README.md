# Distributing the Toontown client

A launcher players run, and the tooling you run to push updates to them.

You hand out **one file**: `ToontownLauncher.exe` (~10 MB). On first run it
creates a `client` folder beside itself and downloads the game — code,
resources, and the Panda3D runtime — into it. After that it checks for updates
on every start and downloads only what changed.

The launcher asks for nothing: check, download, Play. Accounts happen inside the
game, where the Create Account screen takes a one-time access key and pins the
new account to that computer — see [Access keys](#access-keys).

```
    you                                     player
    ---                                     ------
    build_client.py   stage a clean client
    publish_update.py hash, pack, upload  ->  fuckingfast.net  (payload zips)
                      sign the manifest   ->  gist / your box  (manifest.json)
                                                    |
                                              ToontownLauncher.exe
                                              verify signature, diff, patch, play
```

## Answering the hosting question directly

**Yes, fuckingfast.net works for the payloads, and that is how this is set up.**
It has a documented upload API, no size limit, and no speed cap. Two things
about it shape the design, and you should know both:

**1. It cannot host the manifest.** Every upload is a new immutable link, and
the launcher needs *one* URL that stays valid forever and whose contents change
each release. So the few-KB signed `manifest.json` lives somewhere permanent
(a GitHub gist, or your own box) and points at the fuckingfast payloads. The
manifest holds only hashes and links — no game assets — so it is uninteresting
to a takedown and costs nothing to host.

**2. Files expire — but less than feared, once set up right.** Their /help and
/pricing pages contradict each other; observed behaviour matches **/pricing**:
8 days to start, +2 per download (60-day cap), permanent at 30+ downloads in
60 days. Anonymous uploads are worse (~4 days), so always upload under an
account — put its id in `dist/ff_account_id.txt`. Note a Bearer token alone does
not claim an upload; see `ffhost.py`.

A free account also appears to include about **500 MB of permanent storage**:
uploads inside the allowance come back with no expiry field at all. On the first
real publish that made `core` (3.3 MB) and `resources` (462 MB) permanent, leaving
only `runtime` (69 MB) and the index expiring — conveniently, the expensive bucket
is the one that survives.

So the recurring chore is small:

```bash
python -m tools.client_dist.publish_update verify
```

If anything is dead, `republish` re-uploads the same bytes and re-signs the
manifest — no rebuild, no version bump:

```bash
python -m tools.client_dist.publish_update republish
```

`keepalive` can also pull payloads to push their expiry out, and their paid plan
removes expiry entirely if this gets annoying.

**How a download actually happens.** This took some digging, and none of it is
in their developer docs:

1. `GET fuckingfast.net/{id}` — the landing page carries the download control as
   `hx-get="/{id}/download?t=<base64(expiry_ms)>.<hmac>"`
2. `GET /{id}/download?t=<token>` with `hx-request: true` — answers `204` with
   `HX-Redirect: https://ts.fuckingfast.net/d/{id}?v=<signature>`
3. `GET` that URL — serves the bytes, with `Accept-Ranges: bytes` so it resumes

The step-3 signature is minted **per request** and expires, so it cannot be
stored. The manifest therefore records the permanent landing page from step 1,
and the launcher runs the resolve at download time (`fflink.py`, shared between
publisher and launcher). Every retry and resume re-resolves.

Two practical notes. Browser-ish request headers are mandatory — a request with
only a `User-Agent` gets a flat `403`, while adding the ordinary
`Accept`/`Accept-Language`/`Sec-Fetch-*` set makes it `200` from plain `urllib`.
TLS impersonation is *not* needed, which matters because the third-party
scrapers for this site all reach for `curl_cffi`, and that would have meant a
compiled dependency inside the launcher. And because step 1 parses HTML, it is
the piece most likely to break if they restyle the page — `fflink.resolve`
raises a message naming exactly what to re-check.

## One-time setup

```bash
# 1. Create the signing key. Back this up; losing it bricks every shipped launcher.
python -m tools.client_dist.publish_update init

# 2. Issue one signup key per player. They type it into the game's Create
#    Account screen, once; the download itself is open.
python -m tools.client_dist.publish_update keygen --count 5

# 3. First publish. Use --dry-run first to see it work without uploading.
python -m tools.client_dist.publish_update publish --version 1.0.0 \
    --game-server 26.96.33.168:7198 --changelog "First release"

# 4. Put the manifest somewhere permanent and note the URL it prints.
python -m tools.client_dist.publish_update pointer --gist

# 5. Build the launcher (needs: pip install pyinstaller).
python launcher/build_launcher.py --manifest-url https://gist.githubusercontent.com/.../manifest.json
```

Step 5 produces `dist/launcher/ToontownLauncher.exe`. Hand that to a player and
it downloads the game and starts it — no key, nothing to type. The key is for
the one time they make an account, on the game's own Create Account screen.

## Shipping an update

```bash
python -m tools.client_dist.publish_update publish --version 1.0.1 \
    --game-server 26.96.33.168:7198 --changelog "Fixed the Magic Lamp"
python -m tools.client_dist.publish_update pointer --gist
```

That is the whole loop. Players get it on their next launch. You do **not**
rebuild or redistribute the launcher — only when you change the launcher itself
or move the manifest URL.

### Release notes

Whatever you pass to `--changelog` is appended to a permanent history in
`dist/changelog.json`, which `pointer` pushes into the same gist as the
manifest. The launcher's news pane shows the newest 20 out of the manifest
itself and only fetches the archive when a player clicks *Show every release
since the beginning* — the archive is hash-pinned by the signed manifest, so an
edited copy is refused rather than shown.

Nothing needs migrating: the first publish after this landed rebuilds the
history from the manifests already in `dist/releases/`.

### Why updates stay small

The client is partitioned into three buckets, each zipped and uploaded
separately, each keyed by a hash of its own contents:

| bucket | holds | changes |
|---|---|---|
| `runtime` | Panda3D, `python/`, `direct/` | almost never |
| `resources` | `resources/` phase files, models | when you export art |
| `core` | `toontown/`, `otp/`, `etc/`, registries | daily |

If a bucket's contents are unchanged, the previous upload is reused and nothing
is sent. A code-only release uploads one small `core` zip plus a patch. On top
of that, each release gets direct patches from the last 3 versions, and a player
older than that fetches only the buckets holding files they actually need — a
player six versions behind with only code changes downloads `core`, not 1.1 GB.

## Moving the download link without re-shipping the exe

Drop a `launcher.json` beside `ToontownLauncher.exe`:

```json
{
  "manifest_urls": [
    "https://your-new-host.example/manifest.json",
    "https://gist.githubusercontent.com/you/OTHER_ID/raw/manifest.json"
  ]
}
```

These are tried **before** the URL baked into the exe, which stays as a fallback
for when the override is unreachable. Order matters: the launcher uses the first
URL that returns a validly signed manifest, so if the overrides were tried last,
an abandoned-but-still-live gist at the old URL would keep winning and the
override would silently do nothing.

It can also move the install location:

```json
{ "install_dir": "D:\\Games\\Toontown" }
```

**It cannot change the signing public key, and that is deliberate.** The key is
the trust anchor: it is the only thing that decides which updates are real. If a
file next to the exe could set both the URL and the key, then anyone who handed
your players a "fixed config" — or any malware that dropped one — could point the
launcher at their own manifest, signed with their own key, and the launcher would
verify it happily and install whatever code they liked. A wrong *URL* is
harmless, because the manifest there will fail signature verification. A wrong
*key* is total compromise. So the URL is configurable and the key is compiled in.

This means a new exe is only needed when the launcher's own code changes, or when
you rotate the signing key. Moving hosts does not require one.

## Access keys

Keys look like `TT-4KD9M-P2XQ7-WR3NF`, and a key is an **invitation to make one
account**. The download is open to anybody; the key is spent inside the game, on
the Create Account screen, once. After that the player logs in with the username
and password they chose and never needs the key again.

```bash
python -m tools.client_dist.publish_update keygen --count 5
python -m tools.client_dist.publish_update keys
python -m tools.client_dist.publish_update revoke TT-4KD9M-P2XQ7-WR3NF
# or, with a menu:  manage_keys.bat
```

Issuing and revoking are **live immediately** — no republish. The UberDOG reads
`access_keys.json` itself and re-reads it whenever the file changes, which it can
do because the check now runs on the server rather than in the launcher.

The account records which key created it, so **revoking a key locks that account
out**. That is how you remove one person without touching anyone else. Rules are
in `etc/Configrc.prc`:

| variable | default | meaning |
| --- | --- | --- |
| `want-access-key-gate` | `#t` | a key is required to sign up |
| `allow-account-creation` | `#t` | the signup screen works at all |
| `access-key-single-use` | `#t` | one key, one account |
| `access-key-revoke-locks-account` | `#t` | revoking locks the account it made |
| `want-hwid-lock` | `#t` | accounts are pinned to the machine that made them |
| `hwid-lock-legacy-accounts` | `#f` | also pin older accounts, on next login |
| `allow-legacy-playtoken-login` | `#t` | the passwordless `LOGIN_TOKEN` dev login |

`--access-gate` on `publish` additionally locks the *download* by key, as it used
to. Only worth it for a closed test where the files themselves should not
circulate: it means handing out the key twice for one account, and a player who
loses it cannot even reinstall.

### The machine lock

The account is pinned to the computer it was created on, and a login from
anywhere else is refused. The id is a hash of the Windows `MachineGuid` and the
system volume serial (`otp/login/HardwareId.py`) — no id of the player, nothing
that can be read back out of the hash.

Two normal things break it: a new PC, and a Windows reinstall. Fix either with:

```bash
python tools/manage_accounts.py list
python tools/manage_accounts.py pin <name> --hwid <their id>
python tools/manage_accounts.py unpin <name>
```

The id to paste is in the UberDOG line that refused them (it logs the presented
id in full), or the player can run `ShowMachineId.bat` from their game folder.

**Be clear-eyed about what all this is.** Keys and the machine lock both run
against values the client chooses to send, and the client is on the player's
machine — anyone willing to edit it sends whatever they like. They stop an
account being passed around a Discord. The password check is the part that holds.

### Admin, and the hole that used to be here

`LOGIN_TOKEN=<name>` used to log in with no password *and auto-create the account
if the name was unknown*, at `default-access-level`, which defaulted to
`SYSTEM_ADMIN` in code. Anyone who edited `PlayToontown.bat` could be an admin.

Now: unknown names are refused outright, `default-access-level` is `NO_ACCESS` in
both the config and the code, and a token login is only accepted for an account
already pinned to a machine. So `win32/start_game.bat` still goes straight in as
`dev` (pinned here, `SYSTEM_ADMIN` on the account) while the same trick on a
player's PC gets them nothing. Admin comes from the account record, never from
how the game was started.

Accounts are managed with `tools/manage_accounts.py` (`list`, `show`, `create`,
`password`, `level`, `pin`, `unpin`, `key`, `hwid`). `tools/create_account.py`
still works and still defaults to `--access-level SYSTEM_ADMIN`; pass
`--access-level NO_ACCESS`, or use `manage_accounts.py create`, which defaults to
`NO_ACCESS`.

## What the client does and does not contain

`build_client.py` copies everything except a blocklist, so a new root-level
registry ships automatically instead of quietly going missing. Withheld:

- `astron/` — including `databases/accounts.json`, every account you have
- `tools/` — including your signing key and the plaintext access-key list
- `data/`, `logs/`, `win32/`, and the dev-only trees
- `config/` — excluded wholesale, then only the files client code actually reads
  are added back. `admin_book_roles.json`, `redemption_codes.json`,
  `spellbook.json`, `districts.txt`, `boss_battle_waves.json`,
  `cj_contest_state.json` and `bot_*.json`
  are explicitly withheld even though client code names their paths
- server-only `Configrc.prc` variables (68 of them: `bot-*`, `district-*`,
  `accountdb-local-file`, `default-access-level`, …)
### Server code is shipped, and why

`--strip-server-code` exists but is **off by default**, because this codebase's
client/server split will not support it. Client modules import AI ones at module
level and *use them at import time* — `toontown/suit/SellbotBossGlobals.py`
builds a dict of `DistributedGagBarrelAI` classes at module scope,
`toontown/pets/PetBrain.py` imports `DistributedToonAI`, `GolfHoleBase` imports
`DistributedPhysicsWorldAI`. Nineteen such imports exist. Satisfying them drags
in their dependencies too, and the cascade reaches `toontown/bots` — so stripping
either ships most of the server anyway or produces a client that cannot start.

A client that runs beats hiding game logic, so the flag is opt-in and the build
**fails loudly** rather than shipping something broken. The real security
boundary was never stripping: it is the directory blocklist above, which keeps
out `astron/databases/accounts.json`, the signing key, the access-key list, the
admin roster and the redemption codes regardless of this setting.

The import check is what makes that safe. It statically resolves every import in
the staged tree, and it checks *imported names*, not just packages — `from
otp.uberdog import OtpAvatarManager` has to prove `OtpAvatarManager` itself is
present, not merely that `otp.uberdog` is. An earlier version only checked the
package, which shipped a 1.0.1 client that crashed on that exact line.

The Panda3D runtime is bundled and is not optional:
`toontown/battle/_preserved_pyc/` holds `cpython-39` bytecode for four battle
modules whose sources are gone, and its loader refuses any other Python.

## Forcing an update

Bump `server-version` in `etc/Configrc.prc` and the `version` in
`astron/config/astrond.yml` together. Astron's ClientAgent rejects any client
whose version string does not match, so old clients cannot connect at all —
useful when an update changes the DC file or a field's meaning.

## Testing

```bash
python tools/test_client_updater.py
ppython tools/test_account_signup.py
```

`test_client_updater.py` — 85 checks, no network: signing and tamper rejection,
key issue/revoke, fresh install, patch-not-full-download, bucket reuse,
deletions, repair after local corruption, far-behind players fetching only what
they need, corrupt-payload rejection, zip path-traversal refusal, and the
release-note archive (cap, recovery from `dist/releases/`, hash pinning). It also
fails if `launcher/ttlauncher/shared/` has drifted from `tools/client_dist/` —
run `python launcher/build_launcher.py --sync` after editing a shared module.

`test_account_signup.py` — 62 checks against the real `DeveloperAccountDB` with
a throwaway accounts file: signup key validity and single use, machine pinning
and rejection, revocation locking an account out, older accounts still working,
passwordless dev tokens, and every config switch above in both positions. Needs
ppython, because the gate reads Panda config variables.

To look at the launcher window without a server, a manifest, or an install:

```bash
python tools/preview_launcher.py
python tools/preview_launcher.py --shot dist/launcher_preview.png --press play
```

The window is a single painted image (`resources/launcher/launcher.png`) with
its controls hit-tested as rectangles of that render — the table lives in
`launcher/ttlauncher/skin.py`. After re-rendering the art or moving a rectangle,
re-bake the hover/pressed button states and copy them into the package:

```bash
python tools/bake_launcher_skin.py
python launcher/build_launcher.py --sync
```

To rehearse a release without uploading anything:

```bash
python -m tools.client_dist.publish_update publish --version 0.0.1-test --dry-run
python -m ttlauncher --headless --check --install-dir /tmp/ttclient \
    --manifest-url file:///B:/open-toontown-develop/dist/manifest.json
```

## Files

| path | what it is |
|---|---|
| `build_client.py` | stages a clean client tree, strips server code, verifies imports |
| `publish_update.py` | diff, pack, upload, sign, republish, keys, pointer |
| `ffhost.py` | fuckingfast.net upload API, keepalive, CLI probe |
| `fflink.py` | landing page -> signed download URL (shared with the launcher) |
| `manifest.py` | manifest schema, hashing, signing, verification |
| `accesskeys.py` | key generation, normalization, revocation |
| `ed25519_pure.py` | dependency-free signing (RFC 8032 self-test) |
| `access_keys.json` | your plaintext key list — never shipped |
| `../../launcher/` | the launcher players run |
| `../../dist/signing_key.txt` | **private.** Back it up. Never ship it. |
| `../../dist/ff_account_id.txt` | your fuckingfast account id, for longer expiry |
