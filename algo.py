"""SeatDesk algorithms toolkit (standard library only)."""


def merge_sorted(a, b, key=lambda x: x):
    """Merge two lists, each already sorted by key. Ties: the element from a comes first. O(n + m)."""
    merged = []
    i = j = 0
    while i < len(a) and j < len(b):
        if key(b[j]) < key(a[i]):  # strictly smaller, so on a tie a goes first
            merged.append(b[j])
            j += 1
        else:
            merged.append(a[i])
            i += 1
    merged.extend(a[i:])
    merged.extend(b[j:])
    return merged


def second_highest_fare(fares):
    """Second-largest DISTINCT value, or None. One pass, no sorting. O(n)."""
    largest = second = None
    for fare in fares:
        if largest is None or fare > largest:
            second = largest
            largest = fare
        elif fare < largest and (second is None or fare > second):
            second = fare
        # fare == largest: ignored, because we want distinct values
    return second


def duplicate_bookings(bookings):
    """Sorted (passenger_id, trip_id) pairs that occur more than once. One pass with a dict."""
    counts = {}
    for booking in bookings:
        pair = (booking["passenger_id"], booking["trip_id"])
        counts[pair] = counts.get(pair, 0) + 1
    return sorted(pair for pair, n in counts.items() if n > 1)


def pairs_for_budget_nested(fares, budget):
    """Index pairs (i, j), i < j, with fares[i] + fares[j] == budget. Two loops. O(n^2)."""
    pairs = []
    comparisons = 0
    for i in range(len(fares)):
        for j in range(i + 1, len(fares)):
            comparisons += 1
            if fares[i] + fares[j] == budget:
                pairs.append((i, j))
    return pairs, comparisons


def pairs_for_budget_hashed(fares, budget):
    """Same pairs as the nested version, with one dict lookup per fare. O(n)."""
    seen = {}  # fare value -> earlier indices holding it
    pairs = []
    lookups = 0
    for j, fare in enumerate(fares):
        lookups += 1
        for i in seen.get(budget - fare, []):
            pairs.append((i, j))
        seen.setdefault(fare, []).append(j)
    pairs.sort()
    return pairs, lookups


def cosine_similarity(a, b):
    """dot(a, b) / (|a| * |b|); 0.0 if either vector has zero length."""
    dot = sum(x * y for x, y in zip(a, b))
    mag_a = sum(x * x for x in a) ** 0.5
    mag_b = sum(y * y for y in b) ** 0.5
    if mag_a == 0 or mag_b == 0:
        return 0.0
    return dot / (mag_a * mag_b)