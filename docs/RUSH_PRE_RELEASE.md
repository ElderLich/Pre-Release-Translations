# Rush pre-release cards

## Translator workflow

Open your usual locale `AutoPR.py` and select the **Rush** tab.
**Pull published** fetches the latest Pre-Release Translations commit and merges
its workspace into `<LANG>/Rush/raw2/rush-pre-release.cdb` in your local
translation folder. It reads the fetched commit even if local repository changes
prevent a fast-forward. **Fetch Rush updates** also fills missing EN/FR/JP fields
from the web using source snapshots inside Pre-Release Translations. When the
configured Rush source and locale databases are installed (including the usual
`ygopro-rush-duel` and `MDPro4_Data` sibling checkouts), Fetch first obtains the
latest published repository commit and fast-forwards when Git can preserve the
local work. It then fast-forwards the upstream source and reconciles only the
selected locale's workspace and package. English and its Thai fallback are built
together. Use **All locales** for an intentional local rebuild across languages.
New cards therefore appear even before Yugipedia has text: their Chinese upstream entry remains
available for translation, while incomplete localized packages keep their
last-good release. A dirty or diverged checkout that cannot fast-forward stays
intact, with the reason reported in the log. The subsequent upstream reconciliation
preserves reviewed local text and keeps newer source cards. Without those local
sources, Fetch retains the published-only flow and requires a clean `main`
checkout. `rush-refresh --no-pull-first` explicitly uses the current published
workspace without fetching either repository. Use **Open Database in DataEditorX** to edit the local
file, then use **Upload workspace & push to GitHub** when your locale's translations are ready. The
existing GitHub workflow obtains Rush sources, translations and shared artwork
and builds all packages. Translators do not need local upstream repositories or
the maintainer's paths.

Local edits survive refreshes; upstream additions/removals/gameplay are merged
from the published workspace. Conflicting text changes stop for review in
`Rush/Reports/sync.json`. Thai text follows EN, and ZH-CN is upstream-managed;
those two workspaces are reference-only. Korean text remains translator-owned.
See [Translator Workflow](TRANSLATOR_WORKFLOW.md) for the full update/merge flow.

The source paths and all-locale commands below belong to the maintainer workflow
available under **All locales**. They are not translator prerequisites.


Rush has its own packages and workspaces. The standard Super-Pre package flow remains available alongside the locale Rush tools.

## Maintainer all-locale builds

Open any locale's `AutoPR.py` in `Super-Pre Translations`, then select **All locales**. The same window also keeps the standard MyCard, upload/push
and workspace pull actions on its **Standard** tab.

- **Fetch Updates & Build All Locales** fast-forwards the configured
  `ygopro-rush-duel` checkout from `origin/master`, then runs the existing Rush
  sync for all eleven locales. A dirty checkout, another branch, or local-only
  commits stop the fetch without stashing, resetting or discarding anything.
- **Build All Locales** rebuilds using the current local source files after
  translation, prompt or artwork edits. It can optionally skip web text sources.
- Select a locale in the report table to open its workspace or `report.json`.
  The **Shared Artworks** button opens the common artwork folder.

Source and locale database paths are remembered in `.transsuperpre_local.json`
beside the local language folders. Defaults are the sibling `ygopro-rush-duel`
and `MDPro4_Data/Data/locales` folders. A saved path to a missing sibling
`MDPro3_Data/Data/locales` is repaired when the renamed folder exists; existing
checkouts and custom paths are preserved. The window shows a live log and stays
responsive; duplicate Rush builds are blocked across locale windows.
Rush builds save locally and never commit or push. Review the generated outputs
in GitHub Desktop and publish when ready. Existing translation gates, removals,
Thai/English equality and exact inventory exclusions apply to both buttons.

The GUI lives in `Tools/prerelease_gui.py`; installed `AutoPR.py` wrappers load
it from the configured repository, so future GUI updates need no wrapper copy.
`AutoPR.py --menu` retains the old numbered interface.

## GitHub source downloads

The Rush release and the daily freshness check use `windows-2025` with Git Bash.
In December 2026 both the Git clone and the archive API returned HTTP 403 on
AWS-hosted Linux runners while Azure-hosted runners fetched the same project.
[GitHub hosts Windows runners on Azure](https://docs.github.com/en/actions/concepts/runners/github-hosted-runners#cloud-hosts-used-by-github-hosted-runners).
The release job disables Git line-ending conversion so the Lua files in the
packages and the source fingerprint match the upstream bytes.

The workflow and daily freshness check use the project's advertised HTTPS URL,
`https://code.moenext.com/mycard/ygopro-rush-duel.git`. `git.moenext.com` is its
SSH hostname; it does not serve the HTTPS clone used by GitHub runners.
`.github/scripts/fetch_rush_sources.py` fetches fresh shallow checkouts of Rush
and only the `Data/locales/*/rush_cards.cdb` seed databases, with three attempts.
Connections may stay below 1 KiB/s for up to 60 seconds before retrying.
Each clone and sparse database transfer has a five-minute limit, with 15- and
45-second pauses between attempts. Both repositories share a 15-minute download
budget so the 30-minute workflow retains time for packaging. Tags are skipped.
If the Rush Git transfer fails, the remaining attempts use the same server's
GitLab archive API. Each attempt resolves the current `master` commit and
downloads its exact archive. The archive root, required files, entry paths and
sizes are checked before accepting it; its commit is recorded in the build's
source receipt. GitHub translation databases continue to use sparse Git clones.
Timeouts terminate Git workers before partial attempts are discarded. Required
source files are checked, and existing checkouts are never overwritten. A source outage stops publication
instead of building packages from an old cached patch.

## Run locally from a terminal

Install Pillow in the Python environment used for Rush artwork validation and rendering. From the Pre-Release Translations repository:

```powershell
python -m pip install Pillow
python Tools/rush_prerelease.py sync --source-root "D:\Programs\GitHub\ygopro-rush-duel" --translations-root "D:\Programs\GitHub\MDPro4_Data\Data\locales"
```

The source checkout's `RD Patch.cdb` determines the active card IDs, gameplay
data, and original Chinese text. Update that checkout first when importing a
new upstream release. The command does not pull, push, or publish to GitHub.
Paths are arguments and do not need to match the maintainer's machine.

## Files to edit

```text
Shared/
  Rush Artworks/<card ID>.jpg or .png
  Rush/Pre-Release Mappings.csv            Rush printing passwords and CIDs
  Rush/config.json
  Mappings.csv                            shared card-name bindings
  Rush/source.json                         generated source receipt

<LANG>/
  Rush/
    Workspace/rush-pre-release.cdb         translator input
    Base Files/rush-pre-release.cdb        generated original source
    new_cards - exclusive.json             current cards sorted by CID for Duel Links
    report.json                           translation and artwork gaps
  rush-pre-release.ypk                     generated game package
  rush-pre-release.json                    generated card data
  rush-version.txt                         changes only with package content
```

### Duel Links exclusive card text

Every Rush sync rebuilds each selected locale's `Rush/new_cards - exclusive.json`
from the active patch and its localized workspace. Each record contains `id`,
`name` and `effectText`. IDs sort numerically. A retired printing disappears on
the next sync, including when its locale's game package is waiting for review.
Cards awaiting a name, effect, or changed-source review are listed in
`Rush/report.json` and enter the export when resolved. A pending game prompt
alone does not hold a card's name and effect. Thai follows English.

Edit `Shared/Rush/Pre-Release Mappings.csv` to assign a printing's identifiers.
`Password` is the active card ID in the source CDB. Fill `Pre-CID` to reserve a
temporary ID, then fill `CID` yourself when you know the official printing ID.
Keep the original Pre-CID to identify the printing in earlier pre-release exports. You may
reserve a Pre-CID with a name before the password is known, then fill in its
password when assigned. Different printings may share a name and must have
distinct IDs. The builder checks duplicate reservations. New passwords without
an assignment receive their own password as a temporary Pre-CID. The sheet
retains retired rows for later promotion. Commit sheet edits to trigger the
regular Rush workflow, or run the local sync command above.

The companion `Card Replace Database Rush` workspace maintains base printing
CIDs in `Data_Rush.json`, alternate artworks in `Data_Rush_Alternate_Artwork.json`
and Over Rush printings in `OverRush_Art.json`. Consult these maps when identifying
an existing printing.

The Duel Links `MergePreRelease.py` importer writes to the maintained databases,
CID maps and locale JSON only after the printing leaves the upstream patch and
all current packages, and the mapping row has a password and an official CID.
The importer recovers the last verified ten-locale publication from local Git
history, including each locale’s prompts, and keys the canonical text by the
official CID. A password or Pre-CID in these active exports is a temporary key.

Translate names, effect descriptions, and `str1` through `str16` in the
workspace CDB. Gameplay columns are always refreshed from the patch, so edit
those upstream. Existing workspace translations are preserved. Fields still blank or identical
to the original source are filled when newer seed translations become available.
The first import
reuses `rush_cards.cdb` from each published locale, including localized names in
effect prompts. Thai deliberately uses the English workspace and has the exact
same package bytes. Simplified Chinese uses the source text. For an alternate
printing with the same verified name, effect and prompts as its base card,
`Shared/Rush/config.json` can record its native alias and reviewed text hash
under `reviewed_text_reprints`. The builder then copies the base card's
existing locale text and prompts from the usual translated database. Seedless
rebuilds use the printing's saved workspace text. The upstream CDB still owns
the printing's ID and gameplay, and its original text stays in `Rush/Base Files`.
A changed native alias or source text returns the printing to normal review.

For an artwork-only reprint that already has a translated base card, add its
confirmed Japanese street date as `release_date` in the reviewed printing record.
Reserve its Pre-CID in the mapping sheet and keep the approved normal square,
card and layer in the artwork Workbench. Before that date the original CDB
snapshot still includes the upstream printing. The workspace, exclusive JSON,
game package and shared artwork folder contain only eligible printings. A Lua
dependency can still be required by another active card.

The build admits the printing on its release date in Japan if its password is
still in the upstream patch. The daily workflow checks the next release date
even when the upstream commits have not changed. If upstream has already
promoted the printing out of the patch, it follows the regular released-card
workflow. Run the normal sync with `--artwork-workbench "<Artworks/Workbench>"` to import an eligible reviewed
square from its recorded Workbench path. The file must match its approved hash.
A runner without the Workbench lists missing artwork in the usual locale report.

Prisma (KP28 printing `120313001`, reserved Pre-CID `25000`, base `120272065`) becomes eligible
on **13 February 2027**. The three new Vampire cards in the same set remain
active. [Official set announcement](https://yu-gi-oh.jp/news/kotvn7crvm/).

The shared patcher reads its Rush prompts from
[`Tools/rush_prompt_catalog.json`](../Tools/rush_prompt_catalog.json).
Look up the normalized Chinese prompt to find its eight translations, review
status and any equivalent Chinese spellings under `aliases`. Entries for card
names and embedded effect text carry a `skip` reason. To change a Rush prompt,
edit its catalog entry. For a `{CARD}` reference, fill the target card ID or
`self` in the matching `strN` column of `Shared/Mappings.csv`.
Unresolved `{CARD}` placeholders stop publication and appear in `report.json`.
Translator corrections take precedence. Rush sync does not rewrite the published
base `rush_cards.cdb` files.

In the linked local workspace, run `5. Strings Patcher/PatchMenu.py` and choose **5** to
extract the current Standard and Rush Chinese and English text. The menu reads
the two Standard locale `cards.cdb` files, the Rush checkout's `RD Standard.cdb`,
`RD Alternate.cdb` and `RD Patch.cdb`, and the English `DBs/en/rush_cards.cdb`.
On overlapping Chinese Rush IDs, Patch takes precedence over Alternate, then
Standard, including empty prompt slots.

Open `5. Strings Patcher/Exports/Rush/prompts.csv` and filter by card ID or `slot` to compare the
original Chinese with the English reference. Search the catalog for the value
in `catalog_key` to edit the corresponding prompt. `paired` means both sources
have text at the same ID and slot. `missing_en` and `missing_zh` identify gaps
in those source files. Use the card text and script to verify the meaning of
a slot. Extracting again replaces these generated CSVs.

`5. Strings Patcher/Exports/OCG/prompts.csv` provides the same comparison for Standard.
Both export folders include `texts.csv` (Chinese) and `texts_en.csv` (English)
with names, descriptions and all sixteen prompt slots. The local patcher records
new and changed source slots in `Reports/<format>/source_changes.csv`.

New untranslated cards stay in every workspace and appear in `report.json`.
Changed source descriptions/prompts require review when the corresponding
translated fields have not changed since the last successful publication.
A leading Rush print-code line (for example `RD/KP27-JP063`) identifies the
printing rather than its effect. New review baselines exclude only that anchored
line. Rule text, names and prompts still require review. Older reports with
only full-field hashes can use their saved native CDB snapshot when its hashes
match that publication. Otherwise a changed source field remains pending until
a translator reviews it.

When a source correction leaves an existing translation accurate, a maintainer
can confirm it once through the Python builder. Compare the script, printing
and both text rows first. Pass a `frozenset` of
`FieldReview(lang, field, source, translation)` to `synchronize` as
`reviewed_fields`. Use the lowercase builder language, the individual field
name and the complete reviewed `texts` tuples including their IDs. A different
row, locale or field still needs review. The builder keeps all pending text
checks and records the usual new baseline only after a successful build.
Automatic builds never supply reviews.

For an otherwise translated prompt with an exact `self` mapping, Rush can replace
one quoted Chinese source-card name with the existing localized name. Other
Chinese text, ambiguous references and translator-authored wording stay intact.
Automatic name repairs do not count as approval of an upstream prompt change.
Each completed locale publishes independently. A ready Spanish translation,
for example, updates its package immediately even while German or English still
needs review. An unrelated prompt change does not approve a changed effect
description. Pending locales retain their last published review baselines and
packages; their workspaces and reports are saved for translators to complete.
If upstream also retired cards, those IDs are pruned from each pending locale's
last-good package/JSON and its version advances. Retained cards keep their
previously published text and scripts. Untranslated new rows never enter those
retirement-only packages. Pure additions with translation gaps leave that
locale's previous release bytes untouched.

Thai uses the English fallback: selecting either EN or TH rebuilds both, and
Thai follows English translation/review readiness and has the same package bytes.
The Actions summary distinguishes published, already-current and pending locales.
Each changed Rush package also gets an annotated Git tag such as `EN_Rush-v1`,
`ES_Rush-v1`, or `ZH-CN_Rush-v1`. Every locale has its own counter, starting at 1
and increasing only when its package changes. These counters are independent of
the standard `EN-v...` tags and the client-facing `rush-version.txt` timestamps.
Workspace/report-only updates and unchanged packages create no tags; retirement-only
package updates do. Existing packages are not tagged retroactively. The workflow
pushes the package commit and all its tags atomically, then links the published
tags in the Actions summary. These are Git tags, matching the standard workflow;
no separate GitHub Release entries or release assets are created.
Pending translation is a normal successful `sync` outcome; invalid databases,
missing scripts and other build failures still fail the job before releases are
written. The shared source receipt lists only ready locales as built and records
pending counts, so the daily dispatcher continues checking unfinished work.

## Automatic names and card effects

The normal `sync` command now fetches missing names/effects automatically for
English, French and Japanese before applying the existing PromptPatcher
and mappings. Pass `--offline` to use only the local workspaces and translated
seed databases. Existing translator edits take precedence; fetching never
adds card IDs beyond `RD Patch.cdb` or rewrites gameplay columns.

- English and French use [Yugipedia's MediaWiki API](https://yugipedia.com/api.php).
  French reads `fr_name`, `fr_text`, `fr_requirement`, `fr_materials` and
  `fr_condition`, not English fallbacks. If French fields are incomplete, the
  importer uses [CodexYGO's public API](https://codexygo.fr/api/card/v1/docs/?lang=en)
  with `format=rush`. When English names differ (such as Mad Rare/Mad Rhea or
  Praime/Prime), bounded searches using words from the title find candidates.
  Both the verified Yugipedia identity and Rush flag must still match.
  French requirements, materials, continuous effects, choices and Maximum
  ATK are preserved; partial translations stay pending.
- Korean is translator-managed. No Korean web text is fetched; existing Korean
  workspace translations and reviewed Korean locale seeds are preserved. New
  untranslated cards stay pending until the translator supplies them. Upstream
  inventory/gameplay updates, removals and translator-owned PromptPatcher entries
  still apply. `KR/Rush/source_text.json` explicitly reports manual mode.
- Japanese uses [ocg-card.com's Rush lists](https://ocg-card.com/list_r/).
  Examples are [Limited Pack Remastered Edition](https://ocg-card.com/list_r/lp01/)
  and [Cross Art Collection](https://ocg-card.com/list_r/ca01/). This is a
  community card-list site, not a Konami service. The fetcher preserves
  fusion materials, Maximum ATK, conditions and continuous/choice effects.
- The first line of the native patch description supplies the printed code.
  For an alternate printing, the build follows its native CDB alias and checks
  the Chinese name and complete rules against the original printing. It publishes
  the verified original code in the source receipt for translator refreshes.
  Conflicting printed codes and unverified aliases stay unresolved. Review the
  source report or supply a translation in the locale workspace.
- Yugipedia redirects and Japanese rows must list the verified code.
  The two `ocg_slugs` in `Shared/Rush/source_mappings.json` identify sets
  whose Japanese list pages use shortened names.

`<LANG>/Rush/source_text.json` records fetched field sources and unresolved
matches, including missing localized fields, unverified identities and request
failures. `report.json` remains the publication gate. Required missing French or
Korean text blocks publication until a real translation is supplied. The daily
dispatcher retries pending reports even if the Rush upstream revision has not
changed; completed unchanged packages still skip their build.

A live check on 2026-10-11 found complete French source text for all 90 playable
patch cards: five from Yugipedia and 85 through the CodexYGO fallback. English
and Japanese had also matched all 90. These checks do not overwrite existing
translations. Korean automatic fetching is disabled. Future cards remain pending
if their sites have not published complete text; manual translations and locale
seed CDBs remain valid inputs.

The per-language Rush refresh performs the same missing-field lookup using
`Shared/Rush/source.json` and `<LANG>/Rush/Base Files/rush-pre-release.cdb`. It needs
no source checkout or artwork folder. Its local `Rush/Reports/source_text.json`
records the latest source lookup; the package build report remains the last
published build state. Use `rush-refresh --offline` to skip web lookups.

All Rush output descriptions, including preserved workspace translations, use separate `[REQUIREMENT]` / `[EFFECT]` lines for Latin languages, localized
equivalents and one line per bullet option. Japanese, Korean and Chinese retain
native `【】` headings. Compact Latin brackets avoid the full-width glyph padding. Summoning requirements,
Maximum ATK, quoted `[L]`/`[R]` names and effect calculations remain intact.
Formatting changes preserve wording and are committed to workspaces only once
source-review checks pass; formatting alone cannot approve a changed effect.
Unknown wiki templates are reported as unavailable rather than silently losing
part of an effect.

## Shared artwork

Put prepared square Rush artwork crops in `Shared/Rush Artworks`, named after
the **game card ID**, such as `120313019.png`. Shared squares and the pictures in
the YPKs are 512 × 512. The 920 × 920 RGB PNG masters stay in the artwork
Workbench. Rush Artworks exports 512 × 512 copies and preserves an existing
JPEG or PNG filename. The package builder checks the dimensions and preserves
the Shared file bytes. A scheduled printing with approved artwork also gets a
512 × 512 copy when its release date arrives.

Every locale package contains the same images at
`Picture/Rush_Arts/<card ID>.jpg` (or `.png`). MDPro4's existing Rush artwork
loader checks game IDs before CIDs, so a new patch card works before the next
CID mapping update. Only images for the active patch are included. After a
successful sync, artwork for retired card IDs is also deleted from this shared
folder. Retirement is determined from the previous source receipt, existing
workspaces and explicit retired-ID exclusions, compared with the validated current
patch. Artwork prepared for IDs that have never been imported is retained.
Cleanup runs for pending translation builds too, after package validation; an
invalid source or failed build does not delete artwork. The command output and
Actions summary report deletions, and GitHub Actions commits them with the build.
Duplicate JPG/PNG files for one active ID cause a clear error.

Initial import: 89 prepared 512×512 artworks. `120309029` (Nehime the Dimensional
Sworn Ally, Neuron CID 23921) still has no prepared artwork; the report keeps that
gap visible. The simulator name helper `120000011` does not require artwork.

## Exact inventory and removal

The current patch has 93 rows. The packages contain 91: `120307059` and
`120307060` are the two explicitly retired duplicate printings from the approved
sheet inventory, whose surviving IDs are `120231024` and `120238001`. These
reviewed exclusions are in `Shared/Rush/config.json`. New exclusions must be
deliberate; the tool never removes a card just because its name, alias, or
artwork matches another card.

When a card leaves `RD Patch.cdb`, the next reconciliation removes it from every
workspace, generated CDB/JSON, and YPK. Packages are rebuilt from scratch, so
unused card scripts and artwork cannot linger inside old archives. A script
still needed by another active card remains as a dependency. An empty valid
patch produces a valid empty card database and a new package version, allowing
clients to clear the previous pre-release cards.

Patch scripts, alias scripts, explicit Lua dependencies, and shared `RD*.lua`
modules are included. The generic `special.lua` initializer is owned by the
client and is not overridden. Missing required effect scripts stop the build.

## GitHub automation and game URLs

The dedicated Rush workflow builds all locales and commits outputs locally on
the Actions runner before its existing authorized workflow push. The daily
dispatcher checks pending locales, recorded source and translations revisions plus
the shared artwork, inventory configuration and workspace databases before
starting a Rush build. Pushing those release inputs also starts a Rush build.
Python, mapping and prompt catalog updates take effect on the next build. To
apply them immediately, run the Rush workflow manually. An unchanged run has
identical CDB, ZIP, JSON, and version bytes.

The game consumes these stable paths on the repository's `main` branch:

```text
https://raw.githubusercontent.com/ElderLich/Pre-Release-Translations/main/<LANG>/rush-pre-release.ypk
https://raw.githubusercontent.com/ElderLich/Pre-Release-Translations/main/<LANG>/rush-version.txt
```

Folders: `EN`, `DE`, `ES`, `FR`, `IT`, `JP`, `KR`, `PT`, `TH`, `ZH-CN`, `ZH-TW`.
The new links become downloadable after the changes are pushed. Local generation
does not make unpushed files available online.

## Checks

```powershell
python -m unittest discover -s Tools/tests -v
python -m unittest discover -s .github/scripts -p "test_*.py" -v
```

Tests cover source removals across locales, empty patches, exact exclusions,
preserved translator edits, Thai/English equality, missing-translation publication
blocking, script closure, duplicate artwork, source-text review, deterministic
no-op runs, and the daily dispatcher's input fingerprint.

## MDPro4 update settings

The normal Simplified Chinese prerelease source still uses the upstream
`PrereleasePackUrl` and `PrereleasePackVersionUrl` settings. The other ten
languages use `TranslatedPrereleasePackUrl` and
`TranslatedPrereleasePackVersionUrl` templates, with `{locale}` expanded to the
repository folder. Rush uses its separate `RushPrereleasePackUrl` and
`RushPrereleasePackVersionUrl` templates for all eleven locales. Existing custom
locale URLs can be retained through `PrereleasePackOverrides`, keyed by the
full locale code such as `en-US`. The normal and Rush packages and installed
version settings are independent.


## 25 October 2026 package repair

The previous packages were empty in several locales because their old inventory
had retired while untranslated new rows prevented the next complete release.
The shared artwork loader was working; no current rows meant no matching images
could be included. Completing the translation inputs restores the full packages
without disabling the existing publication gate or restoring retired cards.

The local build against Rush source `58714a10` contains 100 card rows, 132 script
files and all 97 available shared illustrations in each of the eleven packages.
The new source cards `120310024` and `120310100` still have no shared illustration;
they remain in `missing_artwork`. English and Thai packages are byte-identical.
These outputs are prepared locally; this repair does not publish them.

- Completed German and Portuguese text for the active inventory, retaining
  existing localized names where available. New unreleased names are fan
  translations, not claims of official European localizations. Completed the
  missing French Ritual Spell/Sengenjin names and text, and normalized existing
  Traditional Chinese text to traditional characters.
- Added 22 current prompt templates in eight translation languages and 17 exact
  card-reference mappings. The Mad Rare Amy/Beeko level prompt follows the current
  scripts' numeric selector; obsolete individual level choices were removed.
  Seed backfill now leaves absent source prompt slots empty instead of restoring
  retired choices from older full-card databases.
- `120000012` (绳之遗物, **The Legacy of Zeil**) is a name-only helper used by
  `c120310021.lua`, `c120310022.lua` and `c120310025.lua`. It has no physical card
  artwork and is classified with the other system identities.
- `120310069` is **Sengenjin**, verified by the `RD/KP27-JP069` printing on
  [its source page](https://yugipedia.com/wiki/Sengenjin_%28Rush_Duel%29).
  The page identifies a non-Effect Ritual Monster with no printed text. The
  importer now keeps that known name with an empty fetched description; it does
  not invent an effect or discard the name. Incomplete Effect Monsters and
  missing French names still remain pending. The existing set-number placeholder
  is retained in the workspace where there is no printed description.
- All 132 GUI catalog keys were already present in the ten non-English catalogs;
  an audit of direct GUI translation lookups found no uncovered keys.

Validation: 55 Rush tests, 28 source-text tests and 12 GUI/workflow tests passed.
Real archive checks cover SQLite integrity, the exact active ID set, matching
JSON, script closure, byte-identical shared images and the EN/TH fallback.
The eleven game/companion `rush_cards.cdb` pairs receive text-only updates for
these active IDs; their gameplay data and all other text rows are preserved.

## 9 November 2026 update repair

The live Rush remote advertised `f2e89063a9eff61d979b5acd9436596704f3c395`.
The isolated snapshot of that revision contains 54 cards.

The updater was running, but nine locales were waiting at the translation gate.
Cosmostar the White Hole Polairy (`120311014`) lacked the `str2` binding to
`120261058` and the `str3` self binding. Paletta (`120312001`) introduced three
untranslated prompt templates. Those templates now cover all eight patcher
languages. German, Portuguese, Italian and Korean also needed six names/effects;
Spanish needed the two Promotion Pack 2027 cards. These manually supplied names
are fan translations using the existing locale terminology. Automatic web text
lookup remains limited to English, French and Japanese; future missing text in
the other locales still needs translation before publication.

The six new Traditional Chinese rows and their prompts were reviewed manually;
the report's Chinese exemption had allowed Simplified Chinese to pass. The saved
Japanese Cosmos Princess name and self prompt also contained a scraped
`（新イラストもあり）` annotation, which was removed. The current Japanese source
parser already excludes that annotation from fresh imports.

Source prompt review found that `120311014.str1` says Fusion Summon, although
`c120293045.lua` uses it for the effect that Special Summons from the Graveyard.
All editable locales now label that action correctly; Thai follows English and
the source-managed ZH-CN entry retains upstream text.

One upstream gameplay discrepancy remains: `script/c120312001.lua:11` registers
`cm.operation`, but the effect body at line 24 is named `cm.activate`, with no
alias connecting them. This requires an upstream script correction. The packages
retain the authoritative Lua bytes; the translation repair does not silently
change gameplay code.

Validation: all eleven packages contain the exact 54-card source inventory,
94 unchanged upstream script files and all 50 available shared artworks. All
locale reports have zero pending translation/review fields, and English/Thai
packages are identical. SQLite integrity, ZIP checksums, gameplay parity,
JSON/workspace/package agreement and local `Rush/raw2` synchronization pass.
The four missing artwork IDs are `120311003`, `120311005`, `120311009` and
`120311014`; they do not block package generation.

## 16 November 2026 Enemy Controller print code

Rush source `630429b5` lists `RD/LP02-JP026` in the Chinese description of
Enemy Controller (`120109070`). Its Saikyō Jump printing is `RD/SJMP-JP070`,
as recorded in the English, French and Japanese source-text reports.
The source-managed ZH-CN package carries the upstream header. The translated
descriptions begin with the activation requirement. [Japanese printing list](https://ocg-card.com/list_r/sj/)
