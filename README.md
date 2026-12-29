# MDFlavours

The flavour catalog for the Dew Tracker app, published so the app can download updates.

App help: [Support](SUPPORT.md) · [Privacy policy](PRIVACY.md) · [Report a problem or flavour correction](https://github.com/OldGafferSoftware/MDFlavours/issues/new) · info@oldgaffersoftware.com

- `catalog.json`: the full catalog (released flavours only)
- `version.json`: a small file the app checks first, so it only downloads the catalog when it changed
- `scripts/validate.py`: run before every commit; checks the rules below and writes `version.json`

App versions 0.x read these through raw GitHub links (keep them working; people may stay on 0.x):

```
https://raw.githubusercontent.com/OldGafferSoftware/MDFlavours/main/version.json
https://raw.githubusercontent.com/OldGafferSoftware/MDFlavours/main/catalog.json
```

The catalog is refreshed each morning by a scheduled task. Each update is one commit, so the history is a record of every change.

From app version 1.1, the app reads the catalog from CloudKit instead. When `catalog.json` changes on `main`, the workflow `.github/workflows/publish-cloudkit.yml` runs `scripts/publish_cloudkit.py`, which copies the catalog to CloudKit and sends update alerts through Apple Push. It does nothing until the repo variable `CLOUDKIT_ENVIRONMENTS` is set. To resend alerts for the current catalog, run the workflow by hand with "Send update alerts again" ticked. Try `python3 scripts/publish_cloudkit.py --previous OLD.json --dry-run` to see the alert text.

## Format

```json
{
  "schemaVersion": 1,
  "version": 2,
  "generated": "2026-10-14",
  "count": 141,
  "license": "CC BY-SA 4.0",
  "attribution": "https://github.com/OldGafferSoftware/MDFlavours#attribution",
  "flavours": [
    {
      "id": "mountain-dew-baja-blast",
      "name": "Baja Blast",
      "notes": "Description shown at the top of the flavour screen",
      "status": "current",
      "markets": ["US", "UK"],
      "availability": "Where to find it, if not ordinary stores",
      "zeroSugar": true,
      "since": "2004",
      "update": "Short note on the latest status",
      "sourceURL": "https://…",
      "changed": "2026-11-13",
      "discontinued": false
    }
  ]
}
```

`status` is `current`, `limited` (on sale for a limited time), `retired`, or `null` when the current status isn't known. `discontinued` repeats `status == "retired"` for app version 0.1, which only reads that field. Every field except `id` and `name` may be `null`.

`changed` is the date (YYYY-MM-DD) this entry was last added or changed in the catalog. Its `update` note says what that change was. The app's "Recent changes" view lists flavours by this date. It is `null` for entries that haven't changed since this field was added on 2026-11-12 (earlier changes were filled in from the repo history).

## Rules

1. Released flavours only. No upcoming, rumoured or cancelled flavours, and no alcoholic products.
2. An `id` is permanent. Never remove or rename one: people's tastings are stored against it. A flavour that ends is marked `retired`.
3. Any change to `flavours` raises `version` by exactly 1, and every new or changed entry gets `changed` set to the catalog's `generated` date and a new `update` note saying what changed (for example "Back on sale in the UK, November 2026").
4. Run `python3 scripts/validate.py` before committing. It refuses a catalog that breaks these rules.

## Attribution

Many entries, and most `notes` text, are adapted from the Wikipedia article [List of Mountain Dew flavors and varieties](https://en.wikipedia.org/wiki/List_of_Mountain_Dew_flavors_and_varieties) by its contributors ([history](https://en.wikipedia.org/w/index.php?title=List_of_Mountain_Dew_flavors_and_varieties&action=history)), snapshot of 2026-10-10. New flavours, and status, market and availability details, are researched daily with AI assistance from news reports and company announcements, linked in each entry's `sourceURL` and written in our own words.

Changes from the article: kept each entry's name and the first sentence of its notes; removed citation markers; combined the tables into one list; removed a leading "Mountain Dew" from names; added "(Energy)" to four energy drink names; left out alcoholic products and two repeated entries; added `id`, `status`, `markets`, `availability`, `zeroSugar`, `since`, `update` and `sourceURL`; added entries for flavours released after the snapshot.

The catalog is licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). This license covers the catalog data only, not the names, which may be trademarks of their owners. This is an unofficial fan project, not affiliated with or endorsed by any brand owner or by Wikipedia.
