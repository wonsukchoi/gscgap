"""Gap analysis — turn raw GSC query rows into content opportunities.

The core idea: queries with lots of impressions and zero clicks are people
searching for something your site *almost* provides. Rank them by how much
traffic a fix would unlock.
"""

import re

# Only treat queries as actionable if they have at least this many impressions.
MIN_IMPRESSIONS = 50

# Position band: on page 1-2 but not in the top 10 yet. Best ROI for content.
MIN_POSITION = 5.0
MAX_POSITION = 15.0

# Collapse queries that share a stem: "react to nextjs", "react to next js",
# "react-to-nextjs-migration" are all the same opportunity.
NORMALIZE_RE = re.compile(r"[^a-z0-9]+")


def normalize_query(q):
    return NORMALIZE_RE.sub(" ", q.lower()).strip()


def _tokens(query):
    """Significant tokens: stopwords removed, compound words split.

    Splits known tech suffixes so "nextjs" == "next js", "seo tools" ==
    "seo-tools", etc. — the common ways query variants differ.
    """
    SUFFIXES = ("js", "ts", "api", "app", "seo", "ui", "ux", "css",
                "html", "ai", "url", "pdf", "gpt", "ml", "qr", "vpn")
    stop = {
        "the", "a", "an", "of", "for", "to", "in", "on", "with", "and",
        "how", "what", "why", "best", "vs", "versus", "guide", "your", "my",
        "near", "me", "top", "use", "using", "vs", "free",
    }
    words = query.split()
    out = []
    for w in words:
        if w in stop or len(w) < 2:
            continue
        for suffix in SUFFIXES:
            if w != suffix and w.endswith(suffix):
                w = w[: -len(suffix)] + " " + suffix
                break
        out.extend(w.split())
    return out


def _similarity(a, b):
    """Jaccard similarity of two token sets."""
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 1.0
    union = sa | sb
    if not union:
        return 0.0
    return len(sa & sb) / len(union)


def _score(row):
    """Opportunity score: more impressions + closer to page 1 = higher."""
    impressions = row["impressions"]
    position = row["position"]
    return impressions * (20.0 - position) / 10.0


def find_gaps(rows, min_impressions=MIN_IMPRESSIONS,
              min_position=MIN_POSITION, max_position=MAX_POSITION):
    """Filter GSC query rows to the opportunity band and rank them."""
    scored = []
    for row in rows:
        # The GSC API returns queries under `keys`; support both shapes.
        keys = row.get("keys") or []
        query = (row.get("query") or (keys[0] if keys else "")).strip()
        impressions = row.get("impressions", 0)
        clicks = row.get("clicks", 0)
        position = row.get("position", 100.0)
        if not query:
            continue
        if clicks > 0:
            continue
        if impressions < min_impressions:
            continue
        if position < min_position or position > max_position:
            continue
        scored.append({
            "query": query,
            "normalized": normalize_query(query),
            "impressions": impressions,
            "clicks": clicks,
            "position": position,
            "ctr": 0.0,
            "score": _score(row),
        })
    scored.sort(key=lambda r: r["score"], reverse=True)
    return scored


def group_variants(gaps, min_similarity=0.6):
    """Cluster queries that are variants of the same opportunity.

    Two queries merge when their significant tokens overlap enough
    (Jaccard similarity >= min_similarity). Aggregated impressions,
    shortest query wins the label, best position wins.
    """
    groups = []
    for g in gaps:
        tokens = _tokens(g["normalized"])
        best = None
        best_sim = 0.0
        for group in groups:
            sim = _similarity(tokens, group["_tokens"])
            if sim > best_sim:
                best_sim = sim
                best = group
        if best is not None and best_sim >= min_similarity:
            base = best
            base["impressions"] += g["impressions"]
            base["variants"] += 1
            if len(g["query"]) < len(base["query"]):
                base["query"] = g["query"]
                base["normalized"] = g["normalized"]
                base["_tokens"] = tokens
            base["position"] = min(base["position"], g["position"])
            base["score"] += g["score"]
        else:
            entry = dict(g)
            entry["variants"] = 1
            entry["_tokens"] = tokens
            groups.append(entry)
    for g in groups:
        g.pop("_tokens", None)
    return sorted(groups, key=lambda r: r["score"], reverse=True)


def top_gaps(gaps, limit=15):
    return gaps[:limit]
