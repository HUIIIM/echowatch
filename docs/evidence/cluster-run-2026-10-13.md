# Cluster run — A5 event clustering on the real database

Date: 2026-10-13 (round 2, batch 3-c)
Code: `listen_mvp/analysis/cluster.py` (`cluster_items`, default
threshold 0.5) over `listen_mvp/dedupe.py` layer-2 similarity.
Data: `data/listen.db`, all 187 items (gdelt 75, hn 50, bluesky 25,
reddit 22, rss 7, techcrunch 7, web 1).

## Method

Two items are linked when any rule fires; clusters are the connected
components (union-find):

- identical canonical URL (both URLs non-empty);
- title similarity >= 0.5, or title+body similarity >= 0.65
  (similarity = 0.7 token Jaccard + 0.3 word-3-gram Jaccard over
  normalized, lightly stemmed tokens);
- shared multi-word capitalized entity in both titles plus title
  token Jaccard >= 0.25.

Cluster label = medoid title (member most similar to the rest).

## Results

- **166 clusters** from 187 items.
- **11 multi-item clusters** holding 32 items; **155 singletons**.
- **Singleton ratio: 93.4% of clusters (155/166); 82.9% of items
  (155/187) sit in a singleton cluster.**
- Size histogram: 7x1, 4x1, 3x3, 2x6, 1x155.

The corpus is genuinely sparse for clustering: the seven sources were
collected with different keywords and windows, so most items are the
only mention of their story in this snapshot. The singleton ratio
reflects the corpus, not a clustering failure - where the same story
does appear more than once, it is found (below).

## Largest / notable clusters

1. **size 7, reddit, span 0.1h** - "The Death of the Witness" x7:
   the same story cross-posted to seven subreddits. Layer-1 hash
   dedupe could not catch these (different URLs); layer 2 did.
2. **size 4, bluesky, span 0.0h** - four JD Supra-affiliated accounts
   posted the identical text "Contracting Opportunities and
   Challenges for Emerging Agentic AI Companies" (bluesky items carry
   no title; the merge is on body similarity = 1.0). Correct.
3. **size 3, hn, span 178.7h** - "An AI agent published a hit piece
   on me" + two follow-up posts. One story arc rather than one story;
   flagged as the loosest merge in the run.
4. **size 3, gdelt** - "Sigenergy Unveils the Latest Energy Solutions
   at Malaysia IGEM 2026" x3 and "Microsoft, Nvidia push AI agents
   onto personal computers" x3: wire syndication copies.
5. **size 2, bluesky** - two biorxiv mirror accounts, identical
   "Pan-cancer estimation..." post text (similarity 1.0). Correct.

## Defects found by this run and fixed in code

1. **Empty-URL false merge**: `canonical_url("")` is the same
   placeholder for every URL-less item, so URL-less items merged.
   Fix: URL rule now requires non-empty URLs on both sides
   (regression test `test_empty_url_items_do_not_merge`).
2. **Rubric-as-entity false merge**: "Launch HN:" was extracted as
   the entity "Launch HN", merging two unrelated product launches.
   Fix: a capitalized phrase immediately followed by ':' is treated
   as a rubric prefix, not an entity (regression test
   `test_rubric_prefix_is_not_an_entity`). The "Launch HN" pair no
   longer merges; the "Cerebras CEO" entity merge in the unit tests
   still works.

## Known borderline miss (recorded, not tuned away)

The two "Kroger to lay off 3,000 ..." bluesky posts are the same
story but score 0.564 on title+body similarity, below the 0.65
full-text bar, so they stay separate. Lowering the bar globally would
risk worse false merges elsewhere; the threshold stays configurable
per call.
