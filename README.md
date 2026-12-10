A common place to identify and share definitions of groups/clusters for pools in the Cardano ecosystem.
The definition of group/cluster is usually very loosely held, allowing many to leverage the wordings. Essentially a pool that may be sharing Core/Relays, Marketing, provisioning pool as a part of a service - are all eligible to be reported to `addendum.json` file on this repository.

The repo in itself could also further be helpful for disputes resolutions/sharing metadata-related information or rules across various tools.

Anyone is free to add commits, we'd expect at least 3 of the existing collaborators to be on same page before it is merged.

In order to add a known pool cluster that's not already in the list, you can directly use [this link](https://github.com/cardano-community/pool_groups/edit/main/addendum.json).

## Data sources

The list is rebuilt by `update_pools.py` (Python 3.15, run every 12 hours via GitHub Actions) from:

| Source | Endpoint | Usage |
| --- | --- | --- |
| [Koios](https://koios.rest) | `api.koios.rest/api/v1/pool_list` | Authoritative list of registered pools and tickers |
| [BalanceAnalytics](https://www.balanceanalytics.io) | `www.balanceanalytics.io/api/groupdata.json` | Preferred group naming, also identifies single pool operators |
| [ADAStat](https://adastat.net) | `api.adastat.net/rest/v1/poolclusters.json` | Pools that publicly declare themselves as a cluster |
| Manual addendum | `addendum.json` in this repo | Clusters/SPaaS participants confirmed by shared infrastructure that neither provider reports |

Groups with a single pool in BalanceAnalytics are treated as single pool operators, and manual addendum entries only fill in pools that the API sources consider single pool operators.

## Generated files

- `spos.json` - every registered pool, with `group`, `adastat_group` and `balanceanalytics_group` values (`null` where unknown)
- `pool_clusters.json` - pools that belong to a group/cluster
- `singlepooloperators.json` - pools that are not identified as part of any group
