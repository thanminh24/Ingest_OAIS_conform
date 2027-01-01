# From submitted files to a long-term archive package

A pipeline that takes a package of documents (SIP), checks it, turns the PDFs into TIFF images, and builds an archive package (AIP). It follows the OAIS model for digital archives. Temporal runs it as a workflow.

![A submitted package is checked, converted and packed, then recorded in Postgres and Elasticsearch](figures/overview.png)

## 1. Install

Needed: Docker with Compose, and Python 3.9 or newer.

```bash
git clone https://github.com/thanminh24/Ingest_OAIS_conform.git
cd Ingest_OAIS_conform
```

DROID is too large to keep here. Download it once:

```bash
curl -LO https://repo1.maven.org/maven2/uk/gov/nationalarchives/droid-binary/6.9.10/droid-binary-6.9.10-bin.zip
unzip -q droid-binary-6.9.10-bin.zip -d docker/droid/dist
```

Start the services and load the format rules:

```bash
pip install -r requirements.txt
docker compose -f docker/setup/docker-compose.yml --profile tools build
docker compose -f docker/setup/docker-compose.yml --profile tools up -d
docker exec -i sip_poc_postgres psql -U sip -d sip < scripts/fpr_seed.sql
```

## 2. Settings

Logins are local defaults. Change them before any other use.

| What | Where |
| --- | --- |
| Postgres name, user and password | `docker/setup/docker-compose.yml` |
| The same for the pipeline | `--fpr-dsn` of `temporal.run_aip` |
| Elasticsearch address | `--es-url` |
| Output folder | `--oais-root` |

## 3. Run

Start the worker, then send it the sample from a second terminal:

```bash
python -m temporal.worker
python -m temporal.run_aip --ingest-dir samples/sip_out_A06.32-001-06-0002
```

The Temporal page is at http://localhost:8233. The result is a folder in `runs/`
and a `.7z` file in `OAIS_ARCHIVE/`.

Check the file list of the archive, without Docker:

```bash
pip install pytest
python -m pytest
```

## 4. Result

On 22 December 2025 the sample package with 9 PDFs went through all steps and
gave 9 TIFF files, one `.7z` archive and one row in Postgres.

## 5. Code layout

```text
temporal/         workflow, worker and start command
aip_pipeline.py   the steps in order
scripts/          reading the package, format rules, packing, saving
docker/           images for the tools, and the Compose file
samples/          one public sample package
tests/            checks of the archive's file list
```

The sample follows Circular 05/2025/TT-BNV of the Vietnamese Ministry of Home Affairs.

## Known limits

- This is a proof of concept. It was not run again when the repo was cleaned for
  publishing.
- Only PDF and TIFF are handled.
- The later quality check of the finished package is not built yet.
- The METS file of the archive package is minimal.

## License

[MIT](LICENSE)
