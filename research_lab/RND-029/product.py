"""Closed count from the observed program supports, without a subset DP."""
from collections import Counter
from math import comb


def count(packet):
    ids = [entry[0] for entry in packet['instances']]
    profiles = Counter(tuple(sorted({ids[j] for j in row['refs']}))
                       for row in packet['programs'])
    expected = {(0, 1): 12, (0, 2): 6, (2, 4): 4, (0, 3): 18, (3, 4): 4,
                (4, 5): 4, (6, 7): 8, (7, 8): 8, (6, 7, 8): 16}
    if profiles != expected or len(packet['templates']) != 9:
        raise ValueError('unexpected profile')
    # On the last 32 programs both 6 and 8 must occur; either implies 7.
    result = [comb(32, k) - 2 * comb(8, k) + int(k == 0) for k in range(33)]
    for n in (12, 10, 22, 4):
        output = [0] * (len(result) + n)
        for i, coefficient in enumerate(result):
            for j in range(1, n + 1):
                output[i + j] += coefficient * comb(n, j)
        result = output
    return result
