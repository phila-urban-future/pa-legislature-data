# Pennsylvania General Assembly legislative record

> **Status: under construction.** Nothing has been harvested yet. This
> README describes what the repository will hold. Before you add anything,
> read [`docs/ORGANIZATION.md`](docs/ORGANIZATION.md), which explains how to
> build it. To see real records in the proposed shape, look in
> [`examples/`](examples).

Every bill and resolution in the Pennsylvania House and Senate, with:

- sponsors
- printer's numbers
- action histories
- floor and committee roll calls
- amendments

Each record is a plain-text file that you can read, diff and cite.

Published by the **Center for Philadelphia's Urban Future** as the companion
to [`phl-council-data`](https://github.com/phila-urban-future/phl-council-data)
(Philadelphia City Council). The two repositories share a layout, field names
and CSV shapes, so one analysis can read either jurisdiction.

The data comes from [palegis.us](https://www.palegis.us/data): the
per-session Bill History export, the chamber RSS feeds, roll-call pages and
member directories.

## Planned layout

| Folder | One file per |
|---|---|
| `bills/<session>/<bill>.toml` | bill or resolution, with its sponsors, printer's numbers, actions and roll calls |
| `members/<member_id>.toml` | legislator, with each House or Senate term |
| `committees/<chamber>/<code>.toml` | standing committee |
| `districts/<map>/<chamber>/<district>.toml` | House or Senate district under a given map, with its counties, municipalities and Census facts; shapes as GeoJSON |
| `harvester/` | the code that collects and loads all of the above |

The records will form a [gitsheets](https://github.com/JarvusInnovations/gitsheets)
store, the same as `phl-council-data`. Each folder is a sheet declared in
`.gitsheets/`, with a JSON Schema that every write is validated against.

## License

When data lands here, it will use the same licenses as `phl-council-data`:

- **Data:** CC BY 4.0.
- **Code:** Apache 2.0.
