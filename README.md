# JSON CSV Data Diff (GitHub Action)

Compare two versions of a data file — **JSON array, JSONL or CSV** — by a key, and get the **new, changed and removed rows** in your job summary. Changed rows show each field's old and new value, with number deltas.

Typical uses:

- Review data PRs: see what a pull request really changes in `products.json` or `prices.csv`, not a 5,000-line text diff
- Scheduled scrapers that commit their output: list only what changed since the last commit
- Guard a dataset: fail the build when rows disappear

Runs on [Apify](https://apify.com) with the Actor [`halhalha/dataset-diff`](https://apify.com/halhalha/dataset-diff).

## Usage: compare a file with the version on the base branch

```yaml
name: Data diff
on:
  pull_request:
    paths: ["data/products.json"]

jobs:
  diff:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - name: Old version from the base branch
        run: git show "origin/${{ github.base_ref }}:data/products.json" > /tmp/products.old.json || echo "[]" > /tmp/products.old.json
      - uses: halhalha/json-csv-data-diff@v1
        with:
          apify-token: ${{ secrets.APIFY_TOKEN }}
          current-file: data/products.json
          previous-file: /tmp/products.old.json
          key-fields: sku
          ignore-fields: scrapedAt
          fail-on: removed
```

## Usage: what did today's scraper run change?

```yaml
      - run: git show HEAD~1:output/jobs.jsonl > /tmp/jobs.old.jsonl || true
      - uses: halhalha/json-csv-data-diff@v1
        with:
          apify-token: ${{ secrets.APIFY_TOKEN }}
          current-file: output/jobs.jsonl
          previous-file: /tmp/jobs.old.jsonl
          key-fields: url
          compare-fields: title, salary
```

## Inputs

| Input | Required | Default | What it does |
|---|---|---|---|
| `apify-token` | yes | | Your Apify API token. Add it as a repository secret. |
| `current-file` | yes | | New version (`.json` array, `.jsonl`/`.ndjson`, or `.csv`). A JSON object with an `items`, `data`, `results` or `rows` array also works. |
| `previous-file` | yes | | Old version. A missing file counts as empty (everything is new). |
| `key-fields` | yes | | Field(s) that identify a row between versions, e.g. `id`, `url`, `sku`. Several fields together form one key. Dot paths work (`shop.id`). |
| `ignore-fields` | no | | Fields that change every time, e.g. `scrapedAt` |
| `compare-fields` | no | | Only these fields count as a change, e.g. `price, inStock` |
| `numbers-as-numbers` | no | `true` | Treat number text (`"10"`, `"4.5"`) as numbers, so a CSV and a JSON version of the same data compare equal. Text with leading zeros (`"01234"`) stays text. |
| `fail-on` | no | `none` | `none`, `removed`, `changed` (changed or removed) or `any` |
| `max-rows` | no | `50` | Most changes listed in the job summary |
| `report-path` | no | `data-diff-report.json` | Full JSON report (every change, field by field) |

## Outputs

`new`, `changed`, `removed` (counts) and `report` (path of the JSON report).

## Limits and cost

- Both files together up to about 8 MB. For bigger data, keep it in Apify datasets and call the Actor directly.
- The comparison runs on your Apify account: **$0.005 per 1,000 rows compared** (both versions counted), minimum $0.005 per run. Apify's free plan includes monthly credit. Create a token at [Apify Console → Settings → Integrations](https://console.apify.com/settings/integrations).

## Also usable without GitHub

The same comparison runs from the Apify API, Python, n8n, Make, Zapier or an AI agent (MCP: `https://mcp.apify.com?tools=halhalha/dataset-diff`). It can also compare two Apify datasets directly and remember the last run for you. See the [Actor page](https://apify.com/halhalha/dataset-diff).

## License

MIT
