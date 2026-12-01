# Third-party notices

## binlist / binlist-data

- Project: https://github.com/binlist/data
- Use: supplemental BIN/IIN records.
- Notes: official public dataset used by binlist.net. Keep source attribution.

## NDT-BIN-Database

- Project: https://github.com/nguyenduytan/NDT-BIN-Database
- Use: large BIN/IIN dataset with issuer, country, scheme, type and level.
- License: MIT. Preserve the project name, author and license notice.

## OpenBIIN

- Project: https://github.com/Wayproyect/openbiin
- Use: BIN6 and 8-digit sub-range records with issuer, country, brand and type.
- License: GPL-3.0. Data and derived data packages are handled under GPL-3.0.

## chakahao

- Site: https://www.chakahao.com/
- Use: Chinese BIN and issuing-bank metadata, including regional and rural banks.
- Notes: public pages were used for attribution data. Review site terms before redistribution.

## freebinchecker

- Site: https://www.freebinchecker.com/
- Use: international BIN lists, country/bank drill-down pages and bank metadata.
- Notes: public pages were used for attribution data. Respect rate limits and site terms.

## mledoze/countries

- Project: https://github.com/mledoze/countries
- Use: ISO 3166 country names, numeric codes, currencies and coordinates.
- Notes: retain source attribution and applicable license notice.

## Data quality

Records may contain upstream conflicts. `qc`, `conflicts`, `infer` and `source`
fields are retained so users can distinguish source values, derived values and
unknown data. A CONFIRMED lookup result means a BIN was found locally; it does
not prove that a card exists, is active or has funds.
