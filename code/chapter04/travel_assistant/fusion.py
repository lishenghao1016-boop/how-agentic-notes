"""按来源身份合并不同检索路径的候选。"""
def fuse(rankings, k=60, limit=3):
    scores, items = {}, {}
    for ranking in rankings:
        seen = set()
        for rank, item in enumerate(ranking, start=1):
            key = (item["name"], item["version"], item["start"], item["end"])
            if key in seen:
                continue
            seen.add(key)
            items[key] = item
            scores[key] = scores.get(key, 0) + 1 / (k + rank)
    keys = sorted(scores, key=scores.get, reverse=True)[:limit]
    return [{**items[key], "fusion_score": scores[key]} for key in keys]
