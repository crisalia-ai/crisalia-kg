# Sample acts

Six small acts in the multi-version Akoma Ntoso format of Normattiva Open Data, used by `make sample` and by the
continuous integration:

| key | act | versions |
|---|---|---|
| `PPR_1948_048U1053` | D.P.R. 2 August 1948, n. 1053, telegraph rates within the Republic | 2 |
| `PLL_1948_048U0564` | Legislative decree 23 April 1948, n. 564, magistrate's court of Carbonia | 2 |
| `PLL_1948_048U0927` | Legislative decree 7 May 1948, n. 927, limit of the financing in US dollars | 3 |
| `PLE_1948_048U1346` | Law 3 November 1948, n. 1346, changes to the state budget estimates | 2 |
| `PDL_1952_052U0190` | Decree-law 8 April 1952, n. 190, tax regime of seed oils | 2 |
| `PDL_1957_057U1193` | Decree-law 20 December 1957, n. 1193, extension of a deadline on cinematography | 2 |

`akn/TIPO/TIPO_ANNO.zip` holds only the files of these acts, with the same names and folders as the packages of the
portal. `catalogue.tsv` and `frame.tsv` are the rows of the build catalogue for the same acts; `@SAMPLES@` is replaced
with the absolute path of this folder at run time.

## License and attribution

Source: Normattiva Open Data, https://dati.normattiva.it. The data are
released under the Creative Commons Attribution 4.0 International license (CC BY 4.0,
https://creativecommons.org/licenses/by/4.0/). The files are unchanged, except that only the acts listed above were
kept in each package.
