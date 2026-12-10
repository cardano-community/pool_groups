#!/usr/bin/env python3
# Objective:
# - Identify pool as individual vs clusters without relying on self-declared elections
#   (which can easily be rigged using social nuances) from more than one source
# - Have strict tolerance: This may mean that a pool whose metadata is updated might take
#   a bit to show up due to the way offline-pool metadata information is designed. All
#   professional SPOs are expected to be aware of the time it takes for this update in metadata
#   aggregators and are expected to accept risk or keep both version of metadata valid for a period.
# - Any mismatch between providers is controlled at source and atleast raised via github issue by relevant pool operator.
#
# High-Level Flow:
# - Download the list of all registered pools from Koios.
# - Download pool group information from BalanceAnalytics and ADAStat.
#   Any manual additions are in addendum.json.
#   - balance_js : pools not part of a group have group = null/SINGLEPOOL
#   - adastat_js : pools not part of a cluster are not in the list
#   - manual_js : clusters, SPaaS participants, etc. reported manually
# - For each registered pool:
#   - Record balanceanalytics_group and adastat_group (null when source has no entry)
#   - Prefer BalanceAnalytics naming over ADAStat when both list a group
#   - Fall back to ADAStat naming, then to addendum.json
# - Second pass: for every ADAStat cluster, use the most common non-single
#   BalanceAnalytics group name for the whole cluster (ties resolved by name).
# - Write spos.json (all pools), pool_clusters.json (grouped pools) and
#   singlepooloperators.json (pools that were not identified as part of a group).

import json
import sys
import time
import traceback
from collections import Counter
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import jsbeautifier

KOIOS_POOL_LIST_URL = (
  'https://api.koios.rest/api/v1/pool_list'
  '?select=pool_id_bech32,ticker,pool_status&pool_status=eq.registered'
  '&offset={offset}&limit={limit}&order=pool_id_bech32.asc'
)
ADASTAT_URL = 'https://api.adastat.net/rest/v1/poolclusters.json'
BALANCE_ANALYTICS_URL = 'https://www.balanceanalytics.io/api/groupdata.json'
clustersf = 'pool_clusters.json'
spof = 'singlepooloperators.json'
addendumf = 'addendum.json'
allf = 'spos.json'

def load_json(url, attempts=5, timeout=60):
  """Download url and return its decoded JSON body, retrying transient failures."""
  last_error = None
  for attempt in range(1, attempts + 1):
    try:
      request = Request(url, headers={'User-Agent': 'pool_groups-updater'})
      with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())
    except HTTPError as error:
      last_error = error
      # Only retry rate limiting and server-side errors
      if error.code != 429 and error.code < 500:
        break
    except (URLError, TimeoutError, json.JSONDecodeError) as error:
      last_error = error
    if attempt < attempts:
      print(f"Retrying {url} after error: {last_error} (attempt {attempt}/{attempts})")
      time.sleep(attempt * 2)
  raise RuntimeError(f"Unable to download {url}: {last_error}")

def save_json(obj, jsonfile):
  """Save Object argument to JSON file argument."""
  options = jsbeautifier.default_options()
  options.indent_size = 2
  options.preserve_newlines = False
  with open(jsonfile, 'w', encoding='utf-8') as f:
    f.write(jsbeautifier.beautify(json.dumps(obj, indent=2, sort_keys=True), options))

def open_json(jsonfile):
  """Open JSON file argument and return it as object."""
  try:
    with open(jsonfile, encoding='utf-8') as f:
      return json.load(f)
  except FileNotFoundError:
    save_json({}, jsonfile)
    return {}

def previous_tickers():
  """Map pool id to last published ticker, used when Koios metadata is missing."""
  try:
    with open(allf, encoding='utf-8') as f:
      return {pool['pool_id_bech32']: pool.get('ticker') for pool in json.load(f)}
  except (OSError, json.JSONDecodeError, TypeError, KeyError, AttributeError):
    return {}

def fetch_koios_pools(limit=1000):
  """Return every registered pool reported by Koios, following pagination."""
  pools = []
  offset = 0
  while offset <= 100000:
    page = load_json(KOIOS_POOL_LIST_URL.format(offset=offset, limit=limit))
    if not isinstance(page, list):
      raise RuntimeError(f"Unexpected Koios pool_list response: {str(page)[:200]}")
    pools.extend(page)
    if len(page) < limit:
      return pools
    offset += limit
  raise RuntimeError("Koios pool_list pagination did not terminate after 100000 pools")

def main():
  try:
    koios_pool_list = fetch_koios_pools()
    adastat_js = load_json(ADASTAT_URL)
    balance_js = load_json(BALANCE_ANALYTICS_URL)
    manual_js = open_json(addendumf)

    # Guard against empty upstream responses wiping out all definitions
    if not koios_pool_list:
      raise RuntimeError("Koios pool_list returned no pools")
    if (not isinstance(balance_js, list) or not balance_js
        or not isinstance(balance_js[0], dict)
        or not balance_js[0].get('pool_group_json')):
      raise RuntimeError("BalanceAnalytics returned no pool groups")
    if not isinstance(adastat_js, dict) or not adastat_js.get('rows'):
      raise RuntimeError("ADAStat returned no pool clusters")

    # BalanceAnalytics: groups with a single pool are effectively single pool operators
    bal_group_size = {}
    for bal_pool in balance_js[0]['pool_group_json']:
      group = bal_pool.get('pool_group')
      if group is not None:
        bal_group_size[group] = bal_group_size.get(group, 0) + 1
    bal_by_pool = {}
    for bal_pool in balance_js[0]['pool_group_json']:
      poolid = bal_pool.get('pool_hash')
      if poolid is None:
        continue
      group = bal_pool.get('pool_group')
      if group is not None and bal_group_size[group] == 1:
        group = 'SINGLEPOOL'
      bal_by_pool.setdefault(poolid, group)

    as_by_pool = {}
    for row in adastat_js['rows']:
      poolid = row.get('pool_id_bech32')
      if poolid is None or row.get('cluster_name') is None:
        continue
      as_by_pool.setdefault(poolid, row['cluster_name'])

    manual_by_pool = {}
    for group_name, group in manual_js.items():
      for poolid in group.get('pools', {}):
        manual_by_pool[poolid] = group_name

    prev_tickers = previous_tickers()
    spos, as_groups = {}, {}
    grplist, singlepooloperatorlist, spolist = [], [], []

    # for now start off assuming every pool is single-operator, until discovered to be otherwise
    for koios_pool in koios_pool_list:
      poolid = koios_pool['pool_id_bech32']
      bal_group = bal_by_pool.get(poolid)
      as_group = as_by_pool.get(poolid)
      group = None
      # Prefer naming convention from BalanceAnalytics over ADAStat
      if bal_group not in (None, 'SINGLEPOOL'):
        group = bal_group
      if as_group is not None:
        as_groups.setdefault(as_group, []).append(poolid)
        if group is None:
          group = as_group
      # Match found for manual addendum to override single pool operator definition
      if group is None and poolid in manual_by_pool:
        group = manual_by_pool[poolid]
      spos[poolid] = {
        "pool_id_bech32": poolid,
        "ticker": koios_pool['ticker'] or prev_tickers.get(poolid),
        "group": group,
        "balanceanalytics_group": bal_group,
        "adastat_group": as_group,
      }

    # Loop through every pool in adastat group list, to fill in groupings from balance analytics
    for as_pools in as_groups.values():
      votes = Counter(
        spos[p]['balanceanalytics_group'] for p in as_pools
        if spos[p]['balanceanalytics_group'] not in (None, 'SINGLEPOOL')
      )
      if votes:
        bal_grpname = min(votes.items(), key=lambda v: (-v[1], v[0]))[0]
        for as_pool in as_pools:
          spos[as_pool]["group"] = bal_grpname

    for spo in sorted(spos):
      spolist.append(spos[spo])
      if spos[spo]["group"] is not None:
        grplist.append(spos[spo])
      else:
        singlepooloperatorlist.append(spos[spo])

    if len(grplist) <= 100:
      print("Something went wrong, pool_group size was unexpectedly too low: "
            + str(len(grplist)))
      sys.exit(1)
    save_json(spolist, allf)
    save_json(grplist, clustersf)
    save_json(singlepooloperatorlist, spof)
  except Exception as e:
    print("Exception: " + str(e))
    traceback.print_exc()
    sys.exit(1)

if __name__ == '__main__':
  main()
